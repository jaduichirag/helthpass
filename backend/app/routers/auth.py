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

from .. import ratelimit, schemas, services
from ..config import settings
from ..database import get_db
from ..deps import CurrentUser, get_current_user, write_audit
from ..models import Citizen, Doctor, Hospital, Organization, User
from ..security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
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


def _tokens_for(user: User, role: str, profile_id: str | None = None,
                healthpass_id: str | None = None, name: str | None = None) -> schemas.TokenResponse:
    return schemas.TokenResponse(
        access_token=create_access_token(user.id, role),
        refresh_token=create_refresh_token(user.id, role),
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
    if db.query(User).filter(User.mobile_number == body.mobile_number, User.user_type == "citizen").first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Mobile number already registered")

    services.otp.send(body.mobile_number)
    token = _registration_token(
        {
            "aadhaar_number": body.aadhaar_number,
            "mobile_number": body.mobile_number,
            "first_name": body.first_name,
            "last_name": body.last_name,
            "dob": body.dob.isoformat() if body.dob else None,
            "gender": body.gender,
            "blood_group": body.blood_group,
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
    if profile["mobile_number"] != body.mobile_number:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mobile number mismatch")
    if not services.otp.verify(body.mobile_number, body.otp):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired OTP")

    user = User(user_type="citizen", mobile_number=profile["mobile_number"], status="active")
    db.add(user)
    db.flush()

    dob = profile.get("dob")
    citizen = Citizen(
        user_id=user.id,
        healthpass_id=services.gen_healthpass_id(db),
        aadhaar_encrypted=services.aadhaar.encrypt(profile["aadhaar_number"]),
        aadhaar_last4=services.aadhaar.last4(profile["aadhaar_number"]),
        first_name=profile["first_name"],
        last_name=profile.get("last_name"),
        dob=datetime.fromisoformat(dob).date() if dob else None,
        gender=profile.get("gender"),
        blood_group=profile.get("blood_group"),
    )
    db.add(citizen)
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
    if not user or not user.mobile_number:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No account found")
    services.otp.send(user.mobile_number)
    return schemas.MessageResponse(
        message="OTP sent",
        detail="Demo mode: use 123456" if settings.demo_otp else None,
    )


def _find_user_by_identifier(db: Session, identifier: str) -> User | None:
    # HealthPass ID -> citizen
    citizen = db.query(Citizen).filter(Citizen.healthpass_id == identifier).first()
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
        # Citizens authenticate by OTP (mobile/HealthPass ID + OTP)
        if body.otp and user.mobile_number and services.otp.verify(user.mobile_number, body.otp):
            authed = True
        elif body.password and user.password_hash and verify_password(body.password, user.password_hash):
            authed = True  # optional password fallback
    else:
        # Staff / admin / verifier authenticate by password
        if body.password and user.password_hash and verify_password(body.password, user.password_hash):
            authed = True

    if not authed:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")

    user.last_login = datetime.now(timezone.utc)
    db.commit()

    profile_id = healthpass_id = name = None
    role = user.user_type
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
    elif role == "verifier":
        o = db.query(Organization).filter(Organization.admin_user_id == user.id).first()
        if o:
            profile_id, name = o.id, o.name

    write_audit(db, user_id=user.id, role=role, action="auth.login", request=request)
    return _tokens_for(user, role, profile_id, healthpass_id, name)


@router.post("/refresh", response_model=schemas.TokenResponse)
def refresh(body: schemas.RefreshRequest, db: Session = Depends(get_db)):
    payload = decode_token(body.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
    user = db.get(User, payload["sub"])
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    return _tokens_for(user, payload.get("role", user.user_type))


@router.post("/logout", response_model=schemas.MessageResponse)
def logout(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db), request: Request = None):
    # Stateless JWT: client discards tokens. We log the event.
    write_audit(db, user_id=current.id, role=current.role, action="auth.logout", request=request)
    return schemas.MessageResponse(message="Logged out")


@router.post("/change-password", response_model=schemas.MessageResponse)
def change_password(
    body: schemas.ChangePasswordRequest,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = current.user
    if user.password_hash and body.old_password:
        if not verify_password(body.old_password, user.password_hash):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Old password incorrect")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return schemas.MessageResponse(message="Password updated")


@router.get("/me", response_model=dict)
def me(current: CurrentUser = Depends(get_current_user)):
    return {"user_id": current.id, "role": current.role, "user_type": current.user.user_type}
