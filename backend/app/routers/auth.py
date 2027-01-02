"""Authentication & registration (citizens, hospitals, login, tokens).

Implements SRS 10 (Authentication Architecture) and 116 (Auth Service APIs).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from jose import jwt
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import contact, ratelimit, schemas, services
from ..config import settings
from ..database import get_db
from ..deps import CurrentUser, oauth2_scheme, end_all_sessions, get_current_user, revoke_token, session_user, write_audit
from ..models import AuditLog, Citizen, Doctor, Hospital, Organization, User
from ..security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    password_problem,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _registration_token(profile: dict) -> str:
    payload = {
        "type": "register",
        "profile": profile,
        "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _profile_name(citizen: Citizen) -> str:
    return f"{citizen.first_name} {citizen.last_name or ''}".strip()


def _who(db: Session, user: User, role: str) -> tuple[str | None, str | None, str | None]:
    """The profile, CareMyBit ID and name shown in the top bar for this account."""
    profile_id = healthpass_id = name = None
    if role == "citizen":
        c = db.query(Citizen).filter(Citizen.user_id == user.id).first()
        if c:
            profile_id, healthpass_id, name = c.id, c.healthpass_id, _profile_name(c)
    elif role == "hospital_admin":
        h = db.query(Hospital).filter(Hospital.admin_user_id == user.id).first()
        if h:
            profile_id, name = h.id, h.hospital_name
    elif role == "doctor":
        d = db.query(Doctor).filter(Doctor.user_id == user.id).first()
        if d:
            profile_id, name = d.id, f"Dr. {d.first_name} {d.last_name or ''}".strip()
    elif role in ("nurse", "receptionist"):
        from ..deps import staff_member
        m = staff_member(db, user.id)
        if m:
            profile_id, name = m.id, f"{m.first_name} {m.last_name or ''}".strip()
    elif role == "verifier":
        o = db.query(Organization).filter(Organization.admin_user_id == user.id).first()
        if o:
            profile_id, name = o.id, o.name

    return profile_id, healthpass_id, name


def _tokens_for(user: User, role: str, profile_id: str | None = None,
                healthpass_id: str | None = None, name: str | None = None,
                act: str | None = None, sid: str | None = None) -> schemas.TokenResponse:
    from ..security import new_session_id
    sid = sid or new_session_id()
    return schemas.TokenResponse(
        access_token=create_access_token(user.id, role, user.token_version or 0, act, sid),
        refresh_token=create_refresh_token(user.id, role, user.token_version or 0, act, sid),
        role=role,
        user_id=user.id,
        profile_id=profile_id,
        healthpass_id=healthpass_id,
        name=name,
    )


# --------------------------- Citizen registration --------------------------- #
@router.post("/register", response_model=schemas.MessageResponse)
def register_citizen(body: schemas.CitizenRegisterRequest, db: Session = Depends(get_db),
                     request: Request = None):
    ratelimit.check(request, "register", body.mobile_number)
    if not services.aadhaar.verify(body.aadhaar_number):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid Aadhaar number")

    # uniqueness checks
    existing = (
        db.query(Citizen)
        .filter(Citizen.aadhaar_last4 == services.aadhaar.last4(body.aadhaar_number))
        .all()
    )
    for c in existing:
        if services.aadhaar.matches(c.aadhaar_encrypted, body.aadhaar_number):
            raise HTTPException(status.HTTP_409_CONFLICT, "Aadhaar already registered")
    mobile = contact.clean_mobile(body.mobile_number)
    other = contact.holder_of(db, mobile)
    if other and contact.used_recently(other):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Mobile number already registered. Log in instead. If this is your new number and "
                            "the account isn't yours, a CareMyBit hospital reception can help.")
    if other and not body.take_over:
        raise contact.TakeOverNeeded(
            "This number is on an older CareMyBit account that hasn't been used for a while. If you got this "
            "number recently (a new SIM), confirm it to continue. The other person keeps their ID and records.")
    body.mobile_number = mobile

    services.otp.send(body.mobile_number, db=db)
    token = _registration_token(
        {
            # The token is readable by the client, so Aadhaar travels encrypted.
            "aadhaar_enc": services.aadhaar.encrypt(body.aadhaar_number),
            "mobile_number": body.mobile_number,
            "first_name": body.first_name,
            "last_name": body.last_name,
            "dob": body.dob.isoformat() if body.dob else None,
            "gender": body.gender,
            "blood_group": body.blood_group,
            "take_over": bool(other),
        }
    )
    return schemas.MessageResponse(
        message="OTP sent. Verify to complete registration.",
        detail=f"registration_token={token}",
    )


@router.post("/verify-otp", response_model=schemas.TokenResponse)
def verify_otp(body: schemas.OTPVerifyRequest, db: Session = Depends(get_db), request: Request = None):
    ratelimit.check(request, "verify-otp", body.mobile_number)
    if not body.registration_token:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "registration_token required")
    payload = decode_token(body.registration_token)
    if not payload or payload.get("type") != "register":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired registration token")
    profile = payload["profile"]
    try:
        body.mobile_number = contact.clean_mobile(body.mobile_number)
    except HTTPException:
        pass
    if profile["mobile_number"] != body.mobile_number:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mobile number mismatch")
    if not services.otp.verify(body.mobile_number, body.otp, db=db):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired OTP")
    aadhaar_number = services.aadhaar.decrypt(profile.get("aadhaar_enc"))
    if not aadhaar_number:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired registration token")
    other = contact.holder_of(db, body.mobile_number)
    if other and (contact.used_recently(other) or not profile.get("take_over")):
        raise HTTPException(status.HTTP_409_CONFLICT, "Mobile number already registered")

    user = User(user_type="citizen", mobile_number=profile["mobile_number"], status="active")
    db.add(user)
    db.flush()

    dob = profile.get("dob")
    citizen = Citizen(
        user_id=user.id,
        healthpass_id=services.gen_healthpass_id(db),
        aadhaar_encrypted=services.aadhaar.encrypt(aadhaar_number),
        aadhaar_last4=services.aadhaar.last4(aadhaar_number),
        first_name=profile["first_name"],
        last_name=profile.get("last_name"),
        dob=datetime.fromisoformat(dob).date() if dob else None,
        gender=profile.get("gender"),
        blood_group=profile.get("blood_group"),
    )
    db.add(citizen)
    db.flush()
    if other:
        contact.release(db, other, request, user.id, "new_registration")
    db.commit()
    db.refresh(citizen)
    write_audit(db, user_id=user.id, role="citizen", action="citizen.registered", request=request)
    return _tokens_for(user, "citizen", citizen.id, citizen.healthpass_id, _profile_name(citizen))


# --------------------------- Login / OTP --------------------------- #
@router.post("/request-otp", response_model=schemas.MessageResponse)
def request_login_otp(body: schemas.RequestOTPRequest, db: Session = Depends(get_db),
                      request: Request = None):
    ratelimit.check(request, "request-otp", body.identifier)
    user = _find_user_by_identifier(db, body.identifier)
    # Same answer whether or not the account exists, so the endpoint cannot be
    # used to find out who is registered.
    if body.channel == "email":
        if user and user.user_type == "citizen" and user.email and user.status != "suspended":
            code = services.otp.send(f"email-login:{user.id}", db=db)
            services.email.send(user.email, "Your CareMyBit login code", f"Your login code is {code}. It works for 5 minutes.")
        return schemas.MessageResponse(message="If this account has an email, a code has been sent to it",
                                       detail="Demo mode: use 123456" if settings.demo_otp else None)
    if user and user.mobile_number and user.status != "suspended":
        services.otp.send(user.mobile_number, db=db)
    return schemas.MessageResponse(
        message="If this number is registered, an OTP has been sent",
        detail="Demo mode: use 123456" if settings.demo_otp else None,
    )


def _find_user_by_identifier(db: Session, identifier: str) -> User | None:
    # CareMyBit ID -> citizen
    citizen = db.query(Citizen).filter(Citizen.healthpass_id == services.card_id(identifier)).first()
    if citizen:
        return db.get(User, citizen.user_id)
    return (
        db.query(User)
        .filter(or_(User.mobile_number == identifier,
                    func.lower(User.email) == identifier.strip().lower()))
        .first()
    )


@router.post("/login", response_model=schemas.TokenResponse)
def login(body: schemas.LoginRequest, db: Session = Depends(get_db), request: Request = None):
    ratelimit.check(request, "login", body.identifier)
    user = _find_user_by_identifier(db, body.identifier)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    if user.status == "suspended":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended")

    authed = False
    if user.user_type == "citizen":
        # Citizens authenticate by OTP (mobile/CareMyBit ID + OTP)
        if body.otp and body.channel == "email":
            authed = bool(user.email) and services.otp.verify(f"email-login:{user.id}", body.otp, db=db)
        elif body.otp and user.mobile_number:
            # A long-unused account may have a number the operator gave to someone new:
            # ask for the date of birth before opening the records.
            c = db.query(Citizen).filter(Citizen.user_id == user.id).first()
            if c and c.dob and contact.is_stale(user):
                if not body.dob:
                    raise HTTPException(status.HTTP_428_PRECONDITION_REQUIRED,
                                        "This account hasn't been used for a while. Confirm your date of birth.")
                if body.dob != c.dob:
                    write_audit(db, user_id=user.id, role="citizen", action="auth.dob_mismatch", request=request)
                    raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                                        "The date of birth doesn't match. If you got this number recently, it may "
                                        "have belonged to someone else: create your own CareMyBit ID with it.")
            authed = services.otp.verify(user.mobile_number, body.otp, db=db)
        elif body.password and user.password_hash and verify_password(body.password, user.password_hash):
            authed = True  # optional password fallback
    else:
        # Staff / admin / verifier authenticate by password
        if body.password and user.password_hash and verify_password(body.password, user.password_hash):
            authed = True

    if not authed:
        write_audit(db, user_id=user.id, role=user.user_type, action="auth.login_failed", request=request)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")

    user.last_login = datetime.now(timezone.utc)
    db.commit()

    role = user.user_type
    profile_id, healthpass_id, name = _who(db, user, role)

    from ..security import new_session_id
    sid = new_session_id()
    write_audit(db, user_id=user.id, role=role, action="auth.login", request=request, session_id=sid)
    return _tokens_for(user, role, profile_id, healthpass_id, name, sid=sid)


@router.post("/refresh", response_model=schemas.TokenResponse)
def refresh(body: schemas.RefreshRequest, db: Session = Depends(get_db), request: Request = None):
    ratelimit.check(request, "refresh", None, per_ip=(60, 60))
    payload = decode_token(body.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
    user = session_user(db, payload)  # suspended, signed out everywhere or already used -> 401
    # Rotation: each refresh token works once. A stolen copy stops working as
    # soon as either party uses it.
    revoke_token(db, payload)
    return _tokens_for(user, payload.get("role", user.user_type), act=payload.get("act"), sid=payload.get("sid"))


@router.post("/logout", response_model=schemas.MessageResponse)
def logout(body: schemas.LogoutRequest | None = None, token: str | None = Depends(oauth2_scheme),
           db: Session = Depends(get_db), request: Request = None):
    """End this device's session: the access token and, if sent, its refresh token."""
    access = decode_token(token) if token else None
    user_id = access.get("sub") if access else None
    revoke_token(db, access)
    if body and body.refresh_token:
        rt = decode_token(body.refresh_token)
        if rt and rt.get("type") == "refresh" and (user_id is None or rt.get("sub") == user_id):
            revoke_token(db, rt)
            user_id = user_id or rt.get("sub")
    if user_id:
        write_audit(db, user_id=user_id, role=access.get("role") if access else None,
                    action="auth.logout", request=request)
    return schemas.MessageResponse(message="Logged out")


