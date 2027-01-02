"""Old reports the patient adds themselves.

With no hospital named (or one not on CareMyBit) the report is kept as "Self-reported".
Naming a hospital on CareMyBit sends it to that hospital's Approvals list: approved, it becomes
"Confirmed by <hospital>" (and the hospital's own record); rejected, the patient keeps their copy,
marked "Not confirmed", with the hospital's reason. Doctors always see which is which.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import ratelimit, services
from ..database import get_db
from ..deps import (CurrentUser, actor_names, get_current_citizen, get_current_user, staff_hospital,
                    write_audit)
from ..hospital_setup import allowed
from ..models import Admission, Citizen, Document, Hospital, Notification, Prescription, Report, Visit
from .documents import content_disposition

router = APIRouter(prefix="/api/v1/my-reports", tags=["my reports"])
hospital_router = APIRouter(prefix="/api/v1/hospitals/approvals", tags=["approvals"])
Approver = allowed("records.approve")

CATEGORIES = ("Lab report", "Discharge summary", "Prescription", "Scan report", "Medical Record")
REASONS = ("Not our patient", "Not our report", "The details don't match our records")


def _now():
    return datetime.now(timezone.utc)


def _notify_patient(db: Session, c: Citizen, title: str, message: str) -> None:
    from .. import guardians
    users = {c.user_id}
    for g in guardians.active_for_ward(db, c.id):
        gc = db.get(Citizen, g.guardian_citizen_id)
        if gc:
            users.add(gc.user_id)
    for u in users:
        if u:
            db.add(Notification(user_id=u, title=title, message=message, category="records"))


def _row(d: Document, hospital_name: str | None = None) -> dict:
    return {"id": d.id, "title": d.title, "category": d.category, "filename": d.filename, "content_type": d.content_type,
            "date": d.created_date.date().isoformat(), "uploaded_at": (d.uploaded_at or d.created_date).isoformat(),
            "status": d.patient_status, "hospital_name": hospital_name or d.claimed_hospital_name,
            "reason": d.review_reason, "reviewed_by": d.reviewed_by_name,
            "reviewed_at": d.reviewed_at.isoformat() if d.reviewed_at else None}


# ------------------------------------------------------------------ the patient -- #
@router.get("/hospitals")
def find_hospitals(q: str = "", citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Hospitals on CareMyBit that can confirm a report: by name or city."""
    s = q.strip()
    if len(s) < 2:
        return []
    like = f"%{s}%"
    hs = (db.query(Hospital).filter(Hospital.status == "approved")
          .filter((Hospital.hospital_name.ilike(like)) | (Hospital.city.ilike(like)))
          .order_by(Hospital.hospital_name).limit(10).all())
    return [{"id": h.id, "name": h.hospital_name, "city": h.city} for h in hs]


