import copy
import hashlib
import json
import re
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..agents.specialists import (
    AGENT_MODEL_VERSIONS,
    audio_intelligence,
    claim_verification,
    media_provenance,
    report_agent,
    social_propagation,
    visual_forensics,
)
from ..core.audit import record_investigation_audit
from ..core.config import get_settings
from ..core.database import SessionLocal
from ..core.models import (
    AgentExecution,
    Claim,
    Evidence,
    FindingReview,
    Investigation,
    InvestigationMedia,
    InvestigationNote,
    MediaAsset,
    Notification,
    ReportVersion,
    SocialPost,
)
from ..core.security import sign_report_hmac
from ..schemas.agents import AgentResult
from .storage import get_storage

settings = get_settings()

SPECIALIST_MAP = {
    "Visual Forensics": visual_forensics,
    "Audio Intelligence": audio_intelligence,
    "Claim Verification": claim_verification,
    "Social Propagation": social_propagation,
    "Media Provenance": media_provenance,
}
ALL_SPECIALISTS = list(SPECIALIST_MAP.keys())

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"SUBMITTED", "QUEUED", "CANCELLED", "ARCHIVED"},
    "SUBMITTED": {"QUEUED", "PROCESSING", "CANCELLED", "ARCHIVED"},
    "QUEUED": {"PROCESSING", "CANCELLED", "ARCHIVED"},
    "PROCESSING": {"UNDER_REVIEW", "COMPLETED", "FAILED", "CANCELLED", "NEEDS_MORE_EVIDENCE"},
    "UNDER_REVIEW": {"COMPLETED", "NEEDS_MORE_EVIDENCE", "QUEUED", "ARCHIVED"},
    "NEEDS_MORE_EVIDENCE": {"QUEUED", "UNDER_REVIEW", "COMPLETED", "ARCHIVED"},
    "COMPLETED": {"UNDER_REVIEW", "QUEUED", "ARCHIVED", "NEEDS_MORE_EVIDENCE"},
    "FAILED": {"QUEUED", "DRAFT", "ARCHIVED", "CANCELLED"},
    "CANCELLED": {"DRAFT", "QUEUED", "ARCHIVED"},
    "ARCHIVED": {"DRAFT", "UNDER_REVIEW", "QUEUED"},
}

_BG_POOL = ThreadPoolExecutor(
    max_workers=settings.max_concurrent_investigations,
    thread_name_prefix="thadam-worker",
)
_DB_WRITE_LOCK = threading.Lock()


def uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def transition_investigation_state(
    db: Session,
    inv: Investigation,
    to_state: str,
    actor_id: str | None = None,
    reason: str = "",
) -> None:
    from_state = inv.status
    if from_state == to_state:
        return
    allowed = ALLOWED_TRANSITIONS.get(from_state, set())
    if to_state not in allowed and from_state not in {"ANALYZING", "REVIEW_REQUIRED", "AWAITING_EVIDENCE", "CORRELATING"}:
        raise ValueError(f"Invalid lifecycle transition from '{from_state}' to '{to_state}'")
    inv.status = to_state
    now = datetime.now(timezone.utc)
    if to_state == "COMPLETED":
        inv.completed_at = now
        inv.progress_pct = 100
        inv.current_stage = "COMPLETED"
    elif to_state == "ARCHIVED":
        inv.archived_at = now
        inv.current_stage = "ARCHIVED"
    elif to_state == "CANCELLED":
        inv.cancel_requested = True
        inv.current_stage = "CANCELLED"
    elif to_state == "QUEUED":
        inv.cancel_requested = False
        inv.paused = False
        inv.progress_pct = 5
        inv.current_stage = "QUEUED"
    record_investigation_audit(
        db,
        investigation_id=inv.id,
        event_type="STATE_TRANSITION",
        detail={"reason": reason or f"Transitioned {from_state} -> {to_state}"},
        actor_id=actor_id,
        from_state=from_state,
        to_state=to_state,
    )


