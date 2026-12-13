from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.models import Organization, RefreshToken, Team, TeamMember, User
from ..core.security import (
    ROLES,
    get_current_user,
    hash_password,
    log_security_event,
    require_permission,
    require_roles,
    uid,
)
from .auth import _user_summary
from .deps import client_ip

router = APIRouter(prefix="/api/v1", tags=["Users & Teams"])


class AdminUserCreate(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    username: str = Field(min_length=3, max_length=80, pattern=r"^[a-zA-Z0-9._-]+$")
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(default="analyst")
    organization_id: str | None = None


class AdminUserUpdate(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    organization_id: str | None = None


class TeamCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=1000)
    organization_id: str | None = None


class TeamMemberAdd(BaseModel):
    user_id: str
    role_in_team: str = Field(default="member", pattern=r"^(lead|member|observer)$")


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9-]+$")


@router.get("/users")
def list_users(user: User = Depends(require_permission("users:manage")), db: Session = Depends(get_db)):
    q = db.query(User)
    if user.role != "platform_admin" and user.organization_id:
        q = q.filter(User.organization_id == user.organization_id)
    return [_user_summary(u) for u in q.order_by(User.created_at).all()]


@router.get("/users/directory")
def user_directory(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Lightweight active-user directory for assigning investigators and team members."""
    q = db.query(User).filter(User.is_active == True)  # noqa: E712
    if user.role != "platform_admin" and user.organization_id:
        q = q.filter(User.organization_id == user.organization_id)
    return [
        {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "email": u.email}
        for u in q.order_by(User.full_name).all()
    ]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    body: AdminUserCreate,
    request: Request,
    actor: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
):
    if body.role not in ROLES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid role. Allowed: {', '.join(ROLES)}")
    if body.role == "platform_admin" and actor.role != "platform_admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a platform_admin can create another platform_admin.")
    email = body.email.strip().lower()
    username = body.username.strip().lower()
    if db.query(User).filter((User.email == email) | (User.username == username)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email or username already exists.")
    org_id = body.organization_id or actor.organization_id
    new_user = User(
        id=uid("usr"),
        email=email,
        username=username,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role=body.role,
        organization_id=org_id,
        is_active=True,
        email_verified=True,
    )
    db.add(new_user)
    log_security_event(db, "USER_CREATED_BY_ADMIN", actor_user_id=actor.id, resource_type="user", resource_id=new_user.id, ip_address=client_ip(request), details={"role": body.role})
    db.commit()
    db.refresh(new_user)
    return _user_summary(new_user)


@router.patch("/users/{user_id}")
def update_user(
    user_id: str,
    body: AdminUserUpdate,
    request: Request,
    actor: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if actor.role != "platform_admin" and target.organization_id != actor.organization_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cannot manage users outside your organization.")
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid role")
        if body.role == "platform_admin" and actor.role != "platform_admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only platform_admin may assign platform_admin role.")
        target.role = body.role
    if body.is_active is not None:
        if target.id == actor.id and body.is_active is False:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot deactivate your own active admin account.")
        target.is_active = body.is_active
        if not body.is_active:
            db.query(RefreshToken).filter(RefreshToken.user_id == target.id).update({"revoked": True})
    if body.full_name is not None:
        target.full_name = body.full_name.strip()
    if body.organization_id is not None and actor.role == "platform_admin":
        target.organization_id = body.organization_id

    log_security_event(
        db,
        "USER_UPDATED_BY_ADMIN",
        actor_user_id=actor.id,
        resource_type="user",
        resource_id=target.id,
        ip_address=client_ip(request),
        details={"role": target.role, "is_active": target.is_active},
    )
    db.commit()
    db.refresh(target)
    return _user_summary(target)


@router.post("/users/{user_id}/deactivate")
def deactivate_user(
    user_id: str,
    request: Request,
    actor: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
):
    return update_user(user_id, AdminUserUpdate(is_active=False), request, actor, db)


@router.get("/organizations")
def list_organizations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(Organization)
    if user.role != "platform_admin" and user.organization_id:
        q = q.filter(Organization.id == user.organization_id)
    return [{"id": o.id, "name": o.name, "slug": o.slug, "created_at": o.created_at.isoformat()} for o in q.all()]


@router.post("/organizations", status_code=status.HTTP_201_CREATED)
def create_organization(
    body: OrganizationCreate,
    actor: User = Depends(require_roles(["platform_admin"])),
    db: Session = Depends(get_db),
):
    if db.query(Organization).filter(Organization.slug == body.slug).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization slug already exists")
    org = Organization(id=uid("org"), name=body.name.strip(), slug=body.slug.strip())
    db.add(org)
    db.commit()
    return {"id": org.id, "name": org.name, "slug": org.slug}


@router.get("/teams")
def list_teams(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(Team)
    if user.role != "platform_admin" and user.organization_id:
        q = q.filter(Team.organization_id == user.organization_id)
    teams = q.order_by(Team.created_at).all()
    out = []
    for t in teams:
        members = db.query(TeamMember).filter(TeamMember.team_id == t.id).all()
        member_list = []
        for m in members:
            u = db.get(User, m.user_id)
            if u:
                member_list.append(
                    {"user_id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "role_in_team": m.role_in_team}
                )
        out.append(
            {
                "id": t.id,
                "organization_id": t.organization_id,
                "name": t.name,
                "description": t.description,
                "members": member_list,
                "created_at": t.created_at.isoformat(),
            }
        )
    return out


@router.post("/teams", status_code=status.HTTP_201_CREATED)
def create_team(
    body: TeamCreate,
    request: Request,
    actor: User = Depends(require_permission("teams:manage")),
    db: Session = Depends(get_db),
):
    org_id = body.organization_id or actor.organization_id
    if not org_id:
        org = db.query(Organization).first()
        org_id = org.id if org else None
    if not org_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No organization available for team")
    team = Team(id=uid("team"), organization_id=org_id, name=body.name.strip(), description=body.description.strip())
    db.add(team)
    db.flush()
    db.add(TeamMember(id=uid("tm"), team_id=team.id, user_id=actor.id, role_in_team="lead"))
    log_security_event(db, "TEAM_CREATED", actor_user_id=actor.id, resource_type="team", resource_id=team.id, ip_address=client_ip(request))
    db.commit()
    return {"id": team.id, "name": team.name, "description": team.description, "organization_id": team.organization_id}


@router.post("/teams/{team_id}/members")
def add_team_member(
    team_id: str,
    body: TeamMemberAdd,
    request: Request,
    actor: User = Depends(require_permission("teams:manage")),
    db: Session = Depends(get_db),
):
    team = db.get(Team, team_id)
    if not team:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team not found")
    target = db.get(User, body.user_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    existing = db.query(TeamMember).filter_by(team_id=team_id, user_id=body.user_id).first()
    if existing:
        existing.role_in_team = body.role_in_team
    else:
        db.add(TeamMember(id=uid("tm"), team_id=team_id, user_id=body.user_id, role_in_team=body.role_in_team))
    log_security_event(db, "TEAM_MEMBER_UPDATED", actor_user_id=actor.id, resource_type="team", resource_id=team_id, ip_address=client_ip(request), details={"user_id": body.user_id})
    db.commit()
    return {"status": "updated", "team_id": team_id, "user_id": body.user_id, "role_in_team": body.role_in_team}


@router.delete("/teams/{team_id}/members/{user_id}")
def remove_team_member(
    team_id: str,
    user_id: str,
    request: Request,
    actor: User = Depends(require_permission("teams:manage")),
    db: Session = Depends(get_db),
):
    deleted = db.query(TeamMember).filter_by(team_id=team_id, user_id=user_id).delete()
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team membership not found")
    log_security_event(db, "TEAM_MEMBER_REMOVED", actor_user_id=actor.id, resource_type="team", resource_id=team_id, ip_address=client_ip(request), details={"user_id": user_id})
    db.commit()
    return {"status": "removed", "team_id": team_id, "user_id": user_id}
