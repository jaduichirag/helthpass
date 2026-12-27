"""Scans (DICOM): bulk upload by the hospital, viewing by doctors, nurses and the patient.

Upload is a small protocol so a whole CD (hundreds of files) survives a slow
connection: create the study, send the files in batches (each batch can be
retried: files already received are skipped), then complete it. Only then does
the patient see it. Who may view follows the same consent rules as every other
record: the patient, and doctors and nurses at the hospital that uploaded it or
at a hospital the patient has given access to. Reception never sees scans.
"""
from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import care_access, imaging, ratelimit, services
from ..config import settings
from ..database import get_db
from ..deps import (CLINICAL_ROLES, CurrentUser, get_current_user, require_active_staff, require_roles,
                    staff_hospital, write_audit)
from ..hospital_setup import needs_feature
from ..models import Citizen, Hospital, ImagingInstance, ImagingStudy, Notification
from .clinical import _actor_name

router = APIRouter(prefix="/api/v1/imaging", tags=["imaging"])
Clinical = require_roles(*CLINICAL_ROLES)
MODALITY_NAMES = {"CT": "CT scan", "MR": "MRI", "CR": "X-ray", "DX": "X-ray", "DR": "X-ray", "US": "Ultrasound",
                  "MG": "Mammogram", "PT": "PET scan", "NM": "Nuclear scan", "XA": "Angiogram", "RF": "Fluoroscopy",
                  "OT": "Image", "SC": "Image", "OP": "Eye photo", "IO": "Dental X-ray", "PX": "Dental X-ray"}
MAX_BATCH_FILES = 40


class StudyCreate(BaseModel):
    citizen_id: str
    description: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(tzinfo=None)


def kind_label(modality: str | None) -> str:
    mods = [m for m in (modality or "").split(",") if m]
    names = []
    for m in mods:
        n = MODALITY_NAMES.get(m, m)
        if n not in names:
            names.append(n)
    return " + ".join(names) or "Scan"


def study_title(s: ImagingStudy) -> str:
    return s.description or kind_label(s.modality)


def _series(db: Session, study_id: str) -> list[dict]:
    rows = (db.query(ImagingInstance).filter(ImagingInstance.study_id == study_id).all())
    groups: dict[str, dict] = {}
    seen = set()
    for r in rows:
        if r.sop_uid in seen:
            continue
        seen.add(r.sop_uid)
        g = groups.setdefault(r.series_uid, {"series_uid": r.series_uid, "number": r.series_number,
                                             "description": r.series_description, "modality": r.modality,
                                             "instances": []})
        g["instances"].append(r)
    out = []
    for g in groups.values():
        inst = sorted(g["instances"], key=lambda r: (r.instance_number if r.instance_number is not None else 1e9,
                                                    r.slice_location if r.slice_location is not None else 0, r.sop_uid))
        g["instances"] = [{"id": r.id, "frames": r.frames or 1, "number": r.instance_number,
                           "location": r.slice_location, "rows": r.rows, "cols": r.cols} for r in inst]
        g["images"] = sum(i["frames"] for i in g["instances"])
        out.append(g)
    out.sort(key=lambda g: (g["number"] if g["number"] is not None else 1e9, g["description"] or ""))
    return out


def study_row(db: Session, s: ImagingStudy, viewer_hospital_id: str | None = None, *, visible: bool = True) -> dict:
    h = db.get(Hospital, s.hospital_id) if s.hospital_id else None
    return {
        "id": s.id, "citizen_id": s.citizen_id, "title": study_title(s), "kind": kind_label(s.modality),
        "description": s.description, "notes": s.notes if visible else None, "modality": s.modality,
        "body_part": s.body_part, "study_date": s.study_date, "status": s.status,
        "series_count": s.series_count or 0, "instance_count": s.instance_count or 0, "total_bytes": s.total_bytes or 0,
        "hospital_id": s.hospital_id, "hospital_name": h.hospital_name if h else None,
        "uploaded_by": s.uploaded_by_name, "created_date": s.created_date.isoformat() if s.created_date else None,
        "completed_at": s.completed_at.isoformat() if s.completed_at else None,
        "own_hospital": viewer_hospital_id is not None and s.hospital_id == viewer_hospital_id,
        "visible": visible, "dicom_names": json.loads(s.dicom_names or "[]") if visible else [],
    }


def _staff_hospital_id(db: Session, current: CurrentUser) -> str | None:
    hospital, _ = staff_hospital(db, current.id)
    return hospital.id if hospital else None


def _viewable(db: Session, current: CurrentUser, s: ImagingStudy) -> bool:
    if current.role == "citizen":
        c = db.query(Citizen).filter(Citizen.user_id == current.id).first()
        return bool(c and c.id == s.citizen_id and s.status == "ready")
    if current.role in CLINICAL_ROLES:
        hid = _staff_hospital_id(db, current)
        if s.status != "ready" and s.hospital_id != hid:
            return False
        full, shared = care_access.access(db, s.citizen_id, hid)
        return care_access.can_see(s.hospital_id, hid, full, s.id, shared)
    return False


