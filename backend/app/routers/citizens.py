"""Citizen portal APIs: profile, address, emergency, family, notifications, logs,
unified timeline and downloadable health card."""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from .. import familycare
from ..contact import clean_optional_mobile
from .. import schemas, services
from ..database import get_db
from ..deps import actor_names, CurrentUser, get_current_citizen, get_current_user, write_audit
from ..models import User as User
from ..models import (
    CitizenPhoto,
    ImagingStudy,
    Address,
    Admission,
    Allergy,
    AuditLog,
    Certificate,
    Citizen,
    Disease,
    Doctor,
    Document,
    EmergencyContact,
    FamilyMember,
    Hospital,
    Notification,
    Prescription,
    Referral,
    Report,
    Surgery,
    Vaccination,
    Visit,
    VitalSigns,
)

router = APIRouter(prefix="/api/v1/citizens", tags=["citizens"])


def _age(dob: date | None) -> int | None:
    if not dob:
        return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


@router.get("/profile", response_model=schemas.CitizenProfile)
def get_profile(citizen: Citizen = Depends(get_current_citizen)):
    return citizen


@router.put("/profile", response_model=schemas.CitizenProfile)
def update_profile(
    body: schemas.CitizenProfileUpdate,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
):
    for field in ("first_name", "last_name", "dob", "gender", "blood_group", "organ_donor", "insurance_info"):
        val = getattr(body, field)
        if val is not None:
            setattr(citizen, field, val)
    if body.address:
        addr = db.query(Address).filter(Address.citizen_id == citizen.id).first()
        if not addr:
            addr = Address(citizen_id=citizen.id)
            db.add(addr)
        for f in ("country", "state", "city", "pincode", "address_line1", "address_line2"):
            v = getattr(body.address, f)
            if v is not None:
                setattr(addr, f, v)
    db.commit()
    db.refresh(citizen)
    return citizen


@router.get("/healthpass-id", response_model=dict)
def get_healthpass_id(citizen: Citizen = Depends(get_current_citizen)):
    return {"healthpass_id": citizen.healthpass_id}


@router.get("/qr", response_model=dict)
def get_citizen_qr(citizen: Citizen = Depends(get_current_citizen)):
    payload = f"{services.CARD_QR_PREFIX}{citizen.healthpass_id}"
    return {"healthpass_id": citizen.healthpass_id, "payload": payload, "qr_image": services.qr_png_base64(payload)}


def _care_notices(db: Session, citizen: Citizen) -> None:
    try:
        familycare.refresh_notices(db, db.get(User, citizen.user_id))
    except Exception:  # reminders must never stop the dashboard loading
        db.rollback()


def _stay_bill(db: Session, a: Admission) -> dict | None:
    """The bill so far for a hospital stay, and what insurance may pay of it (worked out with the
    policy's rules, the same way the claim screens do)."""
    from datetime import timedelta
    from .. import insurance as ins
    from ..models import Bill, Claim, InsurancePolicy
    # From admission (an advance taken at the desk can come a little before) to just after discharge.
    since = a.admitted_at - timedelta(hours=2) if a.admitted_at else None
    q = db.query(Bill).filter(Bill.citizen_id == a.citizen_id, Bill.hospital_id == a.hospital_id, Bill.status != "cancelled")
    if since:
        q = q.filter(Bill.created_at >= since)
    if a.discharged_at:
        q = q.filter(Bill.created_at <= a.discharged_at + timedelta(days=2))
    bills = q.order_by(Bill.created_at.desc()).all()
    claims = (db.query(Claim).filter(Claim.citizen_id == a.citizen_id, Claim.hospital_id == a.hospital_id,
                                     Claim.status.notin_(("rejected", "cancelled")))
              .order_by(Claim.created_at.desc()).all())
    claim = next((c for c in claims if c.admission_id == a.id), None) or next(
        (c for c in claims if since and c.created_at >= since), None)
    if not bills and not claim:
        return None
    total = sum(b.total_paise for b in bills)
    paid = sum(b.paid_paise for b in bills)
    row = {"total": ins.r(total), "paid": ins.r(paid), "due": ins.r(max(0, total - paid)), "bills": len(bills),
           "insurer": None}
    if claim:
        pol = db.get(InsurancePolicy, claim.policy_id)
        bill = db.get(Bill, claim.bill_id) if claim.bill_id else (bills[0] if bills else None)
        b = ins.breakdown(db, claim, pol, bill)
        insurer = b["insurer_pays"]
        base = total if bills else (b["total"] * 100)
        row["insurer"] = {"name": claim.insurer_name, "claim_id": claim.id, "status": claim.status,
                          "pays": insurer, "settled": claim.settled_paise is not None,
                          "you_pay": ins.r(max(0, round(base - insurer * 100))),
                          "from_estimate": not bills}
    return row