@router.post("/logout-all", response_model=schemas.MessageResponse)
def logout_all(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db),
               request: Request = None):
    """Sign out of every device, this one included."""
    if current.acting_by:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the account holder can do this.")
    end_all_sessions(db, current.user)
    write_audit(db, user_id=current.id, role=current.role, action="auth.logout_all", request=request)
    return schemas.MessageResponse(message="Signed out of all devices")


@router.post("/change-password", response_model=schemas.MessageResponse)
def change_password(
    body: schemas.ChangePasswordRequest,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    ratelimit.check(request, "change-password", current.id)
    user = current.user
    if user.password_hash:
        if not body.old_password or not verify_password(body.old_password, user.password_hash):
            write_audit(db, user_id=user.id, role=current.role, action="auth.password_change_failed",
                        request=request)
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
        if verify_password(body.new_password, user.password_hash):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "New password must be different")
    problem = password_problem(body.new_password)
    if problem:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = datetime.now(timezone.utc)
    end_all_sessions(db, user)  # every other device must log in again
    write_audit(db, user_id=user.id, role=current.role, action="auth.password_changed", request=request)
    return schemas.MessageResponse(message="Password updated. Please log in again.")


_SECURITY_EVENTS = {
    "auth.login": "Signed in",
    "auth.login_failed": "Failed sign-in attempt",
    "auth.logout": "Signed out",
    "auth.logout_all": "Signed out of all devices",
    "auth.password_changed": "Password changed",
    "auth.password_change_failed": "Wrong current password entered",
    "citizen.registered": "Account created",
}


