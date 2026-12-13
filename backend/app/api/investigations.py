import asyncio
import hashlib
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc
from sqlalchemy.orm import Session

from ..core.audit import record_investigation_audit
from ..core.database import SessionLocal, get_db
from ..core.models import (
    AgentExecution,
    AuditEvent,
    Claim,
    Evidence,
    EvidenceLink,
    FindingReview,
    Investigation,
    InvestigationMedia,
    InvestigationNote,
    InvestigationTeamShare,
    MediaAsset,
    ReportVersion,
    SocialPost,
    Team,
    User,
)
from ..core.security import can_access_investigation, decode_access_token, log_security_event, require_permission, uid
from ..services.engine import (
    create_report_version_from_db,
    enqueue_investigation,
    reinvestigate,
    run_investigation,
    transition_investigation_state,
)
from ..services.reports import (
    build_full_report_payload,
    export_report_csv,
    export_report_docx,
    export_report_pdf,
)
from ..services.ssrf import SSRFBlockedError, validate_public_url
from .deps import client_ip, get_accessible_investigation

router = APIRouter(tags=["Investigations"])


class InvestigationCreate(BaseModel):
    post_id: str | None = None
    media_asset_id: str | None = None
    media_asset_ids: list[str] = Field(default_factory=list)
    submitted_url: str | None = Field(default=None, max_length=2000)
    submitted_claim: str | None = Field(default=None, max_length=5000)
    title: str | None = Field(default=None, max_length=240)
    description: str = Field(default="", max_length=5000)
    category: str = Field(default="media_authenticity", max_length=80)
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    team_id: str | None = None
    assignee_id: str | None = None
    start_immediately: bool = True
    async_mode: bool = False


class InvestigationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=240)
    description: str | None = Field(default=None, max_length=5000)
    category: str | None = Field(default=None, max_length=80)
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None
    assignee_id: str | None = None
    team_id: str | None = None
    submitted_claim: str | None = Field(default=None, max_length=5000)
    submitted_url: str | None = Field(default=None, max_length=2000)


class TransitionRequest(BaseModel):
    action: Literal[
        "submit",
        "start",
        "pause",
        "resume",
        "cancel",
        "retry",
        "archive",
        "reopen",
        "complete",
        "needs_evidence",
        "review",
    ]
    reason: str = Field(default="", max_length=500)
    resume_from_checkpoint: bool = False


class GenerateReportRequest(BaseModel):
    reason: str = Field(default="Analyst-requested report snapshot", max_length=500)


class AttachMediaRequest(BaseModel):
    media_asset_id: str
    role: Literal["primary", "supporting"] = "supporting"


class EvidenceCreate(BaseModel):
    source_id: str = Field(min_length=3, max_length=300)
    source_url: str | None = Field(default=None, max_length=2000)
    parent_evidence_id: str | None = None
    observation: str = Field(min_length=8, max_length=10000)
    reliability_information: str = Field(default="User-submitted source; requires human validation.", max_length=2000)
    supports_claim: bool | None = None
    contradicts_claim: bool | None = None


class EvidenceLinkCreate(BaseModel):
    source_evidence_id: str
    target_evidence_id: str
    relationship_type: Literal["corroborates", "contradicts", "derived_from", "references"] = "corroborates"
    notes: str = Field(default="", max_length=500)


class ReinvestigateRequest(BaseModel):
    only_agents: list[str] | None = None
    reason: str | None = Field(default=None, max_length=500)
    async_mode: bool = False


class NoteCreate(BaseModel):
    content: str = Field(min_length=2, max_length=5000)


class ReviewCreate(BaseModel):
    target_type: Literal["agent", "claim", "evidence", "overall"] = "overall"
    target_id: str = Field(default="overall", max_length=120)
    disposition: Literal["CONFIRMED", "REJECTED", "INCONCLUSIVE"]
    rationale: str = Field(default="", max_length=2000)


class ClaimOverrideRequest(BaseModel):
    verdict: Literal[
        "SUPPORTED",
        "CONTRADICTED",
        "PARTIALLY_SUPPORTED",
        "MISLEADING",
        "UNVERIFIED",
        "INSUFFICIENT_EVIDENCE",
        "OUTDATED_CONTEXT",
        "CONFLICTING_EVIDENCE",
    ]
    reason: str = Field(min_length=5, max_length=2000)


