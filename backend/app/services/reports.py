import csv
import hashlib
import io
import json
import textwrap
import zipfile
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy.orm import Session

from ..core.models import (
    AgentExecution,
    AuditEvent,
    Claim,
    Evidence,
    FindingReview,
    Investigation,
    InvestigationMedia,
    InvestigationNote,
    MediaAsset,
    ReportVersion,
    SocialPost,
)
from ..core.security import sign_report_hmac, verify_report_hmac


def build_full_report_payload(db: Session, inv: Investigation, report_row: ReportVersion) -> dict[str, Any]:
    """Assemble a complete report payload directly from persisted database records."""
    post = db.get(SocialPost, inv.post_id) if inv.post_id else None
    assets: list[MediaAsset] = []
    if inv.media_asset_id:
        primary = db.get(MediaAsset, inv.media_asset_id)
        if primary:
            assets.append(primary)
    for link in db.query(InvestigationMedia).filter_by(investigation_id=inv.id).all():
        a = db.get(MediaAsset, link.media_asset_id)
        if a and all(existing.id != a.id for existing in assets):
            assets.append(a)

    agents = (
        db.query(AgentExecution)
        .filter_by(investigation_id=inv.id)
        .order_by(AgentExecution.created_at)
        .all()
    )
    evidence = db.query(Evidence).filter_by(investigation_id=inv.id).order_by(Evidence.created_at).all()
    claims = db.query(Claim).filter_by(investigation_id=inv.id).order_by(Claim.created_at).all()
    notes = db.query(InvestigationNote).filter_by(investigation_id=inv.id).order_by(InvestigationNote.created_at).all()
    reviews = db.query(FindingReview).filter_by(investigation_id=inv.id).order_by(FindingReview.created_at).all()
    timeline = db.query(AuditEvent).filter_by(investigation_id=inv.id).order_by(AuditEvent.created_at).all()

    stored_report = json.loads(report_row.report_json)
    hmac_valid = False
    if report_row.signature_hmac:
        hmac_valid = verify_report_hmac(report_row.report_json.encode("utf-8"), report_row.signature_hmac)

    latest_by_agent: dict[str, dict[str, Any]] = {}
    for a in agents:
        latest_by_agent[a.agent_name] = {
            "id": a.id,
            "agent_name": a.agent_name,
            "status": a.status,
            "confidence": a.confidence,
            "uncertainty": a.uncertainty,
            "execution_time_ms": a.execution_time_ms,
            "attempt_count": a.attempt_count,
            "model_version": a.model_version,
            "started_at": a.started_at.isoformat() if a.started_at else None,
            "completed_at": a.completed_at.isoformat() if a.completed_at else None,
            "findings": json.loads(a.findings or "{}"),
            "errors": a.errors,
        }

    visual_f = (latest_by_agent.get("Visual Forensics") or {}).get("findings", {})
    audio_f = (latest_by_agent.get("Audio Intelligence") or {}).get("findings", {})
    claim_f = (latest_by_agent.get("Claim Verification") or {}).get("findings", {})
    social_f = (latest_by_agent.get("Social Propagation") or {}).get("findings", {})
    prov_f = (latest_by_agent.get("Media Provenance") or {}).get("findings", {})
    rep_f = (latest_by_agent.get("Response & Report") or {}).get("findings", {})

    conflicting_findings = stored_report.get("assessments", {}).get("conflicting_findings")
    if conflicting_findings is None:
        try:
            conflicting_findings = json.loads(inv.conflicting_findings_json or "[]")
        except Exception:
            conflicting_findings = []

    missing_caps = stored_report.get("assessments", {}).get("missing_evidence", [])
    recommended_next_steps = rep_f.get("recommended_next_steps") or [
        "Review specialist findings, uncertainty statements, and any conflicting evidence before final publication.",
    ]

    return {
        "metadata": {
            "product": "THADAM Media Forensics & Misinformation Intelligence Platform",
            "investigation_id": inv.id,
            "title": inv.title,
            "description": inv.description,
            "category": inv.category,
            "priority": inv.priority,
            "status": inv.status,
            "report_version": report_row.version,
            "change_reason": report_row.change_reason,
            "collection_timestamp": inv.created_at.isoformat(),
            "completed_at": inv.completed_at.isoformat() if inv.completed_at else None,
            "generated_at": report_row.created_at.isoformat(),
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "report_sha256": report_row.report_hash or hashlib.sha256(report_row.report_json.encode("utf-8")).hexdigest(),
            "signature_hmac": report_row.signature_hmac or sign_report_hmac(report_row.report_json.encode("utf-8")),
            "signature_verified": hmac_valid,
        },
        "overview": {
            "submitted_post_id": post.id if post else None,
            "submitted_claim": inv.submitted_claim or (post.caption if post else None),
            "submitted_url": inv.submitted_url,
            "media_assessment": inv.media_assessment,
            "claim_verdict": inv.claim_verdict,
            "provenance_assessment": inv.provenance_assessment,
            "propagation_assessment": inv.propagation_assessment,
            "recommendation": inv.recommendation,
            "summary": inv.summary,
        },
        "submitted_media": [
            {
                "id": a.id,
                "filename": a.filename,
                "mime_type": a.detected_mime or a.mime_type,
                "media_kind": a.media_kind,
                "size_bytes": a.size_bytes,
                "sha256": a.sha256,
                "source_url": a.source_url,
                "collected_at": a.created_at.isoformat(),
                "created_at": a.created_at.isoformat(),
            }
            for a in assets
        ],
        "agent_executions": [
            {
                "id": a.id,
                "agent_name": a.agent_name,
                "status": a.status,
                "confidence": a.confidence,
                "uncertainty": a.uncertainty,
                "execution_time_ms": a.execution_time_ms,
                "attempt_count": a.attempt_count,
                "model_version": a.model_version,
                "started_at": a.started_at.isoformat() if a.started_at else None,
                "completed_at": a.completed_at.isoformat() if a.completed_at else None,
                "findings": json.loads(a.findings or "{}"),
                "errors": a.errors,
            }
            for a in agents
        ],
        "visual_forensics_findings": {
            "status": (latest_by_agent.get("Visual Forensics") or {}).get("status", "SKIPPED"),
            "result": visual_f.get("result", "NOT_RUN"),
            "checks": visual_f.get("checks", {}),
            "interpretation": visual_f.get("interpretation", "Visual forensics not applicable or not executed."),
            "limitations": visual_f.get("limitations", []),
        },
        "audio_intelligence_findings": {
            "status": (latest_by_agent.get("Audio Intelligence") or {}).get("status", "SKIPPED"),
            "synthetic_audio_classifier": audio_f.get("synthetic_audio_classifier", "NOT_RUN"),
            "transcription": audio_f.get("transcription", "NOT_RUN"),
            "transcript": audio_f.get("transcript"),
            "audio_duration_seconds": audio_f.get("audio_duration_seconds"),
            "signal_metrics": audio_f.get("signal_metrics"),
            "interpretation": audio_f.get("interpretation", "Audio intelligence not applicable or not executed."),
            "limitations": audio_f.get("limitations", []),
        },
        "claim_verification_results": {
            "status": (latest_by_agent.get("Claim Verification") or {}).get("status", "SKIPPED"),
            "verdict": claim_f.get("verdict", inv.claim_verdict),
            "decomposed_claims": claim_f.get("decomposed_claims", []),
            "extracted_entities": claim_f.get("extracted_entities", {}),
            "supporting_evidence": claim_f.get("supporting_evidence", 0),
            "contradicting_evidence": claim_f.get("contradicting_evidence", 0),
            "citations": claim_f.get("citations", []),
        },
        "social_propagation_findings": {
            "status": (latest_by_agent.get("Social Propagation") or {}).get("status", "SKIPPED"),
            "post_count": social_f.get("post_count", 0),
            "unique_accounts": social_f.get("unique_accounts", 0),
            "repost_edges": social_f.get("repost_edges", 0),
            "max_cascade_depth": social_f.get("max_cascade_depth", 0),
            "coordination_risk": social_f.get("coordination_risk", inv.propagation_assessment),
            "community_count": social_f.get("community_count", 0),
            "top_influential_nodes": social_f.get("top_influential_nodes", []),
            "alternative_explanations": social_f.get("alternative_explanations", []),
        },
        "provenance_verification": {
            "status": (latest_by_agent.get("Media Provenance") or {}).get("status", "SKIPPED"),
            "c2pa_status": prov_f.get("c2pa_status", inv.provenance_assessment),
            "provenance": prov_f.get("provenance", inv.provenance_assessment),
            "sha256": prov_f.get("sha256"),
            "duplicate_match": prov_f.get("duplicate_match", False),
            "trust_store": prov_f.get("trust_store"),
            "xmp_metadata": prov_f.get("xmp_metadata"),
        },
        "claims": [
            {
                "id": c.id,
                "claim_text": c.claim_text,
                "verdict": c.override_verdict or c.verdict,
                "automated_verdict": c.verdict,
                "override_verdict": c.override_verdict,
                "override_reason": c.override_reason,
                "confidence": c.confidence,
                "citations": json.loads(c.citations_json or "[]"),
            }
            for c in claims
        ],
        "evidence_records": [
            {
                "id": e.id,
                "source_id": e.source_id,
                "source_url": e.source_url,
                "agent_name": e.agent_name,
                "evidence_type": e.evidence_type,
                "observation": e.observation,
                "reliability_information": e.reliability_information,
                "supports_claim": e.supports_claim,
                "contradicts_claim": e.contradicts_claim,
                "evidence_hash": e.evidence_hash,
                "chain_hash": e.chain_hash,
                "collection_timestamp": e.collection_timestamp.isoformat() if e.collection_timestamp else e.created_at.isoformat(),
                "created_at": e.created_at.isoformat(),
            }
            for e in evidence
        ],
        "conflicting_findings": conflicting_findings,
        "confidence_and_uncertainty": {
            "missing_capabilities": missing_caps,
            "agents": [
                {
                    "agent_name": ag["agent_name"],
                    "status": ag["status"],
                    "confidence": ag["confidence"],
                    "uncertainty": ag["uncertainty"],
                }
                for ag in latest_by_agent.values()
            ],
        },
        "analyst_notes": [
            {"id": n.id, "author_id": n.author_id, "content": n.content, "created_at": n.created_at.isoformat()}
            for n in notes
        ],
        "finding_reviews": [
            {
                "id": r.id,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "disposition": r.disposition,
                "rationale": r.rationale,
                "created_at": r.created_at.isoformat(),
            }
            for r in reviews
        ],
        "recommended_next_steps": recommended_next_steps,
        "timeline": [
            {
                "event_type": t.event_type,
                "from_state": t.from_state,
                "to_state": t.to_state,
                "detail": t.detail,
                "event_hash": t.event_hash,
                "created_at": t.created_at.isoformat(),
            }
            for t in timeline
        ],
        "methodology_and_limitations": [
            "THADAM treats media authenticity, factual claim verification, provenance, and propagation as independent investigative questions.",
            "Deterministic checks (SHA-256, EXIF, ELA, spectral metrics, lexical retrieval, NetworkX centrality) are not trained deepfake classifiers or proof of intent.",
            "Missing C2PA provenance is not proof of forgery. Unconfigured ML adapters report MODEL_UNAVAILABLE rather than fabricated scores.",
            "This report does not constitute automated legal adjudication; findings must be reviewed by a qualified analyst.",
        ],
        "raw_snapshot_assessments": stored_report.get("assessments", {}),
    }


