"""Admin & Regulatory portal + public hospital registration (SRS 12, 69-84).

Hospital approval, doctor approval, verifier approval, user management,
registries, audit log access, platform analytics and feature permission toggles.
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import ratelimit, schemas, services
from ..database import get_db
from ..deps import CurrentUser, actor_names, require_roles, write_audit
from ..features import FEATURE_CATALOG, FEATURE_KEYS
from ..models import (
    AuditLog,
    Certificate,
    Citizen,
    Doctor,
    FeatureToggle,
    Hospital,
    Notification,
    Organization,
    User,
    VerificationLog,
)
from ..security import hash_password, password_problem

router = APIRouter(prefix="/api/v1", tags=["admin"])
AdminOnly = require_roles("admin", "government")


# --------------------------- Public hospital registration --------------------------- #
@router.post("/hospitals/register", response_model=schemas.HospitalSchema, tags=["hospital-portal"])
def register_hospital(body: schemas.HospitalRegisterRequest, db: Session = Depends(get_db),
                      request: Request = None):
    ratelimit.check(request, "hospital-register", body.email, per_ip=(5, 60 * 60), per_id=(5, 60 * 60))
    problem = password_problem(body.admin_password)
    if problem:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
    if db.query(User).filter(func.lower(User.email) == body.email.strip().lower()).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    user = User(user_type="hospital_admin", email=body.email, mobile_number=body.contact_number,
                password_hash=hash_password(body.admin_password), status="active")
    db.add(user)
    db.flush()
    hospital = Hospital(
        hospital_name=body.hospital_name, registration_number=body.registration_number,
        state=body.state, city=body.city, address=body.address, contact_number=body.contact_number,
        email=body.email, gst_number=body.gst_number, pan_number=body.pan_number,
        nabh_number=body.nabh_number, admin_user_id=user.id, status="pending",
    )
    db.add(hospital)
    db.commit()
    db.refresh(hospital)
    return hospital


# --------------------------- Email service check --------------------------- #
@router.get("/admin/email", response_model=dict)
def email_status(current: CurrentUser = Depends(require_roles("admin"))):
    from ..config import settings
    return {"ready": services.email.real, "provider": services.email.provider or None,
            "from": settings.EMAIL_FROM or None}


@router.post("/admin/email/test", response_model=dict)
def email_test(request: Request, current: CurrentUser = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    """Send a test email to the signed-in admin's own address."""
    ratelimit.rate_check(request, "email-test", per_ip=(10, 3600))
    u = db.get(User, current.id)
    if not u or not u.email:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Your account has no email address.")
    if not services.email.real:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No email service is set up yet.")
    ok = services.email.send(u.email, "CareMyBit test email",
                             "This is a test from CareMyBit. Emails to insurers and login codes can now be sent.")
    return {"sent": ok, "to": u.email}


# --------------------------- Dashboard --------------------------- #
@router.get("/admin/dashboard", response_model=dict)
def admin_dashboard(current: CurrentUser = Depends(AdminOnly), db: Session = Depends(get_db)):
    return {
        "citizens": db.query(Citizen).count(),
        "hospitals": {
            "pending": db.query(Hospital).filter(Hospital.status == "pending").count(),
            "approved": db.query(Hospital).filter(Hospital.status == "approved").count(),
            "suspended": db.query(Hospital).filter(Hospital.status == "suspended").count(),
        },
        "doctors": {
            "pending": db.query(Doctor).filter(Doctor.status == "pending").count(),
            "approved": db.query(Doctor).filter(Doctor.status == "approved").count(),
        },
        "verifiers": {
            "pending": db.query(Organization).filter(Organization.status == "pending").count(),
            "approved": db.query(Organization).filter(Organization.status == "approved").count(),
        },
        "certificates_issued": db.query(Certificate).count(),
        "verifications": db.query(VerificationLog).count(),
    }


# --------------------------- Hospital approvals --------------------------- #
@router.get("/admin/hospitals", response_model=list[schemas.HospitalSchema])
def list_hospitals(status_filter: str | None = None, current: CurrentUser = Depends(AdminOnly),
                   db: Session = Depends(get_db)):
    q = db.query(Hospital)
    if status_filter:
        q = q.filter(Hospital.status == status_filter)
    return q.order_by(Hospital.created_date.desc()).all()


@router.post("/admin/hospitals/{hospital_id}/action", response_model=schemas.HospitalSchema)
def hospital_action(
    hospital_id: str,
    body: schemas.ApprovalAction,
    current: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
    request: Request = None,
):
    hospital = db.get(Hospital, hospital_id)
    if not hospital:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hospital not found")
    mapping = {"approve": "approved", "reject": "rejected", "suspend": "suspended", "blacklist": "blacklisted"}
    if body.action not in mapping:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid action")
    hospital.status = mapping[body.action]
    if hospital.status == "approved" and not hospital.hospital_code:
        hospital.hospital_code = services.gen_hospital_code(db, (hospital.state or "GUJ")[:3].upper())
    if hospital.admin_user_id:
        db.add(Notification(user_id=hospital.admin_user_id, title="Hospital status update",
                            message=f"Your hospital is now {hospital.status}", category="approval"))
    db.commit()
    db.refresh(hospital)
    write_audit(db, user_id=current.id, role=current.role, action=f"hospital.{body.action}", request=request)
    return hospital


