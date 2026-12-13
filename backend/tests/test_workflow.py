import math
import struct
from sqlalchemy import text
from app.core.database import engine


def _make_wav_bytes(freq_hz: float = 440.0, duration_s: float = 0.25, sample_rate: int = 16000) -> bytes:
    n_samples = int(duration_s * sample_rate)
    pcm = bytearray()
    for i in range(n_samples):
        val = int(12000 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
        pcm.extend(struct.pack("<h", val))
    data_size = len(pcm)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        data_size,
    )
    return header + bytes(pcm)


def test_health_and_seed(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["posts"] >= 150
    assert r.json()["accounts"] >= 40


def test_scenarios_and_feed(client, investigator_headers):
    assert len(client.get("/api/scenarios", headers=investigator_headers).json()) == 10
    feed = client.get("/api/feed?limit=180", headers=investigator_headers).json()
    assert len(feed) >= 150


def test_investigation_persists_report_and_agent_runs(client, investigator_headers):
    post = client.get("/api/feed?limit=1", headers=investigator_headers).json()[0]
    r = client.post("/api/investigations", json={"post_id": post["id"]}, headers=investigator_headers)
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "COMPLETED"
    assert len(d["agents"]) >= 6
    assert len(d["reports"]) == 1
    assert d["media_assessment"] == "INCONCLUSIVE_FORENSIC_SIGNALS"
    assert d["reports"][0]["version"] == 1


def test_new_evidence_reinvestigation_versions(client, investigator_headers):
    post = client.get("/api/feed?limit=1", headers=investigator_headers).json()[0]
    inv = client.post("/api/investigations", json={"post_id": post["id"]}, headers=investigator_headers).json()
    ev = client.post(
        f"/api/investigations/{inv['id']}/evidence",
        json={
            "source_id": "source:official",
            "observation": "Official bulletin confirms that the central bridge remains open and the collapse report is false.",
            "reliability_information": "Test fixture only; source identity must be checked by an analyst.",
            "supports_claim": False,
            "contradicts_claim": True,
        },
        headers=investigator_headers,
    )
    assert ev.status_code == 200
    d = client.post(f"/api/investigations/{inv['id']}/reinvestigate", headers=investigator_headers)
    assert d.status_code == 200
    assert len(d.json()["reports"]) == 2
    assert d.json()["media_assessment"] == inv["media_assessment"]
    assert any(e["agent_name"] == "Manual Evidence Intake" for e in d.json()["evidence"])


def test_graph_has_nodes_and_edges(client, investigator_headers):
    g = client.get("/api/graph?scenario_id=scenario_09", headers=investigator_headers).json()
    assert len(g["nodes"]) > 0
    assert len(g["edges"]) > 0


def test_fts5_index_exists():
    with engine.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM evidence_fts")).scalar_one()
    assert count >= 4


def test_seeded_claim_evidence_is_scenario_scoped(client, investigator_headers):
    p = client.get("/api/feed?scenario_id=scenario_02&limit=1", headers=investigator_headers).json()[0]
    d = client.post("/api/investigations", json={"post_id": p["id"]}, headers=investigator_headers).json()
    assert d["claim_verdict"] == "CONTRADICTED"
    assert d["media_assessment"] == "INCONCLUSIVE_FORENSIC_SIGNALS"


def test_coordinated_fixture_produces_traceable_graph_indicator(client, investigator_headers):
    p = client.get("/api/feed?scenario_id=scenario_09&limit=1", headers=investigator_headers).json()[0]
    d = client.post("/api/investigations", json={"post_id": p["id"]}, headers=investigator_headers).json()
    prop = next(a["findings"] for a in d["agents"] if a["agent_name"] == "Social Propagation")
    assert prop["burst_indicator"] is True
    assert prop["coordination_risk"] == "ELEVATED_INDICATORS"
    assert prop["graph_edges"] > 0


def test_uploaded_media_can_be_attached_to_investigation(client, investigator_headers):
    wav = _make_wav_bytes()
    upload = client.post(
        "/api/upload",
        files={"file": ("sample.wav", wav, "audio/wav")},
        headers=investigator_headers,
    )
    assert upload.status_code == 200
    asset = upload.json()["media_asset_id"]
    post = client.get("/api/feed?limit=1", headers=investigator_headers).json()[0]
    d = client.post(
        "/api/investigations",
        json={"post_id": post["id"], "media_asset_id": asset},
        headers=investigator_headers,
    )
    assert d.status_code == 200
    assert d.json()["media_asset"]["id"] == asset


def test_simulation_controller_and_engagement_actions(client, investigator_headers):
    p = client.get("/api/feed?limit=1", headers=investigator_headers).json()[0]
    liked = client.post(f"/api/posts/{p['id']}/engage", json={"action": "like"}, headers=investigator_headers)
    assert liked.status_code == 200 and liked.json()["likes"] == p["likes"] + 1
    repost = client.post(f"/api/posts/{p['id']}/engage", json={"action": "repost"}, headers=investigator_headers)
    assert repost.status_code == 200 and repost.json()["parent_post_id"] == p["id"]
    client.post("/api/simulation/start", json={"speed": 2.0}, headers=investigator_headers)
    tick = client.post("/api/simulation/tick", headers=investigator_headers).json()
    assert tick["created"] is True
    assert client.get("/api/simulation/status", headers=investigator_headers).json()["status"] == "RUNNING"
    client.post("/api/simulation/pause", headers=investigator_headers)
    assert client.post("/api/simulation/tick", headers=investigator_headers).json()["created"] is False


def test_uploaded_media_hash_is_used_by_provenance_agent(client, investigator_headers):
    wav = _make_wav_bytes(freq_hz=520.0)
    upload = client.post(
        "/api/upload",
        files={"file": ("sample2.wav", wav, "audio/wav")},
        headers=investigator_headers,
    ).json()
    post = client.get("/api/feed?limit=1", headers=investigator_headers).json()[0]
    d = client.post(
        "/api/investigations",
        json={"post_id": post["id"], "media_asset_id": upload["media_asset_id"]},
        headers=investigator_headers,
    ).json()
    provenance = next(a["findings"] for a in d["agents"] if a["agent_name"] == "Media Provenance")
    assert provenance["sha256"] == upload["sha256"]


def test_report_citations_resolve_to_persisted_evidence(client, investigator_headers):
    p = client.get("/api/feed?scenario_id=scenario_02&limit=1", headers=investigator_headers).json()[0]
    d = client.post("/api/investigations", json={"post_id": p["id"]}, headers=investigator_headers).json()
    refs = []
    for agent in d["agents"]:
        if agent["agent_name"] == "Claim Verification":
            refs.extend(x["evidence_id"] for x in agent["findings"].get("citations", []))
    evidence_ids = {x["id"] for x in d["evidence"]}
    assert set(refs).issubset(evidence_ids)


def test_evaluation_does_not_fabricate_model_accuracy(client, investigator_headers):
    r = client.post("/api/evaluate", headers=investigator_headers).json()
    assert r["real_world_accuracy_claim"] is False
    assert r["model_metrics"]["accuracy"] is None
    assert r["post_count"] >= 150 and r["scenario_count"] == 10


def test_outdated_footage_claim_verdict_is_separate(client, investigator_headers):
    p = client.get("/api/feed?scenario_id=scenario_05&limit=1", headers=investigator_headers).json()[0]
    d = client.post("/api/investigations", json={"post_id": p["id"]}, headers=investigator_headers).json()
    assert d["claim_verdict"] == "OUTDATED_CONTEXT"
    assert d["media_assessment"] == "INCONCLUSIVE_FORENSIC_SIGNALS"