def _discharge_meds(db: Session, a: Admission) -> list[dict]:
    """Medicines from the last prescription written at this hospital during the stay (the discharge medicines)."""
    from datetime import timedelta
    q = db.query(Prescription).filter(Prescription.citizen_id == a.citizen_id, Prescription.hospital_id == a.hospital_id,
                                      Prescription.import_batch_id.is_(None))  # old records are never discharge medicines
    if a.admitted_at:
        q = q.filter(Prescription.prescription_date >= a.admitted_at - timedelta(hours=6))
    if a.discharged_at:
        q = q.filter(Prescription.prescription_date <= a.discharged_at + timedelta(hours=12))
    rx = q.order_by(Prescription.prescription_date.desc()).first()
    if not rx:
        return []
    return [{"name": i.medicine_name, "dosage": i.dosage, "frequency": i.frequency, "duration": i.duration,
             "instructions": i.instructions} for i in rx.items]


@router.get("/lab-trends", response_model=dict)
def lab_trends(person: str | None = None, citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """How each test has changed over time, for me or someone I look after."""
    from .. import labtrends
    people = familycare.cared_for(db, citizen)
    c = next((c for c, _ in people if c.id == person), None) if person else citizen
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Person not found")
    return {"person": {"id": c.id, "name": c.first_name, "relation": next(r for p, r in people if p.id == c.id)},
            "people": [{"id": p.id, "name": p.first_name, "relation": r} for p, r in people],
            "tests": labtrends.overview(db, c)}


@router.get("/lab-reports/recent", response_model=list)
def recent_lab_reports(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Lab reports with results from the last 14 days (me, or someone I look after), for Home."""
    from datetime import timedelta
    from .. import labguide
    from ..models import LabResult
    from .. import labtrends
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=14)
    out = []
    for c, rel in familycare.cared_for(db, citizen):
        series = None
        for r in (db.query(Report).filter(Report.citizen_id == c.id, Report.report_date >= since,
                                         Report.import_batch_id.is_(None))  # an old report isn't news
                  .order_by(Report.report_date.desc()).limit(5)):
            res = [labguide.explain(x.test_name, x.value, x.unit, x.ref_low, x.ref_high, c.gender)
                   for x in db.query(LabResult).filter(LabResult.report_id == r.id).order_by(LabResult.sort)]
            if not res:
                continue
            series = series if series is not None else labtrends.points(db, c)
            labtrends.attach(series, r.id, res)
            off = [x for x in res if x["status"] not in ("normal", "unknown")]
            out.append({"id": r.id, "citizen_id": c.id, "name": c.first_name, "relation": rel, "type": r.report_type,
                        "date": r.report_date.isoformat(), "hospital": _hosp_name(db, r.hospital_id),
                        "total": len(res), "off": len(off), "flagged": off,
                        "trends": sum(1 for x in res if x.get("trend"))})
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


@router.get("/refills", response_model=list)
def refills_due(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Regular medicines (mine or my family's) that run out in the next few days, or just ran out."""
    from .. import refills
    return refills.due(db, citizen)


@router.post("/refills/{item_id}", response_model=dict)
def refill_answer(item_id: str, body: schemas.RefillAnswer, citizen: Citizen = Depends(get_current_citizen),
                  db: Session = Depends(get_db)):
    from .. import refills
    out = refills.answer(db, citizen, item_id, body.action, body.days)
    if not out:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Medicine not found")
    return out


@router.get("/discharged", response_model=list)
def discharged(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Recent hospital stays that ended (me, or someone I look after): medicines, follow-up and warning signs."""
    from datetime import timedelta
    from ..models import Hospital
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    today = familycare.today_ist()
    out = []
    for c, rel in familycare.cared_for(db, citizen):
        for a in (db.query(Admission).filter(Admission.citizen_id == c.id, Admission.status == "discharged",
                                             Admission.discharged_at >= now - timedelta(days=45))
                  .order_by(Admission.discharged_at.desc())):
            recent = a.discharged_at >= now - timedelta(days=14)
            follow = a.follow_up_date and a.follow_up_date >= today
            if not (recent or follow):
                continue
            h = db.get(Hospital, a.hospital_id) if a.hospital_id else None
            out.append({"id": a.id, "citizen_id": c.id, "name": c.first_name, "relation": rel,
                        "hospital": h.hospital_name if h else None, "hospital_phone": h.contact_number if h else None,
                        "doctor": _doc_name(db, a.doctor_id), "reason": a.reason,
                        "admitted_at": a.admitted_at.isoformat() if a.admitted_at else None,
                        "discharged_at": a.discharged_at.isoformat(), "condition": a.discharge_condition,
                        "summary": a.discharge_summary, "advice": a.discharge_advice,
                        "warning_signs": a.warning_signs,
                        "follow_up_date": a.follow_up_date.isoformat() if a.follow_up_date else None,
                        "follow_up_in_days": (a.follow_up_date - today).days if a.follow_up_date else None,
                        "medicines": _discharge_meds(db, a), "bill": _stay_bill(db, a)})
    return out


@router.get("/admitted", response_model=list)
def admitted(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Who is in hospital right now (me, or someone I look after), and in which bed."""
    from ..models import Bed, Ward
    out = []
    for c, rel in familycare.cared_for(db, citizen):
        for a in (db.query(Admission).filter(Admission.citizen_id == c.id, Admission.status == "admitted")
                  .order_by(Admission.admitted_at.desc())):
            b = db.get(Bed, a.bed_id) if a.bed_id else None
            w = db.get(Ward, b.ward_id) if b else None
            out.append({"bill": _stay_bill(db, a),
                        "id": a.id, "citizen_id": c.id, "name": c.first_name, "relation": rel,
                        "hospital": _hosp_name(db, a.hospital_id), "doctor": _doc_name(db, a.doctor_id),
                        "reason": a.reason, "admitted_at": a.admitted_at.isoformat() if a.admitted_at else None,
                        "ward": (w.name if w else a.ward), "bed": (b.label if b else a.bed),
                        "room": b.room if b else None, "floor": w.floor if w else None})
    return out


@router.get("/dashboard", response_model=dict)
def dashboard(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    _care_notices(db, citizen)
    active_diseases = db.query(Disease).filter(Disease.citizen_id == citizen.id, Disease.status == "active").all()
    recent_rx = (
        db.query(Prescription)
        .filter(Prescription.citizen_id == citizen.id, Prescription.import_batch_id.is_(None))
        .order_by(Prescription.prescription_date.desc())
        .limit(5)
        .all()
    )
    emergency_complete = bool(
        citizen.blood_group
        and db.query(EmergencyContact).filter(EmergencyContact.citizen_id == citizen.id).first()
    )
    return {
        "profile": {
            "name": f"{citizen.first_name} {citizen.last_name or ''}".strip(),
            "age": _age(citizen.dob),
            "gender": citizen.gender,
            "blood_group": citizen.blood_group,
            "healthpass_id": citizen.healthpass_id,
        },
        "active_diseases": [d.disease_name for d in active_diseases],
        "recent_prescriptions": [
            {"number": r.prescription_number, "date": r.prescription_date} for r in recent_rx
        ],
        "emergency_profile_complete": emergency_complete,
    }


# --------------------------- Emergency profile --------------------------- #
@router.get("/emergency-profile", response_model=schemas.EmergencyProfile)
def emergency_profile(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    allergies = [a.allergen for a in db.query(Allergy).filter(Allergy.citizen_id == citizen.id)]
    diseases = [
        d.disease_name
        for d in db.query(Disease).filter(Disease.citizen_id == citizen.id, Disease.status == "active")
    ]
    contacts = db.query(EmergencyContact).filter(EmergencyContact.citizen_id == citizen.id).all()
    return schemas.EmergencyProfile(
        blood_group=citizen.blood_group,
        allergies=allergies,
        critical_diseases=diseases,
        current_medications=[],
        organ_donor=citizen.organ_donor,
        insurance_info=citizen.insurance_info,
        emergency_contacts=contacts,
    )


@router.post("/emergency-contacts", response_model=schemas.EmergencyContactSchema)
def add_emergency_contact(
    body: schemas.EmergencyContactSchema,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
):
    contact = EmergencyContact(
        citizen_id=citizen.id,
        name=body.name,
        relationship_type=body.relationship_type,
        mobile_number=clean_optional_mobile(body.mobile_number),
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return contact


@router.delete("/emergency-contacts/{contact_id}", response_model=schemas.MessageResponse)
def delete_emergency_contact(
    contact_id: str, citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)
):
    contact = db.get(EmergencyContact, contact_id)
    if not contact or contact.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contact not found")
    db.delete(contact)
    db.commit()
    return schemas.MessageResponse(message="Contact removed")


# --------------------------- Family members --------------------------- #
@router.get("/family", response_model=list[schemas.FamilyMemberSchema])
def list_family(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return db.query(FamilyMember).filter(FamilyMember.citizen_id == citizen.id).all()


@router.post("/family", response_model=schemas.FamilyMemberSchema)
def add_family(
    body: schemas.FamilyMemberSchema,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
):
    fm = FamilyMember(
        citizen_id=citizen.id,
        member_healthpass_id=body.member_healthpass_id,
        name=body.name,
        relationship_type=body.relationship_type,
        access_granted=body.access_granted,
    )
    db.add(fm)
    db.commit()
    db.refresh(fm)
    return fm


@router.delete("/family/{member_id}", response_model=schemas.MessageResponse)
def remove_family(member_id: str, citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    fm = db.get(FamilyMember, member_id)
    if not fm or fm.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Family member not found")
    db.delete(fm)
    db.commit()
    return schemas.MessageResponse(message="Family member removed")


# --------------------------- Notifications & access logs --------------------------- #
@router.get("/notifications", response_model=list[schemas.NotificationSchema])
def notifications(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        familycare.refresh_notices(db, current.user)
    except Exception:  # reminders must never stop the notifications list loading
        db.rollback()
    return (
        db.query(Notification)
        .filter(Notification.user_id == current.id)
        .order_by(Notification.created_date.desc())
        .limit(100)
        .all()
    )


@router.put("/notifications/{notification_id}/read", response_model=schemas.MessageResponse)
def mark_read(notification_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if not n or n.user_id != current.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    n.status = "read"
    db.commit()
    return schemas.MessageResponse(message="Marked read")


@router.get("/access-logs", response_model=list[schemas.AuditLogSchema])
def access_logs(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Who accessed this citizen's data (transparency, SRS 33)."""
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.target_citizen_id == citizen.id)
        .order_by(AuditLog.created_date.desc())
        .limit(200)
        .all()
    )
    names = actor_names(db, logs)
    out = []
    for l in logs:
        row = schemas.AuditLogSchema.model_validate(l)
        row.actor_name = "You" if l.user_id == citizen.user_id else names.get(l.user_id)
        out.append(row)
    return out


def _hosp_name(db, hid):
    h = db.get(Hospital, hid) if hid else None
    return h.hospital_name if h else None


def _doc_name(db, did):
    d = db.get(Doctor, did) if did else None
    return f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None


def vitals_line(x) -> str:
    parts = []
    if x.bp_systolic and x.bp_diastolic:
        parts.append(f"BP {x.bp_systolic}/{x.bp_diastolic}")
    for val, fmt in ((x.pulse, "Pulse {}"), (x.temperature_f, "Temp {}°F"), (x.spo2, "SpO₂ {}%"),
                     (x.resp_rate, "Resp {}/min"), (x.weight_kg, "Weight {} kg"), (x.height_cm, "Height {} cm")):
        if val is not None:
            parts.append(fmt.format(f"{val:g}" if isinstance(val, float) else val))
    if x.blood_sugar is not None:
        parts.append(f"Sugar {x.blood_sugar} mg/dL" + (f" ({x.sugar_type})" if x.sugar_type else ""))
    return " · ".join(parts)


def _doc_title(doc: Document) -> str:
    """"Lab report: CBC", but not "Discharge summary: Discharge summary"."""
    name = doc.title or doc.filename
    return name if doc.category.lower() in name.lower() else f"{doc.category}: {name}"


@router.get("/timeline", response_model=list[schemas.TimelineEntry])
def timeline(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Unified, dated medical history — visits, prescriptions, surgeries,
    reports, diagnoses, certificates and documents."""
    return timeline_entries(db, citizen)


def timeline_entries(db: Session, citizen: Citizen) -> list[schemas.TimelineEntry]:
    entries: list[schemas.TimelineEntry] = []
    from .visits import note_rows
    for v in db.query(Visit).filter(Visit.citizen_id == citizen.id):
        details = note_rows(v)
        if v.follow_up_date:
            details = details + [{"label": "Follow-up", "value": f"{v.follow_up_date:%d %b %Y}"}]
        entries.append(schemas.TimelineEntry(
            kind="visit", title=f"{v.visit_type} visit — {v.reason}",
            description=v.description, date=v.visit_date, details=details or None, printable=True,
            hospital=_hosp_name(db, v.hospital_id), doctor=_doc_name(db, v.doctor_id), ref_id=v.id, imported=bool(v.import_batch_id)))
    for x in db.query(VitalSigns).filter(VitalSigns.citizen_id == citizen.id):
        entries.append(schemas.TimelineEntry(
            kind="vitals", title="Vitals recorded", description=vitals_line(x), date=x.recorded_at,
            hospital=_hosp_name(db, x.hospital_id), doctor=x.recorded_by_name, ref_id=x.id))
    for a in db.query(Admission).filter(Admission.citizen_id == citizen.id):
        where = ", ".join(p for p in (a.ward, f"bed {a.bed}" if a.bed else None) if p)
        entries.append(schemas.TimelineEntry(
            kind="admission", title=f"Admitted — {a.reason}", description=where or None, date=a.admitted_at,
            hospital=_hosp_name(db, a.hospital_id), doctor=_doc_name(db, a.doctor_id), ref_id=a.id))
        if a.status == "discharged" and a.discharged_at:
            det = [{"label": k, "value": val} for k, val in (
                ("Condition at discharge", a.discharge_condition), ("Summary", a.discharge_summary),
                ("Advice", a.discharge_advice),
                ("Follow-up", f"{a.follow_up_date:%d %b %Y}" if a.follow_up_date else None)) if val]
            entries.append(schemas.TimelineEntry(
                kind="discharge", title=f"Discharged — {a.reason}", details=det or None, date=a.discharged_at,
                hospital=_hosp_name(db, a.hospital_id), doctor=_doc_name(db, a.doctor_id), ref_id=a.id))
    for r in db.query(Referral).filter(Referral.citizen_id == citizen.id):
        entries.append(schemas.TimelineEntry(
            kind="referral", title=f"Referred to {r.to_name}" + (f" · {r.to_department}" if r.to_department else ""),
            description=r.reason + (f" ({r.urgency})" if r.urgency != "routine" else ""), date=r.created_date,
            hospital=_hosp_name(db, r.hospital_id), doctor=_doc_name(db, r.doctor_id), ref_id=r.id))
    for p in db.query(Prescription).filter(Prescription.citizen_id == citizen.id):
        meds = ", ".join(i.medicine_name for i in p.items)
        entries.append(schemas.TimelineEntry(
            kind="prescription", title=f"Prescription {p.prescription_number}",
            description=(p.diagnosis or "") + (f" — {meds}" if meds else ""), date=p.prescription_date,
            hospital=_hosp_name(db, p.hospital_id), doctor=_doc_name(db, p.doctor_id), ref_id=p.id, imported=bool(p.import_batch_id),
            items=[{"medicine": i.medicine_name, "dosage": i.dosage, "frequency": i.frequency,
                    "duration": i.duration, "instructions": i.instructions} for i in p.items] or None))
    for s in db.query(Surgery).filter(Surgery.citizen_id == citizen.id):
        entries.append(schemas.TimelineEntry(
            kind="surgery", title=s.surgery_name, description=s.outcome,
            date=s.surgery_date, hospital=_hosp_name(db, s.hospital_id),
            doctor=_doc_name(db, s.doctor_id), ref_id=s.id, imported=bool(s.import_batch_id)))
    from ..models import LabResult
    from .. import labguide
    from .. import labtrends
    series = None
    for r in db.query(Report).filter(Report.citizen_id == citizen.id):
        res = [labguide.explain(x.test_name, x.value, x.unit, x.ref_low, x.ref_high, citizen.gender)
               for x in db.query(LabResult).filter(LabResult.report_id == r.id).order_by(LabResult.sort)]
        if res:
            series = series if series is not None else labtrends.points(db, citizen)
            labtrends.attach(series, r.id, res)
        off = sum(1 for x in res if x["status"] not in ("normal", "unknown"))
        desc = r.status
        if res:
            desc = (f"{off} of {len(res)} results outside the usual range" if off else "All results in the usual range")
        entries.append(schemas.TimelineEntry(
            kind="report", title=f"{r.report_type} report {r.report_number}",
            description=desc, date=r.report_date, hospital=_hosp_name(db, r.hospital_id), ref_id=r.id, imported=bool(r.import_batch_id),
            results=res or None))
    for d in db.query(Disease).filter(Disease.citizen_id == citizen.id):
        dt = datetime.combine(d.diagnosis_date, datetime.min.time()) if d.diagnosis_date else None
        if dt:
            entries.append(schemas.TimelineEntry(
                kind="diagnosis", title=f"Diagnosis: {d.disease_name}", description=d.status,
                date=dt, hospital=_hosp_name(db, d.hospital_id), doctor=_doc_name(db, d.doctor_id), ref_id=d.id, imported=bool(d.import_batch_id)))
    for vx in db.query(Vaccination).filter(Vaccination.citizen_id == citizen.id):
        if vx.vaccination_date:
            entries.append(schemas.TimelineEntry(
                kind="vaccination", title=vx.vaccine_name + (f" · dose {vx.dose_number}" if vx.dose_number else ""),
                description=f"Next due {vx.next_due_date:%d %b %Y}" if vx.next_due_date else None,
                date=datetime.combine(vx.vaccination_date, datetime.min.time()),
                hospital=_hosp_name(db, vx.hospital_id), ref_id=vx.id, imported=bool(vx.import_batch_id)))
    for c in db.query(Certificate).filter(Certificate.citizen_id == citizen.id):
        entries.append(schemas.TimelineEntry(
            kind="certificate", title=f"{c.certificate_type} — {c.title or c.certificate_number}",
            description=c.status, date=c.created_date, hospital=_hosp_name(db, c.hospital_id),
            doctor=_doc_name(db, c.doctor_id), ref_id=c.id))
    for doc in db.query(Document).filter(Document.citizen_id == citizen.id):
        entries.append(schemas.TimelineEntry(
            kind="document", title=_doc_title(doc),
            description=doc.description, date=doc.created_date,
            hospital=_hosp_name(db, doc.hospital_id) or doc.claimed_hospital_name, ref_id=doc.id,
            imported=bool(doc.import_batch_id), patient_status=doc.patient_status, review_reason=doc.review_reason))
    from .imaging import kind_label, study_title
    for st in db.query(ImagingStudy).filter(ImagingStudy.citizen_id == citizen.id, ImagingStudy.status == "ready"):
        entries.append(schemas.TimelineEntry(
            kind="scan", title=study_title(st),
            description=f"{kind_label(st.modality)} · {st.instance_count} images in {st.series_count} series"
                        + (f" · {st.notes}" if st.notes else ""),
            date=st.completed_at or st.created_date, hospital=_hosp_name(db, st.hospital_id),
            doctor=st.uploaded_by_name, ref_id=st.id))
    entries.sort(key=lambda e: e.date, reverse=True)
    return entries


# --------------------------- Photo (health card) --------------------------- #
def _photo_url(jpeg: bytes | None) -> str | None:
    import base64
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode() if jpeg else None


@router.get("/photo", response_model=dict)
def get_photo(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    row = db.get(CitizenPhoto, citizen.id)
    return {"photo": _photo_url(row.jpeg if row else None)}


@router.post("/photo", response_model=dict)
async def put_photo(request: Request, file: UploadFile = File(...),
                    citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    from ..photos import MAX_UPLOAD, photo_from_upload
    jpeg = photo_from_upload(await file.read(MAX_UPLOAD + 1))
    row = db.get(CitizenPhoto, citizen.id)
    if row:
        row.jpeg, row.updated_at = jpeg, datetime.now(timezone.utc).replace(tzinfo=None)
    else:
        db.add(CitizenPhoto(citizen_id=citizen.id, jpeg=jpeg))
    write_audit(db, user_id=citizen.user_id, role="citizen", action="profile.photo_changed",
                request=request, target_citizen_id=citizen.id)
    db.commit()
    return {"photo": _photo_url(jpeg)}


@router.delete("/photo", response_model=dict)
def delete_photo(request: Request, citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    row = db.get(CitizenPhoto, citizen.id)
    if row:
        db.delete(row)
        write_audit(db, user_id=citizen.user_id, role="citizen", action="profile.photo_removed",
                    request=request, target_citizen_id=citizen.id)
        db.commit()
    return {"photo": None}


@router.get("/health-card")
def health_card(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db),
                request: Request = None):
    """Download the two-sided CareMyBit health card (PDF): front, back, and a print sheet."""
    address = db.query(Address).filter(Address.citizen_id == citizen.id).first()
    emergency = db.query(EmergencyContact).filter(EmergencyContact.citizen_id == citizen.id).first()
    allergies = [a.allergen for a in db.query(Allergy).filter(Allergy.citizen_id == citizen.id)]
    photo = db.get(CitizenPhoto, citizen.id)
    from ..healthcard import health_card_pdf
    pdf = health_card_pdf(citizen, address=address, emergency=emergency, allergies=allergies,
                          photo=photo.jpeg if photo else None)
    write_audit(db, user_id=citizen.user_id, role="citizen", action="health_card.downloaded",
                request=request, target_citizen_id=citizen.id)
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="HealthCard-{citizen.healthpass_id}.pdf"'})