# --------------------------- Doctor approvals --------------------------- #
@router.get("/admin/doctors", response_model=list[schemas.DoctorSchema])
def list_doctors_admin(status_filter: str | None = None, current: CurrentUser = Depends(AdminOnly),
                       db: Session = Depends(get_db)):
    q = db.query(Doctor)
    if status_filter:
        q = q.filter(Doctor.status == status_filter)
    return q.all()


@router.post("/admin/doctors/{doctor_id}/action", response_model=schemas.DoctorSchema)
def doctor_action(
    doctor_id: str,
    body: schemas.ApprovalAction,
    current: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
    request: Request = None,
):
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doctor not found")
    mapping = {"approve": "approved", "reject": "rejected", "suspend": "suspended"}
    if body.action not in mapping:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid action")
    doctor.status = mapping[body.action]
    db.commit()
    db.refresh(doctor)
    write_audit(db, user_id=current.id, role=current.role, action=f"doctor.{body.action}", request=request)
    return doctor


# --------------------------- Verifier approvals --------------------------- #
@router.get("/admin/verifiers", response_model=list[dict])
def list_verifiers(current: CurrentUser = Depends(AdminOnly), db: Session = Depends(get_db)):
    return [
        {"id": o.id, "name": o.name, "org_type": o.org_type, "email": o.email, "status": o.status}
        for o in db.query(Organization).all()
    ]


@router.post("/admin/verifiers/{org_id}/action", response_model=schemas.MessageResponse)
def verifier_action(
    org_id: str,
    body: schemas.ApprovalAction,
    current: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    org = db.get(Organization, org_id)
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    mapping = {"approve": "approved", "reject": "rejected", "suspend": "suspended"}
    if body.action not in mapping:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid action")
    org.status = mapping[body.action]
    db.commit()
    return schemas.MessageResponse(message=f"Verifier {org.status}")


# --------------------------- User management --------------------------- #
@router.get("/admin/users", response_model=list[dict])
def list_users(current: CurrentUser = Depends(AdminOnly), db: Session = Depends(get_db)):
    return [
        {"id": u.id, "user_type": u.user_type, "email": u.email, "mobile": u.mobile_number,
         "status": u.status, "last_login": u.last_login}
        for u in db.query(User).limit(500).all()
    ]


@router.post("/admin/users/{user_id}/suspend", response_model=schemas.MessageResponse)
def suspend_user(user_id: str, current: CurrentUser = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if user.id == current.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot suspend your own account")
    user.status = "suspended"
    user.token_version = int(user.token_version or 0) + 1  # ends their open sessions now
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action=f"admin.user_suspended:{user.id}")
    return schemas.MessageResponse(message="User suspended")


@router.post("/admin/users/{user_id}/activate", response_model=schemas.MessageResponse)
def activate_user(user_id: str, current: CurrentUser = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    user.status = "active"
    db.commit()
    return schemas.MessageResponse(message="User activated")


# --------------------------- Audit & analytics --------------------------- #
@router.get("/admin/audit", response_model=list[schemas.AuditLogSchema])
def audit_logs(current: CurrentUser = Depends(AdminOnly), db: Session = Depends(get_db)):
    logs = db.query(AuditLog).order_by(AuditLog.created_date.desc()).limit(300).all()
    names = actor_names(db, logs)
    patients = {}
    for cid in {l.target_citizen_id for l in logs if l.target_citizen_id}:
        c = db.get(Citizen, cid)
        if c:
            patients[cid] = f"{c.first_name} {c.last_name or ''}".strip()
    out = []
    for l in logs:
        row = schemas.AuditLogSchema.model_validate(l)
        row.actor_name = names.get(l.user_id)
        row.target_name = patients.get(l.target_citizen_id)
        out.append(row)
    return out


# --------------------------- Feature permissions (role toggles) --------------------------- #
@router.get("/admin/permissions", response_model=list[dict])
def list_permissions(current: CurrentUser = Depends(AdminOnly), db: Session = Depends(get_db)):
    """Every feature with its on/off state (default ON), grouped by module/role."""
    toggles = {t.feature_key: t.enabled for t in db.query(FeatureToggle).all()}
    return [
        {
            "key": f["key"],
            "label": f["label"],
            "module": f["module"],
            "roles": f["roles"],
            "enabled": toggles.get(f["key"], True),
        }
        for f in FEATURE_CATALOG
    ]


@router.put("/admin/permissions/{feature_key}", response_model=dict)
def set_permission(
    feature_key: str,
    enabled: bool = Body(..., embed=True),
    current: CurrentUser = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
    request: Request = None,
):
    if feature_key not in FEATURE_KEYS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown feature")
    ft = db.get(FeatureToggle, feature_key)
    if ft is None:
        ft = FeatureToggle(feature_key=feature_key, enabled=enabled)
        db.add(ft)
    else:
        ft.enabled = enabled
    db.commit()
    write_audit(db, user_id=current.id, role=current.role,
                action=f"permission.{'enabled' if enabled else 'disabled'}:{feature_key}", request=request)
    return {"key": feature_key, "enabled": enabled}


@router.get("/analytics/dashboard", response_model=dict)
def analytics(current: CurrentUser = Depends(AdminOnly), db: Session = Depends(get_db)):
    return {
        "total_citizens": db.query(Citizen).count(),
        "total_hospitals": db.query(Hospital).count(),
        "approved_hospitals": db.query(Hospital).filter(Hospital.status == "approved").count(),
        "total_doctors": db.query(Doctor).count(),
        "total_certificates": db.query(Certificate).count(),
        "total_verifications": db.query(VerificationLog).count(),
    }
