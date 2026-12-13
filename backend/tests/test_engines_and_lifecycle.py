import io
import zipfile
from tests.test_workflow import _make_wav_bytes


def test_audio_intelligence_computes_vad_spectrogram_and_fingerprint(client, investigator_headers):
    wav = _make_wav_bytes(freq_hz=660.0, duration_s=0.4)
    up = client.post(
        "/api/v1/media/upload",
        files={"file": ("voice_clip.wav", wav, "audio/wav")},
        headers=investigator_headers,
    )
    assert up.status_code == 200
    mid = up.json()["media_asset_id"]

    res = client.post(f"/api/v1/forensics/audio/{mid}", headers=investigator_headers)
    assert res.status_code == 200
    f = res.json()["findings"]
    assert f["synthetic_audio_classifier"] == "MODEL_UNAVAILABLE"
    assert f["signal_metrics"]["signal_analysis"] == "COMPLETED"
    assert f["signal_metrics"]["sample_rate_hz"] == 16000
    assert len(f["signal_metrics"]["waveform_preview"]) == 64
    assert len(f["signal_metrics"]["spectrogram_preview"]) >= 4
    assert len(f["signal_metrics"]["acoustic_fingerprint"]) == 24
    assert f["signal_metrics"]["vad"]["segment_count"] >= 1


def test_standalone_claim_verification_and_custom_propagation(client, investigator_headers):
    cv = client.post(
        "/api/v1/claims/verify",
        json={
            "claim_text": "The central bridge collapsed on 2026-12-01 with 500 people injured. Residents ask for confirmation.",
            "scenario_id": "scenario_02",
            "allow_external": False,
        },
        headers=investigator_headers,
    )
    assert cv.status_code == 200
    f = cv.json()["findings"]
    assert f["verdict"] == "CONTRADICTED"
    assert len(f["decomposed_claims"]) == 2
    assert "2026-12-01" in f["extracted_entities"]["dates"]

    prop = client.post(
        "/api/v1/propagation/analyze",
        json={
            "name": "Authorized Test Cluster",
            "source_type": "authorized_export",
            "is_synthetic": True,
            "posts": [
                {"id": "p1", "account_id": "a1", "caption": "root", "created_at": "2026-12-12T10:00:00Z"},
                {"id": "p2", "account_id": "a2", "parent_post_id": "p1", "created_at": "2026-12-12T10:00:10Z"},
                {"id": "p3", "account_id": "a3", "parent_post_id": "p2", "created_at": "2026-12-12T10:00:20Z"},
                {"id": "p4", "account_id": "a4", "parent_post_id": "p2", "created_at": "2026-12-12T10:00:30Z"},
                {"id": "p5", "account_id": "a5", "parent_post_id": "p3", "created_at": "2026-12-12T10:00:40Z"},
                {"id": "p6", "account_id": "a6", "parent_post_id": "p3", "created_at": "2026-12-12T10:00:50Z"},
                {"id": "p7", "account_id": "a7", "parent_post_id": "p1", "created_at": "2026-12-12T10:01:00Z"},
                {"id": "p8", "account_id": "a8", "parent_post_id": "p7", "created_at": "2026-12-12T10:01:10Z"},
            ],
        },
        headers=investigator_headers,
    )
    assert prop.status_code == 201
    pf = prop.json()["analysis"]["findings"]
    assert pf["max_cascade_depth"] >= 3
    assert pf["coordination_risk"] == "ELEVATED_INDICATORS"
    assert len(pf["top_influential_nodes"]) > 0


def test_full_investigation_lifecycle_reviews_override_and_exports(client, investigator_headers):
    # Create in DRAFT state without a SocialPost
    draft = client.post(
        "/api/v1/investigations",
        json={
            "title": "Standalone Claim Lifecycle Case",
            "submitted_claim": "City officials announced water service maintenance at Central Station on 2026-12-10.",
            "priority": "HIGH",
            "start_immediately": False,
        },
        headers=investigator_headers,
    )
    assert draft.status_code == 200
    inv_id = draft.json()["id"]
    assert draft.json()["status"] == "DRAFT"

    # Transition DRAFT -> SUBMITTED -> QUEUED (async)
    sub = client.post(f"/api/v1/investigations/{inv_id}/transition", json={"action": "submit"}, headers=investigator_headers)
    assert sub.status_code == 200 and sub.json()["status"] == "SUBMITTED"

    # Run synchronously via selective rerun or start + poll/stream
    start = client.post(f"/api/v1/investigations/{inv_id}/transition", json={"action": "start"}, headers=investigator_headers)
    assert start.status_code == 200

    # Consume SSE stream until terminal state
    with client.stream("GET", f"/api/v1/investigations/{inv_id}/stream", headers=investigator_headers) as stream:
        assert stream.status_code == 200
        lines = [line for line in stream.iter_lines() if line.startswith("data:")]
        assert len(lines) >= 1

    detail = client.get(f"/api/v1/investigations/{inv_id}", headers=investigator_headers).json()
    assert detail["status"] == "COMPLETED"
    assert len(detail["reports"]) >= 1

    # Add analyst note, finding review, and claim override
    note = client.post(
        f"/api/v1/investigations/{inv_id}/notes",
        json={"content": "Verified maintenance schedule via municipal water utility notice."},
        headers=investigator_headers,
    )
    assert note.status_code == 200

    rev = client.post(
        f"/api/v1/investigations/{inv_id}/reviews",
        json={"target_type": "overall", "target_id": "overall", "disposition": "CONFIRMED", "rationale": "Confirmed by utility bulletin."},
        headers=investigator_headers,
    )
    assert rev.status_code == 200

    claim_id = detail["claims"][0]["id"]
    ov = client.post(
        f"/api/v1/investigations/{inv_id}/claims/{claim_id}/override",
        json={"verdict": "SUPPORTED", "reason": "Confirmed directly against municipal water utility press release."},
        headers=investigator_headers,
    )
    assert ov.status_code == 200
    assert ov.json()["claim_verdict"] == "SUPPORTED"

    # Export PDF, DOCX, JSON, CSV
    pdf_r = client.get(f"/api/v1/investigations/{inv_id}/reports/1/export?format=pdf", headers=investigator_headers)
    assert pdf_r.status_code == 200 and pdf_r.content.startswith(b"%PDF-1.4")

    docx_r = client.get(f"/api/v1/investigations/{inv_id}/reports/1/export?format=docx", headers=investigator_headers)
    assert docx_r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(docx_r.content)) as zf:
        assert "word/document.xml" in zf.namelist()

    json_r = client.get(f"/api/v1/investigations/{inv_id}/reports/1/export?format=json", headers=investigator_headers)
    assert json_r.status_code == 200 and json_r.json()["metadata"]["signature_verified"] is True

    csv_r = client.get(f"/api/v1/investigations/{inv_id}/reports/1/export?format=csv", headers=investigator_headers)
    assert csv_r.status_code == 200 and b"INVESTIGATION_SUMMARY" in csv_r.content

    # Archive and reopen
    arch = client.post(f"/api/v1/investigations/{inv_id}/transition", json={"action": "archive"}, headers=investigator_headers)
    assert arch.status_code == 200 and arch.json()["status"] == "ARCHIVED"
    reopen = client.post(f"/api/v1/investigations/{inv_id}/transition", json={"action": "reopen"}, headers=investigator_headers)
    assert reopen.status_code == 200 and reopen.json()["status"] == "UNDER_REVIEW"
