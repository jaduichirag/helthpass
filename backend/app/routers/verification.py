"""Verification portal + public QR/certificate verification (SRS 15, 53-67, 124).

QR & certificate verification are intentionally public (an airport/insurer scans
a code) but every verification is logged (SRS Principle 3). Patient/medical-detail
verification requires a verifier account and respects consent.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .. import schemas, services
from ..database import get_db
from ..deps import CurrentUser, get_current_user, oauth2_scheme, require_roles, write_audit
from ..models import (
    Address,
    Allergy,
    Certificate,
    Citizen,
    ConsentRecord,
    Disease,
    Doctor,
    Document,
    EmergencyContact,
    Hospital,
    Organization,
    Prescription,
    Report,
    Surgery,
    User,
    Vaccination,
    VerificationLog,
    VerificationRequest,
    Visit,
)
from ..security import hash_password

router = APIRouter(prefix="/api/v1", tags=["verification"])


def _age(dob: date | None) -> int | None:
    if not dob:
        return None
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def _evaluate_certificate(db: Session, cert: Certificate) -> str:
    if cert.status in ("revoked", "suspended"):
        return cert.status
    if not services.verify_signature(cert.certificate_number, cert.citizen_id, cert.certificate_type, cert.signature or ""):
        return "invalid"
    if cert.expiry_date and cert.expiry_date < date.today():
        return "expired"
    return "valid"


def _log(db: Session, cert: Certificate | None, result: str, org_label: str | None,
         verifier_id: str | None, request: Request | None):
    log = VerificationLog(
        certificate_id=cert.id if cert else None,
        organization_label=org_label,
        verifier_user_id=verifier_id,
        certificate_type=cert.certificate_type if cert else None,
        result=result,
        ip_address=request.client.host if request and request.client else None,
    )
    db.add(log)
    db.commit()


def _result_payload(db: Session, cert: Certificate, result: str) -> schemas.VerificationResult:
    hospital = db.get(Hospital, cert.hospital_id) if cert.hospital_id else None
    doctor = db.get(Doctor, cert.doctor_id) if cert.doctor_id else None
    citizen = db.get(Citizen, cert.citizen_id)
    return schemas.VerificationResult(
        result=result,
        certificate_number=cert.certificate_number,
        certificate_type=cert.certificate_type,
        title=cert.title,
        issuing_hospital=hospital.hospital_name if hospital else None,
        issuing_doctor=f"Dr. {doctor.first_name} {doctor.last_name or ''}".strip() if doctor else None,
        issue_date=cert.issue_date,
        expiry_date=cert.expiry_date,
        citizen_name=f"{citizen.first_name} {citizen.last_name or ''}".strip() if citizen else None,
        verified_at=datetime.now(timezone.utc),
    )


# Who sees a certificate in full. Anyone else (the public page, a citizen) gets
# the answer "genuine or not" with the holder's name masked.
FULL_VIEW_ROLES = {"verifier", "admin", "hospital_admin", "doctor", "nurse", "receptionist"}


def _optional_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> CurrentUser | None:
    if not token:
        return None
    try:
        return get_current_user(token, db)
    except HTTPException:
        return None


def _mask_name(name: str | None) -> str | None:
    if not name:
        return name
    return " ".join(w[0] + "*" * max(2, len(w) - 1) for w in name.split())


def _masked(r: schemas.VerificationResult) -> schemas.VerificationResult:
    return r.model_copy(update={"citizen_name": _mask_name(r.citizen_name), "certificate_type": None,
                                "title": None, "issuing_doctor": None, "masked": True})


def _lookup_cert(db: Session, qr_payload: str | None, certificate_number: str | None) -> Certificate | None:
    number = certificate_number
    if qr_payload and not number:
        try:
            data = json.loads(qr_payload)
            number = data.get("cert")
        except (json.JSONDecodeError, TypeError):
            number = qr_payload.strip()
    if not number:
        return None
    return db.query(Certificate).filter(Certificate.certificate_number == number).first()


@router.post("/verify/qr", response_model=schemas.VerificationResult)
def verify_qr(body: schemas.QRVerifyRequest, db: Session = Depends(get_db), request: Request = None,
              current: CurrentUser | None = Depends(_optional_user)):
    full = bool(current and current.role in FULL_VIEW_ROLES)
    who = current.id if current else None
    label = None
    if current and current.role == "verifier":
        org = db.query(Organization).filter(Organization.admin_user_id == current.id).first()
        label = org.name if org else None
    cert = _lookup_cert(db, body.qr_payload, body.certificate_number)
    if not cert:
        _log(db, None, "invalid", label, who, request)
        return schemas.VerificationResult(result="invalid", verified_at=datetime.now(timezone.utc), masked=not full)
    result = _evaluate_certificate(db, cert)
    _log(db, cert, result, label, who, request)
    out = _result_payload(db, cert, result)
    return out if full else _masked(out)


@router.post("/verify/certificate", response_model=schemas.VerificationResult)
def verify_certificate(body: schemas.QRVerifyRequest, db: Session = Depends(get_db), request: Request = None,
                       current: CurrentUser | None = Depends(_optional_user)):
    return verify_qr(body, db, request, current)


@router.post("/verify/patient", response_model=schemas.PatientVerifyResult)
def verify_patient(
    healthpass_id: str,
    current: CurrentUser = Depends(require_roles("verifier", "admin")),
    db: Session = Depends(get_db),
    request: Request = None,
):
    citizen = db.query(Citizen).filter(Citizen.healthpass_id == services.card_id(healthpass_id)).first()
    if not citizen:
        return schemas.PatientVerifyResult(result="invalid")
    write_audit(db, user_id=current.id, role=current.role, action="verify.patient",
                request=request, target_citizen_id=citizen.id)
    return schemas.PatientVerifyResult(
        result="valid",
        name=f"{citizen.first_name} {citizen.last_name or ''}".strip(),
        age=_age(citizen.dob),
        gender=citizen.gender,
        healthpass_id=citizen.healthpass_id,
        healthpass_status=citizen.user.status if citizen.user else "active",
    )


def _has_active_consent(db: Session, citizen_id: str, org_id: str | None) -> bool:
    if not org_id:
        return False
    now = datetime.now(timezone.utc)
    for cr in db.query(ConsentRecord).filter(
        ConsentRecord.citizen_id == citizen_id,
        ConsentRecord.organization_id == org_id,
        ConsentRecord.status == "active",
    ):
        if cr.end_date is None or cr.end_date.replace(tzinfo=timezone.utc) >= now:
            return True
    return False


@router.get("/verify/patient/{healthpass_id}/full", response_model=dict)
def verify_patient_full(
    healthpass_id: str,
    current: CurrentUser = Depends(require_roles("verifier", "admin")),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Full citizen record for a verifier — ONLY when the citizen has granted
    active consent to this verifier's organization (SRS consent principle).
    Admins may always view."""
    citizen = db.query(Citizen).filter(Citizen.healthpass_id == services.card_id(healthpass_id)).first()
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Citizen not found")

    consent_ok = current.role == "admin"
    if not consent_ok:
        org = db.query(Organization).filter(Organization.admin_user_id == current.id).first()
        consent_ok = _has_active_consent(db, citizen.id, org.id if org else None)
    if not consent_ok:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Consent required. Send a verification request and ask the citizen to approve it.")

    write_audit(db, user_id=current.id, role=current.role, action="verify.patient.full_record",
                request=request, target_citizen_id=citizen.id)
    addr = db.query(Address).filter(Address.citizen_id == citizen.id).first()
    contacts = db.query(EmergencyContact).filter(EmergencyContact.citizen_id == citizen.id).all()
    return {
        "profile": {
            "name": f"{citizen.first_name} {citizen.last_name or ''}".strip(),
            "healthpass_id": citizen.healthpass_id, "age": _age(citizen.dob),
            "gender": citizen.gender, "blood_group": citizen.blood_group,
            "aadhaar": f"XXXX-XXXX-{citizen.aadhaar_last4}", "organ_donor": citizen.organ_donor,
            "insurance": citizen.insurance_info,
            "address": ", ".join(filter(None, [addr.address_line1, addr.city, addr.state, addr.pincode])) if addr else None,
        },
        "emergency_contacts": [{"name": e.name, "relationship": e.relationship_type, "mobile": e.mobile_number} for e in contacts],
        "diseases": [{"name": d.disease_name, "status": d.status, "date": str(d.diagnosis_date)} for d in
                     db.query(Disease).filter(Disease.citizen_id == citizen.id)],
        "allergies": [a.allergen for a in db.query(Allergy).filter(Allergy.citizen_id == citizen.id)],
        "prescriptions": [{"number": p.prescription_number, "diagnosis": p.diagnosis,
                           "date": p.prescription_date.isoformat()} for p in
                          db.query(Prescription).filter(Prescription.citizen_id == citizen.id)],
        "surgeries": [{"name": s.surgery_name, "outcome": s.outcome,
                       "date": s.surgery_date.isoformat()} for s in
                      db.query(Surgery).filter(Surgery.citizen_id == citizen.id)],
        "reports": [{"number": r.report_number, "type": r.report_type,
                     "date": r.report_date.isoformat()} for r in
                    db.query(Report).filter(Report.citizen_id == citizen.id)],
        "vaccinations": [{"vaccine": v.vaccine_name, "dose": v.dose_number} for v in
                         db.query(Vaccination).filter(Vaccination.citizen_id == citizen.id)],
        "certificates": [{"number": c.certificate_number, "type": c.certificate_type,
                          "status": c.status} for c in
                         db.query(Certificate).filter(Certificate.citizen_id == citizen.id)],
        "visits": [{"type": v.visit_type, "reason": v.reason, "description": v.description,
                    "date": v.visit_date.isoformat()} for v in
                   db.query(Visit).filter(Visit.citizen_id == citizen.id).order_by(Visit.visit_date.desc())],
        "documents": [{"id": d.id, "category": d.category, "title": d.title, "filename": d.filename}
                      for d in db.query(Document).filter(Document.citizen_id == citizen.id)],
    }


