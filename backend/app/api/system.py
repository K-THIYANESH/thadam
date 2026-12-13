import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import desc, text
from sqlalchemy.orm import Session

from ..agents.model_registry import get_model_catalog_status, get_runtime_dependencies
from ..core.config import get_settings
from ..core.database import get_db
from ..core.models import (
    Account,
    AgentExecution,
    Evidence,
    Investigation,
    MediaAsset,
    Notification,
    RefreshToken,
    SecurityAuditLog,
    SocialPost,
    User,
    VerificationToken,
)
from ..core.security import can_access_investigation, get_current_user, log_security_event, require_permission
from ..services.storage import get_storage
from .deps import client_ip

router = APIRouter(tags=["System, Health & Notifications"])
settings = get_settings()


@router.get("/api/v1/health")
@router.get("/api/health")
def health(db: Session = Depends(get_db)):
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    deps = get_runtime_dependencies()
    return {
        "status": "ok" if db_ok else "degraded",
        "product": "THADAM",
        "version": settings.api_version,
        "env": settings.env,
        "database": "connected" if db_ok else "error",
        "storage_backend": settings.storage_backend,
        "worker_mode": settings.worker_mode,
        "posts": db.query(SocialPost).count() if db_ok else 0,
        "accounts": db.query(Account).count() if db_ok else 0,
        "dependencies": deps,
        "models": {
            "visual_manipulation": "AVAILABLE" if (settings.visual_model_path or settings.visual_hf_model) else "MODEL_UNAVAILABLE unless externally configured",
            "synthetic_audio": "AVAILABLE" if settings.audio_model_path else "MODEL_UNAVAILABLE unless externally configured",
            "whisper": "AVAILABLE" if (settings.whisper_model and deps["whisper"]) else "MODEL_UNAVAILABLE unless externally configured",
            "c2pa": "AVAILABLE" if deps["c2pa_python"] else "OPTIONAL_NOT_INSTALLED",
        },
    }


@router.get("/api/v1/dashboard")
@router.get("/api/dashboard")
def dashboard(
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    all_invs = db.query(Investigation).filter(Investigation.id != "seed_reference").order_by(desc(Investigation.created_at)).all()
    visible = [i for i in all_invs if can_access_investigation(user, i, db, write=False)]
    visible_ids = {i.id for i in visible}
    active_states = {"DRAFT", "SUBMITTED", "QUEUED", "PROCESSING", "UNDER_REVIEW", "NEEDS_MORE_EVIDENCE", "ANALYZING", "REVIEW_REQUIRED"}

    priority_dist = {p: 0 for p in ("LOW", "MEDIUM", "HIGH", "CRITICAL")}
    status_dist: dict[str, int] = {}
    for inv in visible:
        priority_dist[inv.priority] = priority_dist.get(inv.priority, 0) + 1
        status_dist[inv.status] = status_dist.get(inv.status, 0) + 1

    exec_rows = (
        db.query(AgentExecution)
        .filter(AgentExecution.investigation_id.in_(visible_ids) if visible_ids else False)
        .order_by(desc(AgentExecution.created_at))
        .limit(200)
        .all()
        if visible_ids
        else []
    )
    agent_status_counts = {s: 0 for s in ("PENDING", "RUNNING", "COMPLETED", "PARTIAL", "FAILED", "CANCELLED", "SKIPPED")}
    for ex in exec_rows:
        agent_status_counts[ex.status] = agent_status_counts.get(ex.status, 0) + 1

    recent_ev_rows = (
        db.query(Evidence)
        .filter(Evidence.investigation_id.in_(visible_ids | {"seed_reference"}))
        .order_by(desc(Evidence.created_at))
        .limit(8)
        .all()
    )

    deps = get_runtime_dependencies()
    return {
        "posts_monitored": db.query(SocialPost).count(),
        "accounts": db.query(Account).count(),
        "total_investigations": len(visible),
        "active_investigations": sum(1 for i in visible if i.status in active_states),
        "completed_investigations": sum(1 for i in visible if i.status == "COMPLETED"),
        "failed_investigations": sum(1 for i in visible if i.status == "FAILED"),
        "evidence_records": db.query(Evidence).count(),
        "unread_notifications": db.query(Notification).filter_by(user_id=user.id, is_read=False).count(),
        "priority_distribution": priority_dist,
        "status_distribution": status_dist,
        "agent_execution_summary": agent_status_counts,
        "processing_activity": [
            {
                "id": ex.id,
                "investigation_id": ex.investigation_id,
                "agent_name": ex.agent_name,
                "status": ex.status,
                "execution_time_ms": ex.execution_time_ms,
                "attempt_count": ex.attempt_count,
                "created_at": ex.created_at.isoformat(),
            }
            for ex in exec_rows[:10]
        ],
        "recent_evidence": [
            {
                "id": e.id,
                "investigation_id": e.investigation_id,
                "agent_name": e.agent_name,
                "evidence_type": e.evidence_type,
                "source_id": e.source_id,
                "evidence_hash": e.evidence_hash,
                "created_at": e.created_at.isoformat(),
            }
            for e in recent_ev_rows
        ],
        "system_health": {
            "database": "connected",
            "storage_backend": settings.storage_backend,
            "worker_mode": settings.worker_mode,
            "ffmpeg": deps["ffmpeg"],
            "ffprobe": deps["ffprobe"],
        },
        "recent_investigations": [
            {
                "id": x.id,
                "title": x.title,
                "post_id": x.post_id,
                "priority": x.priority,
                "status": x.status,
                "claim_verdict": x.claim_verdict,
                "media_assessment": x.media_assessment,
                "recommendation": x.recommendation,
                "summary": x.summary,
                "created_at": x.created_at.isoformat(),
            }
            for x in visible[:8]
        ],
    }


@router.get("/api/v1/system/models")
def system_models(user: User = Depends(get_current_user)):
    return {
        "catalog": get_model_catalog_status(),
        "dependencies": get_runtime_dependencies(),
    }


@router.get("/api/v1/system/config")
def system_config(user: User = Depends(get_current_user)):
    return {
        "env": settings.env,
        "api_version": settings.api_version,
        "database_dialect": "sqlite" if settings.database_url.startswith("sqlite") else "postgresql",
        "storage_backend": settings.storage_backend,
        "worker_mode": settings.worker_mode,
        "max_upload_mb": settings.max_upload_bytes // (1024 * 1024),
        "max_url_fetch_mb": settings.max_url_fetch_bytes // (1024 * 1024),
        "max_image_pixels": settings.max_image_pixels,
        "retention_days": settings.retention_days,
        "rate_limit_per_minute": settings.rate_limit_per_minute,
        "enable_external_search": settings.enable_external_search,
        "allow_public_registration": settings.allow_public_registration,
        "cookie_secure": settings.cookie_secure,
    }


@router.get("/api/v1/system/audit-logs")
def system_audit_logs(
    limit: int = 100,
    user: User = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
):
    rows = db.query(SecurityAuditLog).order_by(SecurityAuditLog.created_at.asc(), SecurityAuditLog.id.asc()).all()
    prev = "GENESIS"
    chain_valid = True
    for r in rows:
        expected_raw = f"{prev}|{r.actor_user_id or ''}|{r.action}|{r.resource_type}|{r.resource_id}|{r.status}|{r.details_json}"
        expected_hash = hashlib.sha256(expected_raw.encode("utf-8")).hexdigest()
        if r.prev_hash != prev or r.record_hash != expected_hash:
            chain_valid = False
        prev = r.record_hash

    recent = list(reversed(rows[-min(limit, 300) :]))
    return {
        "chain_verified": chain_valid,
        "total_records": len(rows),
        "logs": [
            {
                "id": r.id,
                "actor_user_id": r.actor_user_id,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "ip_address": r.ip_address,
                "status": r.status,
                "details": json.loads(r.details_json or "{}"),
                "record_hash": r.record_hash,
                "created_at": r.created_at.isoformat(),
            }
            for r in recent
        ],
    }


@router.get("/api/v1/notifications")
def list_notifications(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Notification)
        .filter_by(user_id=user.id)
        .order_by(desc(Notification.created_at))
        .limit(50)
        .all()
    )
    return [
        {
            "id": n.id,
            "investigation_id": n.investigation_id,
            "title": n.title,
            "message": n.message,
            "level": n.level,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat(),
        }
        for n in rows
    ]