class TeamShareRequest(BaseModel):
    team_id: str
    permission: Literal["read", "edit"] = "read"


def serialize_investigation_detail(inv: Investigation, db: Session) -> dict:
    post = db.get(SocialPost, inv.post_id) if inv.post_id else None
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
    reports = db.query(ReportVersion).filter_by(investigation_id=inv.id).order_by(ReportVersion.version).all()
    timeline = db.query(AuditEvent).filter_by(investigation_id=inv.id).order_by(AuditEvent.created_at).all()
    shares = db.query(InvestigationTeamShare).filter_by(investigation_id=inv.id).all()
    ev_links = db.query(EvidenceLink).filter_by(investigation_id=inv.id).all()

    assets: list[MediaAsset] = []
    if inv.media_asset_id:
        primary = db.get(MediaAsset, inv.media_asset_id)
        if primary:
            assets.append(primary)
    for link in db.query(InvestigationMedia).filter_by(investigation_id=inv.id).all():
        a = db.get(MediaAsset, link.media_asset_id)
        if a and all(x.id != a.id for x in assets):
            assets.append(a)

    def _asset_dict(a: MediaAsset) -> dict:
        return {
            "id": a.id,
            "filename": a.filename,
            "mime_type": a.detected_mime or a.mime_type,
            "media_kind": a.media_kind,
            "sha256": a.sha256,
            "size_bytes": a.size_bytes,
            "source_url": a.source_url,
            "thumbnail_url": f"/api/v1/media/{a.id}/thumbnail" if a.thumbnail_path else None,
            "url": f"/api/media/{a.id}",
        }

    owner = db.get(User, inv.owner_id) if inv.owner_id else None
    assignee = db.get(User, inv.assignee_id) if inv.assignee_id else None

    return {
        "id": inv.id,
        "title": inv.title,
        "description": inv.description,
        "category": inv.category,
        "priority": inv.priority,
        "submitted_url": inv.submitted_url,
        "submitted_claim": inv.submitted_claim,
        "owner": {"id": owner.id, "username": owner.username, "full_name": owner.full_name} if owner else None,
        "assignee": {"id": assignee.id, "username": assignee.username, "full_name": assignee.full_name} if assignee else None,
        "team_id": inv.team_id,
        "team_shares": [{"team_id": s.team_id, "permission": s.permission} for s in shares],
        "post": {
            "id": post.id,
            "caption": post.caption,
            "scenario_id": post.scenario_id,
            "account_id": post.account_id,
            "created_at": post.created_at.isoformat(),
        }
        if post
        else None,
        "media_asset": _asset_dict(assets[0]) if assets else None,
        "media_assets": [_asset_dict(a) for a in assets],
        "status": inv.status,
        "progress_pct": inv.progress_pct,
        "current_stage": inv.current_stage,
        "paused": inv.paused,
        "cancel_requested": inv.cancel_requested,
        "error_message": inv.error_message,
        "media_assessment": inv.media_assessment,
        "claim_verdict": inv.claim_verdict,
        "provenance_assessment": inv.provenance_assessment,
        "propagation_assessment": inv.propagation_assessment,
        "recommendation": inv.recommendation,
        "summary": inv.summary,
        "conflicting_findings": json.loads(inv.conflicting_findings_json or "[]"),
        "agents": [
            {
                "id": a.id,
                "agent_name": a.agent_name,
                "status": a.status,
                "findings": json.loads(a.findings or "{}"),
                "evidence_ids": json.loads(a.evidence_ids or "[]"),
                "input_evidence_ids": json.loads(a.input_evidence_ids or "[]"),
                "confidence": a.confidence,
                "uncertainty": a.uncertainty,
                "execution_time_ms": a.execution_time_ms,
                "attempt_count": a.attempt_count,
                "model_version": a.model_version,
                "started_at": a.started_at.isoformat() if a.started_at else None,
                "completed_at": a.completed_at.isoformat() if a.completed_at else None,
                "errors": a.errors,
            }
            for a in agents
        ],
        "evidence": [
            {
                "id": e.id,
                "source_id": e.source_id,
                "source_url": e.source_url,
                "parent_evidence_id": e.parent_evidence_id,
                "agent_name": e.agent_name,
                "evidence_type": e.evidence_type,
                "observation": e.observation,
                "reliability_information": e.reliability_information,
                "evidence_hash": e.evidence_hash,
                "chain_hash": e.chain_hash,
                "supports_claim": e.supports_claim,
                "contradicts_claim": e.contradicts_claim,
                "created_at": e.created_at.isoformat(),
            }
            for e in evidence
        ],
        "evidence_links": [
            {
                "id": l.id,
                "source_evidence_id": l.source_evidence_id,
                "target_evidence_id": l.target_evidence_id,
                "relationship_type": l.relationship_type,
                "notes": l.notes,
            }
            for l in ev_links
        ],
        "claims": [
            {
                "id": c.id,
                "claim_text": c.claim_text,
                "entities": json.loads(c.entities_json or "{}"),
                "verdict": c.override_verdict or c.verdict,
                "automated_verdict": c.verdict,
                "override_verdict": c.override_verdict,
                "override_reason": c.override_reason,
                "confidence": c.confidence,
                "citations": json.loads(c.citations_json or "[]"),
            }
            for c in claims
        ],
        "notes": [
            {
                "id": n.id,
                "author_id": n.author_id,
                "content": n.content,
                "created_at": n.created_at.isoformat(),
            }
            for n in notes
        ],
        "reviews": [
            {
                "id": r.id,
                "reviewer_id": r.reviewer_id,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "disposition": r.disposition,
                "rationale": r.rationale,
                "created_at": r.created_at.isoformat(),
            }
            for r in reviews
        ],
        "reports": [
            {
                "version": r.version,
                "change_reason": r.change_reason,
                "report_hash": r.report_hash,
                "signature_hmac": r.signature_hmac,
                "report": json.loads(r.report_json),
                "created_at": r.created_at.isoformat(),
            }
            for r in reports
        ],
        "timeline": [
            {
                "event_type": e.event_type,
                "actor_id": e.actor_id,
                "from_state": e.from_state,
                "to_state": e.to_state,
                "detail": e.detail,
                "event_hash": e.event_hash,
                "created_at": e.created_at.isoformat(),
            }
            for e in timeline
        ],
        "created_at": inv.created_at.isoformat(),
        "updated_at": inv.updated_at.isoformat(),
    }