def select_applicable_agents(
    investigation: Investigation,
    post: SocialPost | None,
    media_asset: MediaAsset | None,
    claim_text: str,
    has_propagation_data: bool,
    only_agents: list[str] | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Determine which specialist agents apply to the submitted evidence and why others are skipped."""
    if only_agents is not None:
        selected = [a for a in ALL_SPECIALISTS if a in only_agents]
        skipped = {a: "Excluded by selective agent execution scope." for a in ALL_SPECIALISTS if a not in selected}
        return selected, skipped

    post_media_type = getattr(post, "media_type", None) if post else None
    asset_kind = getattr(media_asset, "media_kind", None) if media_asset else None

    has_visual = asset_kind in {"image", "video"} or (not asset_kind and post_media_type in {"image", "video"})
    has_audio = asset_kind in {"audio", "video"} or (not asset_kind and post_media_type in {"audio", "video"})
    # When both a post and an uploaded media asset exist, if asset is audio-only, visual is skipped unless post has visual
    if asset_kind in {"image", "video"} and post_media_type == "video":
        has_visual = True
    if asset_kind == "audio" and not post:
        has_visual = False
    if asset_kind == "image" and not post:
        has_audio = False

    has_provenance_subject = bool(media_asset or post or investigation.submitted_url)
    has_claim = bool(claim_text.strip())

    selected: list[str] = []
    skipped: dict[str, str] = {}

    if has_visual:
        selected.append("Visual Forensics")
    else:
        skipped["Visual Forensics"] = "No image or video media attached to this investigation."

    if has_audio:
        selected.append("Audio Intelligence")
    else:
        skipped["Audio Intelligence"] = "No audio or video stream attached to this investigation."

    if has_claim:
        selected.append("Claim Verification")
    else:
        skipped["Claim Verification"] = "No textual claim, caption, or description provided."

    if has_propagation_data:
        selected.append("Social Propagation")
    else:
        skipped["Social Propagation"] = "No social propagation graph or post cluster attached."

    if has_provenance_subject:
        selected.append("Media Provenance")
    else:
        skipped["Media Provenance"] = "No media asset, post, or media URL attached for provenance inspection."

    if not selected:
        selected.append("Claim Verification")
        skipped.pop("Claim Verification", None)

    return selected, skipped


def _persist_evidence(
    db: Session,
    inv_id: str,
    agent: str,
    finding: dict[str, Any],
    analyst_id: str | None = None,
    model_version: str = "thadam-engine-v2",
) -> list[str]:
    rows: list[str] = []
    last_ev = (
        db.query(Evidence)
        .filter(Evidence.investigation_id == inv_id)
        .order_by(Evidence.created_at.desc(), Evidence.id.desc())
        .first()
    )
    prev_hash = last_ev.chain_hash if last_ev and last_ev.chain_hash else "GENESIS"

    for key, value in finding.items():
        if key in {"execution_time_ms", "evidence_ids"}:
            continue
        obs = json.dumps({key: value}, ensure_ascii=False)
        eid = uid("ev")
        digest = hashlib.sha256(obs.encode("utf-8")).hexdigest()
        chain_hash = hashlib.sha256(f"{prev_hash}|{eid}|{digest}".encode("utf-8")).hexdigest()
        prev_hash = chain_hash
        row = Evidence(
            id=eid,
            investigation_id=inv_id,
            source_id=f"agent:{agent}",
            agent_name=agent,
            analyst_id=analyst_id,
            evidence_type=key,
            observation=obs,
            reliability_information="Deterministic software observation or adapter output; not a calibrated probability.",
            evidence_hash=digest,
            prev_hash=prev_hash,
            chain_hash=chain_hash,
            model_version=model_version,
        )
        db.add(row)
        rows.append(eid)
    return rows


def detect_conflicting_findings(outputs: list[dict[str, Any]], evidence_rows: list[Any] | None = None) -> list[dict[str, Any]]:
    """Identify and preserve cross-agent and intra-claim disagreements without suppressing them."""
    conflicts: list[dict[str, Any]] = []
    by_agent = {o.get("agent_name"): o for o in outputs}

    claim_out = by_agent.get("Claim Verification") or {}
    claim_f = claim_out.get("findings") or {}
    visual_out = by_agent.get("Visual Forensics") or {}
    visual_f = visual_out.get("findings") or {}
    prov_out = by_agent.get("Media Provenance") or {}
    prov_f = prov_out.get("findings") or {}
    prop_out = by_agent.get("Social Propagation") or {}
    prop_f = prop_out.get("findings") or {}

    sup = int(claim_f.get("supporting_evidence") or 0)
    con = int(claim_f.get("contradicting_evidence") or 0)
    if sup > 0 and con > 0:
        conflicts.append(
            {
                "conflict_type": "CLAIM_EVIDENCE_DISAGREEMENT",
                "agents": ["Claim Verification"],
                "severity": "HIGH",
                "summary": f"Claim Verification found {sup} supporting and {con} contradicting evidence record(s).",
                "preserved_positions": {"supporting": sup, "contradicting": con, "verdict": claim_f.get("verdict")},
            }
        )

    sub_claims = claim_f.get("sub_claim_assessments") or []
    sub_verdicts = {sc.get("verdict") for sc in sub_claims if sc.get("verdict")}
    if "SUPPORTED" in sub_verdicts and "CONTRADICTED" in sub_verdicts:
        conflicts.append(
            {
                "conflict_type": "SUB_CLAIM_DIVERGENCE",
                "agents": ["Claim Verification"],
                "severity": "MEDIUM",
                "summary": "Decomposed sub-claims received opposing verdicts (both SUPPORTED and CONTRADICTED).",
                "preserved_positions": {"sub_claims": sub_claims},
            }
        )

    claim_verdict = claim_f.get("verdict", "INSUFFICIENT_EVIDENCE")
    provenance_status = prov_f.get("provenance", "NOT_ESTABLISHED")
    if provenance_status == "VALID_PROVENANCE_FOUND" and claim_verdict in {"CONTRADICTED", "MISLEADING", "OUTDATED_CONTEXT"}:
        conflicts.append(
            {
                "conflict_type": "PROVENANCE_VS_CLAIM_DIVERGENCE",
                "agents": ["Media Provenance", "Claim Verification"],
                "severity": "MEDIUM",
                "summary": f"Media has valid cryptographic provenance ({provenance_status}), while the accompanying claim is {claim_verdict}.",
                "preserved_positions": {"provenance": provenance_status, "claim_verdict": claim_verdict},
            }
        )

    exif_issues = ((visual_f.get("checks") or {}).get("exif_inspection") or {}).get("exif_inconsistencies") or []
    copy_move_ind = (((visual_f.get("checks") or {}).get("ela_and_pixel_checks") or {}).get("copy_move") or {}).get("indicator")
    if (exif_issues or copy_move_ind == "ELEVATED_DUPLICATE_REGIONS") and provenance_status == "VALID_PROVENANCE_FOUND":
        conflicts.append(
            {
                "conflict_type": "VISUAL_SIGNALS_VS_PROVENANCE",
                "agents": ["Visual Forensics", "Media Provenance"],
                "severity": "HIGH",
                "summary": "Visual deterministic inspection flagged EXIF/pixel anomalies despite a valid C2PA manifest.",
                "preserved_positions": {"exif_inconsistencies": exif_issues, "copy_move": copy_move_ind, "provenance": provenance_status},
            }
        )

    if prop_f.get("coordination_risk") == "ELEVATED_INDICATORS" and claim_verdict == "SUPPORTED":
        conflicts.append(
            {
                "conflict_type": "PROPAGATION_BURST_ON_SUPPORTED_CLAIM",
                "agents": ["Social Propagation", "Claim Verification"],
                "severity": "LOW",
                "summary": "Elevated temporal burst indicators observed alongside a SUPPORTED claim (consistent with breaking news or coordinated sharing).",
                "preserved_positions": {"coordination_risk": prop_f.get("coordination_risk"), "claim_verdict": claim_verdict},
            }
        )

    failed_agents = [o.get("agent_name") for o in outputs if o.get("status") == "FAILED"]
    completed_agents = [o.get("agent_name") for o in outputs if o.get("status") in {"COMPLETED", "PARTIAL"}]
    if failed_agents and completed_agents:
        conflicts.append(
            {
                "conflict_type": "PARTIAL_ORCHESTRATION_FAILURE",
                "agents": failed_agents,
                "severity": "MEDIUM",
                "summary": f"Agent(s) {', '.join(failed_agents)} failed while {', '.join(completed_agents)} succeeded; partial findings preserved.",
                "preserved_positions": {"failed": failed_agents, "succeeded": completed_agents},
            }
        )

    return conflicts


def correlate(outputs: list[dict[str, Any]], evidence_rows: list[Any] | None = None) -> dict[str, Any]:
    claim = next(
        (o["findings"].get("verdict") for o in outputs if o["agent_name"] == "Claim Verification" and o.get("status") not in {"SKIPPED", "CANCELLED", "FAILED"}),
        "INSUFFICIENT_EVIDENCE",
    )
    visual = next(
        (o["findings"].get("result") for o in outputs if o["agent_name"] == "Visual Forensics" and o.get("status") not in {"SKIPPED", "CANCELLED", "FAILED"}),
        "NOT_APPLICABLE" if any(o["agent_name"] == "Visual Forensics" and o.get("status") == "SKIPPED" for o in outputs) else "MODEL_UNAVAILABLE",
    )
    prop = next(
        (o["findings"].get("coordination_risk") for o in outputs if o["agent_name"] == "Social Propagation" and o.get("status") not in {"SKIPPED", "CANCELLED", "FAILED"}),
        "NOT_ASSESSED",
    )
    provenance = next(
        (o["findings"].get("provenance") for o in outputs if o["agent_name"] == "Media Provenance" and o.get("status") not in {"SKIPPED", "CANCELLED", "FAILED"}),
        "NOT_ESTABLISHED",
    )
    audio_cls = next(
        (o["findings"].get("synthetic_audio_classifier") for o in outputs if o["agent_name"] == "Audio Intelligence" and o.get("status") not in {"SKIPPED", "CANCELLED", "FAILED"}),
        "NOT_APPLICABLE" if any(o["agent_name"] == "Audio Intelligence" and o.get("status") == "SKIPPED" for o in outputs) else "MODEL_UNAVAILABLE",
    )

    missing = []
    if visual == "MODEL_UNAVAILABLE":
        missing.append("visual manipulation classifier")
    if audio_cls == "MODEL_UNAVAILABLE":
        missing.append("synthetic audio classifier")
    if claim == "INSUFFICIENT_EVIDENCE":
        missing.append("relevant claim evidence")

    conflicts = detect_conflicting_findings(outputs, evidence_rows)

    layman_parts: list[str] = []
    if visual == "LIKELY_SYNTHETIC_OR_MANIPULATED":
        layman_parts.append("The uploaded media shows strong signs of being AI-generated or edited.")
    elif visual == "NO_MANIPULATION_DETECTED":
        layman_parts.append("The uploaded media appears to be real, with no clear signs of AI generation or editing.")
    elif visual == "INCONCLUSIVE_FORENSIC_SIGNALS":
        layman_parts.append("The image checks found mixed signals and could not confirm whether the media is real or edited.")

    if claim == "SUPPORTED":
        layman_parts.append("The text claim matches trusted evidence.")
    elif claim == "LIKELY_AI_GENERATED":
        layman_parts.append("The submitted text shows strong signs of being AI-generated.")
    elif claim == "LIKELY_HUMAN_WRITTEN":
        layman_parts.append("The submitted text appears to be human-written.")
    elif claim in {"CONTRADICTED", "MISLEADING", "OUTDATED_CONTEXT"}:
        layman_parts.append("The text claim does not match trusted evidence and may be misleading.")
    elif claim == "CONFLICTING_EVIDENCE":
        layman_parts.append("Sources disagree on the text claim.")

    if provenance == "VALID_PROVENANCE_FOUND":
        layman_parts.append("Original camera or creator details were verified.")

    if prop == "ELEVATED_INDICATORS":
        layman_parts.append("This content is spreading unusually fast across accounts.")

    if not layman_parts:
        layman_parts.append("We could not find enough clear evidence to make a firm call, so a human reviewer should take a look.")
    elif conflicts:
        layman_parts.append("Some checks disagreed with each other, so a human review is recommended.")

    summary = " ".join(layman_parts)

    recommendation = (
        "FACT_CHECK_ESCALATION"
        if claim in {"CONTRADICTED", "CONFLICTING_EVIDENCE", "MISLEADING"}
        else "HUMAN_REVIEW"
        if missing or conflicts or prop == "ELEVATED_INDICATORS"
        else "CONTINUE_MONITORING"
    )
    return {
        "media_assessment": visual,
        "claim_verdict": claim,
        "provenance_assessment": provenance,
        "propagation_assessment": prop,
        "recommendation": recommendation,
        "summary": summary,
        "missing_evidence": missing,
        "conflicting_findings": conflicts,
    }


def _resolve_media_path(asset: MediaAsset | None) -> tuple[str | None, Path | None]:
    """Return a local filesystem path for analysis, downloading from S3 to a temp file if needed."""
    if not asset:
        return None, None
    storage = get_storage()
    local = storage.local_path_or_none(asset.storage_path)
    if local:
        return str(local), None
    try:
        data = storage.get_bytes(asset.storage_path)
        suffix = Path(asset.filename).suffix or ".bin"
        tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        tmp.write(data)
        tmp.close()
        return tmp.name, Path(tmp.name)
    except Exception:
        return None, None


def _snapshot_post(p: SocialPost | None) -> SimpleNamespace | None:
    if p is None:
        return None
    return SimpleNamespace(
        id=p.id,
        account_id=p.account_id,
        platform=p.platform,
        caption=p.caption,
        scenario_id=p.scenario_id,
        parent_post_id=p.parent_post_id,
        media_type=p.media_type,
        created_at=p.created_at,
    )


def _snapshot_evidence(e: Evidence) -> SimpleNamespace:
    return SimpleNamespace(
        id=e.id,
        source_id=e.source_id,
        source_url=e.source_url,
        agent_name=e.agent_name,
        evidence_type=e.evidence_type,
        observation=e.observation,
        reliability_information=e.reliability_information,
        supports_claim=e.supports_claim,
        contradicts_claim=e.contradicts_claim,
        created_at=e.created_at,
    )


def _update_agent_execution_row(
    exec_id: str,
    *,
    status: str | None = None,
    findings: dict[str, Any] | None = None,
    evidence_ids: list[str] | None = None,
    confidence: float | None = None,
    uncertainty: str | None = None,
    execution_time_ms: int | None = None,
    attempt_count: int | None = None,
    errors: str | None = None,
    started_at: datetime | None = None,
    completed_at: datetime | None = None,
    model_version: str | None = None,
) -> None:
    """Thread-safe short-transaction update for real-time per-agent status tracking."""
    with _DB_WRITE_LOCK:
        s = SessionLocal()
        try:
            row = s.get(AgentExecution, exec_id)
            if not row:
                return
            if status is not None:
                row.status = status
            if findings is not None:
                row.findings = json.dumps(findings, ensure_ascii=False)
            if evidence_ids is not None:
                row.evidence_ids = json.dumps(evidence_ids)
            if confidence is not None:
                row.confidence = confidence
            if uncertainty is not None:
                row.uncertainty = uncertainty
            if execution_time_ms is not None:
                row.execution_time_ms = execution_time_ms
            if attempt_count is not None:
                row.attempt_count = attempt_count
            if errors is not None:
                row.errors = errors
            if started_at is not None:
                row.started_at = started_at
            if completed_at is not None:
                row.completed_at = completed_at
            if model_version is not None:
                row.model_version = model_version
            s.commit()
        except Exception:
            s.rollback()
        finally:
            s.close()


def _run_agent_with_retry(
    name: str,
    exec_id: str,
    fn: Any,
    args: tuple[Any, ...],
    inv_id: str,
    max_attempts: int = 2,
) -> dict[str, Any]:
    last_exc: Exception | None = None
    started_at = datetime.now(timezone.utc)
    _update_agent_execution_row(exec_id, status="RUNNING", started_at=started_at, attempt_count=1)

    for attempt in range(1, max_attempts + 1):
        try:
            if attempt > 1:
                _update_agent_execution_row(exec_id, status="RUNNING", attempt_count=attempt)
                time.sleep(min(0.5, 0.1 * attempt))
            with ThreadPoolExecutor(max_workers=1) as single_pool:
                fut = single_pool.submit(fn, *args)
                out = fut.result(timeout=settings.agent_timeout_seconds)
            out["_attempt_count"] = attempt
            out["_exec_id"] = exec_id
            out["_started_at"] = started_at
            out["_completed_at"] = datetime.now(timezone.utc)
            out.setdefault("model_version", AGENT_MODEL_VERSIONS.get(name, "thadam-engine-v2"))
            out.setdefault("processing_timestamp", out["_completed_at"].isoformat())
            return out
        except Exception as exc:
            last_exc = exc

    completed_at = datetime.now(timezone.utc)
    return {
        "agent_name": name,
        "investigation_id": inv_id,
        "status": "FAILED",
        "findings": {},
        "evidence_ids": [],
        "input_evidence_ids": [],
        "confidence": 0.0,
        "uncertainty": f"Agent execution failed after {max_attempts} attempt(s).",
        "execution_time_ms": int((completed_at - started_at).total_seconds() * 1000),
        "model_version": AGENT_MODEL_VERSIONS.get(name, "thadam-engine-v2"),
        "processing_timestamp": completed_at.isoformat(),
        "errors": str(last_exc)[:500],
        "recommended_next_action": "HUMAN_REVIEW",
        "_attempt_count": max_attempts,
        "_exec_id": exec_id,
        "_started_at": started_at,
        "_completed_at": completed_at,
    }


def _create_notification(db: Session, user_id: str | None, inv_id: str, title: str, message: str, level: str = "info") -> None:
    if not user_id:
        return
    db.add(
        Notification(
            id=uid("notif"),
            user_id=user_id,
            investigation_id=inv_id,
            title=title,
            message=message,
            level=level,
        )
    )


def create_report_version_from_db(
    db: Session,
    inv: Investigation,
    *,
    reason: str = "Manual report snapshot",
    actor_id: str | None = None,
) -> ReportVersion:
    """Assemble and persist a new immutable signed ReportVersion directly from persisted DB records."""
    post = db.get(SocialPost, inv.post_id) if inv.post_id else None
    assets: list[MediaAsset] = []
    if inv.media_asset_id:
        primary = db.get(MediaAsset, inv.media_asset_id)
        if primary:
            assets.append(primary)
    for link in db.query(InvestigationMedia).filter_by(investigation_id=inv.id).all():
        a = db.get(MediaAsset, link.media_asset_id)
        if a and all(x.id != a.id for x in assets):
            assets.append(a)

    latest_rows = (
        db.query(AgentExecution)
        .filter(AgentExecution.investigation_id == inv.id)
        .order_by(AgentExecution.created_at, AgentExecution.id)
        .all()
    )
    latest_by_agent = {r.agent_name: r for r in latest_rows}
    merged = [
        {
            "agent_name": r.agent_name,
            "status": r.status,
            "findings": json.loads(r.findings or "{}"),
            "evidence_ids": json.loads(r.evidence_ids or "[]"),
            "input_evidence_ids": json.loads(r.input_evidence_ids or "[]"),
            "confidence": r.confidence,
            "uncertainty": r.uncertainty,
            "execution_time_ms": r.execution_time_ms,
            "model_version": r.model_version,
            "processing_timestamp": (r.completed_at or r.created_at).isoformat(),
            "errors": r.errors,
        }
        for name, r in latest_by_agent.items()
        if name != "Response & Report"
    ]
    evidence_rows = db.query(Evidence).filter_by(investigation_id=inv.id).all()
    notes = db.query(InvestigationNote).filter_by(investigation_id=inv.id).all()
    reviews = db.query(FindingReview).filter_by(investigation_id=inv.id).all()
    correlation = correlate(merged, evidence_rows)

    report = AgentResult.model_validate(
        report_agent(
            inv.id,
            post,
            merged,
            correlation,
            investigation=inv,
            media_assets=assets,
            evidence_rows=evidence_rows,
            notes=notes,
            reviews=reviews,
        )
    ).model_dump()

    previous = db.query(ReportVersion).filter(ReportVersion.investigation_id == inv.id).count()
    claim_text = (inv.submitted_claim or "").strip() or (post.caption if post else "") or inv.description or inv.title
    report_data = {
        "investigation_id": inv.id,
        "title": inv.title,
        "version": previous + 1,
        "post_id": post.id if post else None,
        "original_post": post.caption if post else claim_text,
        "submitted_url": inv.submitted_url,
        "assessments": correlation,
        "agents": merged + [report],
        "evidence_ids": [e.id for e in evidence_rows],
        "report": report["findings"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    report_json_str = json.dumps(report_data, ensure_ascii=False, sort_keys=True)
    report_hash = hashlib.sha256(report_json_str.encode("utf-8")).hexdigest()
    sig_hmac = sign_report_hmac(report_json_str.encode("utf-8"))
    rv = ReportVersion(
        id=uid("report"),
        investigation_id=inv.id,
        version=previous + 1,
        created_by=actor_id,
        report_json=report_json_str,
        report_hash=report_hash,
        signature_hmac=sig_hmac,
        change_reason=reason,
    )
    db.add(rv)
    record_investigation_audit(
        db,
        investigation_id=inv.id,
        event_type="REPORT_GENERATED",
        detail={"version": rv.version, "reason": reason, "report_hash": report_hash},
        actor_id=actor_id,
    )
    db.commit()
    db.refresh(rv)
    return rv


def run_investigation(
    db: Session,
    post: SocialPost | None,
    investigation: Investigation,
    reason: str = "Initial investigation",
    only_agents: list[str] | None = None,
    actor_id: str | None = None,
    resume_from_checkpoint: bool = False,
) -> dict[str, Any]:
    if investigation.cancel_requested:
        transition_investigation_state(db, investigation, "CANCELLED", actor_id=actor_id, reason="Cancelled before start")
        db.commit()
        return {"investigation": investigation, "agents": [], "correlation": {}, "report": {}}

    if investigation.status != "QUEUED":
        transition_investigation_state(db, investigation, "QUEUED", actor_id=actor_id, reason=f"{reason} (queued)")
    transition_investigation_state(db, investigation, "PROCESSING", actor_id=actor_id, reason=reason)
    investigation.progress_pct = 10
    investigation.current_stage = "PREPARING_CONTEXT"
    db.commit()

    all_posts = db.query(SocialPost).filter(SocialPost.scenario_id == post.scenario_id).all() if post else []
    media_assets: list[MediaAsset] = []
    if investigation.media_asset_id:
        primary = db.get(MediaAsset, investigation.media_asset_id)
        if primary:
            media_assets.append(primary)
    for link in db.query(InvestigationMedia).filter_by(investigation_id=investigation.id).all():
        a = db.get(MediaAsset, link.media_asset_id)
        if a and all(x.id != a.id for x in media_assets):
            media_assets.append(a)
    media_asset = media_assets[0] if media_assets else None

    media_path, temp_cleanup = _resolve_media_path(media_asset)
    try:
        analysis_post = copy.copy(post) if post else None
        if media_asset and analysis_post:
            analysis_post.media_type = media_asset.media_kind if media_asset.media_kind in {"image", "video", "audio"} else (
                "audio" if media_asset.mime_type.startswith("audio/") else "video"
            )

        claim_text = (
            (investigation.submitted_claim or "").strip()
            or (post.caption if post else "")
            or investigation.description
            or investigation.title
        )

        case_evidence = db.query(Evidence).filter(Evidence.investigation_id == investigation.id).all()
        if post:
            scenario_fixtures = [
                e for e in db.query(Evidence).filter(Evidence.investigation_id == "seed_reference").all()
                if e.source_id.startswith(post.scenario_id + ":")
            ]
        else:
            scenario_fixtures = []

        known_sources = {e.source_id for e in case_evidence}
        for fixture in scenario_fixtures:
            if fixture.source_id not in known_sources:
                clone = Evidence(
                    id=uid("ev"),
                    investigation_id=investigation.id,
                    source_id=fixture.source_id,
                    agent_name=fixture.agent_name,
                    evidence_type=fixture.evidence_type,
                    observation=fixture.observation,
                    reliability_information=fixture.reliability_information,
                    supports_claim=fixture.supports_claim,
                    contradicts_claim=fixture.contradicts_claim,
                    evidence_hash=fixture.evidence_hash,
                    model_version=fixture.model_version,
                )
                db.add(clone)
                case_evidence.append(clone)
                known_sources.add(fixture.source_id)
        db.flush()

        existing_evidence = case_evidence
        try:
            tokens = re.findall(r"[a-zA-Z0-9]{3,}", claim_text.lower())
            if tokens:
                match = " OR ".join('"' + t.replace('"', "") + '"' for t in tokens[:18])
                hit_ids = [
                    r[0]
                    for r in db.execute(
                        text("SELECT evidence_id FROM evidence_fts WHERE evidence_fts MATCH :q ORDER BY bm25(evidence_fts) LIMIT 25"),
                        {"q": match},
                    ).fetchall()
                ]
                if hit_ids:
                    by_id = {e.id: e for e in existing_evidence}
                    matched = [by_id[x] for x in hit_ids if x in by_id]
                    if matched:
                        existing_evidence = matched
        except Exception:
            pass

        selected, skipped_reasons = select_applicable_agents(
            investigation=investigation,
            post=post,
            media_asset=media_asset,
            claim_text=claim_text,
            has_propagation_data=bool(all_posts or post),
            only_agents=only_agents,
        )

        # Resume from checkpoint: skip agents that already succeeded in prior incomplete run
        if resume_from_checkpoint and only_agents is None:
            prior_rows = (
                db.query(AgentExecution)
                .filter(AgentExecution.investigation_id == investigation.id)
                .order_by(AgentExecution.created_at, AgentExecution.id)
                .all()
            )
            prior_latest = {r.agent_name: r for r in prior_rows}
            remaining = []
            for ag in selected:
                prev = prior_latest.get(ag)
                if prev and prev.status in {"COMPLETED", "PARTIAL"}:
                    skipped_reasons[ag] = f"Preserved prior {prev.status} checkpoint result on resume."
                else:
                    remaining.append(ag)
            selected = remaining

        record_investigation_audit(
            db,
            investigation_id=investigation.id,
            event_type="AGENT_SELECTION_PLAN",
            detail={"selected": selected, "skipped": skipped_reasons, "resume_from_checkpoint": resume_from_checkpoint},
            actor_id=actor_id,
        )

        # Create PENDING rows for selected agents & SKIPPED rows for inapplicable ones
        pending_exec_ids: dict[str, str] = {}
        input_ev_ids = [e.id for e in existing_evidence[:40]]
        for name in ALL_SPECIALISTS:
            if name in selected:
                eid = uid("run")
                pending_exec_ids[name] = eid
                db.add(
                    AgentExecution(
                        id=eid,
                        investigation_id=investigation.id,
                        agent_name=name,
                        status="PENDING",
                        findings=json.dumps({"queued": True}),
                        evidence_ids="[]",
                        input_evidence_ids=json.dumps(input_ev_ids if name == "Claim Verification" else ([media_asset.id] if media_asset else [])),
                        confidence=0.0,
                        uncertainty="Pending execution.",
                        execution_time_ms=0,
                        attempt_count=0,
                        model_version=AGENT_MODEL_VERSIONS.get(name, "thadam-engine-v2"),
                        config_version="v2",
                        errors="",
                    )
                )
            elif name in skipped_reasons and not resume_from_checkpoint and only_agents is None:
                db.add(
                    AgentExecution(
                        id=uid("run"),
                        investigation_id=investigation.id,
                        agent_name=name,
                        status="SKIPPED",
                        findings=json.dumps({"skipped_reason": skipped_reasons[name]}),
                        evidence_ids="[]",
                        input_evidence_ids="[]",
                        confidence=0.0,
                        uncertainty=skipped_reasons[name],
                        execution_time_ms=0,
                        attempt_count=0,
                        model_version=AGENT_MODEL_VERSIONS.get(name, "thadam-engine-v2"),
                        config_version="v2",
                        errors="",
                    )
                )

        investigation.progress_pct = 25
        investigation.current_stage = "DISPATCHING_SPECIALISTS"
        db.commit()

        # Wait if investigation was paused before dispatch
        wait_loops = 0
        while investigation.paused and not investigation.cancel_requested and wait_loops < 60:
            investigation.current_stage = "PAUSED"
            db.commit()
            time.sleep(0.25)
            db.refresh(investigation)
            wait_loops += 1

        if investigation.cancel_requested:
            for ag, eid in pending_exec_ids.items():
                _update_agent_execution_row(eid, status="CANCELLED", uncertainty="Investigation cancelled before agent execution.", completed_at=datetime.now(timezone.utc))
            transition_investigation_state(db, investigation, "CANCELLED", actor_id=actor_id, reason="Cancelled before dispatch")
            db.commit()
            return {"investigation": investigation, "agents": [], "correlation": {}, "report": {}}

        outputs: list[dict[str, Any]] = []
        if selected:
            investigation.progress_pct = 35
            investigation.current_stage = "RUNNING_SPECIALISTS"
            db.commit()

            with ThreadPoolExecutor(max_workers=min(5, len(selected))) as pool:
                snap_post = _snapshot_post(post)
                snap_analysis_post = _snapshot_post(analysis_post)
                snap_all_posts = [_snapshot_post(p) for p in all_posts]
                snap_evidence = [_snapshot_evidence(e) for e in existing_evidence]

                future_to_meta: dict[Any, tuple[str, str]] = {}
                for name in selected:
                    fn = SPECIALIST_MAP[name]
                    exec_id = pending_exec_ids[name]
                    if name in {"Visual Forensics", "Audio Intelligence", "Media Provenance"}:
                        args: tuple[Any, ...] = (investigation.id, snap_analysis_post, media_path)
                    elif name == "Claim Verification":
                        args = (investigation.id, claim_text, snap_evidence)
                    else:
                        args = (investigation.id, snap_post, snap_all_posts)
                    fut = pool.submit(_run_agent_with_retry, name, exec_id, fn, args, investigation.id)
                    future_to_meta[fut] = (name, exec_id)

                completed_count = 0
                for future in as_completed(future_to_meta):
                    name, exec_id = future_to_meta[future]
                    with _DB_WRITE_LOCK:
                        db.refresh(investigation)
                        if investigation.cancel_requested:
                            for rem_fut, (_rem_name, rem_eid) in future_to_meta.items():
                                if not rem_fut.done():
                                    rem_fut.cancel()
                                    rem_row = db.get(AgentExecution, rem_eid)
                                    if rem_row and rem_row.status in {"PENDING", "RUNNING"}:
                                        rem_row.status = "CANCELLED"
                                        rem_row.uncertainty = "Investigation cancelled mid-execution."
                                        rem_row.completed_at = datetime.now(timezone.utc)
                            transition_investigation_state(db, investigation, "CANCELLED", actor_id=actor_id, reason="Cancelled mid-execution")
                            db.commit()
                            return {"investigation": investigation, "agents": outputs, "correlation": {}, "report": {}}

                    output = future.result(timeout=settings.agent_timeout_seconds * 2 + 5)
                    if name == "Media Provenance" and media_asset and output.get("findings", {}).get("sha256"):
                        with _DB_WRITE_LOCK:
                            duplicates = (
                                db.query(MediaAsset)
                                .filter(MediaAsset.sha256 == media_asset.sha256, MediaAsset.id != media_asset.id)
                                .count()
                            )
                        output["findings"]["duplicate_match"] = duplicates > 0
                        output["findings"]["duplicate_count"] = duplicates

                    outputs.append(output)
                    completed_count += 1
                    with _DB_WRITE_LOCK:
                        investigation.progress_pct = min(82, 35 + int((completed_count / max(1, len(selected))) * 47))
                        investigation.current_stage = f"COMPLETED_{name.upper().replace(' ', '_')}"
                        db.commit()

        validated_outputs: list[dict[str, Any]] = []
        for raw_out in outputs:
            attempt_count = raw_out.pop("_attempt_count", 1)
            exec_id = raw_out.pop("_exec_id", None)
            started_at = raw_out.pop("_started_at", None)
            completed_at = raw_out.pop("_completed_at", datetime.now(timezone.utc))
            validated = AgentResult.model_validate(raw_out).model_dump()
            ids = _persist_evidence(
                db,
                investigation.id,
                validated["agent_name"],
                validated["findings"],
                analyst_id=actor_id,
                model_version=validated["model_version"],
            )
            validated["evidence_ids"] = ids
            validated_outputs.append(validated)
            if exec_id:
                row = db.get(AgentExecution, exec_id)
                if row:
                    row.status = validated["status"]
                    row.findings = json.dumps(validated["findings"], ensure_ascii=False)
                    row.evidence_ids = json.dumps(ids)
                    row.confidence = validated["confidence"]
                    row.uncertainty = validated["uncertainty"]
                    row.execution_time_ms = validated["execution_time_ms"]
                    row.attempt_count = attempt_count
                    row.model_version = validated["model_version"]
                    row.errors = validated["errors"]
                    row.started_at = started_at or row.started_at
                    row.completed_at = completed_at
        db.flush()

        # Correlate latest persisted execution per specialist so selective reruns & resumptions preserve other agents
        latest_rows = (
            db.query(AgentExecution)
            .filter(AgentExecution.investigation_id == investigation.id)
            .order_by(AgentExecution.created_at, AgentExecution.id)
            .all()
        )
        latest_by_agent = {row.agent_name: row for row in latest_rows}
        merged: list[dict[str, Any]] = []
        for name in ALL_SPECIALISTS:
            row = latest_by_agent.get(name)
            if row:
                merged.append(
                    {
                        "agent_name": name,
                        "status": row.status,
                        "findings": json.loads(row.findings or "{}"),
                        "evidence_ids": json.loads(row.evidence_ids or "[]"),
                        "input_evidence_ids": json.loads(row.input_evidence_ids or "[]"),
                        "confidence": row.confidence,
                        "uncertainty": row.uncertainty,
                        "execution_time_ms": row.execution_time_ms,
                        "model_version": row.model_version,
                        "processing_timestamp": (row.completed_at or row.created_at).isoformat(),
                        "errors": row.errors,
                    }
                )

        all_case_evidence = db.query(Evidence).filter(Evidence.investigation_id == investigation.id).all()
        result = correlate(merged, all_case_evidence)
        claim_finding = next((x["findings"] for x in merged if x["agent_name"] == "Claim Verification" and x["status"] != "SKIPPED"), {})
        if claim_finding.get("claim_text"):
            db.query(Claim).filter(Claim.investigation_id == investigation.id).delete()
            sub_claims = claim_finding.get("sub_claim_assessments") or []
            if sub_claims:
                for sc in sub_claims:
                    db.add(
                        Claim(
                            id=uid("claim"),
                            investigation_id=investigation.id,
                            claim_text=sc["claim_text"],
                            entities_json=json.dumps(claim_finding.get("extracted_entities", {})),
                            verdict=sc.get("verdict", claim_finding.get("verdict", "INSUFFICIENT_EVIDENCE")),
                            confidence=float(next((x["confidence"] for x in merged if x["agent_name"] == "Claim Verification"), 0.0)),
                            explanation=claim_finding.get("note", ""),
                            citations_json=json.dumps(claim_finding.get("citations", [])),
                        )
                    )
            else:
                db.add(
                    Claim(
                        id=uid("claim"),
                        investigation_id=investigation.id,
                        claim_text=claim_finding["claim_text"],
                        entities_json=json.dumps(claim_finding.get("extracted_entities", {})),
                        verdict=claim_finding.get("verdict", "INSUFFICIENT_EVIDENCE"),
                        citations_json=json.dumps(claim_finding.get("citations", [])),
                    )
                )

        for k, v in result.items():
            if k == "conflicting_findings":
                investigation.conflicting_findings_json = json.dumps(v, ensure_ascii=False)
            elif hasattr(investigation, k):
                setattr(investigation, k, v if isinstance(v, str) else json.dumps(v))

        any_failed = any(o["status"] == "FAILED" for o in validated_outputs)
        target_status = "UNDER_REVIEW" if any_failed else "COMPLETED"
        transition_investigation_state(
            db,
            investigation,
            target_status,
            actor_id=actor_id,
            reason=f"{reason} — correlated ({target_status})",
        )
        record_investigation_audit(
            db,
            investigation_id=investigation.id,
            event_type="INVESTIGATION_RUN",
            detail={
                "reason": reason,
                "agents": [o["agent_name"] for o in validated_outputs],
                "skipped": skipped_reasons,
                "conflicts_count": len(result.get("conflicting_findings") or []),
                "correlation": {k: v for k, v in result.items() if k != "conflicting_findings"},
            },
            actor_id=actor_id,
        )

        notes = db.query(InvestigationNote).filter_by(investigation_id=investigation.id).all()
        reviews = db.query(FindingReview).filter_by(investigation_id=investigation.id).all()
        all_outputs = list(merged)
        report = AgentResult.model_validate(
            report_agent(
                investigation.id,
                post,
                all_outputs,
                result,
                investigation=investigation,
                media_assets=media_assets,
                evidence_rows=all_case_evidence,
                notes=notes,
                reviews=reviews,
            )
        ).model_dump()
        report_ids = _persist_evidence(
            db,
            investigation.id,
            report["agent_name"],
            report["findings"],
            analyst_id=actor_id,
            model_version=report["model_version"],
        )
        report["evidence_ids"] = report_ids
        now_rep = datetime.now(timezone.utc)
        db.add(
            AgentExecution(
                id=uid("run"),
                investigation_id=investigation.id,
                agent_name=report["agent_name"],
                status=report["status"],
                findings=json.dumps(report["findings"], ensure_ascii=False),
                evidence_ids=json.dumps(report_ids),
                input_evidence_ids=json.dumps(report.get("input_evidence_ids", [])),
                confidence=report["confidence"],
                uncertainty=report["uncertainty"],
                execution_time_ms=0,
                model_version=report["model_version"],
                config_version="v2",
                errors="",
                started_at=now_rep,
                completed_at=now_rep,
            )
        )
        all_outputs.append(report)

        previous = db.query(ReportVersion).filter(ReportVersion.investigation_id == investigation.id).count()
        report_data = {
            "investigation_id": investigation.id,
            "title": investigation.title,
            "version": previous + 1,
            "post_id": post.id if post else None,
            "original_post": post.caption if post else claim_text,
            "submitted_url": investigation.submitted_url,
            "assessments": result,
            "agents": all_outputs,
            "evidence_ids": [e.id for e in db.query(Evidence).filter(Evidence.investigation_id == investigation.id).all()],
            "report": report["findings"],
            "generated_at": now_rep.isoformat(),
        }
        report_json_str = json.dumps(report_data, ensure_ascii=False, sort_keys=True)
        report_hash = hashlib.sha256(report_json_str.encode("utf-8")).hexdigest()
        sig_hmac = sign_report_hmac(report_json_str.encode("utf-8"))
        db.add(
            ReportVersion(
                id=uid("report"),
                investigation_id=investigation.id,
                version=previous + 1,
                created_by=actor_id,
                report_json=report_json_str,
                report_hash=report_hash,
                signature_hmac=sig_hmac,
                change_reason=reason,
            )
        )
        _create_notification(
            db,
            investigation.owner_id,
            investigation.id,
            f"Investigation {investigation.id} {target_status.lower()}",
            f"{investigation.title} finished with verdict {result['claim_verdict']} ({result['recommendation']}).",
            level="warning" if any_failed else "success",
        )
        db.commit()
        db.refresh(investigation)
        return {"investigation": investigation, "agents": validated_outputs, "correlation": result, "report": report_data}
    except Exception as exc:
        db.rollback()
        inv_row = db.get(Investigation, investigation.id)
        if inv_row:
            inv_row.status = "FAILED"
            inv_row.error_message = str(exc)[:500]
            inv_row.current_stage = "FAILED"
        record_investigation_audit(
            db,
            investigation_id=investigation.id,
            event_type="INVESTIGATION_FAILED",
            detail={"error": str(exc)[:500]},
            actor_id=actor_id,
            to_state="FAILED",
        )
        db.commit()
        raise
    finally:
        if temp_cleanup and temp_cleanup.is_file():
            try:
                temp_cleanup.unlink()
            except OSError:
                pass


def reinvestigate(
    db: Session,
    inv: Investigation,
    evidence: Evidence | None = None,
    only_agents: list[str] | None = None,
    actor_id: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    post = db.get(SocialPost, inv.post_id) if inv.post_id else None
    if only_agents:
        relevant = [a for a in only_agents if a in SPECIALIST_MAP]
        rerun_reason = reason or f"Manual selective rerun: {', '.join(relevant)}"
    elif evidence:
        text_val = (evidence.observation + " " + evidence.reliability_information).lower()
        relevant = ["Claim Verification"]
        if any(k in text_val for k in ("media", "video", "image", "frame", "deepfake")):
            relevant += ["Visual Forensics", "Media Provenance"]
        if any(k in text_val for k in ("audio", "voice", "transcript", "speech")):
            relevant += ["Audio Intelligence"]
        if any(k in text_val for k in ("repost", "account", "cluster", "propagation")):
            relevant += ["Social Propagation"]
        rerun_reason = reason or f"New evidence {evidence.id} added; selective rerun: {', '.join(relevant)}"
    else:
        relevant = ALL_SPECIALISTS
        rerun_reason = reason or "Full re-investigation requested"
    return run_investigation(db, post, inv, reason=rerun_reason, only_agents=relevant, actor_id=actor_id)


def _bg_worker_task(
    inv_id: str,
    reason: str,
    only_agents: list[str] | None,
    actor_id: str | None,
    resume_from_checkpoint: bool = False,
) -> None:
    db = SessionLocal()
    try:
        inv = db.get(Investigation, inv_id)
        if not inv:
            return
        post = db.get(SocialPost, inv.post_id) if inv.post_id else None
        run_investigation(
            db,
            post,
            inv,
            reason=reason,
            only_agents=only_agents,
            actor_id=actor_id,
            resume_from_checkpoint=resume_from_checkpoint,
        )
    except Exception:
        pass
    finally:
        db.close()


def enqueue_investigation(
    inv_id: str,
    reason: str = "Asynchronous investigation queued",
    only_agents: list[str] | None = None,
    actor_id: str | None = None,
    resume_from_checkpoint: bool = False,
) -> None:
    if settings.worker_mode == "redis" and settings.redis_url:
        try:
            import redis  # type: ignore

            client = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
            client.rpush(
                "thadam:investigations",
                json.dumps(
                    {
                        "inv_id": inv_id,
                        "reason": reason,
                        "only_agents": only_agents,
                        "actor_id": actor_id,
                        "resume_from_checkpoint": resume_from_checkpoint,
                    }
                ),
            )
            return
        except Exception:
            # Fall back to in-process bounded worker pool if Redis is unreachable
            pass
    _BG_POOL.submit(_bg_worker_task, inv_id, reason, only_agents, actor_id, resume_from_checkpoint)
