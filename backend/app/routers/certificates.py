"""Certificate viewing for citizens + QR image retrieval (SRS 26, 122)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .. import schemas, services
from ..database import get_db
from ..deps import get_current_citizen
from ..models import Certificate, Citizen, Doctor, Hospital

router = APIRouter(prefix="/api/v1/certificates", tags=["certificates"])


@router.get("", response_model=list[schemas.CertificateSchema])
def my_certificates(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return (
        db.query(Certificate)
        .filter(Certificate.citizen_id == citizen.id)
        .order_by(Certificate.created_date.desc())
        .all()
    )


@router.get("/{certificate_id}", response_model=schemas.CertificateSchema)
def get_certificate(certificate_id: str, citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    cert = db.get(Certificate, certificate_id)
    if not cert or cert.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Certificate not found")
    return cert


@router.get("/{certificate_id}/qr", response_model=dict)
def certificate_qr(certificate_id: str, citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    cert = db.get(Certificate, certificate_id)
    if not cert or cert.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Certificate not found")
    hospital = db.get(Hospital, cert.hospital_id) if cert.hospital_id else None
    doctor = db.get(Doctor, cert.doctor_id) if cert.doctor_id else None
    return {
        "certificate_number": cert.certificate_number,
        "qr_payload": cert.qr_payload,
        "qr_image": services.qr_png_base64(cert.qr_payload or cert.certificate_number),
        "issuing_hospital": hospital.hospital_name if hospital else None,
        "issuing_doctor": f"Dr. {doctor.first_name} {doctor.last_name or ''}".strip() if doctor else None,
    }
