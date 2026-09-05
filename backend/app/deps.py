"""Shared FastAPI dependencies: current user, RBAC guards, audit helper."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import AuditLog, Citizen, Doctor, Hospital, Organization, User
from .security import decode_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login", auto_error=False)


class CurrentUser:
    def __init__(self, user: User, role: str):
        self.user = user
        self.role = role
        self.id = user.id


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = db.get(User, payload["sub"])
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    if user.status == "suspended":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended")
    return CurrentUser(user, payload.get("role", user.user_type))


def require_roles(*roles: str):
    def guard(current: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current.role not in roles:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Role '{current.role}' not permitted for this action",
            )
        return current

    return guard


# --- convenience resolvers ------------------------------------------------- #
def get_current_citizen(
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Citizen:
    if current.role != "citizen":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Citizen account required")
    citizen = db.query(Citizen).filter(Citizen.user_id == current.id).first()
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Citizen profile not found")
    return citizen


def get_current_hospital(
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Hospital:
    if current.role not in ("hospital_admin", "doctor", "nurse"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Hospital staff account required")
    hospital = db.query(Hospital).filter(Hospital.admin_user_id == current.id).first()
    if not hospital and current.role in ("doctor", "nurse"):
        doc = db.query(Doctor).filter(Doctor.user_id == current.id).first()
        if doc and doc.hospital_id:
            hospital = db.get(Hospital, doc.hospital_id)
    if not hospital:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hospital not found for this user")
    return hospital


def get_current_organization(
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Organization:
    if current.role != "verifier":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Verifier account required")
    org = db.query(Organization).filter(Organization.admin_user_id == current.id).first()
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return org


def write_audit(
    db: Session,
    *,
    user_id: str | None,
    role: str | None,
    action: str,
    request: Request | None = None,
    target_citizen_id: str | None = None,
) -> None:
    log = AuditLog(
        user_id=user_id,
        actor_role=role,
        action=action,
        target_citizen_id=target_citizen_id,
        ip_address=(request.client.host if request and request.client else None),
        device_info=(request.headers.get("user-agent") if request else None),
    )
    db.add(log)
    db.commit()