@router.get("")
def my_reports(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """The reports I added, newest first, with where each one stands."""
    docs = (db.query(Document).filter(Document.citizen_id == citizen.id, Document.patient_status.isnot(None))
            .order_by(func.coalesce(Document.uploaded_at, Document.created_date).desc()).all())
    return [_row(d) for d in docs]


@router.post("")
async def add_report(request: Request, title: str = Form(...), report_date: date = Form(...),
                     category: str = Form("Medical Record"), hospital_id: str | None = Form(None),
                     hospital_name: str | None = Form(None), file: UploadFile = File(...),
                     current: CurrentUser = Depends(get_current_user),
                     citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    ratelimit.check(request, "my-reports", current.id, per_ip=(30, 60), per_id=(40, 60 * 60))
    title = title.strip()[:255]
    if not title:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Give the report a title")
    if report_date > date.today():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The date can't be in the future")
    if report_date.year < 1900:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Check the date")
    hospital = None
    if hospital_id:
        hospital = db.get(Hospital, hospital_id)
        if not hospital or hospital.status != "approved":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose the hospital from the list")
    content = await file.read(services.MAX_UPLOAD_BYTES + 1)
    filename = services.clean_filename(file.filename)
    try:
        ctype = services.check_upload(content, filename)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    path = services.storage.save("documents", f"{_now():%Y%m%d%H%M%S%f}_{filename}", content, ctype)
    doc = Document(citizen_id=citizen.id, uploaded_by_user_id=current.id, uploader_role="citizen",
                   category=category if category in CATEGORIES else "Medical Record", title=title, filename=filename,
                   content_type=ctype, file_path=path, size_bytes=len(content),
                   created_date=datetime.combine(report_date, time(12, 0)), uploaded_at=_now(),
                   patient_status="pending" if hospital else "self",
                   claimed_hospital_id=hospital.id if hospital else None,
                   claimed_hospital_name=hospital.hospital_name if hospital else ((hospital_name or "").strip()[:255] or None))
    db.add(doc)
    if hospital:
        db.flush()
        users = {hospital.admin_user_id} if hospital.admin_user_id else set()
        name = f"{citizen.first_name} {citizen.last_name or ''}".strip()
        for u in users:
            db.add(Notification(user_id=u, title="A patient sent a report to confirm",
                                message=f"{name} says \"{title}\" ({report_date:%d %b %Y}) came from your hospital. "
                                        "Open Approvals to confirm or reject it.", category="approvals"))
    db.commit()
    db.refresh(doc)
    write_audit(db, user_id=current.id, role=current.role,
                action="report.self_added" if not hospital else "report.sent_for_approval", request=request,
                target_citizen_id=citizen.id)
    return _row(doc)


@router.delete("/{doc_id}")
def remove_report(doc_id: str, request: Request, current: CurrentUser = Depends(get_current_user),
                  citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Only reports I added, and not once a hospital has confirmed them (they are its record then)."""
    d = db.get(Document, doc_id)
    if not d or d.citizen_id != citizen.id or not d.patient_status:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    if d.patient_status == "approved":
        raise HTTPException(status.HTTP_409_CONFLICT, "The hospital confirmed this report, so it is now their record")
    services.storage.delete(d.file_path)
    db.delete(d)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="report.self_removed", request=request,
                target_citizen_id=citizen.id)
    return {"ok": True}


# ----------------------------------------------------------------- the hospital -- #
def _hospital(db: Session, current: CurrentUser) -> Hospital:
    h, _ = staff_hospital(db, current.id)
    if not h:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hospital not found for this user")
    return h


def _visits_near(db: Session, d: Document, hid: str) -> list[str]:
    """Days this hospital saw the patient (visit, admission, prescription or report it wrote) within 30 days
    of the report's date. A hint, not a rule."""
    a, b = d.created_date - timedelta(days=30), d.created_date + timedelta(days=30)
    days: set[str] = set()
    for model, col in ((Visit, Visit.visit_date), (Admission, Admission.admitted_at),
                       (Prescription, Prescription.prescription_date), (Report, Report.report_date)):
        for (when,) in (db.query(col).filter(model.citizen_id == d.citizen_id, model.hospital_id == hid,
                                             col >= a, col <= b).limit(10).all()):
            days.add(when.date().isoformat())
    near = sorted(days, key=lambda x: abs((date.fromisoformat(x) - d.created_date.date()).days))
    return sorted(near[:3])


def _item(db: Session, d: Document, hid: str) -> dict:
    c = db.get(Citizen, d.citizen_id)
    return {**_row(d), "patient": f"{c.first_name} {c.last_name or ''}".strip() if c else None,
            "patient_id": d.citizen_id, "healthpass_id": c.healthpass_id if c else None,
            "visits_near": _visits_near(db, d, hid), "size": d.size_bytes}


@hospital_router.get("")
def approvals(show: str = "waiting", current: CurrentUser = Depends(Approver), db: Session = Depends(get_db)):
    """waiting: reports waiting for this hospital. done: the last 100 decisions."""
    h = _hospital(db, current)
    q = db.query(Document).filter(Document.claimed_hospital_id == h.id)
    if show == "done":
        docs = (q.filter(Document.patient_status.in_(("approved", "rejected")))
                .order_by(Document.reviewed_at.desc()).limit(100).all())
    else:
        docs = q.filter(Document.patient_status == "pending").order_by(Document.uploaded_at).all()
    return [_item(db, d, h.id) for d in docs]


@hospital_router.get("/count")
def waiting_count(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """For the menu badge. 0 for anyone who can't approve."""
    from ..hospital_setup import can
    h, _ = staff_hospital(db, current.id)
    if not h or not can(h, current.role, "records.approve"):
        return {"waiting": 0}
    n = db.query(Document).filter(Document.claimed_hospital_id == h.id, Document.patient_status == "pending").count()
    return {"waiting": n}


def _pending(db: Session, h: Hospital, doc_id: str) -> Document:
    d = db.get(Document, doc_id)
    if not d or d.claimed_hospital_id != h.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    if d.patient_status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "This report was already answered")
    return d


@hospital_router.get("/{doc_id}/file")
def approval_file(doc_id: str, current: CurrentUser = Depends(Approver), db: Session = Depends(get_db)):
    """The file, to look at before deciding (also after, for reports sent to this hospital)."""
    h = _hospital(db, current)
    d = db.get(Document, doc_id)
    if not d or d.claimed_hospital_id != h.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    data = services.storage.load(d.file_path)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File missing")
    return Response(data, media_type=d.content_type or "application/octet-stream",
                    headers={"Content-Disposition": content_disposition(d.filename).replace("attachment", "inline", 1),
                             "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


def _reviewer(db: Session, current: CurrentUser, h: Hospital) -> str:
    from types import SimpleNamespace
    return actor_names(db, [SimpleNamespace(user_id=current.id)]).get(current.id) or h.hospital_name


def _approve(db: Session, d: Document, h: Hospital, current: CurrentUser, who: str) -> None:
    d.patient_status = "approved"
    d.hospital_id = h.id           # now this hospital's record, like one it uploaded
    d.reviewed_by_user_id, d.reviewed_by_name, d.reviewed_at = current.id, who, _now()
    c = db.get(Citizen, d.citizen_id)
    if c:
        _notify_patient(db, c, f"{h.hospital_name} confirmed your report",
                        f"\"{d.title}\" is now marked Confirmed by {h.hospital_name}.")


class Decision(BaseModel):
    reason: str | None = Field(None, max_length=500)


class Many(BaseModel):
    ids: list[str] = Field(..., min_length=1, max_length=100)


@hospital_router.post("/{doc_id}/approve")
def approve(doc_id: str, request: Request, current: CurrentUser = Depends(Approver), db: Session = Depends(get_db)):
    h = _hospital(db, current)
    d = _pending(db, h, doc_id)
    _approve(db, d, h, current, _reviewer(db, current, h))
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="report.approved", request=request,
                target_citizen_id=d.citizen_id)
    return _item(db, d, h.id)


@hospital_router.post("/approve-many")
def approve_many(body: Many, request: Request, current: CurrentUser = Depends(Approver), db: Session = Depends(get_db)):
    h = _hospital(db, current)
    who = _reviewer(db, current, h)
    done = []
    for i in dict.fromkeys(body.ids):
        d = db.get(Document, i)
        if d and d.claimed_hospital_id == h.id and d.patient_status == "pending":
            _approve(db, d, h, current, who)
            done.append(d)
    db.commit()
    for d in done:
        write_audit(db, user_id=current.id, role=current.role, action="report.approved", request=request,
                    target_citizen_id=d.citizen_id)
    return {"approved": len(done)}


@hospital_router.post("/{doc_id}/reject")
def reject(doc_id: str, body: Decision, request: Request, current: CurrentUser = Depends(Approver),
           db: Session = Depends(get_db)):
    h = _hospital(db, current)
    d = _pending(db, h, doc_id)
    reason = (body.reason or "").strip()
    if not reason:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Say why, so the patient knows")
    d.patient_status = "rejected"
    d.review_reason = reason
    d.reviewed_by_user_id, d.reviewed_by_name, d.reviewed_at = current.id, _reviewer(db, current, h), _now()
    c = db.get(Citizen, d.citizen_id)
    if c:
        _notify_patient(db, c, f"{h.hospital_name} could not confirm your report",
                        f"\"{d.title}\": {reason}. You keep your copy; it is marked Not confirmed.")
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="report.rejected", request=request,
                target_citizen_id=d.citizen_id)
    return _item(db, d, h.id)
