"""Patient-consented access between hospitals.

Rules (used by the portal, the document endpoints and the FHIR API alike):
  * Any hospital may find a patient and see basic identity (name, CareMyBit ID,
    age, gender, blood group) and every record it wrote itself.
  * The patient's records written by OTHER hospitals need an active CareAccess
    grant for that hospital. The patient grants it by reading out an OTP at the
    desk, or by approving the request in the app. Break-glass gives short
    emergency access without the patient, with a reason, and tells the patient.
  * Hospitals can always ADD records for a patient (the patient is notified).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from . import services
from .models import CareAccess, Citizen, Hospital, Notification, User

METHODS = ("otp", "app", "break_glass")
DEFAULT_DAYS = 30
MAX_DAYS = 365
BREAK_GLASS_HOURS = 24
PENDING_TTL = timedelta(days=7)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _otp_key(grant: CareAccess) -> str:
    return f"care-access:{grant.id}"


def _refresh(db: Session, grant: CareAccess) -> CareAccess:
    """Lazily expire grants whose time is up (no background job needed)."""
    now = _now()
    if grant.status == "active" and grant.expires_at and _aware(grant.expires_at) <= now:
        grant.status = "expired"
        db.commit()
    elif grant.status == "pending" and _aware(grant.requested_at) + PENDING_TTL <= now:
        grant.status = "expired"
        db.commit()
    return grant


def active_grant(db: Session, citizen_id: str, hospital_id: str | None) -> CareAccess | None:
    if not hospital_id:
        return None
    grants = (
        db.query(CareAccess)
        .filter(CareAccess.citizen_id == citizen_id, CareAccess.hospital_id == hospital_id,
                CareAccess.status == "active")
        .all()
    )
    for g in grants:
        if _refresh(db, g).status == "active":
            return g
    return None


def has_full_access(db: Session, citizen_id: str, hospital_id: str | None) -> bool:
    return active_grant(db, citizen_id, hospital_id) is not None


def can_see(record_hospital_id: str | None, viewer_hospital_id: str | None, full: bool) -> bool:
    return full or (viewer_hospital_id is not None and record_hospital_id == viewer_hospital_id)


def latest_for(db: Session, citizen_id: str, hospital_id: str) -> CareAccess | None:
    g = (
        db.query(CareAccess)
        .filter(CareAccess.citizen_id == citizen_id, CareAccess.hospital_id == hospital_id)
        .order_by(CareAccess.requested_at.desc())
        .first()
    )
    return _refresh(db, g) if g else None


def _notify(db: Session, citizen: Citizen, title: str, message: str) -> None:
    db.add(Notification(user_id=citizen.user_id, title=title, message=message, category="care_access"))


def _activate(grant: CareAccess) -> None:
    now = _now()
    grant.status = "active"
    grant.decided_at = now
    if grant.method == "break_glass":
        grant.expires_at = now + timedelta(hours=BREAK_GLASS_HOURS)
    else:
        grant.expires_at = now + timedelta(days=grant.duration_days or DEFAULT_DAYS)


def request_access(
    db: Session,
    *,
    citizen: Citizen,
    hospital: Hospital,
    method: str,
    reason: str | None,
    days: int | None,
    user_id: str | None,
    via: str = "portal",
) -> CareAccess:
    if method not in METHODS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"method must be one of {', '.join(METHODS)}")
    if hospital.status != "approved":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Hospital is not approved yet")
    reason = (reason or "").strip() or None
    if method == "break_glass" and (not reason or len(reason) < 10):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Emergency (break-glass) access needs a reason of at least 10 characters")
    days = max(1, min(int(days or DEFAULT_DAYS), MAX_DAYS))

    # One open request per hospital and patient: replace older pending ones.
    for old in db.query(CareAccess).filter(CareAccess.citizen_id == citizen.id,
                                           CareAccess.hospital_id == hospital.id,
                                           CareAccess.status == "pending"):
        old.status = "expired"

    grant = CareAccess(citizen_id=citizen.id, hospital_id=hospital.id, requested_by_user_id=user_id,
                       requested_via=via, method=method, reason=reason, duration_days=days)
    db.add(grant)
    db.flush()

    if method == "break_glass":
        _activate(grant)
        _notify(db, citizen, "Emergency access to your records",
                f"{hospital.hospital_name} opened your full medical history in an emergency "
                f"for {BREAK_GLASS_HOURS} hours. Reason: {reason}. You can revoke it in Hospital access.")
    elif method == "otp":
        from . import guardians
        # A child or elder without a phone: the OTP goes to the family member who looks after them.
        if not guardians.contact_mobile(db, citizen):
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "Patient has no mobile number on file; use in-app approval instead")
        services.otp.send(_otp_key(grant), db=db)
    else:  # app
        _notify(db, citizen, "Hospital is asking to see your records",
                f"{hospital.hospital_name} wants to see your full medical history for {days} days"
                + (f" ({reason})" if reason else "") + ". Open Hospital access to approve or decline.")
    db.commit()
    db.refresh(grant)
    return grant


def verify_otp(db: Session, *, grant: CareAccess, hospital: Hospital, code: str) -> CareAccess:
    if grant.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Access request not found")
    _refresh(db, grant)
    if grant.method != "otp" or grant.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request is {grant.status}, not waiting for an OTP")
    if not services.otp.verify(_otp_key(grant), (code or "").strip(), db=db):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Wrong or expired OTP")
    _activate(grant)
    citizen = db.get(Citizen, grant.citizen_id)
    _notify(db, citizen, "Access granted",
            f"You gave {hospital.hospital_name} access to your medical history for {grant.duration_days} days.")
    db.commit()
    db.refresh(grant)
    return grant


def decide(db: Session, *, grant: CareAccess, citizen: Citizen, action: str) -> CareAccess:
    """Citizen approves / rejects a pending request, or revokes an active grant."""
    if grant.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Access request not found")
    _refresh(db, grant)
    if action in ("approve", "reject"):
        if grant.status != "pending":
            raise HTTPException(status.HTTP_409_CONFLICT, f"This request is already {grant.status}")
        if action == "approve":
            _activate(grant)
        else:
            grant.status = "rejected"
            grant.decided_at = _now()
    elif action == "revoke":
        if grant.status not in ("active", "pending"):
            raise HTTPException(status.HTTP_409_CONFLICT, f"This access is already {grant.status}")
        grant.status = "revoked"
        grant.decided_at = _now()
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown action")
    db.commit()
    db.refresh(grant)
    return grant


def serialize(db: Session, g: CareAccess) -> dict:
    h = db.get(Hospital, g.hospital_id)
    c = db.get(Citizen, g.citizen_id)
    return {
        "id": g.id,
        "citizen_id": g.citizen_id,
        "patient_name": f"{c.first_name} {c.last_name or ''}".strip() if c else None,
        "healthpass_id": c.healthpass_id if c else None,
        "hospital_id": g.hospital_id,
        "hospital_name": h.hospital_name if h else None,
        "hospital_city": h.city if h else None,
        "method": g.method,
        "status": g.status,
        "reason": g.reason,
        "duration_days": g.duration_days,
        "requested_via": g.requested_via,
        "requested_at": _aware(g.requested_at).isoformat() if g.requested_at else None,
        "decided_at": _aware(g.decided_at).isoformat() if g.decided_at else None,
        "expires_at": _aware(g.expires_at).isoformat() if g.expires_at else None,
    }
