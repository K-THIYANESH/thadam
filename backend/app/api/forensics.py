import json
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..agents.audio_intelligence import analyze_audio_media
from ..agents.claim_verification import verify_claim_text
from ..agents.media_provenance import analyze_media_provenance
from ..agents.social_propagation import analyze_propagation_network
from ..agents.visual_forensics import analyze_visual_media
from ..core.database import get_db
from ..core.models import Account, Evidence, MediaAsset, PropagationDataset, SocialPost, User
from ..core.security import require_permission, uid
from ..services.engine import _resolve_media_path

router = APIRouter(tags=["Forensic Engines & Propagation"])


class StandaloneClaimRequest(BaseModel):
    claim_text: str = Field(min_length=5, max_length=5000)
    allow_external: bool = True
    scenario_id: str | None = None


class PropagationPostInput(BaseModel):
    id: str = Field(min_length=1, max_length=120)
    account_id: str = Field(min_length=1, max_length=120)
    parent_post_id: str | None = None
    caption: str = Field(default="", max_length=2000)
    created_at: str | None = None


class PropagationDatasetImport(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=2000)
    source_type: str = Field(default="authorized_export", max_length=40)
    is_synthetic: bool = False
    posts: list[PropagationPostInput] = Field(min_length=1, max_length=2000)


def _load_authorized_asset(db: Session, media_id: str) -> tuple[MediaAsset, str | None, Any]:
    asset = db.get(MediaAsset, media_id)
    if not asset:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Media asset not found")
    path, cleanup = _resolve_media_path(asset)
    return asset, path, cleanup


@router.post("/api/v1/forensics/visual/{media_id}")
def inspect_visual_asset(
    media_id: str,
    user: User = Depends(require_permission("media:read")),
    db: Session = Depends(get_db),
):
    asset, path, cleanup = _load_authorized_asset(db, media_id)
    try:
        return analyze_visual_media(f"standalone_{media_id}", asset.media_kind, path)
    finally:
        if cleanup and cleanup.is_file():
            cleanup.unlink(missing_ok=True)


@router.post("/api/v1/forensics/audio/{media_id}")
def inspect_audio_asset(
    media_id: str,
    user: User = Depends(require_permission("media:read")),
    db: Session = Depends(get_db),
):
    asset, path, cleanup = _load_authorized_asset(db, media_id)
    try:
        return analyze_audio_media(f"standalone_{media_id}", asset.media_kind, path)
    finally:
        if cleanup and cleanup.is_file():
            cleanup.unlink(missing_ok=True)


@router.post("/api/v1/provenance/inspect/{media_id}")
def inspect_media_provenance(
    media_id: str,
    user: User = Depends(require_permission("media:read")),
    db: Session = Depends(get_db),
):
    asset, path, cleanup = _load_authorized_asset(db, media_id)
    try:
        res = analyze_media_provenance(f"standalone_{media_id}", media_id, path)
        duplicates = db.query(MediaAsset).filter(MediaAsset.sha256 == asset.sha256, MediaAsset.id != asset.id).count()
        res["findings"]["duplicate_match"] = duplicates > 0
        res["findings"]["duplicate_count"] = duplicates
        return res
    finally:
        if cleanup and cleanup.is_file():
            cleanup.unlink(missing_ok=True)


@router.post("/api/v1/claims/verify")
def verify_claim_standalone(
    body: StandaloneClaimRequest,
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    q = db.query(Evidence)
    if body.scenario_id:
        q = q.filter(Evidence.source_id.startswith(body.scenario_id + ":"))
    else:
        q = q.filter(Evidence.investigation_id != "")
    evidence_rows = q.limit(300).all()
    return verify_claim_text("standalone_claim", body.claim_text, evidence_rows, allow_external=body.allow_external)


@router.get("/api/v1/graph")
@router.get("/api/graph")
def graph(
    scenario_id: str = "scenario_09",
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    posts = db.query(SocialPost).filter_by(scenario_id=scenario_id).all()
    nodes = []
    edges = []
    seen = set()
    for p in posts:
        if p.account_id not in seen:
            acct = db.get(Account, p.account_id)
            nodes.append({"id": p.account_id, "label": acct.handle if acct else p.account_id, "kind": "account"})
            seen.add(p.account_id)
        nodes.append({"id": p.id, "label": p.id, "kind": "post"})
        edges.append({"source": p.account_id, "target": p.id, "kind": "published"})
        if p.parent_post_id:
            edges.append({"source": p.parent_post_id, "target": p.id, "kind": "repost"})

    analysis = analyze_propagation_network("graph_preview", posts[0], posts) if posts else {"findings": {}}
    return {
        "scenario_id": scenario_id,
        "is_synthetic": True,
        "nodes": nodes,
        "edges": edges,
        "metrics": {
            "posts": len(posts),
            "accounts": len(seen),
            "repost_edges": sum(1 for e in edges if e["kind"] == "repost"),
            **analysis.get("findings", {}),
        },
    }


@router.get("/api/v1/propagation/datasets")
def list_propagation_datasets(
    user: User = Depends(require_permission("investigations:read")),
    db: Session = Depends(get_db),
):
    rows = db.query(PropagationDataset).order_by(PropagationDataset.created_at.desc()).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "description": r.description,
            "source_type": r.source_type,
            "is_synthetic": r.is_synthetic,
            "metrics": json.loads(r.metrics_json or "{}"),
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/api/v1/propagation/analyze", status_code=status.HTTP_201_CREATED)
def analyze_custom_propagation(
    body: PropagationDatasetImport,
    user: User = Depends(require_permission("investigations:create")),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    sim_posts = []
    nodes = []
    edges = []
    seen_acct = set()
    for idx, p in enumerate(body.posts):
        try:
            dt = datetime.fromisoformat(p.created_at) if p.created_at else now
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            dt = now
        sim_posts.append(
            SimpleNamespace(
                id=p.id,
                account_id=p.account_id,
                parent_post_id=p.parent_post_id,
                scenario_id=None,
                caption=p.caption,
                created_at=dt,
            )
        )
        if p.account_id not in seen_acct:
            nodes.append({"id": p.account_id, "label": p.account_id, "kind": "account"})
            seen_acct.add(p.account_id)
        nodes.append({"id": p.id, "label": p.id, "kind": "post"})
        edges.append({"source": p.account_id, "target": p.id, "kind": "published"})
        if p.parent_post_id:
            edges.append({"source": p.parent_post_id, "target": p.id, "kind": "repost"})

    analysis = analyze_propagation_network("custom_dataset", sim_posts[0], sim_posts)
    ds_id = uid("propds")
    ds = PropagationDataset(
        id=ds_id,
        name=body.name.strip(),
        description=body.description.strip(),
        source_type=body.source_type,
        is_synthetic=body.is_synthetic,
        posts_json=json.dumps([p.model_dump() for p in body.posts]),
        metrics_json=json.dumps(analysis["findings"]),
        created_by=user.id,
    )
    db.add(ds)
    db.commit()
    return {
        "dataset_id": ds_id,
        "name": ds.name,
        "is_synthetic": ds.is_synthetic,
        "nodes": nodes,
        "edges": edges,
        "analysis": analysis,
    }