@router.post("/api/v1/investigations")
@router.post("/api/investigations")
def create_investigation(
    body: InvestigationCreate,
    request: Request,
    user: User = Depends(require_permission("investigations:create")),
    db: Session = Depends(get_db),
):
    post = None
    if body.post_id:
        post = db.get(SocialPost, body.post_id)
        if not post:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Post not found")

    all_media_ids: list[str] = []
    if body.media_asset_id:
        all_media_ids.append(body.media_asset_id)
    for mid in body.media_asset_ids:
        if mid not in all_media_ids:
            all_media_ids.append(mid)

    if not post and not all_media_ids and not body.submitted_url and not (body.submitted_claim or "").strip():
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Provide at least one investigation subject: post_id, media_asset_id(s), submitted_url, or submitted_claim.",
        )

    if body.submitted_url:
        try:
            validate_public_url(body.submitted_url)
        except SSRFBlockedError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"submitted_url blocked by SSRF policy: {exc}")

    for mid in all_media_ids:
        if not db.get(MediaAsset, mid):
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Media asset '{mid}' not found")

    if body.assignee_id and not db.get(User, body.assignee_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignee user not found")

    title = (body.title or "").strip()
    if not title:
        if post:
            title = f"Post {post.id} ({post.scenario_id})"
        elif body.submitted_claim:
            title = body.submitted_claim.strip()[:90]
        elif body.submitted_url:
            title = f"URL Investigation: {body.submitted_url[:70]}"
        else:
            title = "Media Forensics Investigation"

    inv_id = uid("inv")
    initial_status = "QUEUED" if body.start_immediately else "DRAFT"
    inv = Investigation(
        id=inv_id,
        title=title,
        description=body.description.strip(),
        category=body.category,
        priority=body.priority,
        post_id=post.id if post else None,
        media_asset_id=all_media_ids[0] if all_media_ids else None,
        submitted_url=body.submitted_url,
        submitted_claim=body.submitted_claim,
        owner_id=user.id,
        assignee_id=body.assignee_id or user.id,
        team_id=body.team_id,
        organization_id=user.organization_id,
        status=initial_status,
        progress_pct=5 if body.start_immediately else 0,
        current_stage=initial_status,
    )
    db.add(inv)
    db.flush()

    for idx, mid in enumerate(all_media_ids):
        asset = db.get(MediaAsset, mid)
        if asset and not asset.investigation_id:
            asset.investigation_id = inv.id
        db.add(
            InvestigationMedia(
                id=uid("invm"),
                investigation_id=inv.id,
                media_asset_id=mid,
                role="primary" if idx == 0 else "supporting",
            )
        )

    record_investigation_audit(
        db,
        investigation_id=inv.id,
        event_type="INVESTIGATION_CREATED",
        detail={"title": inv.title, "category": inv.category, "priority": inv.priority},
        actor_id=user.id,
        to_state=initial_status,
    )
    log_security_event(
        db,
        "INVESTIGATION_CREATED",
        actor_user_id=user.id,
        resource_type="investigation",
        resource_id=inv.id,
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(inv)

    if not body.start_immediately:
        return serialize_investigation_detail(inv, db)

    if body.async_mode:
        enqueue_investigation(inv.id, reason="Initial asynchronous investigation", actor_id=user.id)
        return serialize_investigation_detail(inv, db)

    run_investigation(db, post, inv, actor_id=user.id)
    return serialize_investigation_detail(inv, db)


@router.get("/api/v1/investigations")
@router.get("/api/investigations")
def list_investigations(
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = None,
    category: str | None = None,
    search: str | None = None,
    include_archived: bool = False,
    sort_by: Literal["created_at", "updated_at", "priority"] = "created_at",
    sort_dir: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    q = db.query(Investigation).filter(Investigation.id != "seed_reference")
    if status_filter:
        q = q.filter(Investigation.status == status_filter)
    elif not include_archived:
        q = q.filter(Investigation.status != "ARCHIVED")
    if priority:
        q = q.filter(Investigation.priority == priority)
    if category:
        q = q.filter(Investigation.category == category)

    order_col = getattr(Investigation, sort_by, Investigation.created_at)
    q = q.order_by(asc(order_col) if sort_dir == "asc" else desc(order_col))
    rows = q.all()

    accessible = [i for i in rows if can_access_investigation(user, i, db, write=False)]
    if search:
        s = search.lower()
        accessible = [
            i
            for i in accessible
            if s in (f"{i.id} {i.title} {i.description} {i.summary} {i.submitted_claim or ''}").lower()
        ]

    start_idx = (page - 1) * page_size
    page_rows = accessible[start_idx : start_idx + page_size]

    return [
        {
            "id": i.id,
            "title": i.title,
            "category": i.category,
            "priority": i.priority,
            "post_id": i.post_id,
            "submitted_url": i.submitted_url,
            "submitted_claim": i.submitted_claim,
            "owner_id": i.owner_id,
            "assignee_id": i.assignee_id,
            "status": i.status,
            "progress_pct": i.progress_pct,
            "current_stage": i.current_stage,
            "media_assessment": i.media_assessment,
            "claim_verdict": i.claim_verdict,
            "provenance_assessment": i.provenance_assessment,
            "propagation_assessment": i.propagation_assessment,
            "recommendation": i.recommendation,
            "summary": i.summary,
            "created_at": i.created_at.isoformat(),
            "updated_at": i.updated_at.isoformat(),
        }
        for i in page_rows
    ]


@router.get("/api/v1/investigations/{inv_id}")
@router.get("/api/investigations/{inv_id}")
def investigation_detail(
    inv_id: str,
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=False)
    return serialize_investigation_detail(inv, db)


@router.patch("/api/v1/investigations/{inv_id}")
def update_investigation(
    inv_id: str,
    body: InvestigationUpdate,
    user: User = Depends(require_permission("investigations:write")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    if body.title is not None:
        inv.title = body.title.strip()
    if body.description is not None:
        inv.description = body.description.strip()
    if body.category is not None:
        inv.category = body.category
    if body.priority is not None:
        inv.priority = body.priority
    if body.assignee_id is not None:
        if body.assignee_id and not db.get(User, body.assignee_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignee not found")
        inv.assignee_id = body.assignee_id or None
    if body.team_id is not None:
        if body.team_id and not db.get(Team, body.team_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Team not found")
        inv.team_id = body.team_id or None
    if body.submitted_claim is not None:
        inv.submitted_claim = body.submitted_claim
    if body.submitted_url is not None:
        if body.submitted_url:
            try:
                validate_public_url(body.submitted_url)
            except SSRFBlockedError as exc:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
        inv.submitted_url = body.submitted_url
    record_investigation_audit(db, inv.id, "INVESTIGATION_UPDATED", {"fields": body.model_dump(exclude_none=True)}, actor_id=user.id)
    db.commit()
    db.refresh(inv)
    return serialize_investigation_detail(inv, db)


@router.post("/api/v1/investigations/{inv_id}/share")
def share_investigation_with_team(
    inv_id: str,
    body: TeamShareRequest,
    user: User = Depends(require_permission("investigations:write")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    if not db.get(Team, body.team_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team not found")
    existing = db.query(InvestigationTeamShare).filter_by(investigation_id=inv.id, team_id=body.team_id).first()
    if existing:
        existing.permission = body.permission
    else:
        db.add(InvestigationTeamShare(id=uid("share"), investigation_id=inv.id, team_id=body.team_id, permission=body.permission))
    record_investigation_audit(db, inv.id, "INVESTIGATION_SHARED", {"team_id": body.team_id, "permission": body.permission}, actor_id=user.id)
    db.commit()
    return serialize_investigation_detail(inv, db)


@router.post("/api/v1/investigations/{inv_id}/transition")
def transition_investigation(
    inv_id: str,
    body: TransitionRequest,
    user: User = Depends(require_permission("investigations:write")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    action_map = {
        "submit": "SUBMITTED",
        "start": "QUEUED",
        "cancel": "CANCELLED",
        "retry": "QUEUED",
        "archive": "ARCHIVED",
        "reopen": "UNDER_REVIEW",
        "complete": "COMPLETED",
        "needs_evidence": "NEEDS_MORE_EVIDENCE",
        "review": "UNDER_REVIEW",
    }
    if body.action == "pause":
        inv.paused = True
        record_investigation_audit(db, inv.id, "INVESTIGATION_PAUSED", {"reason": body.reason}, actor_id=user.id)
        db.commit()
        return serialize_investigation_detail(inv, db)
    if body.action == "resume":
        inv.paused = False
        record_investigation_audit(db, inv.id, "INVESTIGATION_RESUMED", {"reason": body.reason}, actor_id=user.id)
        db.commit()
        return serialize_investigation_detail(inv, db)

    if body.action == "archive" and user.role not in {"platform_admin", "org_admin", "investigator", "analyst"}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Role not permitted to archive investigations")

    target = action_map[body.action]
    try:
        transition_investigation_state(db, inv, target, actor_id=user.id, reason=body.reason or f"User action: {body.action}")
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    db.commit()

    if body.action in {"start", "retry"}:
        enqueue_investigation(
            inv.id,
            reason=body.reason or f"Triggered via {body.action}",
            actor_id=user.id,
            resume_from_checkpoint=body.resume_from_checkpoint or (body.action == "retry"),
        )

    db.refresh(inv)
    return serialize_investigation_detail(inv, db)


def _progress_snapshot(s: Session, inv_id: str) -> dict | None:
    row = s.get(Investigation, inv_id)
    if not row:
        return None
    execs = (
        s.query(AgentExecution)
        .filter_by(investigation_id=inv_id)
        .order_by(AgentExecution.created_at)
        .all()
    )
    latest: dict[str, dict] = {}
    for a in execs:
        latest[a.agent_name] = {
            "agent_name": a.agent_name,
            "status": a.status,
            "attempt_count": a.attempt_count,
            "execution_time_ms": a.execution_time_ms,
            "model_version": a.model_version,
            "started_at": a.started_at.isoformat() if a.started_at else None,
            "completed_at": a.completed_at.isoformat() if a.completed_at else None,
        }
    return {
        "id": row.id,
        "status": row.status,
        "progress_pct": row.progress_pct,
        "current_stage": row.current_stage,
        "paused": row.paused,
        "claim_verdict": row.claim_verdict,
        "media_assessment": row.media_assessment,
        "agents": list(latest.values()),
    }


@router.get("/api/v1/investigations/{inv_id}/stream")
async def stream_investigation_progress(
    inv_id: str,
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    get_accessible_investigation(db, user, inv_id, write=False)

    async def event_gen():
        terminal = {"COMPLETED", "FAILED", "CANCELLED", "ARCHIVED", "UNDER_REVIEW", "NEEDS_MORE_EVIDENCE"}
        for _ in range(150):
            s = SessionLocal()
            try:
                payload = _progress_snapshot(s, inv_id)
                if not payload:
                    yield f"data: {json.dumps({'error': 'Investigation not found'})}\n\n"
                    break
                yield f"data: {json.dumps(payload)}\n\n"
                if payload["status"] in terminal:
                    break
            finally:
                s.close()
            await asyncio.sleep(0.35)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.websocket("/api/v1/investigations/{inv_id}/ws")
async def ws_investigation_progress(websocket: WebSocket, inv_id: str):
    token = websocket.query_params.get("access_token") or websocket.cookies.get("thadam_access_token")
    if not token:
        auth_hdr = websocket.headers.get("authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            token = auth_hdr[7:].strip()
    if not token:
        await websocket.close(code=4401)
        return

    s = SessionLocal()
    try:
        payload = decode_access_token(token)
        user = s.get(User, payload["sub"])
        inv = s.get(Investigation, inv_id)
        if not user or not user.is_active or not inv or not can_access_investigation(user, inv, s, write=False):
            await websocket.close(code=4403)
            return
    except Exception:
        await websocket.close(code=4401)
        return
    finally:
        s.close()

    await websocket.accept()
    terminal = {"COMPLETED", "FAILED", "CANCELLED", "ARCHIVED", "UNDER_REVIEW", "NEEDS_MORE_EVIDENCE"}
    try:
        for _ in range(150):
            s2 = SessionLocal()
            try:
                snap = _progress_snapshot(s2, inv_id)
            finally:
                s2.close()
            if not snap:
                await websocket.send_json({"error": "Investigation not found"})
                break
            await websocket.send_json(snap)
            if snap["status"] in terminal:
                break
            await asyncio.sleep(0.35)
    except WebSocketDisconnect:
        pass


@router.post("/api/v1/investigations/{inv_id}/evidence")
@router.post("/api/investigations/{inv_id}/evidence")
def add_evidence(
    inv_id: str,
    body: EvidenceCreate,
    user: User = Depends(require_permission("evidence:write")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    if body.source_url:
        try:
            validate_public_url(body.source_url)
        except SSRFBlockedError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"source_url blocked by SSRF policy: {exc}")

    last_ev = (
        db.query(Evidence)
        .filter(Evidence.investigation_id == inv_id)
        .order_by(Evidence.created_at.desc(), Evidence.id.desc())
        .first()
    )
    prev_hash = last_ev.chain_hash if last_ev and last_ev.chain_hash else "GENESIS"
    eid = uid("ev")
    digest = hashlib.sha256(body.observation.encode("utf-8")).hexdigest()
    chain_hash = hashlib.sha256(f"{prev_hash}|{eid}|{digest}".encode("utf-8")).hexdigest()

    ev = Evidence(
        id=eid,
        investigation_id=inv_id,
        source_id=body.source_id,
        source_url=body.source_url,
        parent_evidence_id=body.parent_evidence_id,
        agent_name="Manual Evidence Intake",
        analyst_id=user.id,
        evidence_type="source_document",
        observation=body.observation,
        reliability_information=body.reliability_information,
        supports_claim=body.supports_claim,
        contradicts_claim=body.contradicts_claim,
        evidence_hash=digest,
        prev_hash=prev_hash,
        chain_hash=chain_hash,
        model_version="manual-v2",
    )
    db.add(ev)
    record_investigation_audit(db, inv_id, "EVIDENCE_ADDED", {"evidence_id": eid, "source_id": body.source_id}, actor_id=user.id)
    db.commit()
    return {
        "evidence_id": eid,
        "evidence_hash": digest,
        "chain_hash": chain_hash,
        "status": "stored",
        "message": "Evidence stored with SHA-256 chain hash. Trigger selective re-investigation to update the report.",
    }


@router.post("/api/v1/investigations/{inv_id}/evidence/link")
def link_evidence(
    inv_id: str,
    body: EvidenceLinkCreate,
    user: User = Depends(require_permission("evidence:write")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    src = db.get(Evidence, body.source_evidence_id)
    tgt = db.get(Evidence, body.target_evidence_id)
    if not src or not tgt or src.investigation_id != inv.id or tgt.investigation_id != inv.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Both evidence records must belong to this investigation")
    link = EvidenceLink(
        id=uid("evlink"),
        investigation_id=inv.id,
        source_evidence_id=src.id,
        target_evidence_id=tgt.id,
        relationship_type=body.relationship_type,
        notes=body.notes,
        created_by=user.id,
    )
    db.add(link)
    record_investigation_audit(db, inv.id, "EVIDENCE_LINKED", {"source": src.id, "target": tgt.id, "type": body.relationship_type}, actor_id=user.id)
    db.commit()
    return {"id": link.id, "status": "linked"}


@router.post("/api/v1/investigations/{inv_id}/reinvestigate")
@router.post("/api/investigations/{inv_id}/reinvestigate")
def rerun(
    inv_id: str,
    body: ReinvestigateRequest | None = None,
    user: User = Depends(require_permission("investigations:write")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    req_body = body or ReinvestigateRequest()
    evs = (
        db.query(Evidence)
        .filter(Evidence.investigation_id == inv_id, Evidence.agent_name == "Manual Evidence Intake")
        .order_by(desc(Evidence.created_at))
        .all()
    )
    if not evs and not req_body.only_agents:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add new evidence or specify agents before re-investigating")

    latest_ev = evs[0] if evs else None
    if req_body.async_mode:
        transition_investigation_state(db, inv, "QUEUED", actor_id=user.id, reason=req_body.reason or "Async selective rerun")
        db.commit()
        enqueue_investigation(inv.id, reason=req_body.reason or "Selective re-investigation", only_agents=req_body.only_agents, actor_id=user.id)
        return serialize_investigation_detail(inv, db)

    reinvestigate(db, inv, evidence=latest_ev, only_agents=req_body.only_agents, actor_id=user.id, reason=req_body.reason)
    return serialize_investigation_detail(inv, db)


@router.post("/api/v1/investigations/{inv_id}/notes")
def add_note(
    inv_id: str,
    body: NoteCreate,
    user: User = Depends(require_permission("investigations:write")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    note = InvestigationNote(id=uid("note"), investigation_id=inv.id, author_id=user.id, content=body.content.strip())
    db.add(note)
    record_investigation_audit(db, inv.id, "NOTE_ADDED", {"note_id": note.id}, actor_id=user.id)
    db.commit()
    return {"id": note.id, "author_id": note.author_id, "content": note.content, "created_at": note.created_at.isoformat()}


@router.post("/api/v1/investigations/{inv_id}/reviews")
def review_finding(
    inv_id: str,
    body: ReviewCreate,
    user: User = Depends(require_permission("investigations:review")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=False)
    rev = FindingReview(
        id=uid("rev"),
        investigation_id=inv.id,
        reviewer_id=user.id,
        target_type=body.target_type,
        target_id=body.target_id,
        disposition=body.disposition,
        rationale=body.rationale.strip(),
    )
    db.add(rev)
    record_investigation_audit(
        db,
        inv.id,
        "FINDING_REVIEWED",
        {"target_type": body.target_type, "target_id": body.target_id, "disposition": body.disposition, "rationale": body.rationale},
        actor_id=user.id,
    )
    db.commit()
    return {
        "id": rev.id,
        "target_type": rev.target_type,
        "target_id": rev.target_id,
        "disposition": rev.disposition,
        "rationale": rev.rationale,
        "created_at": rev.created_at.isoformat(),
    }


@router.post("/api/v1/investigations/{inv_id}/claims/{claim_id}/override")
def override_claim_verdict(
    inv_id: str,
    claim_id: str,
    body: ClaimOverrideRequest,
    user: User = Depends(require_permission("investigations:review")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    claim = db.get(Claim, claim_id)
    if not claim or claim.investigation_id != inv.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found for this investigation")
    prev_verdict = claim.override_verdict or claim.verdict
    claim.override_verdict = body.verdict
    claim.override_by = user.id
    claim.override_reason = body.reason.strip()
    inv.claim_verdict = body.verdict
    record_investigation_audit(
        db,
        inv.id,
        "CLAIM_VERDICT_OVERRIDDEN",
        {"claim_id": claim.id, "from_verdict": prev_verdict, "to_verdict": body.verdict, "reason": body.reason},
        actor_id=user.id,
    )
    db.commit()
    return serialize_investigation_detail(inv, db)


@router.post("/api/v1/investigations/{inv_id}/media")
def attach_media_to_investigation(
    inv_id: str,
    body: AttachMediaRequest,
    user: User = Depends(require_permission("investigations:write")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    asset = db.get(MediaAsset, body.media_asset_id)
    if not asset:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Media asset not found")
    existing = db.query(InvestigationMedia).filter_by(investigation_id=inv.id, media_asset_id=asset.id).first()
    if not existing:
        db.add(InvestigationMedia(id=uid("invm"), investigation_id=inv.id, media_asset_id=asset.id, role=body.role))
    if not inv.media_asset_id:
        inv.media_asset_id = asset.id
    if not asset.investigation_id:
        asset.investigation_id = inv.id
    record_investigation_audit(db, inv.id, "MEDIA_ATTACHED", {"media_asset_id": asset.id, "role": body.role}, actor_id=user.id)
    db.commit()
    return serialize_investigation_detail(inv, db)


@router.post("/api/v1/investigations/{inv_id}/reports")
def generate_report(
    inv_id: str,
    body: GenerateReportRequest | None = None,
    user: User = Depends(require_permission("investigations:write")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=True)
    rv = create_report_version_from_db(
        db,
        inv,
        reason=(body.reason if body else "Analyst-requested report snapshot"),
        actor_id=user.id,
    )
    return {
        "id": rv.id,
        "investigation_id": inv.id,
        "version": rv.version,
        "change_reason": rv.change_reason,
        "report_hash": rv.report_hash,
        "signature_hmac": rv.signature_hmac,
        "created_at": rv.created_at.isoformat(),
    }


@router.get("/api/v1/investigations/{inv_id}/reports/{version}")
def preview_report(
    inv_id: str,
    version: int,
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=False)
    report_row = db.query(ReportVersion).filter_by(investigation_id=inv.id, version=version).first()
    if not report_row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Report version {version} not found")
    return build_full_report_payload(db, inv, report_row)


@router.get("/api/v1/investigations/{inv_id}/reports/{version}/export")
def export_report(
    inv_id: str,
    version: int,
    format: Literal["pdf", "docx", "json", "csv"] = "json",
    user: User = Depends(require_permission("reports:export")),
    db: Session = Depends(get_db),
):
    inv = get_accessible_investigation(db, user, inv_id, write=False)
    report_row = db.query(ReportVersion).filter_by(investigation_id=inv.id, version=version).first()
    if not report_row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Report version {version} not found")

    payload = build_full_report_payload(db, inv, report_row)
    record_investigation_audit(db, inv.id, "REPORT_EXPORTED", {"version": version, "format": format}, actor_id=user.id)
    db.commit()

    if format == "json":
        return Response(
            content=json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{inv.id}_report_v{version}.json"'},
        )
    if format == "csv":
        return Response(
            content=export_report_csv(payload),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{inv.id}_report_v{version}.csv"'},
        )
    if format == "docx":
        return Response(
            content=export_report_docx(payload),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{inv.id}_report_v{version}.docx"'},
        )
    return Response(
        content=export_report_pdf(payload),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{inv.id}_report_v{version}.pdf"'},
    )