# --------------------------- Verifier portal --------------------------- #
@router.post("/verifiers/register", response_model=schemas.MessageResponse)
def register_verifier(
    name: str,
    org_type: str,
    email: str,
    password: str,
    registration_number: str | None = None,
    mobile: str | None = None,
    db: Session = Depends(get_db),
):
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    user = User(user_type="verifier", email=email, password_hash=hash_password(password), status="active")
    db.add(user)
    db.flush()
    org = Organization(
        name=name, org_type=org_type, registration_number=registration_number,
        email=email, mobile=mobile, admin_user_id=user.id, status="pending",
    )
    db.add(org)
    db.commit()
    return schemas.MessageResponse(message="Verifier registered (pending admin approval)")


@router.post("/verifications/request", response_model=schemas.VerificationRequestSchema)
def create_verification_request(
    body: schemas.VerificationRequestCreate,
    current: CurrentUser = Depends(require_roles("verifier", "admin")),
    db: Session = Depends(get_db),
    request: Request = None,
):
    citizen = None
    if body.citizen_id:
        citizen = db.get(Citizen, body.citizen_id)
    elif body.healthpass_id:
        citizen = db.query(Citizen).filter(Citizen.healthpass_id == services.card_id(body.healthpass_id)).first()
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Citizen not found")
    org = db.query(Organization).filter(Organization.admin_user_id == current.id).first()
    vr = VerificationRequest(
        citizen_id=citizen.id,
        organization_id=org.id if org else None,
        requester_label=body.requester_label or (org.name if org else "Verifier"),
        request_type=body.request_type,
        purpose=body.purpose,
        status="pending",
    )
    db.add(vr)
    # notify the citizen that a verifier is requesting access
    from ..models import Notification
    db.add(Notification(user_id=citizen.user_id, title="New verification request",
                        message=f"{vr.requester_label} requested: {body.request_type}", category="verification"))
    db.commit()
    db.refresh(vr)
    write_audit(db, user_id=current.id, role=current.role, action="verification_request.created",
                request=request, target_citizen_id=citizen.id)
    return vr


