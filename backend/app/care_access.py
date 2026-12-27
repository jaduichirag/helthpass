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
from .models import CareAccess, Citizen, Hospital, Notification, ShareCode, User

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


def active_grant(db: Session, citizen_id: str, hospital_id: str | None, scope: str | None = None) -> CareAccess | None:
    """The hospital's current grant. Full access wins over emergency-only when both exist."""
    if not hospital_id:
        return None
    grants = (
        db.query(CareAccess)
        .filter(CareAccess.citizen_id == citizen_id, CareAccess.hospital_id == hospital_id,
                CareAccess.status == "active")
        .all()
    )
    live = [g for g in grants if _refresh(db, g).status == "active" and (scope is None or (g.scope or "full") == scope)]
    rank = {"full": 0, "emergency": 1, "some": 2}
    live.sort(key=lambda g: rank.get(g.scope or "full", 3))
    return live[0] if live else None


def has_full_access(db: Session, citizen_id: str, hospital_id: str | None) -> bool:
    return active_grant(db, citizen_id, hospital_id, scope="full") is not None


def can_see(record_hospital_id: str | None, viewer_hospital_id: str | None, full: bool,
            record_id: str | None = None, shared: frozenset | set = frozenset()) -> bool:
    """Full access, the viewer's own record, or a record the patient picked to share."""
    return (full or (viewer_hospital_id is not None and record_hospital_id == viewer_hospital_id)
            or (record_id is not None and record_id in shared))


def _items(raw: str | None) -> list[str]:
    import json
    try:
        v = json.loads(raw or "[]")
        return [str(x) for x in v] if isinstance(v, list) else []
    except ValueError:
        return []


def shared_ids(db: Session, citizen_id: str, hospital_id: str | None) -> frozenset:
    """Ids of the records the patient picked to share with this hospital ("some records" grants)."""
    if not hospital_id:
        return frozenset()
    out: set[str] = set()
    for g in db.query(CareAccess).filter(CareAccess.citizen_id == citizen_id, CareAccess.hospital_id == hospital_id,
                                         CareAccess.status == "active", CareAccess.scope == "some"):
        if _refresh(db, g).status == "active":
            out.update(_items(g.items))
    return frozenset(out)


def access(db: Session, citizen_id: str, hospital_id: str | None) -> tuple[bool, frozenset]:
    """(full access?, ids shared one by one): what can_see needs."""
    full = has_full_access(db, citizen_id, hospital_id)
    return full, (frozenset() if full else shared_ids(db, citizen_id, hospital_id))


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
    elif grant.duration_hours:
        grant.expires_at = now + timedelta(hours=grant.duration_hours)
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
        "duration_hours": g.duration_hours,
        "scope": g.scope or "full",
        "items_count": len(_items(g.items)) if g.scope == "some" else None,
        "opened_by": _staff_name(db, g.requested_by_user_id),
        "requested_via": g.requested_via,
        "requested_at": _aware(g.requested_at).isoformat() if g.requested_at else None,
        "decided_at": _aware(g.decided_at).isoformat() if g.decided_at else None,
        "expires_at": _aware(g.expires_at).isoformat() if g.expires_at else None,
    }


def _staff_name(db: Session, user_id: str | None) -> str | None:
    if not user_id:
        return None
    from .deps import actor_names
    try:
        from types import SimpleNamespace
        name = actor_names(db, [SimpleNamespace(user_id=user_id)]).get(user_id)
        return name.split(", ")[0] if name else None
    except Exception:  # a name is a nicety, never a reason to fail
        return None


# ------------------------------------------------------------ share codes
SHARE_SCOPES = ("full", "emergency", "some")
MAX_ITEMS = 500
SHARE_HOURS = (24, 24 * 7, 24 * 30)
CODE_MINUTES = 10


def _hash(code: str) -> str:
    import hashlib
    return hashlib.sha256(f"cmb-share:{code}".encode()).hexdigest()


