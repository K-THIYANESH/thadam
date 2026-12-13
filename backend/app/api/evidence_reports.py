import hashlib
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import desc, text
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.models import Evidence, Investigation, ReportVersion, User
from ..core.security import can_access_investigation, require_permission, verify_report_hmac

router = APIRouter(tags=["Evidence Vault & Reports"])


def _can_see_evidence(ev: Evidence, user: User, db: Session) -> bool:
    if ev.investigation_id == "seed_reference":
        return True
    inv = db.get(Investigation, ev.investigation_id)
    if not inv:
        return False
    return can_access_investigation(user, inv, db, write=False)


def _serialize_evidence(e: Evidence) -> dict:
    return {
        "id": e.id,
        "investigation_id": e.investigation_id,
        "source_id": e.source_id,
        "source_url": e.source_url,
        "parent_evidence_id": e.parent_evidence_id,
        "agent_name": e.agent_name,
        "analyst_id": e.analyst_id,
        "evidence_type": e.evidence_type,
        "observation": e.observation,
        "reliability_information": e.reliability_information,
        "evidence_hash": e.evidence_hash,
        "prev_hash": e.prev_hash,
        "chain_hash": e.chain_hash,
        "model_version": e.model_version,
        "supports_claim": e.supports_claim,
        "contradicts_claim": e.contradicts_claim,
        "collection_timestamp": e.collection_timestamp.isoformat() if e.collection_timestamp else e.created_at.isoformat(),
        "created_at": e.created_at.isoformat(),
    }


@router.get("/api/v1/evidence")
@router.get("/api/evidence")
def list_evidence(
    q: str | None = None,
    investigation_id: str | None = None,
    agent_name: str | None = None,
    evidence_type: str | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    rows: list[Evidence] = []
    if q and q.strip():
        tokens = re.findall(r"[a-zA-Z0-9_:-]{2,}", q.strip())
        if tokens:
            try:
                match = " AND ".join('"' + t.replace('"', "") + '"*' for t in tokens[:8])
                hit_ids = [
                    r[0]
                    for r in db.execute(
                        text("SELECT evidence_id FROM evidence_fts WHERE evidence_fts MATCH :q ORDER BY bm25(evidence_fts) LIMIT :lim"),
                        {"q": match, "lim": limit},
                    ).fetchall()
                ]
                if hit_ids:
                    by_id = {e.id: e for e in db.query(Evidence).filter(Evidence.id.in_(hit_ids)).all()}
                    rows = [by_id[eid] for eid in hit_ids if eid in by_id]
            except Exception:
                rows = []
        if not rows:
            ql = q.strip().lower()
            all_rows = db.query(Evidence).order_by(desc(Evidence.created_at)).limit(800).all()
            rows = [e for e in all_rows if ql in (e.observation + e.source_id + e.agent_name + e.evidence_type).lower()]
    else:
        query = db.query(Evidence)
        if investigation_id:
            query = query.filter(Evidence.investigation_id == investigation_id)
        if agent_name:
            query = query.filter(Evidence.agent_name == agent_name)
        if evidence_type:
            query = query.filter(Evidence.evidence_type == evidence_type)
        rows = query.order_by(desc(Evidence.created_at)).limit(limit).all()

    filtered = []
    for e in rows:
        if investigation_id and e.investigation_id != investigation_id:
            continue
        if agent_name and e.agent_name != agent_name:
            continue
        if evidence_type and e.evidence_type != evidence_type:
            continue
        if _can_see_evidence(e, user, db):
            filtered.append(_serialize_evidence(e))
    return filtered[:limit]


@router.get("/api/v1/evidence/{ev_id}/export")
def export_evidence_record(
    ev_id: str,
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    ev = db.get(Evidence, ev_id)
    if not ev:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evidence record not found")
    if not _can_see_evidence(ev, user, db):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not authorized to access this evidence record")

    derived = db.query(Evidence).filter(Evidence.parent_evidence_id == ev.id).all()
    parent = db.get(Evidence, ev.parent_evidence_id) if ev.parent_evidence_id else None
    computed_hash = hashlib.sha256(ev.observation.encode("utf-8")).hexdigest()
    payload = {
        "evidence": _serialize_evidence(ev),
        "integrity_check": {
            "stored_sha256": ev.evidence_hash,
            "recomputed_sha256": computed_hash,
            "hash_matches": computed_hash == ev.evidence_hash,
            "chain_hash": ev.chain_hash,
            "prev_hash": ev.prev_hash,
            "note": "Tamper-evident application hash chain; legal admissibility requires organizational chain-of-custody procedures.",
        },
        "parent_evidence": _serialize_evidence(parent) if parent else None,
        "derived_evidence": [_serialize_evidence(d) for d in derived],
    }
    return Response(
        content=json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{ev.id}_custody.json"'},
    )


@router.get("/api/v1/reports")
def list_reports(
    limit: int = Query(default=100, ge=1, le=300),
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    rows = db.query(ReportVersion).order_by(desc(ReportVersion.created_at)).limit(limit).all()
    out = []
    for r in rows:
        inv = db.get(Investigation, r.investigation_id)
        if not inv or not can_access_investigation(user, inv, db, write=False):
            continue
        hmac_ok = bool(r.signature_hmac and verify_report_hmac(r.report_json.encode("utf-8"), r.signature_hmac))
        out.append(
            {
                "id": r.id,
                "investigation_id": inv.id,
                "investigation_title": inv.title,
                "version": r.version,
                "change_reason": r.change_reason,
                "report_hash": r.report_hash,
                "signature_verified": hmac_ok,
                "claim_verdict": inv.claim_verdict,
                "media_assessment": inv.media_assessment,
                "recommendation": inv.recommendation,
                "created_at": r.created_at.isoformat(),
            }
        )
    return out
