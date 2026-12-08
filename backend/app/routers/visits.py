"""Clinical visits / encounters (SRS 20, 42, 43).

Each visit records date/time, reason ('what they came for') and description.
Hospital staff create visits; citizens view their own visit history; hospital
staff view a patient's visit history.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .. import care_access, schemas
from ..database import get_db
from ..deps import require_active_staff, CurrentUser, get_current_citizen, get_current_user, write_audit
from ..models import Citizen, Doctor, Hospital, Notification, Visit

router = APIRouter(prefix="/api/v1/visits", tags=["visits"], dependencies=[Depends(require_active_staff)])


def _decorate(db: Session, v: Visit) -> schemas.VisitSchema:
    out = schemas.VisitSchema.model_validate(v)
    if v.hospital_id:
        h = db.get(Hospital, v.hospital_id)
        out.hospital_name = h.hospital_name if h else None
    if v.doctor_id:
        d = db.get(Doctor, v.doctor_id)
        out.doctor_name = f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None
    return out


@router.post("", response_model=schemas.VisitSchema)
def create_visit(
    body: schemas.VisitCreate,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    if current.role not in ("hospital_admin", "doctor", "nurse"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only hospital staff can record visits")
    citizen = db.get(Citizen, body.citizen_id)
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    hospital = db.query(Hospital).filter(Hospital.admin_user_id == current.id).first()
    doctor = db.query(Doctor).filter(Doctor.user_id == current.id).first()
    if doctor and not hospital and doctor.hospital_id:
        hospital = db.get(Hospital, doctor.hospital_id)

    visit = Visit(
        citizen_id=body.citizen_id,
        hospital_id=hospital.id if hospital else None,
        doctor_id=doctor.id if doctor else None,
        visit_type=body.visit_type,
        reason=body.reason,
        description=body.description,
        visit_date=body.visit_date or datetime.now(timezone.utc),
        created_by_user_id=current.id,
    )
    db.add(visit)
    db.add(Notification(user_id=citizen.user_id, title="Visit recorded",
                        message=f"{body.visit_type} visit — {body.reason}", category="visit"))
    db.commit()
    db.refresh(visit)
    write_audit(db, user_id=current.id, role=current.role, action="visit.recorded",
                request=request, target_citizen_id=body.citizen_id)
    return _decorate(db, visit)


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
    if current.role not in ("hospital_admin", "doctor", "nurse", "admin", "government"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not permitted")
    visits = (
        db.query(Visit).filter(Visit.citizen_id == citizen_id)
        .order_by(Visit.visit_date.desc()).all()
    )
    if current.role in ("hospital_admin", "doctor", "nurse"):
        # Other hospitals' visits only with the patient's consent.
        hospital_id = staff_hospital_id(db, current.id)
        full = care_access.has_full_access(db, citizen_id, hospital_id)
        visits = [v for v in visits if care_access.can_see(v.hospital_id, hospital_id, full)]
    return [_decorate(db, v) for v in visits]


def staff_hospital_id(db: Session, user_id: str) -> str | None:
    hospital = db.query(Hospital).filter(Hospital.admin_user_id == user_id).first()
    if hospital:
        return hospital.id
    doctor = db.query(Doctor).filter(Doctor.user_id == user_id).first()
    return doctor.hospital_id if doctor else None
