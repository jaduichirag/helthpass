"""Care-access endpoints (portal side; the FHIR API uses the same service).

Hospital staff:  request access (OTP / app / break-glass), confirm the OTP,
                 see their current access to a patient and the hospital's grants.
Citizens:        see who asked, approve / decline, revoke at any time.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import care_access as ca
from ..database import get_db
from ..deps import require_active_staff, CurrentUser, get_current_citizen, get_current_hospital, require_roles, write_audit
from ..models import CareAccess, Citizen, Hospital, ShareCode
from .. import ratelimit

router = APIRouter(prefix="/api/v1/care-access", tags=["care-access"], dependencies=[Depends(require_active_staff)])

HospitalStaff = require_roles("hospital_admin", "doctor", "nurse", "receptionist")


class AccessRequestBody(BaseModel):
    citizen_id: str
    method: str  # otp | app | break_glass
    reason: str | None = None
    days: int | None = None


class OtpBody(BaseModel):
    otp: str


class ShareBody(BaseModel):
    scope: str = "full"
    hours: int = 24
    items: list[str] | None = None   # scope "some": ids of the records picked


class RedeemBody(BaseModel):
    code: str


@router.post("/share-code")
def make_share_code(body: ShareBody, request: Request, citizen: Citizen = Depends(get_current_citizen),
                    db: Session = Depends(get_db)):
    """The patient makes a one-time code (and QR) for the doctor in front of them."""
    ratelimit.check(request, "share-code", citizen.id, per_id=(30, 3600))
    row, code = ca.make_code(db, citizen=citizen, scope=body.scope, hours=body.hours, items=body.items)
    write_audit(db, user_id=citizen.user_id, role="citizen", action=f"care_access.code_made:{row.scope}",
                request=request, target_citizen_id=citizen.id)
    from .. import services
    return {**ca.code_status(db, row), "code": code, "qr": f"CMBSHARE:{code}",
            "qr_image": services.qr_png_base64(f"CMBSHARE:{code}")}


@router.get("/share-code/{code_id}")
def share_code_status(code_id: str, citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    row = db.get(ShareCode, code_id)
    if not row or row.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Share code not found")
    return ca.code_status(db, row)


@router.delete("/share-code/{code_id}")
def cancel_share_code(code_id: str, citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    row = db.get(ShareCode, code_id)
    if not row or row.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Share code not found")
    if not row.used_at:
        row.cancelled = True
        db.commit()
    return ca.code_status(db, row)


@router.post("/redeem")
def redeem_share_code(
    body: RedeemBody,
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Staff type or scan the patient's share code; the hospital gets the access the patient chose."""
    # Six digits are few: a hospital gets a handful of tries, not a million.
    ratelimit.check(request, "share-redeem", hospital.id, per_ip=(20, 600), per_id=(20, 600))
    grant = ca.redeem_code(db, code=body.code, hospital=hospital, user_id=current.id)
    write_audit(db, user_id=current.id, role=current.role, action=f"care_access.granted:code:{grant.scope}",
                request=request, target_citizen_id=grant.citizen_id)
    return ca.serialize(db, grant)


@router.post("/request")
def request_access(
    body: AccessRequestBody,
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    citizen = db.get(Citizen, body.citizen_id)
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    if body.method == "break_glass" and current.role == "receptionist":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Emergency access is for doctors and nurses.")
    grant = ca.request_access(db, citizen=citizen, hospital=hospital, method=body.method,
                              reason=body.reason, days=body.days, user_id=current.id)
    write_audit(db, user_id=current.id, role=current.role, action=f"care_access.requested:{body.method}",
                request=request, target_citizen_id=citizen.id)
    return ca.serialize(db, grant)


@router.post("/{grant_id}/verify-otp")
def verify_otp(
    grant_id: str,
    body: OtpBody,
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    grant = db.get(CareAccess, grant_id)
    if not grant:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Access request not found")
    grant = ca.verify_otp(db, grant=grant, hospital=hospital, code=body.otp)
    write_audit(db, user_id=current.id, role=current.role, action="care_access.granted:otp",
                request=request, target_citizen_id=grant.citizen_id)
    return ca.serialize(db, grant)


@router.get("/patient/{citizen_id}")
def access_for_patient(
    citizen_id: str,
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    """This hospital's current access to one patient (latest request)."""
    g = ca.latest_for(db, citizen_id, hospital.id)
    return {"full_access": ca.has_full_access(db, citizen_id, hospital.id),
            "latest": ca.serialize(db, g) if g else None}


@router.get("/hospital")
def hospital_grants(
    current: CurrentUser = Depends(HospitalStaff),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    grants = (db.query(CareAccess).filter(CareAccess.hospital_id == hospital.id)
              .order_by(CareAccess.requested_at.desc()).limit(200).all())
    return [ca.serialize(db, ca._refresh(db, g)) for g in grants]


@router.get("/mine")
def my_grants(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    grants = (db.query(CareAccess).filter(CareAccess.citizen_id == citizen.id)
              .order_by(CareAccess.requested_at.desc()).all())
    return [ca.serialize(db, ca._refresh(db, g)) for g in grants]


def _decide(action: str):
    def handler(
        grant_id: str,
        citizen: Citizen = Depends(get_current_citizen),
        db: Session = Depends(get_db),
        request: Request = None,
    ):
        grant = db.get(CareAccess, grant_id)
        if not grant:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Access request not found")
        grant = ca.decide(db, grant=grant, citizen=citizen, action=action)
        write_audit(db, user_id=citizen.user_id, role="citizen", action=f"care_access.{action}",
                    request=request, target_citizen_id=citizen.id)
        return ca.serialize(db, grant)

    handler.__name__ = f"{action}_access"
    return handler


for _action in ("approve", "reject", "revoke"):
    router.add_api_route(f"/{{grant_id}}/{_action}", _decide(_action), methods=["POST"])
