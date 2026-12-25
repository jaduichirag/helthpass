"""Waiting-room token screen.

The hospital admin creates a private link for the TV in the waiting room. The TV
opens it without signing in and polls the public endpoint, which returns only
token numbers and doctors: never a patient's name or anything medical. Only a
hash of the link's secret is stored; resetting the link stops the old one at once.
"""
from __future__ import annotations

import hashlib
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from .. import branding, ratelimit
from ..database import get_db
from ..deps import CurrentUser, get_current_hospital, require_active_staff, require_roles, write_audit
from ..hospital_setup import needs_feature
from ..models import Appointment, Doctor, Hospital
from .queue import _doc_name, _local_day_bounds, _today_local

admin_router = APIRouter(prefix="/api/v1/hospitals/display-link", tags=["display"],
                         dependencies=[Depends(require_active_staff), Depends(needs_feature("tv"))])
public_router = APIRouter(prefix="/api/v1/display", tags=["display"])
Admin = require_roles("hospital_admin")


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@admin_router.get("")
def link_status(current: CurrentUser = Depends(Admin), db: Session = Depends(get_db)):
    hospital = get_current_hospital(current, db)
    return {"enabled": bool(hospital.display_key_hash)}


@admin_router.post("")
def create_link(request: Request, current: CurrentUser = Depends(Admin), db: Session = Depends(get_db)):
    """A new secret link. Any earlier link stops working. The secret is shown only now."""
    hospital = get_current_hospital(current, db)
    if hospital.status != "approved":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Available once your hospital is approved")
    key = secrets.token_urlsafe(24)
    hospital.display_key_hash = _hash(key)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="display.link_created", request=request)
    return {"enabled": True, "key": key, "path": f"/display/{key}"}


@admin_router.delete("")
def turn_off(request: Request, current: CurrentUser = Depends(Admin), db: Session = Depends(get_db)):
    hospital = get_current_hospital(current, db)
    hospital.display_key_hash = None
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="display.link_disabled", request=request)
    return {"enabled": False}


@public_router.get("/{key}")
def screen(key: str, request: Request, response: Response, db: Session = Depends(get_db)):
    # A few TVs behind one connection poll every few seconds; anything far beyond that is probing.
    ratelimit.check(request, "display", per_ip=(240, 60))
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    hospital = None
    if 20 <= len(key) <= 64:
        hospital = db.query(Hospital).filter(Hospital.display_key_hash == _hash(key)).first()
    if not hospital or hospital.status != "approved":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This screen link is not active")
    return build_board(db, hospital, known_logo=request.query_params.get("logo"))


def build_board(db: Session, hospital: Hospital, doctor_id: str | None = None, department: str | None = None,
                known_logo: str | None = None) -> dict:
    """Today's tokens for a waiting-room screen: all doctors, one doctor, or one department."""
    start, end = _local_day_bounds(_today_local())
    q = (db.query(Appointment)
         .filter(Appointment.hospital_id == hospital.id, Appointment.token_number.isnot(None),
                 Appointment.checked_in_at >= start, Appointment.checked_in_at < end,
                 Appointment.status.in_(("waiting", "in_consultation", "completed"))))
    if doctor_id:
        q = q.filter(Appointment.doctor_id == doctor_id)
    rows = q.all()
    dept = (department or "").strip().lower()
    doctors: dict[str | None, dict] = {}
    calls = []
    for a in rows:
        d = db.get(Doctor, a.doctor_id) if a.doctor_id else None
        if dept and dept not in ((a.department or "").strip().lower(), ((d.specialization if d else "") or "").strip().lower()):
            continue
        g = doctors.setdefault(a.doctor_id, {
            "doctor_id": a.doctor_id, "name": _doc_name(d) or "Next available doctor",
            "specialization": (d.specialization if d else None) or a.department,
            "now_serving": None, "waiting": [], "seen": 0, "_started": None})
        if a.status == "waiting":
            g["waiting"].append(a.token_number)
        elif a.status == "in_consultation":
            if not g["_started"] or (a.started_at and a.started_at > g["_started"]):
                g["now_serving"], g["_started"] = a.token_number, a.started_at
        else:
            g["seen"] += 1
        if a.started_at and a.status in ("in_consultation", "completed"):
            calls.append({"token": a.token_number, "doctor": g["name"], "specialization": g["specialization"],
                          "at": a.started_at.isoformat() + "Z", "id": _hash(a.id)[:12]})
    out = []
    for g in doctors.values():
        g["waiting"].sort()
        g.pop("_started")
        if g["now_serving"] is not None or g["waiting"]:
            out.append(g)
    out.sort(key=lambda g: (g["doctor_id"] is None, g["name"]))
    calls.sort(key=lambda c: c["at"], reverse=True)
    return {"hospital": hospital.hospital_name, "city": hospital.city, "brand": branding.brand(hospital, known_logo), "doctors": out, "calls": calls[:6],
            "waiting_total": sum(len(g["waiting"]) for g in out)}
