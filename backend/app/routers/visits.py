"""Clinical visits / encounters (SRS 20, 42, 43).

Each visit records date/time, reason ('what they came for') and description,
and optionally a note written in the hospital's own format (see note-templates),
a follow-up date and the queue appointment it came from. Hospital staff create
visits; citizens view their own visit history; hospital staff view a patient's
visit history; both can print a visit note on the hospital's letterhead.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .. import branding, care_access, schemas
from ..database import get_db
from ..deps import (action_time, CLINICAL_ROLES, require_active_staff, staff_hospital, staff_hospital_id, CurrentUser,
                    get_current_citizen, get_current_user, write_audit)
from ..models import (Allergy, Appointment, Citizen, Doctor, Hospital, NoteTemplate, Notification, Prescription,
                      PrescriptionItem, Visit, VitalSigns)

router = APIRouter(prefix="/api/v1/visits", tags=["visits"], dependencies=[Depends(require_active_staff)])


def note_rows(v: Visit) -> list[dict]:
    try:
        rows = json.loads(v.note_data) if v.note_data else []
        return [r for r in rows if isinstance(r, dict) and str(r.get("value") or "").strip()]
    except ValueError:
        return []


def _decorate(db: Session, v: Visit) -> schemas.VisitSchema:
    out = schemas.VisitSchema.model_validate(v)
    if v.hospital_id:
        h = db.get(Hospital, v.hospital_id)
        out.hospital_name = h.hospital_name if h else None
    if v.doctor_id:
        d = db.get(Doctor, v.doctor_id)
        out.doctor_name = f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None
    out.note = note_rows(v)
    return out


@router.post("", response_model=schemas.VisitSchema)
def create_visit(
    body: schemas.VisitCreate,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    if current.role not in CLINICAL_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only doctors, nurses and the hospital admin can record visits")
    citizen = db.get(Citizen, body.citizen_id)
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    hospital, doctor = staff_hospital(db, current.id)

    template = None
    if body.template_id:
        template = db.get(NoteTemplate, body.template_id)
        if not template or not hospital or template.hospital_id != hospital.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown visit-note format")
    note = [{"label": str(r.label)[:200], "value": str(r.value or "")[:5000]} for r in (body.note or [])][:60]
    reason = (body.reason or "").strip() or next((r["value"] for r in note if r["value"].strip()), "")[:255]
    if not reason:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add the reason for the visit")

    appt = None
    if body.appointment_id:
        appt = db.get(Appointment, body.appointment_id)
        if not appt or appt.citizen_id != citizen.id or not hospital or appt.hospital_id != hospital.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown appointment")

    visit = Visit(
        citizen_id=body.citizen_id,
        hospital_id=hospital.id if hospital else None,
        doctor_id=doctor.id if doctor else None,
        visit_type=body.visit_type,
        reason=reason,
        description=body.description,
        visit_date=body.visit_date or action_time(request),
        created_by_user_id=current.id,
        follow_up_date=body.follow_up_date,
        appointment_id=appt.id if appt else None,
        template_id=template.id if template else None,
        template_name=template.name if template else None,
        note_data=json.dumps(note) if note else None,
    )
    db.add(visit)
    if appt and appt.status in ("scheduled", "waiting", "in_consultation"):
        appt.status = "completed"
        appt.completed_at = action_time(request)
    msg = f"{body.visit_type} visit — {reason}"
    if body.follow_up_date:
        msg += f". Follow-up on {body.follow_up_date:%d %b %Y}"
    db.add(Notification(user_id=citizen.user_id, title="Visit recorded", message=msg, category="visit"))
    db.commit()
    db.refresh(visit)
    write_audit(db, user_id=current.id, role=current.role, action="visit.recorded",
                request=request, target_citizen_id=body.citizen_id)
    return _decorate(db, visit)


@router.post("/consult", response_model=dict)
def finish_consult(
    body: schemas.ConsultCreate,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Save a whole consultation at once: vitals, the visit note, the prescription and
    the follow-up, and close the queue appointment. All or nothing."""
    from .. import allergy_check, services
    if current.role not in CLINICAL_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only doctors, nurses and the hospital admin can record visits")
    citizen = db.get(Citizen, body.citizen_id)
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    hospital, doctor = staff_hospital(db, current.id)
    if not hospital:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Choose the hospital you are working at")
    meds = [m for m in body.medicines if (m.medicine_name or "").strip()]
    if meds and current.role not in ("doctor", "hospital_admin"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only doctors can prescribe medicines")
    complaint, diagnosis = (body.complaint or "").strip(), (body.diagnosis or "").strip()
    tests = [x.strip()[:200] for x in body.tests if x and x.strip()]
    if not (complaint or diagnosis):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add what brings the patient in, or the diagnosis")

    # Safety: every recorded allergy counts here, whichever hospital wrote it.
    allergies = [(a.allergen, a.severity) for a in db.query(Allergy).filter(Allergy.citizen_id == citizen.id)]
    found = [c for m in meds for c in allergy_check.clashes(m.medicine_name, allergies)]
    if found and not body.allergy_checked:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "message": "; ".join(f"{c['medicine']} may clash with the patient's {c['allergen']} allergy" for c in found),
            "allergy_clashes": found})

    appt = None
    if body.appointment_id:
        appt = db.get(Appointment, body.appointment_id)
        if not appt or appt.citizen_id != citizen.id or appt.hospital_id != hospital.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown appointment")
    when = action_time(request)

    if body.vitals:
        data = body.vitals.model_dump()
        if any(v not in (None, "") for k, v in data.items() if k != "sugar_type"):
            from .clinical import _actor_name
            db.add(VitalSigns(citizen_id=citizen.id, hospital_id=hospital.id, doctor_id=doctor.id if doctor else None,
                              appointment_id=appt.id if appt else None, recorded_by_user_id=current.id,
                              recorded_by_name=_actor_name(db, current, hospital, doctor),
                              recorded_at=when.replace(tzinfo=None), **data))

    rx = None
    if meds:
        rx = Prescription(prescription_number=services.gen_prescription_number(db), citizen_id=citizen.id,
                          doctor_id=doctor.id if doctor else None, hospital_id=hospital.id,
                          diagnosis=diagnosis or complaint, notes=(body.advice or None))
        for m in meds:
            rx.items.append(PrescriptionItem(medicine_name=m.medicine_name.strip(), dosage=m.dosage, frequency=m.frequency,
                                             duration=m.duration, instructions=m.instructions))
        db.add(rx)
        db.flush()

    note = [{"label": k, "value": v} for k, v in (
        ("Complaint", complaint), ("Diagnosis", diagnosis),
        ("Medicines", "; ".join(" ".join(p for p in (m.medicine_name, m.dosage, m.frequency, m.duration) if p) for m in meds)),
        ("Tests", ", ".join(tests)), ("Advice", (body.advice or "").strip())) if v]
    visit = Visit(citizen_id=citizen.id, hospital_id=hospital.id, doctor_id=doctor.id if doctor else None,
                  visit_type="OPD", reason=(diagnosis or complaint)[:255], description=complaint or None,
                  visit_date=when, created_by_user_id=current.id, follow_up_date=body.follow_up_date,
                  appointment_id=appt.id if appt else None, note_data=json.dumps(note))
    db.add(visit)
    if appt and appt.status in ("scheduled", "waiting", "in_consultation"):
        appt.status, appt.completed_at = "completed", when.replace(tzinfo=None)
    msg = f"Visit at {hospital.hospital_name}: {(diagnosis or complaint)[:120]}"
    if rx:
        msg += f". Prescription {rx.prescription_number} ({len(meds)} medicines)"
    if body.follow_up_date:
        msg += f". Come back on {body.follow_up_date:%d %b %Y}"
    db.add(Notification(user_id=citizen.user_id, title="Visit recorded", message=msg, category="visit"))
    db.commit()
    db.refresh(visit)
    write_audit(db, user_id=current.id, role=current.role, action="visit.consult_finished",
                request=request, target_citizen_id=citizen.id)
    return {"visit_id": visit.id, "prescription_id": rx.id if rx else None,
            "prescription_number": rx.prescription_number if rx else None}


