import io
import zipfile

from tests.test_workflow import _make_wav_bytes
from app.services import engine as eng_mod


def test_applicable_agent_selection_skips_irrelevant_specialists(client, investigator_headers):
    # Claim-only investigation: should run Claim Verification + Response & Report and mark media/social agents SKIPPED
    res = client.post(
        "/api/v1/investigations",
        json={
            "title": "Claim Only Triage",
            "submitted_claim": "Officials announced scheduled power maintenance on 2026-12-11.",
            "async_mode": False,
        },
        headers=investigator_headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["status"] == "COMPLETED"
    by_name = {a["agent_name"]: a for a in data["agents"]}
    assert by_name["Claim Verification"]["status"] == "COMPLETED"
    assert by_name["Visual Forensics"]["status"] == "SKIPPED"
    assert by_name["Audio Intelligence"]["status"] == "SKIPPED"
    assert by_name["Social Propagation"]["status"] == "SKIPPED"
    assert by_name["Media Provenance"]["status"] == "SKIPPED"
    assert by_name["Response & Report"]["status"] == "COMPLETED"

    # Audio-only upload: should skip Visual Forensics and Social Propagation, run Audio + Provenance + Claim
    wav = _make_wav_bytes(freq_hz=500.0, duration_s=0.3)
    up = client.post(
        "/api/v1/media/upload",
        files={"file": ("speech.wav", wav, "audio/wav")},
        headers=investigator_headers,
    )
    assert up.status_code == 200
    mid = up.json()["media_asset_id"]
    audio_inv = client.post(
        "/api/v1/investigations",
        json={
            "title": "Audio Only Case",
            "media_asset_id": mid,
            "submitted_claim": "Speaker claims emergency closure.",
            "async_mode": False,
        },
        headers=investigator_headers,
    )
    assert audio_inv.status_code == 200
    by_name_a = {a["agent_name"]: a for a in audio_inv.json()["agents"]}
    assert by_name_a["Audio Intelligence"]["status"] in {"COMPLETED", "PARTIAL"}
    assert by_name_a["Media Provenance"]["status"] in {"COMPLETED", "PARTIAL"}
    assert by_name_a["Claim Verification"]["status"] == "COMPLETED"
    assert by_name_a["Visual Forensics"]["status"] == "SKIPPED"


def test_partial_agent_failure_preserves_other_outputs_and_conflicts(client, investigator_headers, monkeypatch):
    post = client.get("/api/feed?scenario_id=scenario_02&limit=1", headers=investigator_headers).json()[0]

    def failing_visual(*_args, **_kwargs):
        raise RuntimeError("Simulated transient visual worker crash")

    monkeypatch.setitem(eng_mod.SPECIALIST_MAP, "Visual Forensics", failing_visual)
    res = client.post(
        "/api/v1/investigations",
        json={"post_id": post["id"], "async_mode": False},
        headers=investigator_headers,
    )
    assert res.status_code == 200, res.text
    d = res.json()
    assert d["status"] == "UNDER_REVIEW"
    by_name = {a["agent_name"]: a for a in d["agents"]}
    assert by_name["Visual Forensics"]["status"] == "FAILED"
    assert by_name["Visual Forensics"]["attempt_count"] == 2
    assert by_name["Claim Verification"]["status"] == "COMPLETED"
    assert by_name["Social Propagation"]["status"] == "COMPLETED"
    assert any(c["conflict_type"] == "PARTIAL_ORCHESTRATION_FAILURE" for c in d["conflicting_findings"])

    # Restore Visual Forensics and retry from checkpoint: Visual Forensics recovers without losing Claim Verification
    monkeypatch.undo()
    retry = client.post(
        f"/api/v1/investigations/{d['id']}/transition",
        json={"action": "retry", "resume_from_checkpoint": True, "reason": "Recover failed visual agent"},
        headers=investigator_headers,
    )
    assert retry.status_code == 200
    with client.stream("GET", f"/api/v1/investigations/{d['id']}/stream", headers=investigator_headers) as stream:
        lines = [line for line in stream.iter_lines() if line.startswith("data:")]
        assert len(lines) >= 1

    fresh = client.get(f"/api/v1/investigations/{d['id']}", headers=investigator_headers).json()
    assert fresh["status"] == "COMPLETED"
    assert any(e["event_type"] == "AGENT_SELECTION_PLAN" for e in fresh["timeline"])


def test_conflicting_findings_detection_and_report_preview_generation(client, investigator_headers):
    conflicts = eng_mod.detect_conflicting_findings(
        [
            {
                "agent_name": "Claim Verification",
                "status": "COMPLETED",
                "findings": {
                    "verdict": "CONFLICTING_EVIDENCE",
                    "supporting_evidence": 2,
                    "contradicting_evidence": 1,
                    "sub_claim_assessments": [
                        {"claim_text": "Part A", "verdict": "SUPPORTED"},
                        {"claim_text": "Part B", "verdict": "CONTRADICTED"},
                    ],
                },
            },
            {
                "agent_name": "Media Provenance",
                "status": "COMPLETED",
                "findings": {"provenance": "VALID_PROVENANCE_FOUND"},
            },
        ]
    )
    ctypes = {c["conflict_type"] for c in conflicts}
    assert "CLAIM_EVIDENCE_DISAGREEMENT" in ctypes
    assert "SUB_CLAIM_DIVERGENCE" in ctypes

    # Create case, add note, generate new report version, preview JSON, and export all formats
    inv = client.post(
        "/api/v1/investigations",
        json={
            "title": "Report Synthesis & Preview Test",
            "submitted_claim": "City officials confirmed bridge status.",
            "async_mode": False,
        },
        headers=investigator_headers,
    ).json()
    inv_id = inv["id"]

    client.post(
        f"/api/v1/investigations/{inv_id}/notes",
        json={"content": "Human analyst verified timeline against municipal archive."},
        headers=investigator_headers,
    )
    snap = client.post(
        f"/api/v1/investigations/{inv_id}/reports",
        json={"reason": "Post-note analyst report snapshot"},
        headers=investigator_headers,
    )
    assert snap.status_code == 200
    assert snap.json()["version"] == 2

    preview = client.get(f"/api/v1/investigations/{inv_id}/reports/2", headers=investigator_headers)
    assert preview.status_code == 200
    pjson = preview.json()
    assert pjson["metadata"]["signature_verified"] is True
    assert "visual_forensics_findings" in pjson
    assert "audio_intelligence_findings" in pjson
    assert "claim_verification_results" in pjson
    assert "social_propagation_findings" in pjson
    assert "provenance_verification" in pjson
    assert "conflicting_findings" in pjson
    assert "confidence_and_uncertainty" in pjson
    assert "recommended_next_steps" in pjson
    assert len(pjson["analyst_notes"]) == 1

    for fmt in ("pdf", "docx", "json", "csv"):
        exp = client.get(f"/api/v1/investigations/{inv_id}/reports/2/export?format={fmt}", headers=investigator_headers)
        assert exp.status_code == 200
        if fmt == "pdf":
            assert exp.content.startswith(b"%PDF-1.4")
        elif fmt == "docx":
            with zipfile.ZipFile(io.BytesIO(exp.content)) as zf:
                assert "word/document.xml" in zf.namelist()
        elif fmt == "csv":
            assert b"AGENT_EXECUTION" in exp.content


def test_websocket_investigation_progress(client, investigator_headers):
    inv = client.post(
        "/api/v1/investigations",
        json={"title": "WS Progress Test", "submitted_claim": "Test claim for websocket snapshot", "async_mode": False},
        headers=investigator_headers,
    ).json()
    token = investigator_headers["Authorization"].split(" ", 1)[1]
    with client.websocket_connect(f"/api/v1/investigations/{inv['id']}/ws?access_token={token}") as ws:
        msg = ws.receive_json()
        assert msg["id"] == inv["id"]
        assert msg["status"] == "COMPLETED"
        assert isinstance(msg["agents"], list)
