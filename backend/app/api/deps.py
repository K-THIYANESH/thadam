from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session

from ..core.models import Investigation, User
from ..core.security import can_access_investigation


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


def get_accessible_investigation(
    db: Session,
    user: User,
    inv_id: str,
    write: bool = False,
) -> Investigation:
    inv = db.get(Investigation, inv_id)
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investigation not found")
    if not can_access_investigation(user, inv, db, write=write):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access or modify this investigation",
        )
    return inv
