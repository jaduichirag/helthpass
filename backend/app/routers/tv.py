"""Waiting-room TVs paired with a code (like signing in to a streaming app on a TV).

1. The TV opens /tv. It asks for a pairing code and shows the 6 digits.
2. The hospital admin types the code in CareMyBit (Queue → TV screens → Add TV),
   names the TV and chooses what it shows.
3. The TV, which keeps asking, receives its own secret key once, and keeps it.
Each TV is listed with when it was last online, can be renamed or set to one doctor
or department, and removed on its own. TVs show token numbers only, never names.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import ratelimit
from ..database import get_db
from ..deps import CurrentUser, get_current_hospital, require_active_staff, require_roles, write_audit
from ..hospital_setup import needs_feature
from ..models import DisplayScreen, Doctor, ScreenPairing
from .display import build_board
from .queue import _check_doctor, _doc_name

public_router = APIRouter(prefix="/api/v1/tv", tags=["tv"])
admin_router = APIRouter(prefix="/api/v1/hospitals/screens", tags=["tv"],
                         dependencies=[Depends(require_active_staff), Depends(needs_feature("tv"))])
Admin = require_roles("hospital_admin")

CODE_TTL = timedelta(minutes=10)
ONLINE_WITHIN = timedelta(seconds=90)
MAX_SCREENS = 50
LANGS = ("en", "hi", "gu", "mr", "ta", "te", "bn", "kn", "ml", "pa", "or")
SECONDS = (5, 10, 15, 20, 30)


def screen_langs(s: DisplayScreen) -> list[str]:
    got = [x for x in (s.langs or s.lang or "en").split(",") if x in LANGS]
    return got or ["en"]


def screen_lang_out(s: DisplayScreen) -> dict:
    ls = screen_langs(s)
    return {"lang": ls[0], "langs": ls, "lang_seconds": s.lang_seconds if s.lang_seconds in SECONDS else 10}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


def _nocache(response: Response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"


# ----------------------------------------------------------------- the TV
@public_router.post("/pair")
def start_pairing(request: Request, response: Response, db: Session = Depends(get_db)):
    """A new 6-digit code for a TV to show. The poll token stays on the TV."""
    ratelimit.check(request, "tv-pair", per_ip=(30, 3600))
    _nocache(response)
    now = _now()
    db.query(ScreenPairing).filter(ScreenPairing.expires_at < now).delete()
    live = {c for (c,) in db.query(ScreenPairing.code).all()}
    code = next(c for c in (f"{secrets.randbelow(10**6):06d}" for _ in range(100)) if c not in live)
    poll = secrets.token_urlsafe(24)
    db.add(ScreenPairing(code=code, poll_hash=_hash(poll), expires_at=now + CODE_TTL))
    db.commit()
    return {"code": code, "poll_token": poll, "expires_in": int(CODE_TTL.total_seconds())}


class PollBody(BaseModel):
    poll_token: str = Field(min_length=20, max_length=64)


@public_router.post("/pair/status")
def pairing_status(body: PollBody, request: Request, response: Response, db: Session = Depends(get_db)):
    """Has the admin added this TV yet? If so, hand over its key (once)."""
    ratelimit.check(request, "tv-poll", per_ip=(900, 600))
    _nocache(response)
    p = db.query(ScreenPairing).filter(ScreenPairing.poll_hash == _hash(body.poll_token)).first()
    if not p or p.expires_at < _now():
        raise HTTPException(status.HTTP_410_GONE, "This code has expired")
    if not p.screen_id:
        return {"status": "waiting"}
    s = db.get(DisplayScreen, p.screen_id)
    db.delete(p)
    if not s or s.status != "active":
        db.commit()
        raise HTTPException(status.HTTP_410_GONE, "This code has expired")
    key = secrets.token_urlsafe(32)
    s.key_hash, s.last_seen_at = _hash(key), _now()
    db.commit()
    return {"status": "paired", "key": key, "name": s.name}


def _screen_for(db: Session, key: str | None) -> DisplayScreen:
    s = None
    if key and 30 <= len(key) <= 64:
        s = db.query(DisplayScreen).filter(DisplayScreen.key_hash == _hash(key), DisplayScreen.status == "active").first()
    if not s or not s.hospital or s.hospital.status != "approved":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This TV has been removed. Pair it again.")
    return s


@public_router.get("/board")
def board(request: Request, response: Response, x_screen_key: str | None = Header(default=None),
          db: Session = Depends(get_db)):
    ratelimit.check(request, "display", per_ip=(240, 60))
    _nocache(response)
    s = _screen_for(db, x_screen_key)
    now = _now()
    if not s.last_seen_at or now - s.last_seen_at > timedelta(seconds=30):
        s.last_seen_at = now
        db.commit()
    out = build_board(db, s.hospital, s.doctor_id, s.department, known_logo=request.query_params.get("logo"))
    out["screen"] = {"name": s.name, **screen_lang_out(s)}
    return out


# ----------------------------------------------------------------- the hospital admin
class PairBody(BaseModel):
    code: str = Field(pattern=r"^\s*\d{3}\s?\d{3}\s*$")
    name: str = Field(min_length=1, max_length=100)
    doctor_id: str | None = None
    department: str | None = Field(default=None, max_length=100)
    lang: str = "en"
    langs: list[str] | None = Field(default=None, max_length=len(LANGS))
    lang_seconds: int | None = None


class ScreenUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    doctor_id: str | None = None
    department: str | None = Field(default=None, max_length=100)
    lang: str | None = None
    langs: list[str] | None = Field(default=None, max_length=len(LANGS))
    lang_seconds: int | None = None


def _row(db: Session, s: DisplayScreen) -> dict:
    now = _now()
    d = db.get(Doctor, s.doctor_id) if s.doctor_id else None
    return {"id": s.id, "name": s.name, "doctor_id": s.doctor_id, "doctor_name": _doc_name(d) if d else None,
            "department": s.department, **screen_lang_out(s), "paired": bool(s.key_hash),
            "online": bool(s.last_seen_at and now - s.last_seen_at <= ONLINE_WITHIN),
            "last_seen_at": s.last_seen_at.isoformat() + "Z" if s.last_seen_at else None,
            "created_date": s.created_date.isoformat() + "Z"}


def _apply(db: Session, hospital, s: DisplayScreen, name, doctor_id, department, lang, sent: set,
           langs=None, lang_seconds=None):
    if "name" in sent and name is not None:
        s.name = name.strip()
    if "doctor_id" in sent:
        s.doctor_id = _check_doctor(db, hospital, doctor_id).id if doctor_id else None
    if "department" in sent:
        s.department = (department or "").strip() or None
    if "lang" in sent and lang is not None:
        if lang not in LANGS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown language")
        s.lang, s.langs = lang, lang
    if "langs" in sent and langs is not None:
        clean = list(dict.fromkeys(langs))
        if not clean or any(x not in LANGS for x in clean):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose at least one language from the list")
        s.lang, s.langs = clean[0], ",".join(clean)
    if "lang_seconds" in sent and lang_seconds is not None:
        if lang_seconds not in SECONDS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Switch time must be 5, 10, 15, 20 or 30 seconds")
        s.lang_seconds = lang_seconds
    if s.doctor_id and s.department:
        s.department = None  # one doctor already narrows it down


@admin_router.get("")
def list_screens(current: CurrentUser = Depends(Admin), db: Session = Depends(get_db)):
    hospital = get_current_hospital(current, db)
    rows = (db.query(DisplayScreen).filter(DisplayScreen.hospital_id == hospital.id, DisplayScreen.status == "active")
            .order_by(DisplayScreen.created_date).all())
    out = [_row(db, s) for s in rows]
    return {"screens": out, "total": len(out), "online": sum(1 for r in out if r["online"])}


@admin_router.post("/pair")
def pair_screen(body: PairBody, request: Request, current: CurrentUser = Depends(Admin), db: Session = Depends(get_db)):
    # 6 digits for 10 minutes: a handful of tries per admin is plenty, guessing is not.
    ratelimit.check(request, "tv-pair-admin", current.id, per_ip=(30, 600), per_id=(15, 600))
    hospital = get_current_hospital(current, db)
    if hospital.status != "approved":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Available once your hospital is approved")
    code = body.code.replace(" ", "").strip()
    p = (db.query(ScreenPairing).filter(ScreenPairing.code == code, ScreenPairing.expires_at >= _now(),
                                        ScreenPairing.screen_id.is_(None)).first())
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Code not found or expired. Check the number on the TV.")
    if db.query(DisplayScreen).filter(DisplayScreen.hospital_id == hospital.id, DisplayScreen.status == "active").count() >= MAX_SCREENS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"You can have up to {MAX_SCREENS} TVs. Remove one first.")
    s = DisplayScreen(hospital_id=hospital.id, name=body.name.strip(), paired_by_user_id=current.id, lang="en", lang_seconds=10)
    _apply(db, hospital, s, body.name, body.doctor_id, body.department, body.lang,
           {"doctor_id", "department", "lang"} | (body.model_fields_set & {"langs", "lang_seconds"}),
           body.langs, body.lang_seconds)
    db.add(s)
    db.flush()
    p.screen_id = s.id
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="display.tv_paired", request=request)
    return _row(db, s)


def _own(db: Session, hospital, screen_id: str) -> DisplayScreen:
    s = db.get(DisplayScreen, screen_id)
    if not s or s.hospital_id != hospital.id or s.status != "active":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "TV not found")
    return s


@admin_router.put("/{screen_id}")
def update_screen(screen_id: str, body: ScreenUpdate, current: CurrentUser = Depends(Admin), db: Session = Depends(get_db)):
    hospital = get_current_hospital(current, db)
    s = _own(db, hospital, screen_id)
    _apply(db, hospital, s, body.name, body.doctor_id, body.department, body.lang, body.model_fields_set,
           body.langs, body.lang_seconds)
    db.commit()
    return _row(db, s)


@admin_router.delete("/{screen_id}")
def remove_screen(screen_id: str, request: Request, current: CurrentUser = Depends(Admin), db: Session = Depends(get_db)):
    """The TV stops at once and goes back to showing a new pairing code."""
    hospital = get_current_hospital(current, db)
    s = _own(db, hospital, screen_id)
    s.status, s.key_hash = "removed", None
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="display.tv_removed", request=request)
    return {"message": "TV removed"}