def _get_viewable(db: Session, current: CurrentUser, study_id: str) -> ImagingStudy:
    s = db.get(ImagingStudy, study_id)
    if not s:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found")
    if not _viewable(db, current, s):
        if current.role in CLINICAL_ROLES:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This scan is from another hospital. Ask the patient for access first.")
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not permitted")
    return s


def _own_uploading(db: Session, current: CurrentUser, study_id: str) -> tuple[ImagingStudy, str]:
    s = db.get(ImagingStudy, study_id)
    hid = _staff_hospital_id(db, current)
    if not s or s.hospital_id != hid:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found")
    if s.status != "uploading":
        raise HTTPException(status.HTTP_409_CONFLICT, "This scan is already finished")
    return s, hid


# ----------------------------------------------------------------- upload (staff)
@router.post("/studies", dependencies=[Depends(require_active_staff), Depends(needs_feature("scans"))])
def create_study(body: StudyCreate, request: Request, current: CurrentUser = Depends(Clinical),
                 db: Session = Depends(get_db)):
    ratelimit.check(request, "imaging-create", current.id, per_ip=(60, 3600), per_id=(60, 3600))
    hospital, doctor = staff_hospital(db, current.id)
    if not hospital or hospital.status != "approved":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Available once your hospital is approved")
    if not db.get(Citizen, body.citizen_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    s = ImagingStudy(citizen_id=body.citizen_id, hospital_id=hospital.id, doctor_id=doctor.id if doctor else None,
                     uploaded_by_user_id=current.id, uploaded_by_name=_actor_name(db, current, hospital, doctor),
                     description=(body.description or "").strip() or None, notes=(body.notes or "").strip() or None)
    db.add(s)
    db.commit()
    db.refresh(s)
    return study_row(db, s, hospital.id)


@router.post("/studies/{study_id}/files", dependencies=[Depends(require_active_staff), Depends(needs_feature("scans"))])
async def upload_files(study_id: str, request: Request, files: list[UploadFile] = File(...),
                       current: CurrentUser = Depends(Clinical), db: Session = Depends(get_db)):
    """Add a batch of DICOM files. Safe to retry: files already received are skipped."""
    ratelimit.check(request, "imaging-upload", current.id, per_ip=(900, 600), per_id=(900, 600))
    s, _ = _own_uploading(db, current, study_id)
    if len(files) > MAX_BATCH_FILES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Send at most {MAX_BATCH_FILES} files at a time")
    max_file = settings.IMAGING_MAX_FILE_MB * 1024 * 1024
    max_study = settings.IMAGING_MAX_STUDY_MB * 1024 * 1024
    known = {u for (u,) in db.query(ImagingInstance.sop_uid).filter(ImagingInstance.study_id == s.id).all()}
    names = set(json.loads(s.dicom_names or "[]"))
    added, skipped, dupes = 0, [], 0
    for f in files:
        name = services.clean_filename(f.filename)
        content = await f.read(max_file + 1)
        if len(content) > max_file:
            skipped.append({"name": name, "reason": f"Larger than {settings.IMAGING_MAX_FILE_MB} MB"})
            continue
        try:
            h = imaging.read_header(content)
        except imaging.NotDicom as e:
            skipped.append({"name": name, "reason": str(e)})
            continue
        if h["sop_uid"] in known:
            dupes += 1
            continue
        if (s.total_bytes or 0) + len(content) > max_study:
            skipped.append({"name": name, "reason": f"The scan is over the {settings.IMAGING_MAX_STUDY_MB} MB limit"})
            continue
        path = services.storage.save(f"imaging/{s.id}", f"{uuid.uuid4().hex}.dcm", content, "application/dicom")
        db.add(ImagingInstance(study_id=s.id, sop_uid=h["sop_uid"], series_uid=h["series_uid"],
                               series_number=h["series_number"], series_description=h["series_description"],
                               modality=h["modality"], instance_number=h["instance_number"],
                               slice_location=h["slice_location"], rows=h["rows"], cols=h["cols"], frames=h["frames"],
                               transfer_syntax=h["transfer_syntax"], size_bytes=len(content), file_path=path))
        known.add(h["sop_uid"])
        added += 1
        s.total_bytes = (s.total_bytes or 0) + len(content)
        mods = [m for m in (s.modality or "").split(",") if m]
        if h["modality"] and h["modality"] not in mods and len(mods) < 4:
            s.modality = ",".join(mods + [h["modality"]])
        s.study_uid = s.study_uid or h["study_uid"]
        s.body_part = s.body_part or h["body_part"]
        s.study_date = s.study_date or (f"{h['study_date'][:4]}-{h['study_date'][4:6]}-{h['study_date'][6:8]}"
                                        if h["study_date"] and len(h["study_date"]) == 8 else None)
        if not s.description and h["study_description"]:
            s.description = h["study_description"]
        if h["patient_name"] and len(names) < 5:
            names.add(h["patient_name"])
        db.commit()
    s.dicom_names = json.dumps(sorted(names))
    # Batches can arrive in parallel: count from the database, not by adding up.
    q = db.query(ImagingInstance).filter(ImagingInstance.study_id == s.id)
    s.series_count = q.with_entities(func.count(func.distinct(ImagingInstance.series_uid))).scalar()
    s.instance_count = q.with_entities(func.count(ImagingInstance.id)).scalar()
    s.total_bytes = q.with_entities(func.coalesce(func.sum(ImagingInstance.size_bytes), 0)).scalar()
    db.commit()
    return {"added": added, "already_received": dupes, "skipped": skipped, "study": study_row(db, s, s.hospital_id)}


@router.post("/studies/{study_id}/complete", dependencies=[Depends(require_active_staff), Depends(needs_feature("scans"))])
def complete_study(study_id: str, request: Request, current: CurrentUser = Depends(Clinical),
                   db: Session = Depends(get_db)):
    s, hid = _own_uploading(db, current, study_id)
    if not s.instance_count:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No images were received. Choose the DICOM files again.")
    s.status, s.completed_at = "ready", _now()
    citizen = db.get(Citizen, s.citizen_id)
    hospital = db.get(Hospital, hid)
    db.add(Notification(user_id=citizen.user_id, title="New scan added",
                        message=f"{hospital.hospital_name} added your {study_title(s)} ({s.instance_count} images). "
                                f"Open it from your medical history.", category="record"))
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="record.imaging.created", request=request,
                target_citizen_id=s.citizen_id)
    return study_row(db, s, hid)


