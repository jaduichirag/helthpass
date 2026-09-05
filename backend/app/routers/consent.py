"""Consent management + citizen-side verification request handling (SRS 14, 29, 30)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..deps import get_current_citizen, write_audit
from ..models import Citizen, ConsentRecord, Notification, Organization, VerificationRequest

router = APIRouter(prefix="/api/v1/consents", tags=["consent"])

_DURATION = {
    "one_time": None,
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
    "permanent": None,
}


def _end_date(consent_type: str) -> datetime | None:
    delta = _DURATION.get(consent_type)
    if delta is None:
        return None
    return datetime.now(timezone.utc) + delta


@router.get("", response_model=list[schemas.ConsentSchema])
def list_consents(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return (
        db.query(ConsentRecord)
        .filter(ConsentRecord.citizen_id == citizen.id)
        .order_by(ConsentRecord.start_date.desc())
        .all()
    )


@router.post("", response_model=schemas.ConsentSchema)
def grant_consent(
    body: schemas.ConsentCreate,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
    request: Request = None,
):
    if body.consent_type not in _DURATION:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid consent type")
    label = body.grantee_label
    if body.organization_id:
        org = db.get(Organization, body.organization_id)
        if org:
            label = org.name
    consent = ConsentRecord(
        citizen_id=citizen.id,
        organization_id=body.organization_id,
        grantee_label=label,
        consent_type=body.consent_type,
        purpose=body.purpose,
        scope=body.scope,
        end_date=_end_date(body.consent_type),
        status="active",
    )
    db.add(consent)
    db.commit()
    db.refresh(consent)
    write_audit(db, user_id=citizen.user_id, role="citizen", action="consent.granted",
                request=request, target_citizen_id=citizen.id)
    return consent


@router.delete("/{consent_id}", response_model=schemas.MessageResponse)
def revoke_consent(
    consent_id: str,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
    request: Request = None,
):
    consent = db.get(ConsentRecord, consent_id)
    if not consent or consent.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Consent not found")
    consent.status = "revoked"
    db.commit()
    write_audit(db, user_id=citizen.user_id, role="citizen", action="consent.revoked",
                request=request, target_citizen_id=citizen.id)
    return schemas.MessageResponse(message="Consent revoked")


# ---- verification requests addressed to the citizen ----
@router.get("/verification-requests", response_model=list[schemas.VerificationRequestSchema])
def my_verification_requests(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return (
        db.query(VerificationRequest)
        .filter(VerificationRequest.citizen_id == citizen.id)
        .order_by(VerificationRequest.created_date.desc())
        .all()
    )


@router.post("/verification-requests/{request_id}/respond", response_model=schemas.MessageResponse)
def respond_verification_request(
    request_id: str,
    action: schemas.ApprovalAction,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
    request: Request = None,
):
    vr = db.get(VerificationRequest, request_id)
    if not vr or vr.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    if action.action == "approve":
        vr.status = "approved"
        # auto-create a short consent so the verifier can proceed
        consent = ConsentRecord(
            citizen_id=citizen.id,
            organization_id=vr.organization_id,
            grantee_label=vr.requester_label,
            consent_type="7d",
            purpose=vr.purpose or vr.request_type,
            scope=vr.request_type,
            end_date=_end_date("7d"),
            status="active",
        )
        db.add(consent)
    elif action.action == "reject":
        vr.status = "rejected"
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "action must be approve or reject")

    # notify the requesting verifier organisation
    if vr.organization_id:
        org = db.get(Organization, vr.organization_id)
        if org and org.admin_user_id:
            verb = "approved" if vr.status == "approved" else "rejected"
            db.add(Notification(
                user_id=org.admin_user_id,
                title=f"Verification request {verb}",
                message=f"{citizen.first_name} {citizen.last_name or ''} {verb} your '{vr.request_type}' request.",
                category="verification",
            ))
    db.commit()
    write_audit(db, user_id=citizen.user_id, role="citizen", action=f"verification_request.{vr.status}",
                request=request, target_citizen_id=citizen.id)
    return schemas.MessageResponse(message=f"Request {vr.status}")
