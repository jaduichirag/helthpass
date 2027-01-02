"""Shared FastAPI dependencies: current user, RBAC guards, audit helper."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .database import get_db
from datetime import datetime, timedelta, timezone

from .models import AuditLog, Citizen, Doctor, DoctorAffiliation, Hospital, Organization, RevokedToken, StaffMember, User
from .ratelimit import client_ip
from .security import decode_token

HOSPITAL_ROLES = ("hospital_admin", "doctor", "nurse", "receptionist")
# Roles that may read and write clinical records (reception handles the front desk only).
CLINICAL_ROLES = ("hospital_admin", "doctor", "nurse")
STAFF_TITLES = {"nurse": "Nurse", "receptionist": "Reception"}

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login", auto_error=False)


class CurrentUser:
    def __init__(self, user: User, role: str, acting_by: str | None = None):
        self.user = user
        self.role = role
        self.id = user.id
        # Set when a family member opened this person's records (their user id).
        self.acting_by = acting_by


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
    return CurrentUser(user, payload.get("role", user.user_type), payload.get("act"))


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
    act = payload.get("act")
    if act:
        # Opened by a family member: only while they still look after this person
        # and their own account is in good standing.
        from . import guardians
        guardian = db.get(User, act)
        if not guardian or guardian.status == "suspended" or not guardians.managing(db, act, user.id):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "You no longer look after this account.")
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


def doctor_hospital_id(db: Session, doctor: Doctor | None) -> str | None:
    """Where a doctor is working right now: a hospital they visit (if they switched
    to it and the arrangement is still active), otherwise their home hospital."""
    if not doctor:
        return None
    hid = doctor.active_hospital_id
    if hid and hid != doctor.hospital_id:
        aff = (db.query(DoctorAffiliation)
               .filter(DoctorAffiliation.doctor_id == doctor.id, DoctorAffiliation.hospital_id == hid,
                       DoctorAffiliation.status == "active").first())
        if aff:
            return hid
    return doctor.hospital_id


def staff_member(db: Session, user_id: str) -> StaffMember | None:
    return db.query(StaffMember).filter(StaffMember.user_id == user_id).first()


def staff_hospital(db: Session, user_id: str) -> tuple[Hospital | None, Doctor | None]:
    """The hospital a staff user is acting for, and their doctor profile if any."""
    hospital = db.query(Hospital).filter(Hospital.admin_user_id == user_id).first()
    doctor = db.query(Doctor).filter(Doctor.user_id == user_id).first()
    if hospital:
        return hospital, doctor
    if doctor:
        hid = doctor_hospital_id(db, doctor)
        return (db.get(Hospital, hid) if hid else None), doctor
    member = staff_member(db, user_id)
    if member:
        return db.get(Hospital, member.hospital_id), None
    return None, None


def staff_hospital_id(db: Session, user_id: str) -> str | None:
    hospital, _ = staff_hospital(db, user_id)
    return hospital.id if hospital else None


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
        or "/hospitals/doctors/" in path and (path.endswith("/deactivate") or path.endswith("/reset-password")) \
        or path.endswith("/hospitals/staff") or "/hospitals/staff/" in path \
        or "/hospitals/note-templates" in path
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
    if role in STAFF_TITLES:
        member = staff_member(db, user_id)
        if not member or member.status != "active":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your staff account is inactive. Ask your hospital admin.")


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
def no_family_acting(current: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """For steps only the person themselves may take (deleting the account, the login phone)."""
    if current.acting_by:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the account holder can do this.")
    return current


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
    if current.role not in HOSPITAL_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Hospital staff account required")
    hospital, _ = staff_hospital(db, current.id)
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


def request_session_id(request: Request) -> str | None:
    """The sign-in this request belongs to, from its bearer token (None without one)."""
    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    payload = decode_token(auth[7:].strip())
    return (payload or {}).get("sid")


def write_audit(
    db: Session,
    *,
    user_id: str | None,
    role: str | None,
    action: str,
    request: Request | None = None,
    target_citizen_id: str | None = None,
    session_id: str | None = None,
) -> None:
    hospital_id = staff_hospital_id(db, user_id) if user_id and role in HOSPITAL_ROLES else None
    if not session_id and request is not None:
        session_id = request_session_id(request)
    log = AuditLog(
        user_id=user_id,
        actor_role=role,
        hospital_id=hospital_id,
        action=action,
        target_citizen_id=target_citizen_id,
        ip_address=(client_ip(request) if request else None),
        device_info=(request.headers.get("user-agent") if request else None),
        session_id=session_id,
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
        elif user.user_type in STAFF_TITLES and staff_member(db, uid):
            m = staff_member(db, uid)
            h = db.get(Hospital, m.hospital_id)
            name = f"{STAFF_TITLES[user.user_type]} {m.first_name} {m.last_name or ''}".strip() + (f", {h.hospital_name}" if h else "")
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


# Changes made offline are sent later; the browser says when they really happened.
OFFLINE_MAX_AGE_HOURS = 72


def action_time(request: Request | None) -> datetime:
    """When the user did this (UTC, aware): the X-Offline-At time of a change that was
    saved offline and sent later, if it is believable; otherwise now."""
    now = datetime.now(timezone.utc)
    raw = request.headers.get("x-offline-at") if request is not None else None
    if not raw:
        return now
    try:
        t = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return now
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    t = t.astimezone(timezone.utc)
    if now - timedelta(hours=OFFLINE_MAX_AGE_HOURS) <= t <= now + timedelta(minutes=2):
        return min(t, now)
    return now
