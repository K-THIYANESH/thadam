import hashlib
import hmac
import json
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import (
    Investigation,
    InvestigationTeamShare,
    SecurityAuditLog,
    TeamMember,
    User,
)

settings = get_settings()
_ph = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)
_AUDIT_LOCK = threading.Lock()

ROLES = (
    "platform_admin",
    "org_admin",
    "investigator",
    "analyst",
    "researcher",
    "viewer",
)

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "platform_admin": {
        "system:admin",
        "users:manage",
        "teams:manage",
        "audit:read",
        "investigations:create",
        "investigations:read",
        "investigations:write",
        "investigations:review",
        "investigations:archive",
        "media:upload",
        "media:read",
        "evidence:write",
        "reports:export",
        "simulation:manage",
        "evaluation:run",
    },
    "org_admin": {
        "users:manage",
        "teams:manage",
        "audit:read",
        "investigations:create",
        "investigations:read",
        "investigations:write",
        "investigations:review",
        "investigations:archive",
        "media:upload",
        "media:read",
        "evidence:write",
        "reports:export",
        "simulation:manage",
        "evaluation:run",
    },
    "investigator": {
        "investigations:create",
        "investigations:read",
        "investigations:write",
        "investigations:review",
        "investigations:archive",
        "media:upload",
        "media:read",
        "evidence:write",
        "reports:export",
        "simulation:manage",
    },
    "analyst": {
        "investigations:create",
        "investigations:read",
        "investigations:write",
        "investigations:review",
        "media:upload",
        "media:read",
        "evidence:write",
        "reports:export",
    },
    "researcher": {
        "investigations:create",
        "investigations:read",
        "investigations:write",
        "media:upload",
        "media:read",
        "evidence:write",
        "reports:export",
        "simulation:manage",
        "evaluation:run",
    },
    "viewer": {
        "investigations:read",
        "media:read",
        "reports:export",
    },
}


def uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def sign_report_hmac(payload_bytes: bytes) -> str:
    return hmac.new(
        settings.report_signing_key.encode("utf-8"),
        payload_bytes,
        hashlib.sha256,
    ).hexdigest()


def verify_report_hmac(payload_bytes: bytes, signature_hex: str) -> bool:
    expected = sign_report_hmac(payload_bytes)
    return hmac.compare_digest(expected, signature_hex)


def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.id,
        "username": user.username,
        "role": user.role,
        "org_id": user.organization_id,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        if payload.get("type") != "access":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Access token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token")


def log_security_event(
    db: Session,
    action: str,
    actor_user_id: str | None = None,
    resource_type: str = "auth",
    resource_id: str = "",
    ip_address: str = "",
    status_label: str = "SUCCESS",
    details: dict | None = None,
) -> SecurityAuditLog:
    with _AUDIT_LOCK:
        last = db.query(SecurityAuditLog).order_by(SecurityAuditLog.created_at.desc(), SecurityAuditLog.id.desc()).first()
        prev_hash = last.record_hash if last else "GENESIS"
        details_str = json.dumps(details or {}, ensure_ascii=False, sort_keys=True)
        raw = f"{prev_hash}|{actor_user_id or ''}|{action}|{resource_type}|{resource_id}|{status_label}|{details_str}"
        record_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        entry = SecurityAuditLog(
            id=uid("secaudit"),
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            status=status_label,
            details_json=details_str,
            prev_hash=prev_hash,
            record_hash=record_hash,
        )
        db.add(entry)
        return entry


_QUERY_TOKEN_PREFIXES = ("/api/media/", "/api/v1/media/", "/api/v1/investigations/")


def _extract_token(request: Request, creds: HTTPAuthorizationCredentials | None) -> str | None:
    if creds and creds.credentials:
        return creds.credentials
    cookie_tok = request.cookies.get("thadam_access_token")
    if cookie_tok:
        return cookie_tok
    if request.method == "GET":
        path = request.url.path
        if path.startswith("/api/media/") or path.startswith("/api/v1/media/") or path.endswith("/stream"):
            query_tok = request.query_params.get("access_token")
            if query_tok:
                return query_tok
    return None


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    token = _extract_token(request, creds)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    payload = decode_access_token(token)
    user = db.get(User, payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive or not found")
    return user


def get_optional_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User | None:
    token = _extract_token(request, creds)
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        user = db.get(User, payload["sub"])
        if user and user.is_active:
            return user
    except HTTPException:
        return None
    return None


def has_permission(user: User, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(user.role, set())


def require_permission(permission: str):
    def _dep(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' lacks required permission '{permission}'",
            )
        return user

    return _dep


def require_roles(roles: Iterable[str]):
    allowed = set(roles)

    def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not authorized for this action",
            )
        return user

    return _dep


def user_team_ids(db: Session, user_id: str) -> set[str]:
    rows = db.query(TeamMember.team_id).filter(TeamMember.user_id == user_id).all()
    return {r[0] for r in rows}


def can_access_investigation(
    user: User,
    inv: Investigation,
    db: Session,
    write: bool = False,
) -> bool:
    if write and not has_permission(user, "investigations:write"):
        return False
    if not write and not has_permission(user, "investigations:read"):
        return False
    if user.role == "platform_admin":
        return True
    if user.role == "org_admin" and (not inv.organization_id or inv.organization_id == user.organization_id):
        return True
    if inv.owner_id in (None, user.id) or inv.assignee_id == user.id:
        return True
    teams = user_team_ids(db, user.id)
    if inv.team_id and inv.team_id in teams:
        return True
    shares = (
        db.query(InvestigationTeamShare)
        .filter(InvestigationTeamShare.investigation_id == inv.id)
        .all()
    )
    for share in shares:
        if share.team_id in teams:
            if not write or share.permission == "edit":
                return True
    if not write and inv.organization_id and inv.organization_id == user.organization_id:
        return True
    return False
