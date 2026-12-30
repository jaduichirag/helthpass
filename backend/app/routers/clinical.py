"""More clinical records: vitals, admission and discharge, referrals, and each
hospital's own visit-note formats.

Visibility follows the same consent rules as every other record: a hospital sees
what it wrote itself, and other hospitals' records only with the patient's
permission. A referral is also visible to the hospital it was sent to.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..deps import (action_time, CLINICAL_ROLES, HOSPITAL_ROLES, STAFF_TITLES, CurrentUser, get_current_hospital,
                    require_active_staff, require_roles, staff_hospital, staff_member, write_audit)
from ..hospital_setup import allowed, needs_feature
from ..models import (Admission, Citizen, Doctor, DoctorAffiliation, Hospital, NoteTemplate, Notification,
                      Referral, VitalSigns)

router = APIRouter(prefix="/api/v1/hospitals", tags=["clinical"], dependencies=[Depends(require_active_staff)])

Clinical = require_roles(*CLINICAL_ROLES)
Prescriber = require_roles("doctor", "hospital_admin")
Admin = require_roles("hospital_admin")
AnyStaff = require_roles(*HOSPITAL_ROLES)


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _citizen(db: Session, citizen_id: str) -> Citizen:
    c = db.get(Citizen, citizen_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    return c


def _notify(db: Session, c: Citizen, title: str, message: str, category: str = "record"):
    db.add(Notification(user_id=c.user_id, title=title, message=message, category=category))


def _actor_name(db: Session, current: CurrentUser, hospital: Hospital, doctor: Doctor | None) -> str:
    if doctor:
        return f"Dr. {doctor.first_name} {doctor.last_name or ''}".strip()
    if current.role in STAFF_TITLES:
        m = staff_member(db, current.id)
        if m:
            return f"{STAFF_TITLES[current.role]} {m.first_name} {m.last_name or ''}".strip()
    return hospital.hospital_name


def _doc_name(db: Session, did: str | None) -> str | None:
    d = db.get(Doctor, did) if did else None
    return f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None


def _patient(db: Session, cid: str) -> dict | None:
    c = db.get(Citizen, cid)
    return {"citizen_id": c.id, "name": f"{c.first_name} {c.last_name or ''}".strip(),
            "healthpass_id": c.healthpass_id} if c else None


# --------------------------- Vitals --------------------------- #
@router.post("/vitals", response_model=schemas.VitalsSchema)
def record_vitals(
    body: schemas.VitalsCreate,
    request: Request,
    current: CurrentUser = Depends(allowed("records.vitals")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    c = _citizen(db, body.citizen_id)
    data = body.model_dump(exclude={"citizen_id", "appointment_id"})
    if not any(v not in (None, "") for k, v in data.items() if k not in ("notes", "sugar_type")):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter at least one reading")
    _, doctor = staff_hospital(db, current.id)
    v = VitalSigns(citizen_id=c.id, hospital_id=hospital.id, doctor_id=doctor.id if doctor else None,
                   appointment_id=body.appointment_id, recorded_by_user_id=current.id,
                   recorded_by_name=_actor_name(db, current, hospital, doctor),
                   recorded_at=action_time(request).replace(tzinfo=None), **data)
    db.add(v)
    db.commit()
    db.refresh(v)
    write_audit(db, user_id=current.id, role=current.role, action="record.vitals.created",
                request=request, target_citizen_id=c.id)
    return v


# --------------------------- Admission & discharge --------------------------- #
def _adm_row(db: Session, a: Admission) -> dict:
    from .beds import moves_for
    return {**schemas.AdmissionSchema.model_validate(a).model_dump(), "patient": _patient(db, a.citizen_id),
            "doctor_name": _doc_name(db, a.doctor_id), "bed_moves": moves_for(db, a.id)}


@router.post("/admissions", dependencies=[Depends(needs_feature("inpatients"))], response_model=dict)
def admit(
    body: schemas.AdmissionCreate,
    request: Request,
    current: CurrentUser = Depends(Prescriber),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    c = _citizen(db, body.citizen_id)
    if db.query(Admission).filter(Admission.citizen_id == c.id, Admission.hospital_id == hospital.id,
                                  Admission.status == "admitted").first():
        raise HTTPException(status.HTTP_409_CONFLICT, "This patient is already admitted here")
    _, doctor = staff_hospital(db, current.id)
    doctor_id = body.doctor_id or (doctor.id if doctor else None)
    a = Admission(citizen_id=c.id, hospital_id=hospital.id, doctor_id=doctor_id, reason=body.reason,
                  ward=body.ward, bed=body.bed, admitted_at=body.admitted_at or _now(),
                  created_by_user_id=current.id)
    db.add(a)
    if body.bed_id:
        from .beds import take_bed
        db.flush()
        take_bed(db, hospital, a, body.bed_id, current=current, requested_by="doctor", reason="Admitted")
    _notify(db, c, "Admitted", f"{hospital.hospital_name}: admitted for {body.reason}"
            + (f", {body.ward}" if body.ward else "") + (f" bed {body.bed}" if body.bed else "") + ".")
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="record.admission.created",
                request=request, target_citizen_id=c.id)
    return _adm_row(db, a)


@router.put("/admissions/{admission_id}/discharge", dependencies=[Depends(needs_feature("inpatients"))], response_model=dict)
def discharge(
    admission_id: str,
    body: schemas.DischargeBody,
    request: Request,
    current: CurrentUser = Depends(Prescriber),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    a = db.get(Admission, admission_id)
    if not a or a.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admission not found")
    if a.status != "admitted":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Already discharged")
    a.status, a.discharged_at = "discharged", _now()
    a.discharge_condition, a.discharge_summary = body.discharge_condition, body.discharge_summary
    a.discharge_advice, a.follow_up_date = body.discharge_advice, body.follow_up_date
    a.warning_signs = (body.warning_signs or "").strip() or None
    from .beds import free_bed
    free_bed(db, hospital, a)
    c = db.get(Citizen, a.citizen_id)
    if c:
        _notify(db, c, "Discharged", f"{hospital.hospital_name}: discharge summary added"
                + (f". Follow-up on {body.follow_up_date:%d %b %Y}" if body.follow_up_date else "") + ".")
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="record.admission.discharged",
                request=request, target_citizen_id=a.citizen_id)
    return _adm_row(db, a)


@router.get("/admissions", dependencies=[Depends(needs_feature("inpatients"))], response_model=list[dict])
def list_admissions(
    state: str = "admitted",
    current: CurrentUser = Depends(Clinical),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """In-patients now (state=admitted) or recent discharges (state=discharged)."""
    q = db.query(Admission).filter(Admission.hospital_id == hospital.id)
    if state == "discharged":
        q = q.filter(Admission.status == "discharged").order_by(Admission.discharged_at.desc()).limit(100)
    else:
        q = q.filter(Admission.status == "admitted").order_by(Admission.admitted_at)
    return [_adm_row(db, a) for a in q.all()]


# --------------------------- Referrals --------------------------- #
def _ref_row(db: Session, r: Referral, viewer: Hospital) -> dict:
    src = db.get(Hospital, r.hospital_id) if r.hospital_id else None
    return {**schemas.ReferralSchema.model_validate(r).model_dump(), "patient": _patient(db, r.citizen_id),
            "from_hospital": src.hospital_name if src else None, "doctor_name": _doc_name(db, r.doctor_id),
            "direction": "out" if r.hospital_id == viewer.id else "in"}


@router.get("/referral-targets", dependencies=[Depends(needs_feature("referrals"))], response_model=list[dict])
def referral_targets(
    q: str = "",
    current: CurrentUser = Depends(Clinical),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """Approved hospitals on CareMyBit to refer to (name or city, 2+ letters)."""
    q = q.strip().replace("%", "").replace("_", "")
    if len(q) < 2:
        return []
    rows = (db.query(Hospital).filter(Hospital.status == "approved", Hospital.id != hospital.id,
                                      (Hospital.hospital_name.ilike(f"%{q}%")) | (Hospital.city.ilike(f"{q}%")))
            .limit(8).all())
    return [{"id": h.id, "name": h.hospital_name, "city": h.city} for h in rows]


@router.post("/referrals", dependencies=[Depends(needs_feature("referrals"))], response_model=dict)
def refer(
    body: schemas.ReferralCreate,
    request: Request,
    current: CurrentUser = Depends(Prescriber),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    c = _citizen(db, body.citizen_id)
    to_name = (body.to_name or "").strip()
    if body.to_hospital_id:
        target = db.get(Hospital, body.to_hospital_id)
        if not target or target.status != "approved":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown hospital")
        to_name = target.hospital_name
    if not to_name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Say where the patient is referred to")
    _, doctor = staff_hospital(db, current.id)
    r = Referral(citizen_id=c.id, hospital_id=hospital.id, doctor_id=doctor.id if doctor else None,
                 to_hospital_id=body.to_hospital_id, to_name=to_name, to_department=body.to_department,
                 to_doctor=body.to_doctor, reason=body.reason, urgency=body.urgency, created_by_user_id=current.id)
    db.add(r)
    _notify(db, c, "Referral", f"{hospital.hospital_name} referred you to {to_name}"
            + (f" ({body.to_department})" if body.to_department else "") + ".")
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="record.referral.created",
                request=request, target_citizen_id=c.id)
    return _ref_row(db, r, hospital)


@router.get("/referrals", dependencies=[Depends(needs_feature("referrals"))], response_model=list[dict])
def list_referrals(
    direction: str = "out",
    current: CurrentUser = Depends(Clinical),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    col = Referral.to_hospital_id if direction == "in" else Referral.hospital_id
    rows = db.query(Referral).filter(col == hospital.id).order_by(Referral.created_date.desc()).limit(200).all()
    return [_ref_row(db, r, hospital) for r in rows]


@router.put("/referrals/{referral_id}/{state}", dependencies=[Depends(needs_feature("referrals"))], response_model=dict)
def referral_state(
    referral_id: str,
    state: str,
    request: Request,
    current: CurrentUser = Depends(Clinical),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    r = db.get(Referral, referral_id)
    if not r or hospital.id not in (r.hospital_id, r.to_hospital_id) or state not in ("seen", "closed"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Referral not found")
    if state == "seen" and r.to_hospital_id != hospital.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only the receiving hospital marks a referral seen")
    r.status = state
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action=f"referral.{state}", request=request,
                target_citizen_id=r.citizen_id)
    return _ref_row(db, r, hospital)


# --------------------------- Visit-note formats --------------------------- #
STARTERS = [
    ("General OPD (SOAP)", None, [
        {"label": "Chief complaint", "type": "text", "required": True},
        {"label": "History of present illness", "type": "textarea"},
        {"label": "Examination findings", "type": "textarea"},
        {"label": "Provisional diagnosis", "type": "text"},
        {"label": "Investigations advised", "type": "textarea"},
        {"label": "Plan & advice", "type": "textarea"},
    ]),
    ("Follow-up visit", None, [
        {"label": "Reason for follow-up", "type": "text", "required": True},
        {"label": "Progress since last visit", "type": "select", "options": ["Better", "Same", "Worse"]},
        {"label": "Taking medicines as advised", "type": "checkbox"},
        {"label": "Findings", "type": "textarea"},
        {"label": "Changes to treatment", "type": "textarea"},
    ]),
    ("Antenatal check-up", "Obstetrics & Gynaecology", [
        {"label": "Reason for visit", "type": "text", "required": True},
        {"label": "Weeks of pregnancy", "type": "number", "unit": "weeks"},
        {"label": "Fundal height", "type": "number", "unit": "cm"},
        {"label": "Foetal heart rate", "type": "number", "unit": "bpm"},
        {"label": "Oedema", "type": "select", "options": ["None", "Mild", "Moderate", "Severe"]},
        {"label": "Complaints & findings", "type": "textarea"},
        {"label": "Advice", "type": "textarea"},
    ]),
]


def _tpl_row(t: NoteTemplate) -> dict:
    try:
        fields = json.loads(t.fields or "[]")
    except ValueError:
        fields = []
    return {"id": t.id, "name": t.name, "department": t.department, "fields": fields,
            "is_default": bool(t.is_default), "status": t.status, "updated_date": t.updated_date or t.created_date}


def _set_default(db: Session, hospital: Hospital, keep: NoteTemplate):
    for t in db.query(NoteTemplate).filter(NoteTemplate.hospital_id == hospital.id, NoteTemplate.id != keep.id):
        t.is_default = False


@router.get("/note-templates", response_model=list[dict])
def list_templates(
    current: CurrentUser = Depends(Clinical),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    rows = (db.query(NoteTemplate).filter(NoteTemplate.hospital_id == hospital.id, NoteTemplate.status == "active")
            .order_by(NoteTemplate.created_date).all())
    rows.sort(key=lambda t: not t.is_default)
    return [_tpl_row(t) for t in rows]


@router.post("/note-templates", dependencies=[Depends(needs_feature("note_formats"))], response_model=dict)
def create_template(
    body: schemas.NoteTemplateBody,
    request: Request,
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    t = NoteTemplate(hospital_id=hospital.id, name=body.name, department=body.department,
                     fields=json.dumps([f.model_dump(exclude_none=True) for f in body.fields]),
                     is_default=body.is_default)
    db.add(t)
    db.flush()
    if body.is_default:
        _set_default(db, hospital, t)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="note_template.saved", request=request)
    return _tpl_row(t)


@router.post("/note-templates/starters", dependencies=[Depends(needs_feature("note_formats"))], response_model=list[dict])
def add_starters(
    request: Request,
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """Add ready-made formats (general OPD, follow-up, antenatal) to edit from."""
    have = {t.name for t in db.query(NoteTemplate).filter(NoteTemplate.hospital_id == hospital.id,
                                                          NoteTemplate.status == "active")}
    any_default = db.query(NoteTemplate).filter(NoteTemplate.hospital_id == hospital.id,
                                                NoteTemplate.status == "active", NoteTemplate.is_default.is_(True)).first()
    for i, (name, dept, fields) in enumerate(STARTERS):
        if name not in have:
            db.add(NoteTemplate(hospital_id=hospital.id, name=name, department=dept, fields=json.dumps(fields),
                                is_default=(i == 0 and not any_default)))
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="note_template.saved", request=request)
    return list_templates(current, hospital, db)


@router.put("/note-templates/{template_id}", dependencies=[Depends(needs_feature("note_formats"))], response_model=dict)
def update_template(
    template_id: str,
    body: schemas.NoteTemplateBody,
    request: Request,
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    t = db.get(NoteTemplate, template_id)
    if not t or t.hospital_id != hospital.id or t.status != "active":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Format not found")
    t.name, t.department, t.is_default = body.name, body.department, body.is_default
    t.fields = json.dumps([f.model_dump(exclude_none=True) for f in body.fields])
    t.updated_date = _now()
    if body.is_default:
        _set_default(db, hospital, t)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="note_template.saved", request=request)
    return _tpl_row(t)


@router.delete("/note-templates/{template_id}", dependencies=[Depends(needs_feature("note_formats"))], response_model=schemas.MessageResponse)
def archive_template(
    template_id: str,
    request: Request,
    current: CurrentUser = Depends(Admin),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """Remove a format from use. Notes already written with it keep their content."""
    t = db.get(NoteTemplate, template_id)
    if not t or t.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Format not found")
    t.status, t.is_default = "archived", False
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="note_template.archived", request=request)
    return schemas.MessageResponse(message="Format removed")
