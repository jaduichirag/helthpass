"""Your own login details: mobile number and email. Hospital desk and support help."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import contact, guardians, ratelimit, services
from ..database import get_db
from ..deps import CurrentUser, get_current_user, no_family_acting, require_roles, write_audit
from ..models import Citizen, User
from ..security import verify_password

router = APIRouter(prefix="/api/v1", tags=["account"])


class MobileChange(BaseModel):
    mobile_number: str = Field(min_length=10, max_length=15)
    otp: str | None = Field(default=None, max_length=6)
    take_over: bool = False          # "this is my new SIM": move it off an old, unused account


class EmailChange(BaseModel):
    email: str = Field(default="", max_length=254)   # empty = remove (patients only)
    otp: str | None = Field(default=None, max_length=6)
    password: str | None = Field(default=None, max_length=128)   # staff: email is their login


class DeskMobileChange(MobileChange):
    id_checked: bool = False         # the desk looked at the patient's photo ID


def _mask_email(e: str | None) -> str | None:
    if not e or "@" not in e:
        return e
    name, dom = e.split("@", 1)
    return (name[:2] + "•" * max(1, len(name) - 2)) + "@" + dom


@router.get("/account/contact")
def my_contact(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    u = current.user
    return {"mobile_number": u.mobile_number, "email": u.email, "role": current.role,
            "email_login": current.role == "citizen" and bool(u.email),
            "acting": bool(current.acting_by)}


@router.post("/account/mobile")
def change_my_mobile(body: MobileChange, request: Request, current: CurrentUser = Depends(no_family_acting),
                     db: Session = Depends(get_db)):
    """First call sends an OTP to the new number; the second, with the OTP, saves it."""
    user = current.user
    mobile = contact.clean_mobile(body.mobile_number)
    if mobile == user.mobile_number:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That is already your number.")
    other = contact.check_number(db, mobile, user.id, body.take_over)
    key = f"change-mobile:{user.id}:{mobile}"
    if not body.otp:
        ratelimit.check(request, "change-mobile", user.id, per_id=(5, 3600))
        services.otp.send(key, db=db)
        return {"otp_sent": True, "to": guardians.mask(mobile)}
    if not services.otp.verify(key, body.otp.strip(), db=db):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Wrong or expired OTP")
    if other:
        contact.release(db, other, request, user.id, "self")
    old = user.mobile_number
    user.mobile_number = mobile
    contact.tell_old_number(db, user, old, mobile)
    db.commit()
    write_audit(db, user_id=user.id, role=current.role, action="contact.mobile_changed", request=request)
    return {"saved": True, "mobile_number": mobile}


@router.post("/account/email")
def change_my_email(body: EmailChange, request: Request, current: CurrentUser = Depends(no_family_acting),
                    db: Session = Depends(get_db)):
    user = current.user
    staff = current.role != "citizen"
    if staff and not (body.password and user.password_hash and verify_password(body.password, user.password_hash)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Enter your current password to change your login email.")
    if not body.email.strip():
        if staff:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Staff need an email to log in.")
        user.email = None
        db.commit()
        write_audit(db, user_id=user.id, role=current.role, action="contact.email_removed", request=request)
        return {"saved": True, "email": None}
    email = contact.clean_email(body.email)
    if email == (user.email or "").lower():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That is already your email.")
    if contact.email_taken(db, email, user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "This email is already used by another CareMyBit account.")
    key = f"change-email:{user.id}:{email}"
    if not body.otp:
        ratelimit.check(request, "change-email", user.id, per_id=(5, 3600))
        code = services.otp.send(key, db=db)
        services.email.send(email, "Your CareMyBit code", f"Your code to confirm this email is {code}. It works for 5 minutes.")
        return {"code_sent": True, "to": _mask_email(email)}
    if not services.otp.verify(key, body.otp.strip(), db=db):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Wrong or expired code")
    old = user.email
    user.email = email
    db.commit()
    if old:
        services.email.send(old, "Your CareMyBit email was changed",
                            f"Your CareMyBit login email was changed to {_mask_email(email)}. If this wasn't you, contact support.")
    write_audit(db, user_id=user.id, role=current.role, action="contact.email_changed", request=request)
    return {"saved": True, "email": email}


# ------------- Help at a hospital desk, or from CareMyBit support ------------- #
def desk_change(db: Session, citizen: Citizen, body: DeskMobileChange, request: Request, current: CurrentUser, how: str):
    """The patient is in front of the desk (or on a support call) with their card. The desk
    checks their photo ID; the OTP proves they hold the new number."""
    if not body.id_checked:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Check the patient's photo ID first, then tick the box.")
    a = guardians.age(citizen.dob)
    if a is not None and a < guardians.OWN_PHONE_AGE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Children under {guardians.OWN_PHONE_AGE} use their parent's number. Their parent manages this in My family.")
    user = db.get(User, citizen.user_id)
    mobile = contact.clean_mobile(body.mobile_number)
    if mobile == user.mobile_number:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That is already this patient's number.")
    other = contact.check_number(db, mobile, user.id, body.take_over, desk=True)
    key = f"desk-mobile:{citizen.id}:{mobile}"
    if not body.otp:
        ratelimit.check(request, "desk-mobile", current.id, per_id=(30, 3600))
        services.otp.send(key, db=db)
        return {"otp_sent": True, "to": guardians.mask(mobile)}
    if not services.otp.verify(key, body.otp.strip(), db=db):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Wrong or expired OTP")
    if other:
        contact.release(db, other, request, current.id, how)
    old = user.mobile_number
    user.mobile_number = mobile
    user.last_login = datetime.now(timezone.utc)   # identity was checked in person just now
    contact.tell_old_number(db, user, old, mobile)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action=f"contact.mobile_changed.{how}",
                request=request, target_citizen_id=citizen.id)
    return {"saved": True, "mobile": guardians.mask(mobile)}


@router.get("/admin/support/patient")
def support_find(q: str, current: CurrentUser = Depends(require_roles("admin")), db: Session = Depends(get_db),
                 request: Request = None):
    """Support looks up a patient by the CareMyBit ID on their card."""
    hid = services.card_id(q)
    c = db.query(Citizen).filter(Citizen.healthpass_id == hid).first()
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No CareMyBit ID like that.")
    u = db.get(User, c.user_id)
    write_audit(db, user_id=current.id, role="admin", action="support.patient_lookup", request=request,
                target_citizen_id=c.id)
    return {"citizen_id": c.id, "healthpass_id": c.healthpass_id,
            "name": f"{c.first_name} {c.last_name or ''}".strip(), "dob": c.dob.isoformat() if c.dob else None,
            "mobile": guardians.mask(u.mobile_number) if u.mobile_number else None,
            "email": _mask_email(u.email), "aadhaar_last4": c.aadhaar_last4}


@router.post("/admin/support/patient/{citizen_id}/mobile")
def support_change(citizen_id: str, body: DeskMobileChange, request: Request,
                   current: CurrentUser = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    c = db.get(Citizen, citizen_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    return desk_change(db, c, body, request, current, "support")


# ------------------------------------------------------------- preferences -- #
# Settings that follow the person to every device and survive logging out:
# the app language, and small screen choices (getting-started checklist, the
# reception calling panel). Saved on the user's own row.
import json  # noqa: E402

PREF_LANGS = ("en", "hi", "gu", "mr", "ta", "te", "bn", "kn", "ml", "pa", "or")
PREF_KEYS = {"steps", "calling_panel"}   # anything else is ignored
PREF_MAX_BYTES = 4000


class PreferencesBody(BaseModel):
    language: str | None = None
    ui: dict | None = None


def _pref_owner(current: CurrentUser) -> str:
    # A parent looking at a child's account keeps their own settings.
    return current.acting_by or current.id


def _prefs_out(u: User) -> dict:
    try:
        ui = json.loads(u.ui_prefs) if u.ui_prefs else {}
    except ValueError:
        ui = {}
    return {"language": u.language, "ui": ui if isinstance(ui, dict) else {}}


@router.get("/account/preferences")
def get_preferences(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return _prefs_out(db.get(User, _pref_owner(current)))


@router.put("/account/preferences")
def put_preferences(body: PreferencesBody, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    u = db.get(User, _pref_owner(current))
    if body.language is not None:
        if body.language not in PREF_LANGS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a language from the list")
        u.language = body.language
    if body.ui is not None:
        merged = {**_prefs_out(u)["ui"], **{k: v for k, v in body.ui.items() if k in PREF_KEYS}}
        raw = json.dumps(merged, separators=(",", ":"))
        if len(raw) > PREF_MAX_BYTES:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Too many settings to save")
        u.ui_prefs = raw
    db.commit()
    return _prefs_out(u)