def export_report_csv(payload: dict[str, Any]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "record_kind",
            "id",
            "agent_or_source",
            "type_or_status",
            "verdict_or_support",
            "hash",
            "timestamp",
            "detail",
        ]
    )
    meta = payload["metadata"]
    ov = payload["overview"]
    writer.writerow(
        [
            "INVESTIGATION_SUMMARY",
            meta["investigation_id"],
            f"Report v{meta['report_version']}",
            meta["status"],
            f"media={ov['media_assessment']};claim={ov['claim_verdict']};prov={ov['provenance_assessment']};prop={ov['propagation_assessment']}",
            meta["report_sha256"],
            meta["generated_at"],
            ov["summary"],
        ]
    )
    for m in payload["submitted_media"]:
        writer.writerow(["MEDIA_ASSET", m["id"], m["filename"], m["mime_type"], m["media_kind"], m["sha256"], m["created_at"], m.get("source_url") or ""])
    for ag in payload["agent_executions"]:
        writer.writerow(["AGENT_EXECUTION", ag["id"], ag["agent_name"], ag["status"], f"conf={ag['confidence']}", ag.get("model_version") or "", ag.get("completed_at") or meta["generated_at"], ag["uncertainty"]])
    for cf in payload.get("conflicting_findings", []):
        writer.writerow(["CONFLICTING_FINDING", cf.get("conflict_type", "CONFLICT"), ",".join(cf.get("agents", [])), cf.get("severity", "MEDIUM"), "CONFLICT_PRESERVED", "", meta["generated_at"], cf.get("summary", "")])
    for ev in payload["evidence_records"]:
        stance = "SUPPORTS" if ev["supports_claim"] else "CONTRADICTS" if ev["contradicts_claim"] else "NEUTRAL"
        writer.writerow(["EVIDENCE", ev["id"], f"{ev['agent_name']} ({ev['source_id']})", ev["evidence_type"], stance, ev["evidence_hash"], ev["created_at"], ev["observation"]])
    return buf.getvalue().encode("utf-8")


