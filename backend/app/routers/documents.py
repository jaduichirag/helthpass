"""Document upload / list / download (SRS 24, 43, 143).

- Hospital staff / doctors upload any file for a patient (medical records,
  scans, prescription PDFs, discharge summaries, etc.).
- Citizens list and download their own documents.
- Verifiers can download a document only when the citizen has granted active
  consent (SRS consent principle).
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import care_access, schemas, services
from ..database import get_db
from ..deps import require_active_staff, CurrentUser, get_current_user, write_audit
from ..models import Citizen, ConsentRecord, Doctor, Document, Hospital

router = APIRouter(prefix="/api/v1/documents", tags=["documents"], dependencies=[Depends(require_active_staff)])

HOSPITAL_ROLES = ("hospital_admin", "doctor", "nurse")


def content_disposition(filename: str) -> str:
    """Attachment header that survives non-ASCII filenames (RFC 6266)."""
    ascii_name = filename.encode("ascii", "replace").decode().replace('"', "")
    return f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(filename)}'


def _hospital_and_doctor(db: Session, current: CurrentUser):
    hospital = db.query(Hospital).filter(Hospital.admin_user_id == current.id).first()
    doctor = db.query(Doctor).filter(Doctor.user_id == current.id).first()
    if doctor and not hospital and doctor.hospital_id:
        hospital = db.get(Hospital, doctor.hospital_id)
    return hospital, doctor


def _has_active_consent(db: Session, citizen_id: str, org_admin_user_id: str) -> bool:
    from ..models import Organization

    org = db.query(Organization).filter(Organization.admin_user_id == org_admin_user_id).first()
    if not org:
        return False
    now = datetime.now(timezone.utc)
    consents = db.query(ConsentRecord).filter(
        ConsentRecord.citizen_id == citizen_id,
        ConsentRecord.organization_id == org.id,
        ConsentRecord.status == "active",
    ).all()
    for cr in consents:
        if cr.end_date is None or cr.end_date.replace(tzinfo=timezone.utc) >= now:
            return True
    return False


@router.post("", response_model=schemas.DocumentSchema)
async def upload_document(
    citizen_id: str = Form(...),
    category: str = Form("Medical Record"),
    title: str | None = Form(None),
    description: str | None = Form(None),
    file: UploadFile = File(...),
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    if current.role not in ("hospital_admin", "doctor", "nurse"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only hospital staff can upload documents")
    citizen = db.get(Citizen, citizen_id)
    if not citizen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    hospital, doctor = _hospital_and_doctor(db, current)

    content = await file.read(services.MAX_UPLOAD_BYTES + 1)
    filename = services.clean_filename(file.filename)
    try:
        content_type = services.check_upload(content, filename)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    safe_name = f"{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{filename}"
    path = services.storage.save("documents", safe_name, content, content_type)

    doc = Document(
        citizen_id=citizen_id,
        hospital_id=hospital.id if hospital else None,
        doctor_id=doctor.id if doctor else None,
        uploaded_by_user_id=current.id,
        uploader_role=current.role,
        category=category,
        title=(title or filename)[:255],
        description=description,
        filename=filename,
        content_type=content_type,
        file_path=path,
        size_bytes=len(content),
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    write_audit(db, user_id=current.id, role=current.role, action=f"document.uploaded:{category}",
                request=request, target_citizen_id=citizen_id)
    return doc


@router.get("", response_model=list[schemas.DocumentSchema])
def list_documents(
    citizen_id: str | None = None,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Citizens see their own; hospital staff see a given patient's documents."""
    if current.role == "citizen":
        c = db.query(Citizen).filter(Citizen.user_id == current.id).first()
        if not c:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Citizen profile not found")
        target = c.id
    else:
        if not citizen_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "citizen_id required")
        target = citizen_id
    docs = (
        db.query(Document)
        .filter(Document.citizen_id == target)
        .order_by(Document.created_date.desc())
        .all()
    )
    if current.role in HOSPITAL_ROLES:
        hospital, _ = _hospital_and_doctor(db, current)
        hid = hospital.id if hospital else None
        full = care_access.has_full_access(db, target, hid)
        docs = [d for d in docs if care_access.can_see(d.hospital_id, hid, full)]
    elif current.role == "verifier":
        if not _has_active_consent(db, target, current.id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Citizen consent required")
    elif current.role not in ("citizen", "admin", "government"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not permitted")
    return docs


@router.get("/{document_id}/download")
def download_document(
    document_id: str,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    request: Request = None,
):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")

    allowed = False
    if current.role == "citizen":
        c = db.query(Citizen).filter(Citizen.user_id == current.id).first()
        allowed = c and c.id == doc.citizen_id
    elif current.role in HOSPITAL_ROLES:
        hospital, _ = _hospital_and_doctor(db, current)
        hid = hospital.id if hospital else None
        allowed = care_access.can_see(doc.hospital_id, hid, care_access.has_full_access(db, doc.citizen_id, hid))
        if not allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "This document is from another hospital. Ask the patient for access first.")
    elif current.role in ("admin", "government"):
        allowed = True
    elif current.role == "verifier":
        allowed = _has_active_consent(db, doc.citizen_id, current.id)
        if not allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Citizen consent required to access this document")
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not permitted")

    content = services.storage.load(doc.file_path)
    if content is None:
        raise HTTPException(status.HTTP_410_GONE, "File no longer available")
    write_audit(db, user_id=current.id, role=current.role, action="document.downloaded",
                request=request, target_citizen_id=doc.citizen_id)
    return Response(content, media_type=doc.content_type or "application/octet-stream",
                    headers={"Content-Disposition": content_disposition(doc.filename)})
