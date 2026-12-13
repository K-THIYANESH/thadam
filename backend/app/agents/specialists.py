from datetime import datetime, timezone
from typing import Any

from .audio_intelligence import analyze_audio_media
from .claim_verification import verify_claim_text
from .media_provenance import analyze_media_provenance
from .social_propagation import analyze_propagation_network
from .visual_forensics import analyze_visual_media

AGENTS = [
    "Visual Forensics",
    "Audio Intelligence",
    "Claim Verification",
    "Social Propagation",
    "Media Provenance",
    "Response & Report",
]

AGENT_MODEL_VERSIONS: dict[str, str] = {
    "Visual Forensics": "thadam-visual-v2",
    "Audio Intelligence": "thadam-audio-v2",
    "Claim Verification": "thadam-claim-v2",
    "Social Propagation": "thadam-propagation-v2",
    "Media Provenance": "thadam-provenance-v2",
    "Response & Report": "thadam-report-v2",
}


def _enrich_agent_meta(agent_name: str, out: dict[str, Any]) -> dict[str, Any]:
    out.setdefault("model_version", AGENT_MODEL_VERSIONS.get(agent_name, "thadam-engine-v2"))
    out.setdefault(
        "processing_timestamp",
        out.get("findings", {}).get("processing_timestamp") or datetime.now(timezone.utc).isoformat(),
    )
    out.setdefault("input_evidence_ids", [])
    return out


def visual_forensics(inv_id: str, post: Any | None, media_path: str | None = None) -> dict[str, Any]:
    media_type = getattr(post, "media_type", "unknown") if post else "unknown"
    return _enrich_agent_meta("Visual Forensics", analyze_visual_media(inv_id, media_type, media_path))


def audio_intelligence(inv_id: str, post: Any | None, media_path: str | None = None) -> dict[str, Any]:
    media_type = getattr(post, "media_type", "unknown") if post else "unknown"
    return _enrich_agent_meta("Audio Intelligence", analyze_audio_media(inv_id, media_type, media_path))


def claim_verification(inv_id: str, caption: str, evidence_rows: list[Any]) -> dict[str, Any]:
    out = verify_claim_text(inv_id, caption, evidence_rows)
    out["input_evidence_ids"] = [getattr(e, "id", "") for e in evidence_rows if getattr(e, "id", None)][:50]
    return _enrich_agent_meta("Claim Verification", out)


def social_propagation(inv_id: str, post: Any | None, all_posts: list[Any]) -> dict[str, Any]:
    if not all_posts:
        return _enrich_agent_meta(
            "Social Propagation",
            {
                "agent_name": "Social Propagation",
                "investigation_id": inv_id,
                "status": "PARTIAL",
                "findings": {
                    "post_count": 0,
                    "unique_accounts": 0,
                    "repost_edges": 0,
                    "coordination_risk": "NOT_ASSESSED",
                    "note": "No social propagation dataset or post cluster attached to this investigation.",
                },
                "evidence_ids": [],
                "confidence": 0.0,
                "uncertainty": "No social propagation records provided.",
                "execution_time_ms": 0,
                "errors": "",
                "recommended_next_action": "CORRELATE",
            },
        )
    return _enrich_agent_meta("Social Propagation", analyze_propagation_network(inv_id, post, all_posts))


def media_provenance(inv_id: str, post: Any | None, media_path: str | None = None) -> dict[str, Any]:
    return _enrich_agent_meta(
        "Media Provenance",
        analyze_media_provenance(inv_id, getattr(post, "id", inv_id) if post else inv_id, media_path),
    )


