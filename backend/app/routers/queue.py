"""Appointments and the day's patient queue.

Reception books an appointment (or adds a walk-in), checks the patient in and
gets a token number; the patient then waits in their doctor's queue until the
doctor starts and completes the consultation. Anyone at the desk can change
things by hand: reassign the doctor, reschedule, cancel, mark no-show or reopen.
Each step is in the audit log, and the patient is told about bookings and changes.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..deps import (action_time, CLINICAL_ROLES, HOSPITAL_ROLES, CurrentUser, get_current_citizen, get_current_hospital,
                    require_active_staff, require_roles, staff_hospital, write_audit)
from ..hospital_setup import allowed, can
from ..models import Appointment, Admission, Citizen, Doctor, DoctorAffiliation, Hospital, Notification, Visit

router = APIRouter(prefix="/api/v1/hospitals/appointments", tags=["appointments"],
                   dependencies=[Depends(require_active_staff)])
citizen_router = APIRouter(prefix="/api/v1/appointments", tags=["appointments"])

AnyStaff = require_roles(*HOSPITAL_ROLES)
QueueDesk = allowed("queue.manage")
# Days and tokens follow Indian time: the platform serves Indian hospitals.
LOCAL_TZ = timezone(timedelta(hours=5, minutes=30))
OPEN = ("scheduled", "waiting", "in_consultation")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _local_day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, LOCAL_TZ).astimezone(timezone.utc).replace(tzinfo=None)
    return start, start + timedelta(days=1)


def _today_local() -> date:
    return datetime.now(LOCAL_TZ).date()


def _doc_name(d: Doctor | None) -> str | None:
    return f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None


def _check_doctor(db: Session, hospital: Hospital, doctor_id: str | None) -> Doctor | None:
    """The doctor must work here: their home hospital or an active visiting arrangement."""
    if not doctor_id:
        return None
    d = db.get(Doctor, doctor_id)
    ok = d and d.status == "approved" and (d.hospital_id == hospital.id or db.query(DoctorAffiliation).filter(
        DoctorAffiliation.doctor_id == d.id, DoctorAffiliation.hospital_id == hospital.id,
        DoctorAffiliation.status == "active").first())
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a doctor who works at this hospital")
    return d


def _next_token(db: Session, hospital_id: str) -> int:
    start, end = _local_day_bounds(_today_local())
    rows = (db.query(Appointment.token_number)
            .filter(Appointment.hospital_id == hospital_id, Appointment.checked_in_at >= start,
                    Appointment.checked_in_at < end, Appointment.token_number.isnot(None)).all())
    return max((r[0] for r in rows), default=0) + 1


def _age(dob: date | None) -> int | None:
    if not dob:
        return None
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def _row(db: Session, a: Appointment, cache: dict | None = None) -> dict:
    cache = cache if cache is not None else {}

    def get(model, key):
        if not key:
            return None
        if (model, key) not in cache:
            cache[(model, key)] = db.get(model, key)
        return cache[(model, key)]

    c, d = get(Citizen, a.citizen_id), get(Doctor, a.doctor_id)
    return {
        "id": a.id, "status": a.status, "kind": a.kind or "booked", "token_number": a.token_number,
        "scheduled_at": a.scheduled_at, "checked_in_at": a.checked_in_at, "started_at": a.started_at,
        "completed_at": a.completed_at, "department": a.department, "reason": a.reason, "notes": a.notes,
        "patient": {"citizen_id": c.id, "name": f"{c.first_name} {c.last_name or ''}".strip(),
                    "healthpass_id": c.healthpass_id, "age": _age(c.dob), "gender": c.gender} if c else None,
        "doctor": {"id": d.id, "name": _doc_name(d), "specialization": d.specialization} if d else None,
    }


def _notify(db: Session, a: Appointment, title: str, message: str):
    c = db.get(Citizen, a.citizen_id)
    if c:
        db.add(Notification(user_id=c.user_id, title=title, message=message, category="appointment"))


def _when(dt: datetime | None) -> str:
    if not dt:
        return ""
    return dt.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ).strftime("%d %b %Y, %I:%M %p")


@router.get("", response_model=list[dict])
def list_appointments(
    day: date | None = None,
    doctor_id: str | None = None,
    mine: bool = False,
    current: CurrentUser = Depends(AnyStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """One day's appointments and queue (today by default, Indian time).
    Booked visits count on the day they are scheduled; walk-ins on the day they arrived."""
    start, end = _local_day_bounds(day or _today_local())
    q = db.query(Appointment).filter(Appointment.hospital_id == hospital.id,
                                     Appointment.scheduled_at >= start, Appointment.scheduled_at < end)
    if mine:
        _, me = staff_hospital(db, current.id)
        q = q.filter(Appointment.doctor_id == (me.id if me else "-"))
    elif doctor_id:
        q = q.filter(Appointment.doctor_id == doctor_id)
    cache: dict = {}
    rows = [_row(db, a, cache) for a in q.all()]
    if can(hospital, current.role, "billing.make"):
        from .billing import bills_for_appointments
        bills = bills_for_appointments(db, [r["id"] for r in rows])
        for r in rows:
            r["bill"] = bills.get(r["id"])
    rows.sort(key=lambda r: (r["token_number"] is None, r["token_number"] or 0, r["scheduled_at"] or datetime.min))
    return rows


@router.post("", response_model=dict)
def book(
    body: schemas.AppointmentCreate,
    request: Request,
    current: CurrentUser = Depends(QueueDesk),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    c = db.get(Citizen, body.citizen_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    d = _check_doctor(db, hospital, body.doctor_id)
    now = action_time(request).replace(tzinfo=None)
    a = Appointment(citizen_id=c.id, hospital_id=hospital.id, doctor_id=d.id if d else None,
                    department=body.department, reason=body.reason, created_by_user_id=current.id,
                    kind="walk_in" if body.walk_in else "booked", updated_date=now)
    if body.walk_in:
        a.scheduled_at, a.checked_in_at, a.status = now, now, "waiting"
        a.token_number = _next_token(db, hospital.id)
    else:
        if not body.scheduled_at:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a date and time")
        a.scheduled_at, a.status = _naive_utc(body.scheduled_at), "scheduled"
    db.add(a)
    db.flush()
    if body.walk_in:
        _notify(db, a, "Checked in", f"{hospital.hospital_name}: your token is {a.token_number}"
                + (f" for {_doc_name(d)}" if d else "") + ".")
    else:
        _notify(db, a, "Appointment booked", f"{hospital.hospital_name}"
                + (f" with {_doc_name(d)}" if d else "") + f" on {_when(a.scheduled_at)}.")
    db.commit()
    write_audit(db, user_id=current.id, role=current.role,
                action="appointment.walk_in" if body.walk_in else "appointment.booked",
                request=request, target_citizen_id=c.id)
    return _row(db, a)


def _get(db: Session, hospital: Hospital, appt_id: str) -> Appointment:
    a = db.get(Appointment, appt_id)
    if not a or a.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Appointment not found")
    return a


@router.patch("/{appt_id}", response_model=dict)
def change(
    appt_id: str,
    body: schemas.AppointmentUpdate,
    request: Request,
    current: CurrentUser = Depends(QueueDesk),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """Change an appointment by hand: another doctor, another time, department or reason."""
    a = _get(db, hospital, appt_id)
    if a.status in ("completed", "cancelled"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This appointment is closed. Reopen it first.")
    sent = body.model_fields_set
    changes = []
    if "doctor_id" in sent and body.doctor_id != a.doctor_id:
        d = _check_doctor(db, hospital, body.doctor_id)
        a.doctor_id = d.id if d else None
        changes.append(f"now with {_doc_name(d)}" if d else "doctor to be assigned")
    if "scheduled_at" in sent and body.scheduled_at and _naive_utc(body.scheduled_at) != a.scheduled_at:
        a.scheduled_at = _naive_utc(body.scheduled_at)
        if a.status == "waiting":  # moved to another time: back to booked
            a.status, a.token_number, a.checked_in_at = "scheduled", None, None
        changes.append(f"moved to {_when(a.scheduled_at)}")
    for f in ("department", "reason", "notes"):
        if f in sent:
            setattr(a, f, getattr(body, f))
    a.updated_date = _utcnow()
    if changes:
        _notify(db, a, "Appointment changed", f"{hospital.hospital_name}: " + "; ".join(changes) + ".")
    db.commit()
    action = "appointment.reassigned" if any(c.startswith(("now with", "doctor")) for c in changes) else \
        "appointment.rescheduled" if changes else "appointment.updated"
    write_audit(db, user_id=current.id, role=current.role, action=action, request=request,
                target_citizen_id=a.citizen_id)
    return _row(db, a)


@router.post("/{appt_id}/status", response_model=dict)
def set_status(
    appt_id: str,
    body: schemas.AppointmentStatus,
    request: Request,
    current: CurrentUser = Depends(AnyStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    a = _get(db, hospital, appt_id)
    now = action_time(request).replace(tzinfo=None)
    act = body.action
    allowed = {
        "check_in": ("scheduled",), "start": ("scheduled", "waiting"), "complete": ("waiting", "in_consultation"),
        "cancel": OPEN, "no_show": ("scheduled", "waiting"), "reopen": ("completed", "cancelled", "no_show"),
    }[act]
    if a.status not in allowed:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Can't do this while the appointment is {a.status.replace('_', ' ')}")
    if act in ("start", "complete") and current.role not in CLINICAL_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only doctors and nurses start or finish consultations")
    if act not in ("start", "complete") and not can(hospital, current.role, "queue.manage"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your hospital hasn't allowed your role to change the queue. Ask your hospital admin (Hospital setup).")
    if act == "check_in":
        a.status, a.checked_in_at = "waiting", now
        a.token_number = _next_token(db, hospital.id)
        _notify(db, a, "Checked in", f"{hospital.hospital_name}: your token is {a.token_number}.")
    elif act == "start":
        _, me = staff_hospital(db, current.id)
        if current.role == "doctor" and me and a.doctor_id != me.id:
            a.doctor_id = me.id  # the doctor who calls the patient in takes the appointment
        if not a.checked_in_at:
            a.checked_in_at = now
            a.token_number = a.token_number or _next_token(db, hospital.id)
        a.status, a.started_at = "in_consultation", now
    elif act == "complete":
        a.status, a.completed_at = "completed", now
    elif act == "cancel":
        a.status = "cancelled"
        a.notes = ((a.notes + "\n") if a.notes else "") + f"Cancelled: {body.note}" if body.note else a.notes
        _notify(db, a, "Appointment cancelled", f"{hospital.hospital_name}: your appointment on {_when(a.scheduled_at)} was cancelled.")
    elif act == "no_show":
        a.status = "no_show"
    elif act == "reopen":
        a.status, a.completed_at = ("waiting" if a.checked_in_at else "scheduled"), None
    a.updated_date = now
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action=f"appointment.{act}", request=request,
                target_citizen_id=a.citizen_id)
    return _row(db, a)


@router.get("/patient/{citizen_id}", response_model=list[dict])
def patient_appointments(
    citizen_id: str,
    current: CurrentUser = Depends(AnyStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """This patient's appointments at this hospital (for the front desk)."""
    rows = (db.query(Appointment).filter(Appointment.citizen_id == citizen_id, Appointment.hospital_id == hospital.id)
            .order_by(Appointment.scheduled_at.desc()).limit(30).all())
    cache: dict = {}
    return [_row(db, a, cache) for a in rows]


