import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.database import get_db
from ..core.models import Investigation, InvestigationMedia, MediaAsset, User
from ..core.security import can_access_investigation, log_security_event, require_permission, uid
from ..services.ssrf import SSRFBlockedError, extract_webpage_metadata, safe_fetch_url
from ..services.storage import (
    generate_thumbnail,
    get_storage,
    read_upload_bounded,
    validate_media_payload,
)
from .deps import client_ip

router = APIRouter(tags=["Media Ingestion & Storage"])
settings = get_settings()


class UrlFetchRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    filename_hint: str | None = Field(default=None, max_length=200)


def _store_media_bytes(
    db: Session,
    user: User,
    data: bytes,
    declared_mime: str,
    filename: str,
    source_url: str | None = None,
    ip: str = "",
) -> dict:
    meta = validate_media_payload(data, declared_mime, filename)
    clean_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename or "upload.bin").name)
    storage = get_storage()
    storage_path = storage.put_bytes(clean_name, data)
    thumb_path = generate_thumbnail(storage_path, meta["media_kind"], meta["detected_mime"], storage)

    duplicate = db.query(MediaAsset).filter(MediaAsset.sha256 == meta["sha256"]).first()
    asset_id = uid("media")
    retention_until = datetime.now(timezone.utc) + timedelta(days=settings.retention_days)
    asset = MediaAsset(
        id=asset_id,
        uploaded_by=user.id,
        filename=clean_name,
        mime_type=meta["detected_mime"],
        detected_mime=meta["detected_mime"],
        media_kind=meta["media_kind"],
        sha256=meta["sha256"],
        size_bytes=meta["size_bytes"],
        storage_backend=settings.storage_backend,
        storage_path=storage_path,
        thumbnail_path=thumb_path,
        source_url=source_url,
        metadata_json=json.dumps({"width": meta["width"], "height": meta["height"], "declared_mime": declared_mime}),
        retention_until=retention_until,
    )
    db.add(asset)
    log_security_event(
        db,
        "MEDIA_UPLOADED" if not source_url else "MEDIA_FETCHED_URL",
        actor_user_id=user.id,
        resource_type="media_asset",
        resource_id=asset_id,
        ip_address=ip,
        details={"sha256": meta["sha256"], "mime": meta["detected_mime"], "size": meta["size_bytes"]},
    )
    db.commit()
    return {
        "media_asset_id": asset_id,
        "filename": clean_name,
        "mime_type": meta["detected_mime"],
        "media_kind": meta["media_kind"],
        "size": meta["size_bytes"],
        "sha256": meta["sha256"],
        "width": meta["width"],
        "height": meta["height"],
        "duplicate_match": duplicate is not None,
        "duplicate_of_media_id": duplicate.id if duplicate else None,
        "has_thumbnail": bool(thumb_path),
        "thumbnail_url": f"/api/v1/media/{asset_id}/thumbnail" if thumb_path else None,
        "url": f"/api/media/{asset_id}",
        "status": "stored",
        "message": "Media validated via binary signature and securely stored. No uploaded file is ever executed.",
    }


@router.post("/api/v1/media/upload")
@router.post("/api/upload")
async def upload_media(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(require_permission("media:upload")),
    db: Session = Depends(get_db),
):
    data = await read_upload_bounded(file)
    return _store_media_bytes(
        db=db,
        user=user,
        data=data,
        declared_mime=file.content_type or "application/octet-stream",
        filename=file.filename or "upload.bin",
        ip=client_ip(request),
    )


@router.post("/api/v1/media/fetch-url")
def fetch_url_media(
    body: UrlFetchRequest,
    request: Request,
    user: User = Depends(require_permission("media:upload")),
    db: Session = Depends(get_db),
):
    try:
        data, content_type, final_url = safe_fetch_url(body.url)
    except SSRFBlockedError as exc:
        log_security_event(
            db,
            "SSRF_BLOCKED",
            actor_user_id=user.id,
            resource_type="url",
            resource_id=body.url[:120],
            ip_address=client_ip(request),
            status_label="BLOCKED",
            details={"reason": str(exc)},
        )
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"URL blocked by SSRF security policy: {exc}")
    except Exception as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Failed to fetch remote media safely: {str(exc)[:200]}")

    inferred_name = body.filename_hint or Path(final_url.split("?")[0]).name or "remote_media.bin"
    stored = _store_media_bytes(
        db=db,
        user=user,
        data=data,
        declared_mime=content_type,
        filename=inferred_name,
        source_url=final_url,
        ip=client_ip(request),
    )
    if content_type == "text/html":
        stored["webpage_metadata"] = extract_webpage_metadata(data, final_url)
    return stored