def report_agent(
    inv_id: str,
    post: Any | None,
    outputs: list[dict[str, Any]],
    correlation: dict[str, Any],
    *,
    investigation: Any | None = None,
    media_assets: list[Any] | None = None,
    evidence_rows: list[Any] | None = None,
    notes: list[Any] | None = None,
    reviews: list[Any] | None = None,
) -> dict[str, Any]:
    """Synthesize a structured forensic report directly from persisted investigation records."""
    now_iso = datetime.now(timezone.utc).isoformat()
    by_agent = {o.get("agent_name"): o for o in outputs}

    visual_f = (by_agent.get("Visual Forensics") or {}).get("findings", {})
    audio_f = (by_agent.get("Audio Intelligence") or {}).get("findings", {})
    claim_f = (by_agent.get("Claim Verification") or {}).get("findings", {})
    social_f = (by_agent.get("Social Propagation") or {}).get("findings", {})
    prov_f = (by_agent.get("Media Provenance") or {}).get("findings", {})

    conflicts = correlation.get("conflicting_findings") or []
    missing = correlation.get("missing_evidence") or []

    next_steps: list[str] = []
    if correlation.get("recommendation") == "FACT_CHECK_ESCALATION":
        next_steps.append("Escalate claim findings to human fact-checking lead and attach primary archival sources.")
    if "visual manipulation classifier" in missing:
        next_steps.append("Configure licensed visual deepfake weights (THADAM_VISUAL_MODEL_PATH) if ML classification is required.")
    if "synthetic audio classifier" in missing:
        next_steps.append("Configure ASVspoof-compatible audio weights (THADAM_AUDIO_MODEL_PATH) for voice spoof scoring.")
    if "relevant claim evidence" in missing:
        next_steps.append("Collect and ingest additional verified primary-source evidence and rerun Claim Verification.")
    if conflicts:
        next_steps.append("Resolve preserved cross-agent conflicts via analyst finding dispositions and claim overrides.")
    if not next_steps:
        next_steps.append("Complete human analyst sign-off and export signed report version for archival.")

    media_summaries = [
        {
            "id": getattr(m, "id", None),
            "filename": getattr(m, "filename", None),
            "mime_type": getattr(m, "detected_mime", None) or getattr(m, "mime_type", None),
            "media_kind": getattr(m, "media_kind", None),
            "size_bytes": getattr(m, "size_bytes", None),
            "sha256": getattr(m, "sha256", None),
            "source_url": getattr(m, "source_url", None),
            "collected_at": m.created_at.isoformat() if getattr(m, "created_at", None) else None,
        }
        for m in (media_assets or [])
    ]

    ev_refs = [
        {
            "id": getattr(e, "id", None),
            "source_id": getattr(e, "source_id", None),
            "agent_name": getattr(e, "agent_name", None),
            "evidence_type": getattr(e, "evidence_type", None),
            "evidence_hash": getattr(e, "evidence_hash", None),
        }
        for e in (evidence_rows or [])[:40]
    ]

    agent_summaries = [
        {
            "agent_name": o.get("agent_name"),
            "status": o.get("status"),
            "confidence": o.get("confidence", 0.0),
            "uncertainty": o.get("uncertainty", ""),
            "execution_time_ms": o.get("execution_time_ms", 0),
            "model_version": o.get("model_version", "thadam-engine-v2"),
            "processing_timestamp": o.get("processing_timestamp", now_iso),
            "errors": o.get("errors", ""),
        }
        for o in outputs
    ]

    findings = {
        "report_sections": [
            "Investigation overview",
            "Media information & file hashes",
            "Collection & processing timestamps",
            "Agent execution summaries",
            "Visual forensics findings",
            "Audio intelligence findings",
            "Claim verification results",
            "Social propagation findings",
            "Provenance verification",
            "Evidence references",
            "Conflicting findings",
            "Confidence & uncertainty",
            "Analyst notes & conclusions",
            "Recommended next steps",
            "Methodology & limitations",
        ],
        "overview": {
            "investigation_id": inv_id,
            "title": getattr(investigation, "title", None) if investigation else None,
            "priority": getattr(investigation, "priority", None) if investigation else None,
            "post_id": getattr(post, "id", None) if post else None,
            "media_assessment": correlation.get("media_assessment"),
            "claim_verdict": correlation.get("claim_verdict"),
            "provenance_assessment": correlation.get("provenance_assessment"),
            "propagation_assessment": correlation.get("propagation_assessment"),
            "recommendation": correlation.get("recommendation"),
            "summary": correlation.get("summary"),
        },
        "media_info": media_summaries,
        "timestamps": {
            "investigation_created_at": investigation.created_at.isoformat() if investigation and getattr(investigation, "created_at", None) else None,
            "report_generated_at": now_iso,
        },
        "agent_summaries": agent_summaries,
        "domain_findings": {
            "visual_forensics": {
                "status": (by_agent.get("Visual Forensics") or {}).get("status", "SKIPPED"),
                "result": visual_f.get("result", "NOT_RUN"),
                "sampled_frames": (visual_f.get("checks") or {}).get("sampled_frames", 0),
                "face_detections": (visual_f.get("checks") or {}).get("face_detections", 0),
                "exif_inconsistencies": ((visual_f.get("checks") or {}).get("exif_inspection") or {}).get("exif_inconsistencies", []),
                "interpretation": visual_f.get("interpretation", "Visual inspection not applicable or skipped."),
            },
            "audio_intelligence": {
                "status": (by_agent.get("Audio Intelligence") or {}).get("status", "SKIPPED"),
                "synthetic_audio_classifier": audio_f.get("synthetic_audio_classifier", "NOT_RUN"),
                "transcription": audio_f.get("transcription", "NOT_RUN"),
                "transcript": audio_f.get("transcript"),
                "audio_duration_seconds": audio_f.get("audio_duration_seconds"),
                "interpretation": audio_f.get("interpretation", "Audio inspection not applicable or skipped."),
            },
            "claim_verification": {
                "status": (by_agent.get("Claim Verification") or {}).get("status", "SKIPPED"),
                "verdict": claim_f.get("verdict", "INSUFFICIENT_EVIDENCE"),
                "decomposed_claims": claim_f.get("decomposed_claims", []),
                "supporting_evidence": claim_f.get("supporting_evidence", 0),
                "contradicting_evidence": claim_f.get("contradicting_evidence", 0),
                "citations": claim_f.get("citations", []),
            },
            "social_propagation": {
                "status": (by_agent.get("Social Propagation") or {}).get("status", "SKIPPED"),
                "post_count": social_f.get("post_count", 0),
                "unique_accounts": social_f.get("unique_accounts", 0),
                "repost_edges": social_f.get("repost_edges", 0),
                "max_cascade_depth": social_f.get("max_cascade_depth", 0),
                "coordination_risk": social_f.get("coordination_risk", "NOT_ASSESSED"),
                "community_count": social_f.get("community_count", 0),
            },
            "media_provenance": {
                "status": (by_agent.get("Media Provenance") or {}).get("status", "SKIPPED"),
                "c2pa_status": prov_f.get("c2pa_status", "NOT_RUN"),
                "provenance": prov_f.get("provenance", "NOT_ESTABLISHED"),
                "sha256": prov_f.get("sha256"),
                "duplicate_match": prov_f.get("duplicate_match", False),
            },
        },
        "evidence_references": ev_refs,
        "conflicting_findings": conflicts,
        "confidence_and_uncertainty": {
            "agent_confidences": {o.get("agent_name"): o.get("confidence", 0.0) for o in outputs},
            "agent_uncertainties": {o.get("agent_name"): o.get("uncertainty", "") for o in outputs},
            "missing_capabilities": missing,
        },
        "analyst_notes_count": len(notes or []),
        "finding_reviews_count": len(reviews or []),
        "recommended_next_steps": next_steps,
        "methodology_and_limitations": [
            "THADAM evaluates media authenticity, factual claims, provenance, and propagation as independent dimensions.",
            "Unconfigured deepfake/synthetic-speech classifiers report MODEL_UNAVAILABLE rather than fabricated scores.",
            "Missing C2PA credentials or elevated burst indicators are structural observations, not proof of forgery or malicious intent.",
        ],
        "summary": correlation.get("summary", ""),
        "recommendation": correlation.get("recommendation", "HUMAN_REVIEW"),
        "agent_count": len(outputs),
        "processing_timestamp": now_iso,
    }
    return _enrich_agent_meta(
        "Response & Report",
        {
            "agent_name": "Response & Report",
            "investigation_id": inv_id,
            "status": "COMPLETED",
            "findings": findings,
            "evidence_ids": [e["id"] for e in ev_refs if e.get("id")],
            "input_evidence_ids": [e["id"] for e in ev_refs if e.get("id")],
            "confidence": 0.0,
            "uncertainty": "This report synthesizes persisted deterministic checks, evidence records, and any configured model runs; it is not an automated final adjudication.",
            "execution_time_ms": 0,
            "errors": "",
            "recommended_next_action": "HUMAN_REVIEW",
        },
    )