# --------------------------- The patient's side --------------------------- #
@citizen_router.get("/mine", response_model=dict)
def my_appointments(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Upcoming and recent appointments, and follow-up dates doctors have set."""
    rows = (db.query(Appointment).filter(Appointment.citizen_id == citizen.id)
            .order_by(Appointment.scheduled_at.desc()).limit(40).all())
    cache: dict = {}
    names: dict = {}

    def hname(hid):
        if hid not in names:
            h = db.get(Hospital, hid) if hid else None
            names[hid] = h.hospital_name if h else None
        return names[hid]

    out = []
    for a in rows:
        r = _row(db, a, cache)
        r.pop("notes", None)
        r["hospital_name"] = hname(a.hospital_id)
        out.append(r)
    today = _today_local()
    follow = []
    for v in db.query(Visit).filter(Visit.citizen_id == citizen.id, Visit.follow_up_date.isnot(None)):
        if v.follow_up_date >= today:
            follow.append({"date": v.follow_up_date, "hospital_name": hname(v.hospital_id),
                           "doctor": _doc_name(db.get(Doctor, v.doctor_id)) if v.doctor_id else None,
                           "reason": v.reason})
    for ad in db.query(Admission).filter(Admission.citizen_id == citizen.id, Admission.follow_up_date.isnot(None)):
        if ad.follow_up_date >= today:
            follow.append({"date": ad.follow_up_date, "hospital_name": hname(ad.hospital_id),
                           "doctor": _doc_name(db.get(Doctor, ad.doctor_id)) if ad.doctor_id else None,
                           "reason": f"After discharge: {ad.reason}"})
    follow.sort(key=lambda f: f["date"])
    return {"appointments": out, "follow_ups": follow}


@citizen_router.post("/mine/{appt_id}/cancel", response_model=schemas.MessageResponse)
def cancel_mine(appt_id: str, request: Request, citizen: Citizen = Depends(get_current_citizen),
                db: Session = Depends(get_db)):
    a = db.get(Appointment, appt_id)
    if not a or a.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Appointment not found")
    if a.status != "scheduled":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only a booked appointment that hasn't started can be cancelled")
    a.status = "cancelled"
    a.notes = ((a.notes + "\n") if a.notes else "") + "Cancelled by the patient"
    a.updated_date = _utcnow()
    db.commit()
    write_audit(db, user_id=citizen.user_id, role="citizen", action="appointment.cancelled_by_patient",
                request=request, target_citizen_id=citizen.id)
    return schemas.MessageResponse(message="Appointment cancelled")