@router.get("", response_model=list[schemas.VisitSchema])
def my_visits(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    visits = (
        db.query(Visit).filter(Visit.citizen_id == citizen.id)
        .order_by(Visit.visit_date.desc()).all()
    )
    return [_decorate(db, v) for v in visits]


@router.get("/patient/{citizen_id}", response_model=list[schemas.VisitSchema])
def patient_visits(
    citizen_id: str,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current.role not in (*CLINICAL_ROLES, "admin", "government"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not permitted")
    visits = (
        db.query(Visit).filter(Visit.citizen_id == citizen_id)
        .order_by(Visit.visit_date.desc()).all()
    )
    if current.role in CLINICAL_ROLES:
        # Other hospitals' visits only with the patient's consent.
        hospital_id = staff_hospital_id(db, current.id)
        full, shared = care_access.access(db, citizen_id, hospital_id)
        visits = [v for v in visits if care_access.can_see(v.hospital_id, hospital_id, full, v.id, shared)]
    return [_decorate(db, v) for v in visits]


def _age(dob) -> int | None:
    if not dob:
        return None
    t = datetime.now(timezone.utc).date()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


@router.get("/{visit_id}/print", response_model=dict)
def print_visit(
    visit_id: str,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Everything needed to print a visit note on the hospital's letterhead:
    the hospital, the patient, the doctor, that day's vitals and prescriptions."""
    v = db.get(Visit, visit_id)
    if not v:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Visit not found")
    citizen = db.get(Citizen, v.citizen_id)
    if current.role == "citizen":
        if not citizen or citizen.user_id != current.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Visit not found")
    elif current.role in CLINICAL_ROLES:
        hid = staff_hospital_id(db, current.id)
        full, shared = care_access.access(db, v.citizen_id, hid)
        if not care_access.can_see(v.hospital_id, hid, full, v.id, shared):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This visit is from another hospital. Ask the patient for access.")
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not permitted")

    h = db.get(Hospital, v.hospital_id) if v.hospital_id else None
    d = db.get(Doctor, v.doctor_id) if v.doctor_id else None
    day = v.visit_date.date()
    same_day = lambda dt: dt is not None and dt.date() == day  # noqa: E731
    vitals = [x for x in db.query(VitalSigns).filter(VitalSigns.citizen_id == v.citizen_id,
                                                     VitalSigns.hospital_id == v.hospital_id)
              if same_day(x.recorded_at)]
    vitals.sort(key=lambda x: x.recorded_at, reverse=True)
    rx = [p for p in db.query(Prescription).filter(Prescription.citizen_id == v.citizen_id,
                                                   Prescription.hospital_id == v.hospital_id)
          if same_day(p.prescription_date) and (not v.doctor_id or p.doctor_id == v.doctor_id)]
    write_audit(db, user_id=current.id, role=current.role, action="visit.printed",
                request=request, target_citizen_id=v.citizen_id)
    return {
        "hospital": {"name": h.hospital_name, "address": h.address, "city": h.city, "state": h.state,
                     "contact": h.contact_number, "email": h.email, "registration": h.registration_number,
                     "code": h.hospital_code, **branding.brand(h)} if h else None,
        "doctor": {"name": f"Dr. {d.first_name} {d.last_name or ''}".strip(), "qualification": d.qualification,
                   "specialization": d.specialization, "registration": d.registration_number} if d else None,
        "patient": {"name": f"{citizen.first_name} {citizen.last_name or ''}".strip(), "healthpass_id": citizen.healthpass_id,
                    "age": _age(citizen.dob), "gender": citizen.gender, "blood_group": citizen.blood_group} if citizen else None,
        "visit": {"id": v.id, "date": v.visit_date, "type": v.visit_type, "reason": v.reason,
                  "description": v.description, "format": v.template_name, "note": note_rows(v),
                  "follow_up_date": v.follow_up_date},
        "vitals": schemas.VitalsSchema.model_validate(vitals[0]).model_dump() if vitals else None,
        "prescriptions": [{"number": p.prescription_number, "diagnosis": p.diagnosis,
                           "items": [{"medicine_name": i.medicine_name, "dosage": i.dosage, "frequency": i.frequency,
                                      "duration": i.duration, "instructions": i.instructions} for i in p.items]}
                          for p in rx],
    }
