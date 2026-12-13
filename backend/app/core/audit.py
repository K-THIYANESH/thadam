import hashlib
import json
import threading
from sqlalchemy.orm import Session
from .models import AuditEvent
from .security import uid

_INV_AUDIT_LOCK = threading.Lock()


def record_investigation_audit(
    db: Session,
    investigation_id: str,
    event_type: str,
    detail: dict | str,
    actor_id: str | None = None,
    from_state: str | None = None,
    to_state: str | None = None,
) -> AuditEvent:
    with _INV_AUDIT_LOCK:
        last = (
            db.query(AuditEvent)
            .filter(AuditEvent.investigation_id == investigation_id)
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .first()
        )
        prev_hash = last.event_hash if last and last.event_hash else "GENESIS"
        detail_str = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False, sort_keys=True)
        raw = f"{prev_hash}|{investigation_id}|{actor_id or ''}|{event_type}|{from_state or ''}|{to_state or ''}|{detail_str}"
        event_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        ev = AuditEvent(
            id=uid("audit"),
            investigation_id=investigation_id,
            actor_id=actor_id,
            event_type=event_type,
            from_state=from_state,
            to_state=to_state,
            detail=detail_str,
            prev_hash=prev_hash,
            event_hash=event_hash,
        )
        db.add(ev)
        return ev
