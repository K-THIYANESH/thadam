from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.database import get_db
from ..core.models import Organization, RefreshToken, Team, TeamMember, User, VerificationToken
from ..core.security import (
    ROLE_PERMISSIONS,
    create_access_token,
    generate_opaque_token,
    get_current_user,
    hash_password,
    hash_token,
    log_security_event,
    uid,
    verify_password,
)
from .deps import client_ip

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
settings = get_settings()


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    username: str = Field(min_length=3, max_length=80, pattern=r"^[a-zA-Z0-9._-]+$")
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=2, max_length=255)  # username or email
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=8, max_length=256)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=8, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    current_password: str | None = None
    new_password: str | None = Field(default=None, min_length=8, max_length=128)


def _user_summary(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "organization_id": user.organization_id,
        "is_active": user.is_active,
        "email_verified": user.email_verified,
        "permissions": sorted(ROLE_PERMISSIONS.get(user.role, set())),
        "created_at": user.created_at.isoformat(),
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(
        key="thadam_access_token",
        value=access_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key="thadam_refresh_token",
        value=refresh_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie("thadam_access_token", path="/")
    response.delete_cookie("thadam_refresh_token", path="/")


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    if not settings.allow_public_registration:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Public registration is disabled by administrator policy.")
    email = body.email.strip().lower()
    username = body.username.strip().lower()
    if db.query(User).filter(or_(User.email == email, User.username == username)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email or username is already registered.")

    org = db.query(Organization).first()
    user = User(
        id=uid("usr"),
        email=email,
        username=username,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role="analyst",
        organization_id=org.id if org else None,
        is_active=True,
        email_verified=False,
    )
    db.add(user)
    db.flush()

    default_team = db.get(Team, "team_core_forensics")
    if default_team:
        db.add(TeamMember(id=uid("tm"), team_id=default_team.id, user_id=user.id, role_in_team="member"))

    raw_verify = generate_opaque_token()
    db.add(
        VerificationToken(
            id=uid("vtok"),
            user_id=user.id,
            purpose="email_verify",
            token_hash=hash_token(raw_verify),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
    )
    log_security_event(db, "AUTH_REGISTER", actor_user_id=user.id, resource_type="user", resource_id=user.id, ip_address=client_ip(request))
    db.commit()

    payload = {
        "user": _user_summary(user),
        "message": "Account created. Verify your email address before sensitive operations.",
    }
    if settings.env != "production":
        payload["dev_verification_token"] = raw_verify
    return payload


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    ident = body.identifier.strip().lower()
    user = db.query(User).filter(or_(User.email == ident, User.username == ident)).first()
    if not user or not verify_password(body.password, user.password_hash):
        log_security_event(
            db,
            "AUTH_LOGIN_FAILED",
            actor_user_id=user.id if user else None,
            ip_address=client_ip(request),
            status_label="FAILURE",
            details={"identifier": ident},
        )
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username/email or password.")
    if not user.is_active:
        log_security_event(
            db,
            "AUTH_LOGIN_INACTIVE",
            actor_user_id=user.id,
            ip_address=client_ip(request),
            status_label="FAILURE",
        )
        db.commit()
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account has been deactivated.")

    user.last_login_at = datetime.now(timezone.utc)
    access_tok = create_access_token(user)
    raw_refresh = generate_opaque_token()
    db.add(
        RefreshToken(
            id=uid("rtok"),
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    log_security_event(db, "AUTH_LOGIN", actor_user_id=user.id, resource_type="session", resource_id=user.id, ip_address=client_ip(request))
    db.commit()
    _set_auth_cookies(response, access_tok, raw_refresh)
    return {
        "access_token": access_tok,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_expire_minutes * 60,
        "user": _user_summary(user),
    }


@router.post("/refresh")
def refresh_session(request: Request, response: Response, body: RefreshRequest | None = None, db: Session = Depends(get_db)):
    raw_tok = (body.refresh_token if body else None) or request.cookies.get("thadam_refresh_token")
    if not raw_tok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token required.")
    tok_row = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(raw_tok)).first()
    if not tok_row or tok_row.revoked or _as_utc(tok_row.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token is invalid, expired, or revoked.")

    user = db.get(User, tok_row.user_id)
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User account is inactive.")

    tok_row.revoked = True
    new_refresh = generate_opaque_token()
    db.add(
        RefreshToken(
            id=uid("rtok"),
            user_id=user.id,
            token_hash=hash_token(new_refresh),
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    access_tok = create_access_token(user)
    log_security_event(db, "AUTH_REFRESH", actor_user_id=user.id, ip_address=client_ip(request))
    db.commit()
    _set_auth_cookies(response, access_tok, new_refresh)
    return {
        "access_token": access_tok,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_expire_minutes * 60,
        "user": _user_summary(user),
    }


@router.post("/logout")
def logout(request: Request, response: Response, body: RefreshRequest | None = None, db: Session = Depends(get_db)):
    raw_tok = (body.refresh_token if body else None) or request.cookies.get("thadam_refresh_token")
    actor = None
    if raw_tok:
        tok_row = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(raw_tok)).first()
        if tok_row:
            tok_row.revoked = True
            actor = tok_row.user_id
    log_security_event(db, "AUTH_LOGOUT", actor_user_id=actor, ip_address=client_ip(request))
    db.commit()
    _clear_auth_cookies(response)
    return {"status": "logged_out"}


@router.post("/verify-email")
def verify_email(body: VerifyEmailRequest, request: Request, db: Session = Depends(get_db)):
    row = (
        db.query(VerificationToken)
        .filter(
            VerificationToken.token_hash == hash_token(body.token),
            VerificationToken.purpose == "email_verify",
        )
        .first()
    )
    if not row or row.used or _as_utc(row.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Verification token is invalid or expired.")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    row.used = True
    user.email_verified = True
    log_security_event(db, "AUTH_EMAIL_VERIFIED", actor_user_id=user.id, resource_type="user", resource_id=user.id, ip_address=client_ip(request))
    db.commit()
    return {"status": "verified", "user": _user_summary(user)}


@router.post("/forgot-password")
def forgot_password(body: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    raw_reset = None
    if user and user.is_active:
        raw_reset = generate_opaque_token()
        db.add(
            VerificationToken(
                id=uid("vtok"),
                user_id=user.id,
                purpose="password_reset",
                token_hash=hash_token(raw_reset),
                expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
            )
        )
        log_security_event(db, "AUTH_PASSWORD_RESET_REQUESTED", actor_user_id=user.id, ip_address=client_ip(request))
        db.commit()

    resp = {"status": "accepted", "message": "If an active account matches that email, a password reset token has been issued."}
    if settings.env != "production" and raw_reset:
        resp["dev_reset_token"] = raw_reset
    return resp


@router.post("/reset-password")
def reset_password(body: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    row = (
        db.query(VerificationToken)
        .filter(
            VerificationToken.token_hash == hash_token(body.token),
            VerificationToken.purpose == "password_reset",
        )
        .first()
    )
    if not row or row.used or _as_utc(row.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password reset token is invalid or expired.")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    row.used = True
    user.password_hash = hash_password(body.new_password)
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id).update({"revoked": True})
    log_security_event(db, "AUTH_PASSWORD_RESET", actor_user_id=user.id, resource_type="user", resource_id=user.id, ip_address=client_ip(request))
    db.commit()
    return {"status": "password_reset"}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return _user_summary(user)


@router.patch("/me")
def update_profile(body: ProfileUpdateRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.full_name:
        user.full_name = body.full_name.strip()
    if body.new_password:
        if not body.current_password or not verify_password(body.current_password, user.password_hash):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is required and must match.")
        user.password_hash = hash_password(body.new_password)
        db.query(RefreshToken).filter(RefreshToken.user_id == user.id).update({"revoked": True})
    log_security_event(db, "PROFILE_UPDATED", actor_user_id=user.id, resource_type="user", resource_id=user.id, ip_address=client_ip(request))
    db.commit()
    db.refresh(user)
    return _user_summary(user)
