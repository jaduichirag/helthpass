"""Shared FastAPI dependencies: current user, RBAC guards, audit helper."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .database import get_db
from datetime import datetime, timezone

from .models import AuditLog, Citizen, Doctor, Hospital, Organization, RevokedToken, User
from .ratelimit import client_ip
from .security import decode_token

HOSPITAL_ROLES = ("hospital_admin", "doctor", "nurse")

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
    user = session_user(db, payload)
    return CurrentUser(user, payload.get("role", user.user_type))


def session_user(db: Session, payload: dict) -> User:
    """The user a valid token belongs to, unless that session has been ended."""
    user = db.get(User, payload.get("sub"))
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    if user.status == "suspended":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended")
    if int(payload.get("ver") or 0) != int(user.token_version or 0):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ended. Please log in again.")
    jti = payload.get("jti")
    if jti and db.get(RevokedToken, jti):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ended. Please log in again.")
    return user


def revoke_token(db: Session, payload: dict | None) -> None:
    """End one token (logout, refresh rotation). Expired entries are pruned here."""
    if not payload or not payload.get("jti"):
        return
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    db.query(RevokedToken).filter(RevokedToken.expires_at < now).delete(synchronize_session=False)
    if not db.get(RevokedToken, payload["jti"]):
        exp = datetime.fromtimestamp(int(payload.get("exp", 0)), timezone.utc).replace(tzinfo=None)
        db.add(RevokedToken(jti=payload["jti"], expires_at=exp))
    db.commit()


def end_all_sessions(db: Session, user: User) -> None:
    user.token_version = int(user.token_version or 0) + 1
    db.commit()


def staff_hospital(db: Session, user_id: str) -> tuple[Hospital | None, Doctor | None]:
    hospital = db.query(Hospital).filter(Hospital.admin_user_id == user_id).first()
    doctor = db.query(Doctor).filter(Doctor.user_id == user_id).first()
    if doctor and not hospital and doctor.hospital_id:
        hospital = db.get(Hospital, doctor.hospital_id)
    return hospital, doctor


def require_active_staff(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> None:
    """Router guard: hospital staff may touch patient data only once their hospital
    is approved (and, for doctors, once the doctor is verified and active).
    Requests without a staff token pass through to the endpoint's own checks;
    the dashboard stays open so staff can see their status, and a hospital admin
    can set up departments and doctors (no patient data) while under review."""
    path = request.url.path.rstrip("/")
    if path.endswith("/hospitals/dashboard"):
        return
    setup = path.endswith("/hospitals/departments") or path.endswith("/hospitals/doctors") \
        or "/hospitals/doctors/" in path and (path.endswith("/deactivate") or path.endswith("/reset-password"))
    payload = decode_token(token) if token else None
    if not payload or payload.get("type") != "access" or payload.get("role") not in HOSPITAL_ROLES:
        return
    role, user_id = payload["role"], payload.get("sub")
    hospital, doctor = staff_hospital(db, user_id)
    if setup and role == "hospital_admin" and hospital and hospital.status == "pending":
        return
    if not hospital or hospital.status != "approved":
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Your hospital is not approved yet, so patient records are locked.")
    if role == "doctor" and (not doctor or doctor.status != "approved"):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Your doctor account is awaiting verification or is inactive.")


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
        ip_address=(client_ip(request) if request else None),
        device_info=(request.headers.get("user-agent") if request else None),
    )
    db.add(log)
    db.commit()


def actor_names(db: Session, logs) -> dict[str, str]:
    """Readable names for the people behind audit entries: a hospital, a doctor
    (with their hospital), a verifying organization, a citizen or an admin."""
    names: dict[str, str] = {}
    for uid in {l.user_id for l in logs if l.user_id}:
        user = db.get(User, uid)
        if not user:
            continue
        name = None
        if user.user_type == "hospital_admin":
            h = db.query(Hospital).filter(Hospital.admin_user_id == uid).first()
            name = h.hospital_name if h else None
        elif user.user_type in ("doctor", "nurse"):
            d = db.query(Doctor).filter(Doctor.user_id == uid).first()
            if d:
                h = db.get(Hospital, d.hospital_id) if d.hospital_id else None
                name = f"Dr. {d.first_name} {d.last_name or ''}".strip() + (f", {h.hospital_name}" if h else "")
        elif user.user_type == "verifier":
            o = db.query(Organization).filter(Organization.admin_user_id == uid).first()
            name = o.name if o else None
        elif user.user_type == "citizen":
            c = db.query(Citizen).filter(Citizen.user_id == uid).first()
            name = f"{c.first_name} {c.last_name or ''}".strip() if c else None
        elif user.user_type == "admin":
            name = "Platform admin"
        elif user.user_type == "government":
            name = "Government (read-only)"
        names[uid] = name or user.email or "Unknown user"
    return names