@router.delete("/studies/{study_id}", dependencies=[Depends(require_active_staff)])
def cancel_upload(study_id: str, current: CurrentUser = Depends(Clinical), db: Session = Depends(get_db)):
    """Abandon an unfinished upload and delete what was received."""
    s, _ = _own_uploading(db, current, study_id)
    for inst in db.query(ImagingInstance).filter(ImagingInstance.study_id == s.id).all():
        services.storage.delete(inst.file_path)
        db.delete(inst)
    db.delete(s)
    db.commit()
    return {"message": "Upload cancelled"}


# ----------------------------------------------------------------- listing and viewing
@router.get("/studies", dependencies=[Depends(require_active_staff)])
def patient_studies(citizen_id: str, current: CurrentUser = Depends(Clinical), db: Session = Depends(get_db)):
    """A patient's scans for the hospital profile. Other hospitals' scans are listed, but
    can only be opened with the patient's consent (like every other record)."""
    hid = _staff_hospital_id(db, current)
    full, shared = care_access.access(db, citizen_id, hid)
    rows = (db.query(ImagingStudy).filter(ImagingStudy.citizen_id == citizen_id, ImagingStudy.status == "ready")
            .order_by(ImagingStudy.created_date.desc()).all())
    return [study_row(db, s, hid, visible=True) for s in rows
            if care_access.can_see(s.hospital_id, hid, full, s.id, shared)]


@router.get("/mine")
def my_studies(current: CurrentUser = Depends(require_roles("citizen")), db: Session = Depends(get_db)):
    c = db.query(Citizen).filter(Citizen.user_id == current.id).first()
    rows = (db.query(ImagingStudy).filter(ImagingStudy.citizen_id == c.id, ImagingStudy.status == "ready")
            .order_by(ImagingStudy.created_date.desc()).all()) if c else []
    return [study_row(db, s) for s in rows]


@router.get("/studies/{study_id}")
def study_detail(study_id: str, request: Request, current: CurrentUser = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    s = _get_viewable(db, current, study_id)
    hid = _staff_hospital_id(db, current) if current.role in CLINICAL_ROLES else None
    c = db.get(Citizen, s.citizen_id)
    out = study_row(db, s, hid)
    out["patient"] = {"name": " ".join(x for x in (c.first_name, c.last_name) if x), "healthpass_id": c.healthpass_id}
    out["series"] = _series(db, s.id)
    write_audit(db, user_id=current.id, role=current.role, action="imaging.viewed", request=request,
                target_citizen_id=s.citizen_id)
    return out


@router.get("/instances/{instance_id}/pixels")
def instance_pixels(instance_id: str, request: Request, frame: int = Query(0, ge=0, le=100000),
                    current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """One decoded image for the viewer (see imaging.render_frame for the format)."""
    ratelimit.check(request, "imaging-pixels", current.id, per_ip=(6000, 600), per_id=(6000, 600))
    inst = db.get(ImagingInstance, instance_id)
    if not inst:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    _get_viewable(db, current, inst.study_id)
    content = services.storage.load(inst.file_path)
    if content is None:
        raise HTTPException(status.HTTP_410_GONE, "Image no longer available")
    try:
        body = imaging.render_frame(content, frame)
    except ValueError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    except Exception as e:  # noqa: BLE001 - unsupported compression or a broken file
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "This image can't be shown (unsupported compression or damaged file)") from e
    headers = {"Cache-Control": "no-store"}
    if "gzip" in (request.headers.get("accept-encoding") or ""):
        body = imaging.gzip_fast(body)
        headers["Content-Encoding"] = "gzip"
    return Response(body, media_type="application/octet-stream", headers=headers)
