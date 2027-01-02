"""Hospital portal APIs (SRS 34-52, 125-126).

Covers patient search/registration, doctor/nurse/department management,
appointments, and creation of medical records, prescriptions, surgeries,
lab reports, vaccinations and certificates for patients.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import imaging as imaging_router
from .account import DeskMobileChange, desk_change
from ..contact import clean_mobile, clean_optional_mobile, holder_of
from .. import care_access, ratelimit, schemas, services
from ..database import get_db
from ..deps import (CLINICAL_ROLES, HOSPITAL_ROLES, actor_names, require_active_staff, staff_hospital, staff_member,
                    CurrentUser, get_current_hospital, get_current_user, require_roles, write_audit)
from ..hospital_setup import allowed
from ..models import (
    ImagingStudy,
    Admission,
    Allergy,
    Appointment,
    AuditLog,
    Certificate,
    Citizen,
    Department,
    Disease,
    Doctor,
    Document,
    Hospital,
    Notification,
    Prescription,
    PrescriptionItem,
    Referral,
    Report,
    StaffMember,
    Surgery,
    Implant,
    User,
    Vaccination,
    Visit,
    VitalSigns,
)
from ..security import hash_password, temporary_password

router = APIRouter(prefix="/api/v1/hospitals", tags=["hospital-portal"], dependencies=[Depends(require_active_staff)])

HospitalStaff = require_roles(*HOSPITAL_ROLES)
Clinical = require_roles(*CLINICAL_ROLES)


def _age(dob: date | None) -> int | None:
    if not dob:
        return None
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def _doctor_for_user(db: Session, user_id: str) -> Doctor | None:
    return db.query(Doctor).filter(Doctor.user_id == user_id).first()


def _visit_row(db: Session, v: Visit, label, own_id: str) -> dict:
    from .visits import note_rows
    d = db.get(Doctor, v.doctor_id) if v.doctor_id else None
    return {"id": v.id, "visit_type": v.visit_type, "reason": v.reason, "description": v.description,
            "visit_date": v.visit_date.isoformat() if v.visit_date else None,
            "follow_up_date": v.follow_up_date.isoformat() if v.follow_up_date else None,
            "template_name": v.template_name, "note": note_rows(v), "appointment_id": v.appointment_id,
            "doctor_name": f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None,
            "hospital_name": label(v.hospital_id), "own_record": v.hospital_id == own_id,
            "imported": bool(v.import_batch_id)}


def _notify(db: Session, citizen: Citizen, title: str, message: str, category: str):
    db.add(Notification(user_id=citizen.user_id, title=title, message=message, category=category))


# --------------------------- Dashboard --------------------------- #
@router.get("/dashboard", response_model=dict)
def dashboard(
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    from .queue import _local_day_bounds, _row as appt_row, _today_local
    _, doctor = staff_hospital(db, current.id)
    member = staff_member(db, current.id) if current.role in ("nurse", "receptionist") else None
    start, end = _local_day_bounds(_today_local())
    aq = db.query(Appointment).filter(Appointment.hospital_id == hospital.id,
                                      Appointment.scheduled_at >= start, Appointment.scheduled_at < end)
    if current.role == "doctor" and doctor:
        aq = aq.filter(Appointment.doctor_id == doctor.id)
    todays = aq.all()
    counts = {k: sum(1 for a in todays if a.status == k)
              for k in ("scheduled", "waiting", "in_consultation", "completed", "cancelled", "no_show")}
    live = sorted((a for a in todays if a.status in ("waiting", "in_consultation", "scheduled")),
                  key=lambda a: ({"in_consultation": 0, "waiting": 1}.get(a.status, 2), a.token_number or 0, a.scheduled_at))
    cache: dict = {}
    today_list = [appt_row(db, a, cache) for a in live[:10]]
    invites = 0
    if doctor:
        from ..models import DoctorAffiliation
        invites = db.query(DoctorAffiliation).filter(DoctorAffiliation.doctor_id == doctor.id,
                                                     DoctorAffiliation.status == "invited").count()

    def _name(cid):
        c = db.get(Citizen, cid) if cid else None
        return (f"{c.first_name} {c.last_name or ''}".strip(), c.healthpass_id, c.id) if c else (None, None, None)

    # Patients this person worked with most recently (from their own audit trail).
    recent, seen = [], set()
    rows = (db.query(AuditLog)
            .filter(AuditLog.user_id == current.id, AuditLog.target_citizen_id.isnot(None))
            .order_by(AuditLog.created_date.desc()).limit(80).all())
    for r in rows:
        if r.target_citizen_id in seen:
            continue
        seen.add(r.target_citizen_id)
        n, hp, cid = _name(r.target_citizen_id)
        if n:
            recent.append({"citizen_id": cid, "name": n, "healthpass_id": hp, "last_seen": r.created_date})
        if len(recent) == 6:
            break
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30)
    my_records = (db.query(AuditLog)
                  .filter(AuditLog.user_id == current.id, AuditLog.created_date >= since,
                          or_(AuditLog.action.like("record.%"), AuditLog.action == "visit.recorded",
                              AuditLog.action.like("document.uploaded%"), AuditLog.action == "certificate.generated"))
                  .count())
    return {
        "role": current.role,
        "me": ({"name": f"Dr. {doctor.first_name} {doctor.last_name or ''}".strip(), "status": doctor.status,
                "specialization": doctor.specialization, "code": doctor.doctor_code,
                "visiting": doctor.hospital_id != hospital.id} if doctor and current.role == "doctor" else None),
        "staff": ({"name": f"{member.first_name} {member.last_name or ''}".strip(), "role": member.role,
                   "department": member.department, "shift": member.shift, "status": member.status} if member else None),
        "queue": counts,
        "invites": invites,
        "inpatients": db.query(Admission).filter(Admission.hospital_id == hospital.id, Admission.status == "admitted").count(),
        "referrals_in": db.query(Referral).filter(Referral.to_hospital_id == hospital.id, Referral.status == "sent").count(),
        "staff_count": db.query(StaffMember).filter(StaffMember.hospital_id == hospital.id, StaffMember.status == "active").count(),
        "hospital": {"id": hospital.id, "name": hospital.hospital_name, "code": hospital.hospital_code, "status": hospital.status},
        "active_doctors": db.query(Doctor).filter(Doctor.hospital_id == hospital.id, Doctor.status == "approved").count(),
        "pending_doctors": db.query(Doctor).filter(Doctor.hospital_id == hospital.id, Doctor.status == "pending").count(),
        "departments": db.query(Department).filter(Department.hospital_id == hospital.id).count(),
        "todays_appointments": len([a for a in todays if a.status not in ("cancelled", "no_show")]),
        "surgeries": db.query(Surgery).filter(Surgery.hospital_id == hospital.id).count(),
        "certificates_issued": db.query(Certificate).filter(Certificate.hospital_id == hospital.id).count(),
        "records_added_30d": my_records,
        "today": today_list,
        "recent_patients": recent,
    }


# --------------------------- Patient search & registration --------------------------- #
@router.get("/patients/search", response_model=list[schemas.PatientSearchResult])
def search_patients(
    q: str,
    current: CurrentUser = Depends(HospitalStaff),
    db: Session = Depends(get_db),
    request: Request = None,
):
    # Search is for finding the patient at the desk, not for browsing the
    # registry: exact CareMyBit ID, mobile or Aadhaar, or a name of 3+ letters.
    q = (q or "").strip()
    # A scanned health card (or a handheld scanner typing into the box) gives "HEALTHPASS:<id>".
    if q.upper().startswith(("CAREMYBIT:", "HEALTHPASS:")):
        q = q.split(":", 1)[1].strip()
    if len(q) < 3:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Type at least 3 characters")
    if len(q) > 64:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Search text is too long")
    ratelimit.check(request, "patient-search", current.id, per_ip=(60, 60), per_id=(120, 10 * 60))
    # Patients who asked to delete their account no longer show up.
    query = db.query(Citizen).join(User, User.id == Citizen.user_id).filter(User.deletion_requested_at.is_(None))
    digits = q.replace(" ", "")
    if digits.isdigit() and len(digits) == 12:
        matches = [c for c in query.filter(Citizen.aadhaar_last4 == digits[-4:]).all()
                   if services.aadhaar.matches(c.aadhaar_encrypted, digits)]
    elif digits.isdigit():
        matches = query.filter(User.mobile_number == digits).limit(5).all() if len(digits) >= 10 else []
        # A parent gives their own number for a child (or an elder) they look after.
        from ..models import Guardianship
        for m in list(matches):
            for g in db.query(Guardianship).filter(Guardianship.guardian_citizen_id == m.id,
                                                   Guardianship.status == "active"):
                w = db.get(Citizen, g.ward_citizen_id)
                if w and w not in matches and not db.get(User, w.user_id).deletion_requested_at:
                    matches.append(w)
    elif q.upper().startswith(("CMB-", "HP-")):
        matches = query.filter(func.upper(Citizen.healthpass_id) == services.card_id(q)).limit(1).all()
    else:
        like = q.replace("%", "").replace("_", "")
        matches = (
            query.filter(or_(Citizen.first_name.ilike(f"{like}%"), Citizen.last_name.ilike(f"{like}%"),
                             (Citizen.first_name + " " + func.coalesce(Citizen.last_name, "")).ilike(f"{like}%")))
            .limit(10)
            .all()
        )
    write_audit(db, user_id=current.id, role=current.role, action="patient.search", request=request)
    from .. import guardians

    def _carer(c):
        for g in guardians.active_for_ward(db, c.id):
            if guardians.can_manage(db, g):
                gc = db.get(Citizen, g.guardian_citizen_id)
                if gc:
                    return f"{gc.first_name} {gc.last_name or ''}".strip() + f" ({guardians.inverse(g.relationship_type, gc.gender)})"
        return None
    return [
        schemas.PatientSearchResult(
            citizen_id=c.id,
            healthpass_id=c.healthpass_id,
            name=f"{c.first_name} {c.last_name or ''}".strip(),
            age=_age(c.dob),
            gender=c.gender,
            looked_after_by=_carer(c),
        )
        for c in matches
    ]


@router.post("/patients/{citizen_id}/mobile")
def desk_change_mobile(
    citizen_id: str,
    body: DeskMobileChange,
    current: CurrentUser = Depends(allowed("patients.register")),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Reception updates a patient's number: the patient shows their card and photo ID,
    and reads out the OTP sent to the new number."""
    c = db.get(Citizen, citizen_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    return desk_change(db, c, body, request, current, "hospital")


@router.post("/patients/register", response_model=schemas.PatientSearchResult)
def register_patient(
    body: schemas.CitizenRegisterRequest,
    current: CurrentUser = Depends(allowed("patients.register")),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Hospital-initiated patient registration (SRS 37). Links/creates a CareMyBit account."""
    if not services.aadhaar.verify(body.aadhaar_number):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid Aadhaar number")
    body.mobile_number = clean_mobile(body.mobile_number)
    last4 = services.aadhaar.last4(body.aadhaar_number)
    enc = services.aadhaar.encrypt(body.aadhaar_number)
    existing = db.query(Citizen).filter(Citizen.aadhaar_last4 == last4).all()
    for c in existing:
        if services.aadhaar.matches(c.aadhaar_encrypted, body.aadhaar_number):
            return schemas.PatientSearchResult(
                citizen_id=c.id, healthpass_id=c.healthpass_id,
                name=f"{c.first_name} {c.last_name or ''}".strip(), age=_age(c.dob), gender=c.gender,
            )
    if holder_of(db, body.mobile_number):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "This mobile number is already on a CareMyBit account. Search for the patient "
                            "with this number, or register them with their own number.")
    user = User(user_type="citizen", mobile_number=body.mobile_number, status="active")
    db.add(user)
    db.flush()
    citizen = Citizen(
        user_id=user.id,
        healthpass_id=services.gen_healthpass_id(db),
        aadhaar_encrypted=enc,
        aadhaar_last4=last4,
        first_name=body.first_name,
        last_name=body.last_name,
        dob=body.dob,
        gender=body.gender,
        blood_group=body.blood_group,
    )
    db.add(citizen)
    db.commit()
    db.refresh(citizen)
    write_audit(db, user_id=current.id, role=current.role, action="patient.registered",
                request=request, target_citizen_id=citizen.id)
    return schemas.PatientSearchResult(
        citizen_id=citizen.id, healthpass_id=citizen.healthpass_id,
        name=f"{citizen.first_name} {citizen.last_name or ''}".strip(), age=_age(citizen.dob), gender=citizen.gender,
    )


@router.get("/patients/{citizen_id}", response_model=dict)
def patient_profile(
    citizen_id: str,
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Identity + this hospital's own records always; records from other hospitals
    only while the patient has granted this hospital access (see care_access)."""
    citizen = db.get(Citizen, citizen_id)
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    grant = care_access.active_grant(db, citizen.id, hospital.id)
    from .. import guardians
    from .family import family_history_for
    looked_after = []
    for g in guardians.active_for_ward(db, citizen.id):
        if not guardians.can_manage(db, g):
            continue
        gc = db.get(Citizen, g.guardian_citizen_id)
        if gc:
            looked_after.append({"name": f"{gc.first_name} {gc.last_name or ''}".strip(),
                                 "relationship": guardians.inverse(g.relationship_type, gc.gender)})
    otp_to = guardians.mask(guardians.contact_mobile(db, citizen))
    family = {"looked_after_by": looked_after, "otp_goes_to": otp_to,
              "own_phone": guardians.has_phone(db, citizen)}
    from ..models import CitizenPhoto
    from .citizens import _photo_url
    ph = db.get(CitizenPhoto, citizen.id)
    photo = _photo_url(ph.jpeg if ph else None)   # the patient's own photo, to check who is at the desk
    if current.role == "receptionist":
        # The front desk sees who the patient is and their appointments here, never medical records.
        write_audit(db, user_id=current.id, role=current.role, action="patient.profile.viewed:front-desk",
                    request=request, target_citizen_id=citizen.id)
        prof = schemas.CitizenProfile.model_validate(citizen).model_dump()
        prof.pop("insurance_info", None)
        empty = {k: [] for k in ("diseases", "prescriptions", "surgeries", "reports", "vaccinations", "certificates",
                                 "allergies", "visits", "documents", "vitals", "admissions", "referrals", "scans")}
        return {"profile": prof, "photo": photo, "age": _age(citizen.dob), "front_desk": True, **empty, "family": family,
                "access": {"full_access": grant is not None, "grant": care_access.serialize(db, grant) if grant else None,
                           "hidden_records": 0, "hospital_name": hospital.hospital_name}}
    full = grant is not None and (grant.scope or "full") == "full"
    emergency = not full and care_access.active_grant(db, citizen.id, hospital.id, scope="emergency") is not None
    shared = frozenset() if full else care_access.shared_ids(db, citizen.id, hospital.id)   # picked one by one
    write_audit(db, user_id=current.id, role=current.role,
                action="patient.profile.viewed:" + ("full" if full else "emergency" if emergency else "some" if shared else "own-records"),
                request=request, target_citizen_id=citizen.id)

    names: dict[str | None, str | None] = {None: None}

    def label(hid):
        if hid not in names:
            h = db.get(Hospital, hid)
            names[hid] = h.hospital_name if h else None
        return names[hid]

    hidden = {"count": 0}

    def _doc_label(did):
        d = db.get(Doctor, did) if did else None
        return f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None

    def visible(rows):
        out = []
        for r in rows:
            if care_access.can_see(r.hospital_id, hospital.id, full, r.id, shared):
                out.append(r)
            else:
                hidden["count"] += 1
        return out

    def dump(schema, rows, every=False):
        return [{**schema.model_validate(r).model_dump(), "hospital_name": label(r.hospital_id),
                 "own_record": r.hospital_id == hospital.id} for r in (list(rows) if every else visible(rows))]

    q = lambda model: db.query(model).filter(model.citizen_id == citizen.id)  # noqa: E731
    visits = visible(q(Visit).order_by(Visit.visit_date.desc()))
    documents = visible(q(Document).order_by(Document.created_date.desc()))
    result = {
        "profile": schemas.CitizenProfile.model_validate(citizen).model_dump(),
        "photo": photo,
        "age": _age(citizen.dob),
        "diseases": dump(schemas.DiseaseSchema, q(Disease), every=emergency),
        "prescriptions": dump(schemas.PrescriptionSchema, q(Prescription)),
        "surgeries": dump(schemas.SurgerySchema, q(Surgery)),
        "reports": dump(schemas.ReportSchema, q(Report)),
        "vaccinations": dump(schemas.VaccinationSchema, q(Vaccination)),
        "certificates": dump(schemas.CertificateSchema, q(Certificate)),
        # Allergies go with any sharing, so no one prescribes without them.
        "allergies": dump(schemas.AllergySchema, q(Allergy), every=True) if full or emergency or shared else [],
        "visits": [_visit_row(db, v, label, hospital.id) for v in visits],
        "vitals": dump(schemas.VitalsSchema, q(VitalSigns).order_by(VitalSigns.recorded_at.desc())),
        "admissions": [{**r, "doctor_name": _doc_label(r["doctor_id"])}
                       for r in dump(schemas.AdmissionSchema, q(Admission).order_by(Admission.admitted_at.desc()))],
        "referrals": [{**schemas.ReferralSchema.model_validate(r).model_dump(), "hospital_name": label(r.hospital_id),
                       "own_record": r.hospital_id == hospital.id, "doctor_name": _doc_label(r.doctor_id)}
                      for r in q(Referral).order_by(Referral.created_date.desc())
                      if r.to_hospital_id == hospital.id or care_access.can_see(r.hospital_id, hospital.id, full, r.id, shared)],
        "scans": [imaging_router.study_row(db, st, hospital.id)
                  for st in q(ImagingStudy).filter(ImagingStudy.status == "ready").order_by(ImagingStudy.created_date.desc())
                  if care_access.can_see(st.hospital_id, hospital.id, full, st.id, shared)],
        "documents": [
            {"id": d.id, "category": d.category, "title": d.title, "filename": d.filename,
             "created_date": d.created_date.isoformat(), "hospital_name": label(d.hospital_id),
             "own_record": d.hospital_id == hospital.id, "imported": bool(d.import_batch_id),
             "patient_status": d.patient_status, "claimed_hospital_name": d.claimed_hospital_name}
            for d in documents
        ],
    }
    # Family history is medical: only with the patient's consent for full history.
    result["family"] = {**family, "history": family_history_for(db, citizen) if full else None}
    result["access"] = {
        "full_access": full,
        "scope": (grant.scope or "full") if grant else None,
        "grant": care_access.serialize(db, grant) if grant else None,
        "hidden_records": hidden["count"],
        "hospital_name": hospital.hospital_name,
    }
    return result


@router.get("/activity", response_model=list[schemas.ActivityEntry])
def hospital_activity(
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """Combined work history for the hospital + its doctors: every record-creating
    action taken by this hospital's staff, with timestamps and the patient involved."""
    staff_ids = {hospital.admin_user_id}
    for d in db.query(Doctor).filter(Doctor.hospital_id == hospital.id):
        if d.user_id:
            staff_ids.add(d.user_id)
    for m in db.query(StaffMember).filter(StaffMember.hospital_id == hospital.id):
        if m.user_id:
            staff_ids.add(m.user_id)
    staff_ids.discard(None)
    # Work done here, not sign-ins (those are on each person's Security page). Entries
    # carry the hospital they were done at; older ones are matched by who did them.
    logs = (
        db.query(AuditLog)
        .filter(or_(AuditLog.hospital_id == hospital.id,
                    AuditLog.hospital_id.is_(None) & AuditLog.user_id.in_(staff_ids)),
                ~AuditLog.action.like("auth.%"))
        .order_by(AuditLog.created_date.desc())
        .limit(200)
        .all()
    )
    names = actor_names(db, logs)
    out = []
    for l in logs:
        name = hp = None
        if l.target_citizen_id:
            c = db.get(Citizen, l.target_citizen_id)
            if c:
                name = f"{c.first_name} {c.last_name or ''}".strip()
                hp = c.healthpass_id
        out.append(schemas.ActivityEntry(action=l.action, actor_name=names.get(l.user_id), patient_name=name,
                   patient_healthpass_id=hp, actor_role=l.actor_role, date=l.created_date))
    return out


@router.get("/doctors/me/card")
def my_doctor_card(
    current: CurrentUser = Depends(require_roles("doctor")),
    db: Session = Depends(get_db),
):
    """Download a doctor ID card PDF (QR + credentials)."""
    doctor = db.query(Doctor).filter(Doctor.user_id == current.id).first()
    if not doctor:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doctor profile not found")
    hospital = db.get(Hospital, doctor.hospital_id) if doctor.hospital_id else None
    pdf = services.doctor_card_pdf(doctor, hospital)
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="DoctorCard-{doctor.doctor_code}.pdf"'})


# --------------------------- Doctor management --------------------------- #
@router.post("/doctors", response_model=schemas.DoctorSchema)
def add_doctor(
    body: schemas.DoctorCreate,
    current: CurrentUser = Depends(require_roles("hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    user = None
    temp_password = None
    body.mobile = clean_optional_mobile(body.mobile)
    if body.email:
        if db.query(User).filter(func.lower(User.email) == body.email.strip().lower()).first():
            raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
        temp_password = temporary_password()
        user = User(user_type="doctor", email=body.email, mobile_number=body.mobile,
                    password_hash=hash_password(temp_password), status="active")
        db.add(user)
        db.flush()
    doctor = Doctor(
        user_id=user.id if user else None,
        hospital_id=hospital.id,
        doctor_code=services.gen_doctor_code(db),
        registration_number=body.registration_number,
        first_name=body.first_name,
        last_name=body.last_name,
        specialization=body.specialization,
        qualification=body.qualification,
        experience=body.experience,
        email=body.email,
        mobile=body.mobile,
        status="pending",  # awaits platform admin verification (SRS 13)
    )
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    doctor.temporary_password = temp_password  # returned once, never stored in plain text
    return doctor


@router.put("/doctors/{doctor_id}/deactivate", response_model=schemas.MessageResponse)
def deactivate_doctor(
    doctor_id: str,
    current: CurrentUser = Depends(require_roles("hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    doc = db.get(Doctor, doctor_id)
    if not doc or doc.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doctor not found")
    doc.status = "inactive"
    db.commit()
    return schemas.MessageResponse(message="Doctor deactivated")


@router.post("/doctors/{doctor_id}/reset-password", response_model=dict)
def reset_doctor_password(
    doctor_id: str,
    request: Request,
    current: CurrentUser = Depends(require_roles("hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """Issue a new one-time password for one of this hospital's doctors and sign
    them out everywhere. The password is returned once and never stored."""
    doc = db.get(Doctor, doctor_id)
    if not doc or doc.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doctor not found")
    user = db.get(User, doc.user_id) if doc.user_id else None
    if not user:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This doctor has no login. Add an email to give them one.")
    ratelimit.check(request, "doctor-reset", current.id)
    temp = temporary_password()
    user.password_hash = hash_password(temp)
    user.token_version = (user.token_version or 0) + 1
    write_audit(db, user_id=current.id, role=current.role, action="doctor.password_reset", request=request)
    db.commit()
    return {"email": user.email, "first_name": doc.first_name, "last_name": doc.last_name, "temporary_password": temp}


# --------------------------- Departments --------------------------- #
@router.get("/departments", response_model=list[schemas.DepartmentSchema])
def list_departments(hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    return db.query(Department).filter(Department.hospital_id == hospital.id).all()


@router.post("/departments", response_model=schemas.DepartmentSchema)
def add_department(
    body: schemas.DepartmentSchema,
    current: CurrentUser = Depends(require_roles("hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    dept = Department(hospital_id=hospital.id, department_name=body.department_name,
                      head_doctor=body.head_doctor, location=body.location, status=body.status)
    db.add(dept)
    db.commit()
    db.refresh(dept)
    return dept


# --------------------------- Medical record creation --------------------------- #
@router.post("/diseases", response_model=schemas.DiseaseSchema)
def add_disease(
    body: schemas.DiseaseSchema,
    current: CurrentUser = Depends(require_roles("doctor", "hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    doc = _doctor_for_user(db, current.id)
    disease = Disease(citizen_id=body.citizen_id, disease_name=body.disease_name,
                      diagnosis_date=body.diagnosis_date or date.today(), status=body.status,
                      notes=body.notes, hospital_id=hospital.id, doctor_id=doc.id if doc else None)
    db.add(disease)
    citizen = db.get(Citizen, body.citizen_id)
    if citizen:
        _notify(db, citizen, "Diagnosis recorded", f"{body.disease_name} added by {hospital.hospital_name}", "diagnosis")
    db.commit()
    db.refresh(disease)
    write_audit(db, user_id=current.id, role=current.role, action="record.disease.created",
                request=request, target_citizen_id=body.citizen_id)
    return disease


@router.post("/prescriptions", response_model=schemas.PrescriptionSchema)
def create_prescription(
    body: schemas.PrescriptionCreate,
    current: CurrentUser = Depends(require_roles("doctor", "hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    doc = _doctor_for_user(db, current.id)
    rx = Prescription(
        prescription_number=services.gen_prescription_number(db),
        citizen_id=body.citizen_id, doctor_id=doc.id if doc else None,
        hospital_id=hospital.id, diagnosis=body.diagnosis, notes=body.notes,
    )
    for item in body.items:
        rx.items.append(PrescriptionItem(
            medicine_name=item.medicine_name, dosage=item.dosage,
            frequency=item.frequency, duration=item.duration, instructions=item.instructions,
        ))
    db.add(rx)
    citizen = db.get(Citizen, body.citizen_id)
    if citizen:
        _notify(db, citizen, "New prescription", f"Prescription {rx.prescription_number} issued", "prescription")
    db.commit()
    db.refresh(rx)
    write_audit(db, user_id=current.id, role=current.role, action="record.prescription.created",
                request=request, target_citizen_id=body.citizen_id)
    return rx


@router.post("/surgeries", response_model=schemas.SurgerySchema)
def create_surgery(
    body: schemas.SurgeryCreate,
    current: CurrentUser = Depends(require_roles("doctor", "hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    doc = _doctor_for_user(db, current.id)
    surgery = Surgery(
        citizen_id=body.citizen_id, doctor_id=doc.id if doc else None, hospital_id=hospital.id,
        surgery_name=body.surgery_name, surgery_type=body.surgery_type, department=body.department,
        outcome=body.outcome, notes=body.notes, surgery_date=body.surgery_date or datetime.now(timezone.utc),
    )
    for imp in body.implants:
        surgery.implants.append(Implant(implant_type=imp.implant_type, manufacturer=imp.manufacturer,
                                        serial_number=imp.serial_number))
    db.add(surgery)
    citizen = db.get(Citizen, body.citizen_id)
    if citizen:
        _notify(db, citizen, "Surgery recorded", f"{body.surgery_name} recorded by {hospital.hospital_name}", "surgery")
    db.commit()
    db.refresh(surgery)
    write_audit(db, user_id=current.id, role=current.role, action="record.surgery.created",
                request=request, target_citizen_id=body.citizen_id)
    return surgery


@router.get("/lab-tests", response_model=dict)
def lab_tests(current: CurrentUser = Depends(Clinical)):
    """Common tests with their units and usual ranges, for the results form."""
    from .. import labguide
    return labguide.catalogue()


@router.post("/reports", response_model=schemas.ReportSchema)
def create_report(
    body: schemas.ReportCreate,
    current: CurrentUser = Depends(Clinical),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    report = Report(report_number=services.gen_report_number(db), citizen_id=body.citizen_id,
                    hospital_id=hospital.id, report_type=body.report_type, file_path=body.file_path)
    db.add(report)
    db.flush()
    from ..models import LabResult
    from .. import labguide
    citizen = db.get(Citizen, body.citizen_id)
    flagged = 0
    for i, x in enumerate(body.results):
        db.add(LabResult(report_id=report.id, citizen_id=body.citizen_id, test_name=x.test.strip(), value=x.value.strip(),
                         unit=(x.unit or "").strip() or None, ref_low=x.low, ref_high=x.high, sort=i))
        e = labguide.explain(x.test, x.value, x.unit, x.low, x.high, citizen.gender if citizen else None)
        flagged += e["status"] not in ("normal", "unknown")
    if citizen:
        msg = f"{body.report_type} report uploaded"
        if body.results:
            msg += f": {flagged} of {len(body.results)} results outside the usual range" if flagged else ": all results in the usual range"
        _notify(db, citizen, "New report", msg + ". Open it to see what each result means.", "report")
    db.commit()
    db.refresh(report)
    write_audit(db, user_id=current.id, role=current.role, action="record.report.created",
                request=request, target_citizen_id=body.citizen_id)
    return report


@router.post("/vaccinations", response_model=schemas.VaccinationSchema)
def create_vaccination(
    body: schemas.VaccinationSchema,
    current: CurrentUser = Depends(Clinical),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    vax = Vaccination(citizen_id=body.citizen_id, hospital_id=hospital.id, vaccine_name=body.vaccine_name,
                      dose_number=body.dose_number, vaccination_date=body.vaccination_date or date.today(),
                      next_due_date=body.next_due_date)
    db.add(vax)
    citizen = db.get(Citizen, body.citizen_id)
    if citizen:
        _notify(db, citizen, "Vaccination recorded", f"{body.vaccine_name} recorded by {hospital.hospital_name}", "vaccination")
    db.commit()
    db.refresh(vax)
    write_audit(db, user_id=current.id, role=current.role, action="record.vaccination.created",
                target_citizen_id=body.citizen_id)
    return vax


@router.post("/certificates", response_model=schemas.CertificateSchema)
def generate_certificate(
    body: schemas.CertificateCreate,
    current: CurrentUser = Depends(require_roles("doctor", "hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    doc = _doctor_for_user(db, current.id)
    number = services.gen_certificate_number(db, body.certificate_type)
    signature = services.sign_certificate(number, body.citizen_id, body.certificate_type)
    qr_payload = services.build_qr_payload(number, signature, hospital.hospital_code,
                                           doc.doctor_code if doc else None)
    cert = Certificate(
        certificate_number=number, citizen_id=body.citizen_id, hospital_id=hospital.id,
        doctor_id=doc.id if doc else None, certificate_type=body.certificate_type, title=body.title,
        details=body.details, issue_date=body.issue_date or date.today(), expiry_date=body.expiry_date,
        signature=signature, qr_payload=qr_payload, status="issued",
    )
    db.add(cert)
    citizen = db.get(Citizen, body.citizen_id)
    if citizen:
        _notify(db, citizen, "Certificate issued", f"{body.certificate_type} certificate {number} issued", "certificate")
    db.commit()
    db.refresh(cert)
    write_audit(db, user_id=current.id, role=current.role, action="certificate.generated",
                request=request, target_citizen_id=body.citizen_id)
    return cert


@router.put("/certificates/{certificate_id}/revoke", response_model=schemas.MessageResponse)
def revoke_certificate(
    certificate_id: str,
    current: CurrentUser = Depends(require_roles("doctor", "hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    cert = db.get(Certificate, certificate_id)
    if not cert or cert.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Certificate not found")
    cert.status = "revoked"
    db.commit()
    return schemas.MessageResponse(message="Certificate revoked")
