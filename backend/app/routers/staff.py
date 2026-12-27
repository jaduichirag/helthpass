"""Hospital staff: doctors (own and visiting), nurses and receptionists.

* The hospital admin adds nurses and receptionists; each gets their own login
  with a one-time password, like doctors do.
* A verified doctor can also work at other hospitals as a visiting doctor. The
  other hospital invites them by doctor code and registration number; the doctor
  accepts, then switches between their hospitals from the top bar. Every record
  they write is tagged with the hospital they were working at.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..contact import clean_optional_mobile
from .. import ratelimit, schemas
from ..database import get_db
from ..deps import (HOSPITAL_ROLES, CurrentUser, doctor_hospital_id, get_current_hospital, require_active_staff,
                    require_roles, write_audit)
from ..models import Doctor, DoctorAffiliation, Hospital, StaffMember, User
from ..security import hash_password, temporary_password

router = APIRouter(prefix="/api/v1/hospitals", tags=["hospital-staff"], dependencies=[Depends(require_active_staff)])

Admin = require_roles("hospital_admin")
AnyStaff = require_roles(*HOSPITAL_ROLES)


def _now():
    return datetime.now(timezone.utc)


def _doctor_row(d: Doctor, kind: str, aff: DoctorAffiliation | None = None, home: Hospital | None = None) -> dict:
    return {
        "id": d.id, "doctor_code": d.doctor_code, "first_name": d.first_name, "last_name": d.last_name,
        "specialization": d.specialization, "qualification": d.qualification,
        "registration_number": d.registration_number, "email": d.email if kind == "own" else None,
        "status": d.status, "kind": kind,
        "affiliation_id": aff.id if aff else None, "affiliation_status": aff.status if aff else None,
        "schedule": aff.schedule if aff else None, "home_hospital": home.hospital_name if home else None,
    }


# --------------------------- Doctors (own + visiting) --------------------------- #
@router.get("/doctors", response_model=list[dict])
def list_doctors(
    current: CurrentUser = Depends(AnyStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """This hospital's own doctors, then visiting doctors (invited or active)."""
    rows = [_doctor_row(d, "own") for d in db.query(Doctor).filter(Doctor.hospital_id == hospital.id)
            .order_by(Doctor.first_name)]
    affs = (db.query(DoctorAffiliation)
            .filter(DoctorAffiliation.hospital_id == hospital.id, DoctorAffiliation.status.in_(("invited", "active")))
            .all())
    for a in affs:
        d = db.get(Doctor, a.doctor_id)
        if d:
            rows.append(_doctor_row(d, "visiting", a, db.get(Hospital, d.hospital_id) if d.hospital_id else None))
    return rows


@router.post("/doctors/visiting", response_model=dict)
def invite_visiting_doctor(
    body: schemas.VisitingInvite,
    request: Request,
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """Invite a doctor already verified on CareMyBit (at another hospital) to work
    here as a visiting doctor. Both the doctor code and registration number must
    match, and the doctor has to accept."""
    ratelimit.check(request, "visiting-invite", current.id)
    d = db.query(Doctor).filter(func.upper(Doctor.doctor_code) == body.doctor_code.strip().upper()).first()
    if not d or (d.registration_number or "").strip().lower() != body.registration_number.strip().lower():
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            "No doctor matches this code and registration number. Ask the doctor for both.")
    if d.status != "approved":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This doctor is not verified yet.")
    if d.hospital_id == hospital.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This doctor already works at your hospital.")
    aff = (db.query(DoctorAffiliation)
           .filter(DoctorAffiliation.doctor_id == d.id, DoctorAffiliation.hospital_id == hospital.id).first())
    if aff and aff.status in ("invited", "active"):
        raise HTTPException(status.HTTP_409_CONFLICT, "This doctor is already invited or visiting.")
    if not aff:
        aff = DoctorAffiliation(doctor_id=d.id, hospital_id=hospital.id)
        db.add(aff)
    aff.status, aff.schedule, aff.created_date, aff.responded_at = "invited", body.schedule, _now(), None
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="doctor.visiting_invited", request=request)
    return _doctor_row(d, "visiting", aff, db.get(Hospital, d.hospital_id) if d.hospital_id else None)


@router.put("/doctors/visiting/{affiliation_id}/end", response_model=schemas.MessageResponse)
def end_visiting(
    affiliation_id: str,
    request: Request,
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    aff = db.get(DoctorAffiliation, affiliation_id)
    if not aff or aff.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    aff.status, aff.responded_at = "ended", _now()
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="doctor.visiting_ended", request=request)
    return schemas.MessageResponse(message="Visiting arrangement ended")


# --------------------------- A doctor's own hospitals --------------------------- #
def _me(db: Session, current: CurrentUser) -> Doctor:
    d = db.query(Doctor).filter(Doctor.user_id == current.id).first()
    if not d:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doctor profile not found")
    return d