@router.post("/api/v1/notifications/{notif_id}/read")
def mark_notification_read(
    notif_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    n = db.get(Notification, notif_id)
    if not n or n.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    n.is_read = True
    db.commit()
    return {"status": "read", "id": notif_id}


@router.post("/api/v1/notifications/read-all")
def mark_all_notifications_read(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(Notification).filter_by(user_id=user.id, is_read=False).update({"is_read": True})
    db.commit()
    return {"status": "all_read"}


@router.post("/api/v1/system/retention/prune")
def prune_expired_data(
    request: Request,
    user: User = Depends(require_permission("system:admin")),
    db: Session = Depends(get_db),
):
    """Purge expired auth tokens and expired unlinked media assets according to THADAM_RETENTION_DAYS."""
    now = datetime.now(timezone.utc)
    expired_refresh = db.query(RefreshToken).filter(RefreshToken.expires_at < now).delete(synchronize_session=False)
    expired_verify = db.query(VerificationToken).filter(VerificationToken.expires_at < now).delete(synchronize_session=False)

    storage = get_storage()
    expired_media_rows = (
        db.query(MediaAsset)
        .filter(MediaAsset.retention_until.isnot(None), MediaAsset.retention_until < now, MediaAsset.investigation_id.is_(None))
        .all()
    )
    pruned_media = 0
    for asset in expired_media_rows:
        try:
            storage.delete(asset.storage_path)
            if asset.thumbnail_path and asset.thumbnail_path != asset.storage_path:
                storage.delete(asset.thumbnail_path)
        except Exception:
            pass
        db.delete(asset)
        pruned_media += 1

    log_security_event(
        db,
        "RETENTION_PRUNED",
        actor_user_id=user.id,
        resource_type="system",
        resource_id="retention",
        ip_address=client_ip(request),
        details={"refresh_tokens": expired_refresh, "verification_tokens": expired_verify, "media_assets": pruned_media},
    )
    db.commit()
    return {
        "status": "pruned",
        "expired_refresh_tokens": expired_refresh,
        "expired_verification_tokens": expired_verify,
        "expired_media_assets": pruned_media,
    }