def _pdf_escape(text: str) -> str:
    safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def export_report_pdf(payload: dict[str, Any]) -> bytes:
    """Generate a valid multi-page PDF 1.4 investigative report without external C dependencies."""
    meta = payload["metadata"]
    ov = payload["overview"]

    lines: list[tuple[str, int]] = []

    def add_heading(title: str):
        lines.append(("", 10))
        lines.append((title, 13))

    def add_line(text: str, size: int = 9):
        for raw_line in str(text).splitlines() or [""]:
            wrapped = textwrap.wrap(raw_line, width=92) or [""]
            for w in wrapped:
                lines.append((w, size))

    lines.append(("THADAM — DIGITAL MEDIA & MISINFORMATION INVESTIGATION REPORT", 14))
    add_line(f"Case ID: {meta['investigation_id']} | Report v{meta['report_version']} | Status: {meta['status']}")
    add_line(f"Title: {meta['title']}")
    add_line(f"Collected: {meta.get('collection_timestamp')} | Generated: {meta['generated_at']} | Priority: {meta['priority']}")
    add_line(f"Report SHA-256: {meta['report_sha256']}")
    add_line(f"HMAC Signature: {meta['signature_hmac']} (Verified: {meta['signature_verified']})")

    add_heading("1. INVESTIGATION OVERVIEW & CORRELATED ASSESSMENTS")
    add_line(f"Submitted Claim / Post: {ov.get('submitted_claim') or 'N/A'}")
    if ov.get("submitted_url"):
        add_line(f"Submitted URL: {ov['submitted_url']}")
    add_line(f"Media Authenticity: {ov['media_assessment']}")
    add_line(f"Claim Verdict: {ov['claim_verdict']}")
    add_line(f"Media Provenance: {ov['provenance_assessment']}")
    add_line(f"Social Propagation: {ov['propagation_assessment']}")
    add_line(f"Recommendation: {ov['recommendation']}")
    add_line(f"Summary: {ov['summary']}")

    add_heading("2. SUBMITTED MEDIA & CRYPTOGRAPHIC HASHES")
    if not payload["submitted_media"]:
        add_line("No binary media assets attached.")
    for m in payload["submitted_media"]:
        add_line(f"- {m['filename']} ({m['mime_type']}, {m['size_bytes']} bytes) | SHA-256: {m['sha256']} | Collected: {m['created_at']}")

    add_heading("3. SPECIALIST AGENT EXECUTION SUMMARY")
    for ag in payload["agent_executions"]:
        add_line(f"[{ag['agent_name']}] Status={ag['status']} | Model={ag.get('model_version')} | Confidence={ag['confidence']} | Time={ag['execution_time_ms']}ms")
        add_line(f"  Uncertainty: {ag['uncertainty']}")
        if ag.get("errors"):
            add_line(f"  Errors: {ag['errors']}")

    add_heading("4. DOMAIN FINDINGS (VISUAL, AUDIO, CLAIMS, PROPAGATION, PROVENANCE)")
    vf = payload["visual_forensics_findings"]
    add_line(f"Visual Forensics ({vf['status']}): Result={vf['result']} | {vf['interpretation']}")
    af = payload["audio_intelligence_findings"]
    add_line(f"Audio Intelligence ({af['status']}): Classifier={af['synthetic_audio_classifier']} | Transcription={af['transcription']} | Duration={af.get('audio_duration_seconds')}s")
    sp = payload["social_propagation_findings"]
    add_line(f"Social Propagation ({sp['status']}): Posts={sp['post_count']} | Accounts={sp['unique_accounts']} | Depth={sp['max_cascade_depth']} | Risk={sp['coordination_risk']}")
    pv = payload["provenance_verification"]
    add_line(f"Media Provenance ({pv['status']}): Status={pv['provenance']} | Duplicate={pv['duplicate_match']} | SHA-256={pv.get('sha256') or 'N/A'}")

    add_heading("5. CLAIM VERIFICATION & CITATIONS")
    if not payload["claims"]:
        add_line("No structured claims persisted.")
    for cl in payload["claims"]:
        add_line(f"- Claim: {cl['claim_text']}")
        add_line(f"  Verdict: {cl['verdict']} (Automated: {cl['automated_verdict']})")
        if cl.get("override_reason"):
            add_line(f"  Analyst Override Rationale: {cl['override_reason']}")

    add_heading("6. CONFLICTING FINDINGS & UNCERTAINTY")
    if not payload.get("conflicting_findings"):
        add_line("No cross-agent conflicts recorded.")
    for cf in payload.get("conflicting_findings", []):
        add_line(f"- [{cf.get('severity')}] {cf.get('conflict_type')}: {cf.get('summary')}")
    missing_caps = (payload.get("confidence_and_uncertainty") or {}).get("missing_capabilities") or []
    if missing_caps:
        add_line(f"Missing Capabilities: {', '.join(missing_caps)}")

    add_heading("7. ANALYST REVIEWS, NOTES & RECOMMENDED NEXT STEPS")
    for rev in payload["finding_reviews"]:
        add_line(f"- Review [{rev['target_type']}:{rev['target_id']}]: {rev['disposition']} — {rev['rationale']}")
    for note in payload["analyst_notes"]:
        add_line(f"- Note ({note['created_at']}): {note['content']}")
    for step in payload.get("recommended_next_steps", []):
        add_line(f"* Next step: {step}")

    add_heading("8. EVIDENCE LEDGER EXCERPT (TRACEABLE SHA-256 RECORDS)")
    for ev in payload["evidence_records"][:25]:
        obs_short = ev["observation"].replace("\n", " ")[:180]
        add_line(f"- {ev['id']} | {ev['agent_name']} | {ev['evidence_type']} | {obs_short}")
        add_line(f"  Hash: {ev['evidence_hash']}")

    add_heading("9. INVESTIGATION TIMELINE")
    for t in payload["timeline"][:20]:
        add_line(f"- {t['created_at']} | {t['event_type']} | {t['from_state'] or '-'} -> {t['to_state'] or '-'}")

    add_heading("10. METHODOLOGY & LIMITATIONS")
    for lim in payload["methodology_and_limitations"]:
        add_line(f"- {lim}")

    pages_lines: list[list[tuple[str, int]]] = []
    cur: list[tuple[str, int]] = []
    y = 750
    for text, sz in lines:
        step = 16 if sz >= 13 else 12
        if y - step < 52:
            pages_lines.append(cur)
            cur = []
            y = 750
        cur.append((text, sz))
        y -= step
    if cur:
        pages_lines.append(cur)

    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")
    pages_id = add_obj(b"")
    font_reg_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids: list[int] = []
    total_pages = len(pages_lines)
    for page_idx, plines in enumerate(pages_lines, start=1):
        stream_cmds = ["BT"]
        cur_y = 750
        for txt, sz in plines:
            font_ref = "/F2" if sz >= 13 else "/F1"
            step = 16 if sz >= 13 else 12
            stream_cmds.append(f"1 0 0 1 48 {cur_y} Tm {font_ref} {sz} Tf ({_pdf_escape(txt)}) Tj")
            cur_y -= step
        footer = f"THADAM Forensic Report | {meta['investigation_id']} | Page {page_idx} of {total_pages}"
        stream_cmds.append(f"1 0 0 1 48 28 Tm /F1 8 Tf ({_pdf_escape(footer)}) Tj")
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1", errors="replace")
        content_id = add_obj(f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii") + stream_bytes + b"\nendstream")
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_reg_id} 0 R /F2 {font_bold_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(obj)
        out.extend(b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def export_report_docx(payload: dict[str, Any]) -> bytes:
    """Generate a valid OOXML .docx investigative report using Python's built-in zipfile."""
    meta = payload["metadata"]
    ov = payload["overview"]

    paras: list[tuple[str, bool]] = [
        ("THADAM — Digital Media & Misinformation Investigation Report", True),
        (f"Case ID: {meta['investigation_id']} | Version: v{meta['report_version']} | Status: {meta['status']}", False),
        (f"Title: {meta['title']}", False),
        (f"Collected: {meta.get('collection_timestamp')} | Generated: {meta['generated_at']} | SHA-256: {meta['report_sha256']}", False),
        (f"HMAC-SHA256 Signature: {meta['signature_hmac']} (Verified: {meta['signature_verified']})", False),
        ("1. Investigation Overview", True),
        (f"Submitted Claim/Post: {ov.get('submitted_claim') or 'N/A'}", False),
        (f"Media Authenticity: {ov['media_assessment']} | Claim Verdict: {ov['claim_verdict']}", False),
        (f"Provenance: {ov['provenance_assessment']} | Propagation: {ov['propagation_assessment']}", False),
        (f"Recommendation: {ov['recommendation']}", False),
        (f"Summary: {ov['summary']}", False),
        ("2. Submitted Media Assets", True),
    ]
    if not payload["submitted_media"]:
        paras.append(("No binary media files attached.", False))
    for m in payload["submitted_media"]:
        paras.append((f"{m['filename']} ({m['mime_type']}, {m['size_bytes']} B) — SHA-256: {m['sha256']}", False))

    paras.append(("3. Specialist Agent Executions & Domain Findings", True))
    for ag in payload["agent_executions"]:
        paras.append((f"{ag['agent_name']} ({ag.get('model_version')}): status={ag['status']}, confidence={ag['confidence']}, time={ag['execution_time_ms']}ms — {ag['uncertainty']}", False))
    vf = payload["visual_forensics_findings"]
    af = payload["audio_intelligence_findings"]
    sp = payload["social_propagation_findings"]
    pv = payload["provenance_verification"]
    paras.append((f"Visual Forensics: {vf['result']} | {vf['interpretation']}", False))
    paras.append((f"Audio Intelligence: {af['synthetic_audio_classifier']} | Transcription={af['transcription']} | {af['interpretation']}", False))
    paras.append((f"Social Propagation: Posts={sp['post_count']}, Accounts={sp['unique_accounts']}, Depth={sp['max_cascade_depth']}, Risk={sp['coordination_risk']}", False))
    paras.append((f"Media Provenance: {pv['provenance']} | Duplicate={pv['duplicate_match']}", False))

    paras.append(("4. Claims, Conflicting Findings & Evidence Citations", True))
    for cl in payload["claims"]:
        paras.append((f"Claim: {cl['claim_text']} | Verdict: {cl['verdict']}", False))
    for cf in payload.get("conflicting_findings", []):
        paras.append((f"CONFLICT [{cf.get('severity')}]: {cf.get('summary')}", False))
    for ev in payload["evidence_records"][:35]:
        paras.append((f"[{ev['id']}] ({ev['agent_name']} / {ev['evidence_type']}) {ev['observation'][:240]} | hash={ev['evidence_hash']}", False))

    paras.append(("5. Analyst Notes, Reviews & Recommended Next Steps", True))
    for rev in payload["finding_reviews"]:
        paras.append((f"Review ({rev['target_type']}:{rev['target_id']}): {rev['disposition']} — {rev['rationale']}", False))
    for note in payload["analyst_notes"]:
        paras.append((f"Note ({note['created_at']}): {note['content']}", False))
    for step in payload.get("recommended_next_steps", []):
        paras.append((f"Next Step: {step}", False))

    paras.append(("6. Methodology & Limitations", True))
    for lim in payload["methodology_and_limitations"]:
        paras.append((f"- {lim}", False))

    body_xml = []
    for text, bold in paras:
        safe_txt = escape(str(text))
        rpr = "<w:rPr><w:b/><w:sz w:val=\"26\"/></w:rPr>" if bold else "<w:rPr><w:sz w:val=\"20\"/></w:rPr>"
        body_xml.append(f"<w:p><w:r>{rpr}<w:t xml:space=\"preserve\">{safe_txt}</w:t></w:r></w:p>")

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body_xml)}<w:sectPr/></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()