def _naive(dt: datetime) -> datetime:
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def own_record_ids(db: Session, citizen_id: str, ids: list[str]) -> list[str]:
    """Keep only ids of this patient's own records, in any record table."""
    from .models import (Admission, Certificate, Disease, Document, ImagingStudy, Prescription, Referral, Report,
                         Surgery, Vaccination, Visit, VitalSigns)
    want = {str(i) for i in ids if i}
    found: set[str] = set()
    for model in (Visit, VitalSigns, Admission, Referral, Prescription, Surgery, Report, Disease, Vaccination,
                  Certificate, Document, ImagingStudy):
        left = list(want - found)
        if not left:
            break
        found.update(r[0] for r in db.query(model.id).filter(model.citizen_id == citizen_id, model.id.in_(left)))
    return sorted(found)


def make_code(db: Session, *, citizen: Citizen, scope: str, hours: int,
              items: list[str] | None = None) -> tuple[ShareCode, str]:
    """A fresh 6-digit code; the patient's older unused codes stop working."""
    import json
    import secrets
    if scope not in SHARE_SCOPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose everything, emergency details or some records")
    if hours not in SHARE_HOURS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose 24 hours, 7 days or 30 days")
    picked = None
    if scope == "some":
        if len(items or []) > MAX_ITEMS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That is too many records for one code. Choose Everything instead.")
        ids = own_record_ids(db, citizen.id, items or [])
        if not ids:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick at least one visit to share")
        picked = json.dumps(ids)
    now = _naive(_now())
    for old in db.query(ShareCode).filter(ShareCode.citizen_id == citizen.id, ShareCode.used_at.is_(None),
                                          ShareCode.cancelled.is_(False)):
        old.cancelled = True
    for _ in range(20):
        code = f"{secrets.randbelow(1_000_000):06d}"
        clash = db.query(ShareCode).filter(ShareCode.code_hash == _hash(code), ShareCode.used_at.is_(None),
                                           ShareCode.cancelled.is_(False), ShareCode.expires_at > now).first()
        if not clash:
            break
    row = ShareCode(citizen_id=citizen.id, code_hash=_hash(code), scope=scope, hours=hours, items=picked,
                    created_at=now, expires_at=now + timedelta(minutes=CODE_MINUTES))
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, code


def code_status(db: Session, row: ShareCode) -> dict:
    now = _naive(_now())
    state = ("used" if row.used_at else "cancelled" if row.cancelled
             else "expired" if _naive(row.expires_at) <= now else "waiting")
    out = {"id": row.id, "status": state, "scope": row.scope, "hours": row.hours,
           "items_count": len(_items(row.items)) if row.scope == "some" else None,
           "expires_at": _aware(row.expires_at).isoformat()}
    if row.grant_id:
        g = db.get(CareAccess, row.grant_id)
        if g:
            out["grant"] = serialize(db, g)
    return out


def redeem_code(db: Session, *, code: str, hospital: Hospital, user_id: str | None) -> CareAccess:
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != 6:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A share code has 6 digits")
    if hospital.status != "approved":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Hospital is not approved yet")
    now = _naive(_now())
    row = db.query(ShareCode).filter(ShareCode.code_hash == _hash(code), ShareCode.used_at.is_(None),
                                     ShareCode.cancelled.is_(False), ShareCode.expires_at > now).first()
    if not row:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "That code is wrong or has expired. Ask the patient to make a new one.")
    citizen = db.get(Citizen, row.citizen_id)
    grant = CareAccess(citizen_id=citizen.id, hospital_id=hospital.id, requested_by_user_id=user_id,
                       requested_via="portal", method="code", scope=row.scope, items=row.items, duration_hours=row.hours,
                       duration_days=max(1, row.hours // 24))
    db.add(grant)
    db.flush()
    _activate(grant)
    row.used_at, row.grant_id = now, grant.id
    who = _staff_name(db, user_id)
    what = {"full": "your full medical history", "emergency": "your emergency details"}.get(
        row.scope, f"the {len(_items(row.items))} records you picked")
    _notify(db, citizen, "Your share code was used",
            f"{(who + ' at ') if who and who != hospital.hospital_name else ''}{hospital.hospital_name} opened {what}. "
            "You can stop sharing any time on your Sharing page.")
    db.commit()
    db.refresh(grant)
    return grant
