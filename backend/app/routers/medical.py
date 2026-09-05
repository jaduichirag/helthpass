"""Citizen-facing medical record reads (diseases, allergies, prescriptions,
surgeries, reports, vaccinations) + full medical history timeline."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from .. import schemas, services
from ..database import get_db
from ..deps import get_current_citizen
from ..models import (
    Allergy,
    Citizen,
    Disease,
    Doctor,
    Hospital,
    Prescription,
    Report,
    Surgery,
    Vaccination,
)

router = APIRouter(prefix="/api/v1", tags=["medical-records"])


@router.get("/diseases", response_model=list[schemas.DiseaseSchema])
def my_diseases(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return db.query(Disease).filter(Disease.citizen_id == citizen.id).order_by(Disease.diagnosis_date.desc()).all()


@router.get("/allergies", response_model=list[schemas.AllergySchema])
def my_allergies(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return db.query(Allergy).filter(Allergy.citizen_id == citizen.id).all()


@router.post("/allergies", response_model=schemas.AllergySchema)
def add_allergy(
    body: schemas.AllergySchema,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
):
    a = Allergy(citizen_id=citizen.id, allergen=body.allergen, severity=body.severity, notes=body.notes)
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


@router.get("/prescriptions", response_model=list[schemas.PrescriptionSchema])
def my_prescriptions(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return (
        db.query(Prescription)
        .filter(Prescription.citizen_id == citizen.id)
        .order_by(Prescription.prescription_date.desc())
        .all()
    )


@router.get("/prescriptions/{prescription_id}/pdf")
def prescription_pdf(prescription_id: str, citizen: Citizen = Depends(get_current_citizen),
                     db: Session = Depends(get_db)):
    rx = db.get(Prescription, prescription_id)
    if not rx or rx.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prescription not found")
    doctor = db.get(Doctor, rx.doctor_id) if rx.doctor_id else None
    hospital = db.get(Hospital, rx.hospital_id) if rx.hospital_id else None
    pdf = services.prescription_pdf(rx, citizen, doctor, hospital)
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{rx.prescription_number}.pdf"'})


@router.get("/surgeries", response_model=list[schemas.SurgerySchema])
def my_surgeries(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return (
        db.query(Surgery)
        .filter(Surgery.citizen_id == citizen.id)
        .order_by(Surgery.surgery_date.desc())
        .all()
    )


@router.get("/reports", response_model=list[schemas.ReportSchema])
def my_reports(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return db.query(Report).filter(Report.citizen_id == citizen.id).order_by(Report.report_date.desc()).all()


@router.get("/vaccinations", response_model=list[schemas.VaccinationSchema])
def my_vaccinations(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return db.query(Vaccination).filter(Vaccination.citizen_id == citizen.id).all()


@router.get("/medical-history", response_model=dict)
def medical_history(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Complete health timeline (SRS 20)."""
    return {
        "diseases": [schemas.DiseaseSchema.model_validate(d).model_dump() for d in
                     db.query(Disease).filter(Disease.citizen_id == citizen.id)],
        "surgeries": [schemas.SurgerySchema.model_validate(s).model_dump() for s in
                      db.query(Surgery).filter(Surgery.citizen_id == citizen.id)],
        "prescriptions": [schemas.PrescriptionSchema.model_validate(p).model_dump() for p in
                          db.query(Prescription).filter(Prescription.citizen_id == citizen.id)],
        "reports": [schemas.ReportSchema.model_validate(r).model_dump() for r in
                    db.query(Report).filter(Report.citizen_id == citizen.id)],
        "vaccinations": [schemas.VaccinationSchema.model_validate(v).model_dump() for v in
                         db.query(Vaccination).filter(Vaccination.citizen_id == citizen.id)],
        "allergies": [schemas.AllergySchema.model_validate(a).model_dump() for a in
                      db.query(Allergy).filter(Allergy.citizen_id == citizen.id)],
    }
