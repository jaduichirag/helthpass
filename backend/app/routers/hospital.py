"""Hospital portal APIs (SRS 34-52, 125-126).

Covers patient search/registration, doctor/nurse/department management,
appointments, and creation of medical records, prescriptions, surgeries,
lab reports, vaccinations and certificates for patients.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import schemas, services
from ..database import get_db
from ..deps import CurrentUser, get_current_hospital, get_current_user, require_roles, write_audit
from ..models import (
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
    Nurse,
    Prescription,
    PrescriptionItem,
    Report,
    Surgery,
    Implant,
    User,
    Vaccination,
    Visit,
)
from ..security import hash_password

router = APIRouter(prefix="/api/v1/hospitals", tags=["hospital-portal"])

HospitalStaff = require_roles("hospital_admin", "doctor", "nurse")


def _age(dob: date | None) -> int | None:
    if not dob:
        return None
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def _doctor_for_user(db: Session, user_id: str) -> Doctor | None:
    return db.query(Doctor).filter(Doctor.user_id == user_id).first()


def _notify(db: Session, citizen: Citizen, title: str, message: str, category: str):
    db.add(Notification(user_id=citizen.user_id, title=title, message=message, category=category))


# --------------------------- Dashboard --------------------------- #
@router.get("/dashboard", response_model=dict)
def dashboard(
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    today = datetime.now(timezone.utc).date()
    appts = db.query(Appointment).filter(Appointment.hospital_id == hospital.id).all()
    return {
        "hospital": {"id": hospital.id, "name": hospital.hospital_name, "code": hospital.hospital_code, "status": hospital.status},
        "active_doctors": db.query(Doctor).filter(Doctor.hospital_id == hospital.id, Doctor.status == "approved").count(),
        "pending_doctors": db.query(Doctor).filter(Doctor.hospital_id == hospital.id, Doctor.status == "pending").count(),
        "departments": db.query(Department).filter(Department.hospital_id == hospital.id).count(),
        "todays_appointments": sum(1 for a in appts if a.scheduled_at and a.scheduled_at.date() == today),
        "surgeries": db.query(Surgery).filter(Surgery.hospital_id == hospital.id).count(),
        "certificates_issued": db.query(Certificate).filter(Certificate.hospital_id == hospital.id).count(),
    }


# --------------------------- Patient search & registration --------------------------- #
@router.get("/patients/search", response_model=list[schemas.PatientSearchResult])
def search_patients(
    q: str,
    current: CurrentUser = Depends(HospitalStaff),
    db: Session = Depends(get_db),
):
    query = db.query(Citizen).join(User, User.id == Citizen.user_id)
    matches = (
        query.filter(
            or_(
                Citizen.healthpass_id.ilike(f"%{q}%"),
                Citizen.first_name.ilike(f"%{q}%"),
                Citizen.last_name.ilike(f"%{q}%"),
                User.mobile_number.ilike(f"%{q}%"),
                Citizen.aadhaar_last4 == q[-4:],
            )
        )
        .limit(25)
        .all()
    )
    return [
        schemas.PatientSearchResult(
            citizen_id=c.id,
            healthpass_id=c.healthpass_id,
            name=f"{c.first_name} {c.last_name or ''}".strip(),
            age=_age(c.dob),
            gender=c.gender,
        )
        for c in matches
    ]


@router.post("/patients/register", response_model=schemas.PatientSearchResult)
def register_patient(
    body: schemas.CitizenRegisterRequest,
    current: CurrentUser = Depends(HospitalStaff),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Hospital-initiated patient registration (SRS 37). Links/creates a HealthPass account."""
    if not services.aadhaar.verify(body.aadhaar_number):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid Aadhaar number")
    last4 = services.aadhaar.last4(body.aadhaar_number)
    enc = services.aadhaar.encrypt(body.aadhaar_number)
    existing = db.query(Citizen).filter(Citizen.aadhaar_last4 == last4).all()
    for c in existing:
        if services.aadhaar.matches(c.aadhaar_encrypted, body.aadhaar_number):
            return schemas.PatientSearchResult(
                citizen_id=c.id, healthpass_id=c.healthpass_id,
                name=f"{c.first_name} {c.last_name or ''}".strip(), age=_age(c.dob), gender=c.gender,
            )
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
    db: Session = Depends(get_db),
    request: Request = None,
):
    citizen = db.get(Citizen, citizen_id)
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    write_audit(db, user_id=current.id, role=current.role, action="patient.profile.viewed",
                request=request, target_citizen_id=citizen.id)
    return {
        "profile": schemas.CitizenProfile.model_validate(citizen).model_dump(),
        "age": _age(citizen.dob),
        "diseases": [schemas.DiseaseSchema.model_validate(d).model_dump() for d in
                     db.query(Disease).filter(Disease.citizen_id == citizen.id)],
        "prescriptions": [schemas.PrescriptionSchema.model_validate(p).model_dump() for p in
                          db.query(Prescription).filter(Prescription.citizen_id == citizen.id)],
        "surgeries": [schemas.SurgerySchema.model_validate(s).model_dump() for s in
                      db.query(Surgery).filter(Surgery.citizen_id == citizen.id)],
        "reports": [schemas.ReportSchema.model_validate(r).model_dump() for r in
                    db.query(Report).filter(Report.citizen_id == citizen.id)],
        "certificates": [schemas.CertificateSchema.model_validate(c).model_dump() for c in
                         db.query(Certificate).filter(Certificate.citizen_id == citizen.id)],
        "visits": [
            {"id": v.id, "visit_type": v.visit_type, "reason": v.reason, "description": v.description,
             "visit_date": v.visit_date.isoformat() if v.visit_date else None}
            for v in db.query(Visit).filter(Visit.citizen_id == citizen.id).order_by(Visit.visit_date.desc())
        ],
        "documents": [
            {"id": d.id, "category": d.category, "title": d.title, "filename": d.filename,
             "created_date": d.created_date.isoformat()}
            for d in db.query(Document).filter(Document.citizen_id == citizen.id).order_by(Document.created_date.desc())
        ],
    }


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
    staff_ids.discard(None)
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.user_id.in_(staff_ids))
        .order_by(AuditLog.created_date.desc())
        .limit(200)
        .all()
    )
    out = []
    for l in logs:
        name = hp = None
        if l.target_citizen_id:
            c = db.get(Citizen, l.target_citizen_id)
            if c:
                name = f"{c.first_name} {c.last_name or ''}".strip()
                hp = c.healthpass_id
        out.append(schemas.ActivityEntry(action=l.action, patient_name=name,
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
@router.get("/doctors", response_model=list[schemas.DoctorSchema])
def list_doctors(hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    return db.query(Doctor).filter(Doctor.hospital_id == hospital.id).all()


@router.post("/doctors", response_model=schemas.DoctorSchema)
def add_doctor(
    body: schemas.DoctorCreate,
    current: CurrentUser = Depends(require_roles("hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    user = None
    if body.email:
        user = User(user_type="doctor", email=body.email, mobile_number=body.mobile,
                    password_hash=hash_password("Doctor@123"), status="active")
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


# --------------------------- Departments & nurses --------------------------- #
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


@router.get("/nurses", response_model=list[schemas.NurseSchema])
def list_nurses(hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    return db.query(Nurse).filter(Nurse.hospital_id == hospital.id).all()


@router.post("/nurses", response_model=schemas.NurseSchema)
def add_nurse(
    body: schemas.NurseSchema,
    current: CurrentUser = Depends(require_roles("hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    nurse = Nurse(hospital_id=hospital.id, name=body.name, registration_number=body.registration_number,
                  department=body.department, mobile=body.mobile, email=body.email,
                  shift=body.shift, status=body.status)
    db.add(nurse)
    db.commit()
    db.refresh(nurse)
    return nurse


# --------------------------- Appointments --------------------------- #
@router.get("/appointments", response_model=list[schemas.AppointmentSchema])
def list_appointments(hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    return db.query(Appointment).filter(Appointment.hospital_id == hospital.id).all()


@router.post("/appointments", response_model=schemas.AppointmentSchema)
def create_appointment(
    body: schemas.AppointmentSchema,
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    appt = Appointment(citizen_id=body.citizen_id, doctor_id=body.doctor_id, hospital_id=hospital.id,
                       department=body.department, scheduled_at=body.scheduled_at, status=body.status)
    db.add(appt)
    db.commit()
    db.refresh(appt)
    return appt


# --------------------------- Medical record creation --------------------------- #
@router.post("/diseases", response_model=schemas.DiseaseSchema)
def add_disease(
    body: schemas.DiseaseSchema,
    current: CurrentUser = Depends(HospitalStaff),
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


@router.post("/reports", response_model=schemas.ReportSchema)
def create_report(
    body: schemas.ReportCreate,
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    report = Report(report_number=services.gen_report_number(db), citizen_id=body.citizen_id,
                    hospital_id=hospital.id, report_type=body.report_type, file_path=body.file_path)
    db.add(report)
    citizen = db.get(Citizen, body.citizen_id)
    if citizen:
        _notify(db, citizen, "New report", f"{body.report_type} report uploaded", "report")
    db.commit()
    db.refresh(report)
    write_audit(db, user_id=current.id, role=current.role, action="record.report.created",
                request=request, target_citizen_id=body.citizen_id)
    return report


@router.post("/vaccinations", response_model=schemas.VaccinationSchema)
def create_vaccination(
    body: schemas.VaccinationSchema,
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    vax = Vaccination(citizen_id=body.citizen_id, hospital_id=hospital.id, vaccine_name=body.vaccine_name,
                      dose_number=body.dose_number, vaccination_date=body.vaccination_date or date.today(),
                      next_due_date=body.next_due_date)
    db.add(vax)
    db.commit()
    db.refresh(vax)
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