@router.get("/verifications/requests", response_model=list[dict])
def my_requests(
    current: CurrentUser = Depends(require_roles("verifier", "admin")),
    db: Session = Depends(get_db),
):
    """Access requests this verifier has sent, with their current status."""
    org = db.query(Organization).filter(Organization.admin_user_id == current.id).first()
    q = db.query(VerificationRequest)
    if current.role != "admin":
        if not org:
            return []
        q = q.filter(VerificationRequest.organization_id == org.id)
    out = []
    for r in q.order_by(VerificationRequest.created_date.desc()).limit(200):
        c = db.get(Citizen, r.citizen_id) if r.citizen_id else None
        out.append({
            "id": r.id,
            "citizen_name": f"{c.first_name} {c.last_name or ''}".strip() if c else None,
            "healthpass_id": c.healthpass_id if c else None,
            "request_type": r.request_type,
            "purpose": r.purpose,
            "status": r.status,
            "created_date": r.created_date,
        })
    return out


@router.get("/verifications/requests/{request_id}/result", response_model=dict)
def request_result(
    request_id: str,
    current: CurrentUser = Depends(require_roles("verifier", "admin")),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """What the verifier asked for — shown once the citizen approves and consent
    is active. Returns the requested certificates (with live validity) + basic
    patient identity."""
    vr = db.get(VerificationRequest, request_id)
    if not vr:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    org = db.query(Organization).filter(Organization.admin_user_id == current.id).first()
    if current.role != "admin" and (not org or vr.organization_id != org.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your request")

    citizen = db.get(Citizen, vr.citizen_id) if vr.citizen_id else None
    base = {
        "request_type": vr.request_type,
        "purpose": vr.purpose,
        "status": vr.status,
        "citizen_name": f"{citizen.first_name} {citizen.last_name or ''}".strip() if citizen else None,
        "healthpass_id": citizen.healthpass_id if citizen else None,
    }
    if vr.status != "approved":
        base["access"] = vr.status  # pending / rejected
        base["message"] = ("Waiting for the citizen to approve."
                           if vr.status == "pending" else "The citizen rejected this request.")
        return base

    consent_ok = current.role == "admin"
    if not consent_ok and citizen:
        consent_ok = _has_active_consent(db, citizen.id, vr.organization_id)
    if not consent_ok:
        base["access"] = "expired"
        base["message"] = "Consent has expired or been revoked. Send a new request."
        return base

    write_audit(db, user_id=current.id, role=current.role, action="verification_request.viewed",
                request=request, target_citizen_id=citizen.id)
    all_certs = db.query(Certificate).filter(Certificate.citizen_id == citizen.id).all()
    rt = (vr.request_type or "").lower()
    matched = [c for c in all_certs if rt and (rt in (c.certificate_type or "").lower())]
    show = matched or all_certs
    base["access"] = "granted"
    base["patient"] = {"name": base["citizen_name"], "age": _age(citizen.dob), "gender": citizen.gender}
    base["certificates"] = [
        {
            "certificate_number": c.certificate_number,
            "certificate_type": c.certificate_type,
            "title": c.title,
            "issue_date": str(c.issue_date) if c.issue_date else None,
            "expiry_date": str(c.expiry_date) if c.expiry_date else None,
            "result": _evaluate_certificate(db, c),
        }
        for c in show
    ]
    return base


@router.get("/verifications", response_model=list[dict])
def verification_history(
    current: CurrentUser = Depends(require_roles("verifier", "admin")),
    db: Session = Depends(get_db),
):
    logs = db.query(VerificationLog).order_by(VerificationLog.verification_date.desc()).limit(200).all()
    return [
        {
            "id": l.id,
            "certificate_type": l.certificate_type,
            "result": l.result,
            "organization": l.organization_label,
            "verified_at": l.verification_date,
            "ip_address": l.ip_address,
        }
        for l in logs
    ]


@router.get("/verifications/dashboard", response_model=dict)
def verifier_dashboard(
    current: CurrentUser = Depends(require_roles("verifier", "admin")),
    db: Session = Depends(get_db),
):
    logs = db.query(VerificationLog).all()
    return {
        "total": len(logs),
        "valid": sum(1 for l in logs if l.result == "valid"),
        "invalid": sum(1 for l in logs if l.result == "invalid"),
        "expired": sum(1 for l in logs if l.result == "expired"),
        "revoked": sum(1 for l in logs if l.result == "revoked"),
    }