@router.get("/my-hospitals", response_model=dict)
def my_hospitals(current: CurrentUser = Depends(require_roles("doctor")), db: Session = Depends(get_db)):
    """The hospitals this doctor works at, the one they are working at now, and
    invitations waiting for an answer."""
    d = _me(db, current)
    now_id = doctor_hospital_id(db, d)
    out, invites = [], []
    home = db.get(Hospital, d.hospital_id) if d.hospital_id else None
    if home:
        out.append({"hospital_id": home.id, "name": home.hospital_name, "city": home.city, "kind": "home",
                    "schedule": None, "affiliation_id": None})
    for a in db.query(DoctorAffiliation).filter(DoctorAffiliation.doctor_id == d.id,
                                                DoctorAffiliation.status.in_(("invited", "active"))):
        h = db.get(Hospital, a.hospital_id)
        if not h:
            continue
        row = {"hospital_id": h.id, "name": h.hospital_name, "city": h.city, "kind": "visiting",
               "schedule": a.schedule, "affiliation_id": a.id}
        (out if a.status == "active" else invites).append(row)
    return {"current_hospital_id": now_id, "hospitals": out, "invites": invites}


@router.post("/my-hospitals/{affiliation_id}/{answer}", response_model=schemas.MessageResponse)
def answer_invite(
    affiliation_id: str,
    answer: str,
    request: Request,
    current: CurrentUser = Depends(require_roles("doctor")),
    db: Session = Depends(get_db),
):
    d = _me(db, current)
    aff = db.get(DoctorAffiliation, affiliation_id)
    if not aff or aff.doctor_id != d.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if answer == "accept" and aff.status == "invited":
        aff.status = "active"
    elif answer == "decline" and aff.status == "invited":
        aff.status = "declined"
    elif answer == "leave" and aff.status == "active":
        aff.status = "ended"
        if d.active_hospital_id == aff.hospital_id:
            d.active_hospital_id = None
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nothing to do")
    aff.responded_at = _now()
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action=f"doctor.visiting_{answer}", request=request)
    return schemas.MessageResponse(message="Done")


@router.post("/my-hospitals/switch", response_model=dict)
def switch_hospital(
    body: schemas.SwitchHospital,
    request: Request,
    current: CurrentUser = Depends(require_roles("doctor")),
    db: Session = Depends(get_db),
):
    d = _me(db, current)
    target = db.get(Hospital, body.hospital_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hospital not found")
    if target.id == d.hospital_id:
        d.active_hospital_id = None
    else:
        aff = (db.query(DoctorAffiliation)
               .filter(DoctorAffiliation.doctor_id == d.id, DoctorAffiliation.hospital_id == target.id,
                       DoctorAffiliation.status == "active").first())
        if not aff:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You don't work at this hospital.")
        if target.status != "approved":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This hospital is not approved yet.")
        d.active_hospital_id = target.id
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="doctor.switched_hospital", request=request)
    return {"hospital_id": target.id, "name": target.hospital_name}


# --------------------------- Nurses & receptionists --------------------------- #
@router.get("/staff", response_model=list[schemas.StaffSchema])
def list_staff(
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    return (db.query(StaffMember).filter(StaffMember.hospital_id == hospital.id)
            .order_by(StaffMember.role, StaffMember.first_name).all())


@router.post("/staff", response_model=schemas.StaffSchema)
def add_staff(
    body: schemas.StaffCreate,
    request: Request,
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    email = body.email.strip().lower()
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    temp = temporary_password()
    body.mobile = clean_optional_mobile(body.mobile)
    user = User(user_type=body.role, email=email, mobile_number=body.mobile,
                password_hash=hash_password(temp), status="active")
    db.add(user)
    db.flush()
    m = StaffMember(user_id=user.id, hospital_id=hospital.id, role=body.role, first_name=body.first_name,
                    last_name=body.last_name, department=body.department, shift=body.shift,
                    registration_number=body.registration_number, email=email, mobile=body.mobile)
    db.add(m)
    db.commit()
    db.refresh(m)
    write_audit(db, user_id=current.id, role=current.role, action=f"staff.added:{body.role}", request=request)
    out = schemas.StaffSchema.model_validate(m)
    out.temporary_password = temp  # shown once, never stored in plain text
    return out


def _member(db: Session, hospital: Hospital, staff_id: str) -> tuple[StaffMember, User | None]:
    m = db.get(StaffMember, staff_id)
    if not m or m.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Staff member not found")
    return m, (db.get(User, m.user_id) if m.user_id else None)


@router.post("/staff/{staff_id}/reset-password", response_model=dict)
def reset_staff_password(
    staff_id: str,
    request: Request,
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    m, user = _member(db, hospital, staff_id)
    if not user:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This person has no login")
    ratelimit.check(request, "doctor-reset", current.id)
    temp = temporary_password()
    user.password_hash = hash_password(temp)
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="staff.password_reset", request=request)
    return {"email": user.email, "first_name": m.first_name, "last_name": m.last_name, "temporary_password": temp}


@router.put("/staff/{staff_id}/{state}", response_model=schemas.StaffSchema)
def set_staff_state(
    staff_id: str,
    state: str,
    request: Request,
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    if state not in ("activate", "deactivate"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    m, user = _member(db, hospital, staff_id)
    m.status = "active" if state == "activate" else "inactive"
    if user and state == "deactivate":
        user.token_version = (user.token_version or 0) + 1  # sign them out everywhere
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action=f"staff.{state}d", request=request)
    return m