def _device(ua: str | None) -> str:
    ua = ua or ""
    browser = next((b for b in ("Edg", "OPR", "Chrome", "Firefox", "Safari") if b in ua), None)
    browser = {"Edg": "Edge", "OPR": "Opera"}.get(browser, browser)
    system = next((n for k, n in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                  ("Windows", "Windows"), ("Mac OS", "macOS"), ("Linux", "Linux")) if k in ua), None)
    if browser or system:
        return " on ".join(x for x in (browser, system) if x)
    return "API client" if ua else "Unknown device"


def _mask_ip(ip: str | None) -> str | None:
    if not ip:
        return None
    if ":" in ip:
        return ":".join(ip.split(":")[:3]) + ":…"
    parts = ip.split(".")
    return ".".join(parts[:3] + ["x"]) if len(parts) == 4 else ip


@router.get("/security", response_model=dict)
def security_overview(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """What a user needs to check their own account: recent sign-ins and failed attempts."""
    user = current.user
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == user.id, AuditLog.action.in_(list(_SECURITY_EVENTS)))
        .order_by(AuditLog.created_date.desc())
        .limit(10)
        .all()
    )
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30)
    failed = (
        db.query(func.count(AuditLog.id))
        .filter(AuditLog.user_id == user.id, AuditLog.action == "auth.login_failed", AuditLog.created_date >= since)
        .scalar()
    )
    return {
        "role": current.role,
        "sign_in_method": "otp" if user.user_type == "citizen" else "password",
        "has_password": bool(user.password_hash),
        "password_changed_at": user.password_changed_at,
        "last_login": user.last_login,
        "failed_attempts_30d": failed or 0,
        "session_minutes": settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        "events": [
            {"action": r.action, "label": _SECURITY_EVENTS[r.action], "at": r.created_date,
             "device": _device(r.device_info), "ip": _mask_ip(r.ip_address)}
            for r in rows
        ],
    }


@router.get("/me", response_model=dict)
def me(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    profile_id, healthpass_id, name = _who(db, current.user, current.role)
    return {"user_id": current.id, "role": current.role, "user_type": current.user.user_type,
            "profile_id": profile_id, "healthpass_id": healthpass_id, "name": name}
