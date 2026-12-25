"""A patient's own data: download a full copy, or delete the account (30-day grace period)."""
from __future__ import annotations

import os
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import privacy, ratelimit, services
from ..config import settings
from ..database import get_db
from ..deps import (CurrentUser, no_family_acting, get_current_citizen, get_current_hospital, get_current_user, require_active_staff,
                    require_roles, write_audit)
from ..models import Citizen, Notification, User

router = APIRouter(prefix="/api/v1/citizens/me", tags=["my data"])


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() + "Z" if d else None


@router.get("/export")
def export(request: Request, background: BackgroundTasks, citizen: Citizen = Depends(get_current_citizen),
           current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    ratelimit.check(request, "data-export", current.id, per_ip=(20, 3600), per_id=(5, 3600))
    path = privacy.export_zip(db, citizen)
    background.add_task(os.remove, path)
    write_audit(db, user_id=current.id, role=current.role, action="data.exported",
                target_citizen_id=citizen.id, request=request)
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return FileResponse(path, media_type="application/zip", filename=f"CareMyBit-{citizen.healthpass_id}-{day}.zip",
                        headers={"Cache-Control": "no-store"})


@router.get("/deletion")
def deletion_status(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    user = db.get(User, citizen.user_id)
    keep = privacy.retention(db, citizen)
    return {"scheduled": bool(user.deletion_requested_at), "requested_at": _iso(user.deletion_requested_at),
            "delete_on": _iso(privacy.delete_on(db, user, citizen)), "keep_forever": keep["days"] is None,
            "period": keep["label"], "period_set_by": keep["set_by"]}


@router.post("/deletion/otp")
def deletion_otp(request: Request, citizen: Citizen = Depends(get_current_citizen),
                 current: CurrentUser = Depends(no_family_acting), db: Session = Depends(get_db)):
    """Send an OTP to the patient's mobile to confirm it is really them."""
    ratelimit.check(request, "request-otp", current.id)
    user = db.get(User, citizen.user_id)
    if not user.mobile_number:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No mobile number on this account")
    services.otp.send(user.mobile_number, db=db)
    return {"message": f"OTP sent to the mobile ending {user.mobile_number[-4:]}",
            "detail": "Demo mode: use 123456" if settings.demo_otp else None}


class DeletionBody(BaseModel):
    otp: str = Field(min_length=4, max_length=8)


@router.post("/deletion")
def request_deletion(body: DeletionBody, request: Request, citizen: Citizen = Depends(get_current_citizen),
                     current: CurrentUser = Depends(no_family_acting), db: Session = Depends(get_db)):
    ratelimit.check(request, "verify-otp", current.id)
    user = db.get(User, citizen.user_id)
    if not (user.mobile_number and services.otp.verify(user.mobile_number, body.otp.strip(), db=db)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Wrong or expired OTP")
    if not user.deletion_requested_at:
        user.deletion_requested_at = datetime.now(timezone.utc).replace(tzinfo=None)
        privacy.revoke_hospital_access(db, citizen)
        # End every other session: a stolen phone can't keep using the account.
        user.token_version = (user.token_version or 0) + 1
        when = privacy.delete_on(db, user, citizen)
        msg = (f"Your account and records will be deleted on {when:%d %b %Y}. " if when else
               "Your account is closed. A hospital that treated you keeps records permanently, so they are not erased. ")
        db.add(Notification(user_id=user.id, category="account", title="Account scheduled for deletion",
                            message=msg + "Log in and choose 'Keep my account' to cancel."))
        db.commit()
        write_audit(db, user_id=current.id, role=current.role, action="account.deletion_requested",
                    target_citizen_id=citizen.id, request=request)
    return deletion_status(citizen, db)


@router.delete("/deletion")
def cancel_deletion(request: Request, citizen: Citizen = Depends(get_current_citizen),
                    current: CurrentUser = Depends(no_family_acting), db: Session = Depends(get_db)):
    user = db.get(User, citizen.user_id)
    if user.deletion_requested_at:
        user.deletion_requested_at = None
        db.add(Notification(user_id=user.id, category="account", title="Account deletion cancelled",
                            message="Your account and records will be kept."))
        db.commit()
        write_audit(db, user_id=current.id, role=current.role, action="account.deletion_cancelled",
                    target_citizen_id=citizen.id, request=request)
    return deletion_status(citizen, db)


# ------------------------------------------------------------------ hospital setting
hospital_router = APIRouter(prefix="/api/v1/hospitals/record-retention", tags=["my data"],
                            dependencies=[Depends(require_active_staff)])


class RetentionBody(BaseModel):
    period: str


@hospital_router.get("")
def get_retention(current: CurrentUser = Depends(require_roles("hospital_admin")), db: Session = Depends(get_db)):
    h = get_current_hospital(current, db)
    key = h.record_retention or "30d"
    return {"period": key, "label": privacy.RETENTION_LABEL[key],
            "options": [{"value": k, "label": v} for k, v in privacy.RETENTION_LABEL.items()]}


@hospital_router.put("")
def set_retention(body: RetentionBody, request: Request, current: CurrentUser = Depends(require_roles("hospital_admin")),
                  db: Session = Depends(get_db)):
    if body.period not in privacy.RETENTION:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose 30 days, 6 months, 1 year, 5 years or never")
    h = get_current_hospital(current, db)
    h.record_retention = body.period
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="hospital.record_retention_changed", request=request)
    return get_retention(current, db)