@router.get("/api/v1/media")
def list_media(
    limit: int = 100,
    user: User = Depends(require_permission("media:read")),
    db: Session = Depends(get_db),
):
    rows = db.query(MediaAsset).order_by(desc(MediaAsset.created_at)).limit(min(limit, 300)).all()
    out = []
    for a in rows:
        if a.investigation_id:
            inv = db.get(Investigation, a.investigation_id)
            if inv and not can_access_investigation(user, inv, db, write=False):
                continue
        out.append(
            {
                "id": a.id,
                "filename": a.filename,
                "mime_type": a.detected_mime or a.mime_type,
                "media_kind": a.media_kind,
                "sha256": a.sha256,
                "size_bytes": a.size_bytes,
                "storage_backend": a.storage_backend,
                "source_url": a.source_url,
                "has_thumbnail": bool(a.thumbnail_path),
                "thumbnail_url": f"/api/v1/media/{a.id}/thumbnail" if a.thumbnail_path else None,
                "url": f"/api/media/{a.id}",
                "metadata": json.loads(a.metadata_json or "{}"),
                "retention_until": a.retention_until.isoformat() if a.retention_until else None,
                "created_at": a.created_at.isoformat(),
            }
        )
    return out


def _authorize_media_access(asset: MediaAsset, user: User, db: Session) -> None:
    if user.role == "platform_admin":
        return
    if asset.investigation_id:
        inv = db.get(Investigation, asset.investigation_id)
        if inv and not can_access_investigation(user, inv, db, write=False):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not authorized to access this media asset")
        return
    links = db.query(InvestigationMedia).filter(InvestigationMedia.media_asset_id == asset.id).all()
    if links:
        for link in links:
            inv = db.get(Investigation, link.investigation_id)
            if inv and can_access_investigation(user, inv, db, write=False):
                return
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not authorized to access this media asset")
    if asset.uploaded_by and asset.uploaded_by != user.id:
        if user.role == "org_admin":
            uploader = db.get(User, asset.uploaded_by)
            if uploader and uploader.organization_id == user.organization_id:
                return
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not authorized to access another user's unattached media asset")


@router.get("/api/v1/media/{media_id}")
@router.get("/api/media/{media_id}")
def get_media(
    media_id: str,
    user: User = Depends(require_permission("media:read")),
    db: Session = Depends(get_db),
):
    asset = db.get(MediaAsset, media_id)
    if not asset:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Media asset not found")
    _authorize_media_access(asset, user, db)
    storage = get_storage()
    data = storage.get_bytes(asset.storage_path)
    return Response(
        content=data,
        media_type=asset.detected_mime or asset.mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{asset.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.get("/api/v1/media/{media_id}/thumbnail")
def get_media_thumbnail(
    media_id: str,
    user: User = Depends(require_permission("media:read")),
    db: Session = Depends(get_db),
):
    asset = db.get(MediaAsset, media_id)
    if not asset or not asset.thumbnail_path:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Thumbnail not available")
    _authorize_media_access(asset, user, db)
    storage = get_storage()
    data = storage.get_bytes(asset.thumbnail_path)
    return Response(content=data, media_type="image/png", headers={"X-Content-Type-Options": "nosniff"})


@router.delete("/api/v1/media/{media_id}")
def delete_media(
    media_id: str,
    request: Request,
    user: User = Depends(require_permission("investigations:archive")),
    db: Session = Depends(get_db),
):
    asset = db.get(MediaAsset, media_id)
    if not asset:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Media asset not found")
    if user.role not in {"platform_admin", "org_admin"} and asset.uploaded_by not in (None, user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the uploader or an administrator can delete media")
    storage = get_storage()
    storage.delete(asset.storage_path)
    if asset.thumbnail_path and asset.thumbnail_path != asset.storage_path:
        try:
            storage.delete(asset.thumbnail_path)
        except Exception:
            pass
    db.delete(asset)
    log_security_event(db, "MEDIA_DELETED", actor_user_id=user.id, resource_type="media_asset", resource_id=media_id, ip_address=client_ip(request))
    db.commit()
    return {"status": "deleted", "media_id": media_id}
