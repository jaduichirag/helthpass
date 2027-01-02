"""Bring in old records: the hospital admin uploads an Excel or CSV file from the old system,
matches its columns, checks it (nothing is saved), brings it in, and can undo it.
The rules are in app/imports.py."""
from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from .. import imports, ratelimit
from ..database import get_db
from ..deps import CurrentUser, actor_names, get_current_hospital, require_active_staff, require_roles, write_audit
from ..models import Hospital, ImportBatch

router = APIRouter(prefix="/api/v1/hospitals/imports", tags=["imports"], dependencies=[Depends(require_active_staff)])
Admin = require_roles("hospital_admin")


async def _read(file: UploadFile) -> bytes:
    content = await file.read(imports.MAX_BYTES + 1)
    if len(content) > imports.MAX_BYTES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This file is bigger than 5 MB. Split it into smaller files.")
    return content


def _table(file: UploadFile, content: bytes):
    try:
        return imports.read_table(file.filename or "", content)
    except imports.ImportError_ as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))


def _mapping(raw: str) -> dict:
    try:
        m = json.loads(raw or "{}")
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The column matching is not valid")
    if not isinstance(m, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The column matching is not valid")
    return {str(k): (str(v) if v else None) for k, v in m.items()}


def _kind(kind: str) -> str:
    if kind not in imports.KINDS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose what the file holds")
    return kind


@router.get("/kinds")
def kinds(current: CurrentUser = Depends(Admin)):
    return imports.describe()


@router.get("/template/{kind}")
def template(kind: str, current: CurrentUser = Depends(Admin)):
    _kind(kind)
    body = "\ufeff" + imports.template_csv(kind)      # the mark makes Excel read the file as UTF-8
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="caremybit-{kind}-template.csv"'})


@router.post("/inspect")
async def inspect(kind: str = Form(...), file: UploadFile = File(...), current: CurrentUser = Depends(Admin)):
    """The file's columns, a few rows, and our guess of which column is which."""
    _kind(kind)
    headers, rows = _table(file, await _read(file))
    return {"filename": file.filename, "columns": headers, "rows": len(rows),
            "sample": [[imports._show(x) for x in r] for r in rows[:5]],
            "mapping": imports.suggest(kind, headers)}


async def _run(request: Request, kind: str, mapping: str, date_order: str, file: UploadFile, current: CurrentUser,
               hospital: Hospital, db: Session, save: bool) -> dict:
    _kind(kind)
    ratelimit.check(request, "imports", current.id, per_ip=(30, 60), per_id=(60, 10 * 60))
    headers, rows = _table(file, await _read(file))
    name = actor_names(db, [SimpleNamespace(user_id=current.id)]).get(current.id) or hospital.hospital_name
    try:
        result = imports.run(db, hospital_id=hospital.id, user_id=current.id, user_name=name, kind=kind,
                             filename=file.filename or "file", headers=headers, rows=rows,
                             mapping=_mapping(mapping), order=date_order, save=save)
    except imports.ImportError_ as e:
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    except Exception:
        db.rollback()
        raise
    if save:
        write_audit(db, user_id=current.id, role=current.role, action="records.imported", request=request)
    return result


@router.post("/check")
async def check(request: Request, kind: str = Form(...), mapping: str = Form("{}"), date_order: str = Form("dmy"),
                file: UploadFile = File(...), current: CurrentUser = Depends(Admin),
                hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """A dry run: what would come in, which new patients, and which rows would be skipped. Saves nothing."""
    return await _run(request, kind, mapping, date_order, file, current, hospital, db, save=False)


@router.post("")
async def bring_in(request: Request, kind: str = Form(...), mapping: str = Form("{}"), date_order: str = Form("dmy"),
                   file: UploadFile = File(...), current: CurrentUser = Depends(Admin),
                   hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    return await _run(request, kind, mapping, date_order, file, current, hospital, db, save=True)


@router.get("")
def history(current: CurrentUser = Depends(Admin), hospital: Hospital = Depends(get_current_hospital),
            db: Session = Depends(get_db)):
    rows = (db.query(ImportBatch).filter(ImportBatch.hospital_id == hospital.id)
            .order_by(ImportBatch.created_date.desc()).limit(100))
    return [imports.batch_row(b) for b in rows]


def _batch(db: Session, hospital: Hospital, batch_id: str) -> ImportBatch:
    b = db.get(ImportBatch, batch_id)
    if not b or b.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Import not found")
    return b


@router.get("/{batch_id}/problems.csv")
def problems(batch_id: str, current: CurrentUser = Depends(Admin), hospital: Hospital = Depends(get_current_hospital),
             db: Session = Depends(get_db)):
    b = _batch(db, hospital, batch_id)
    return Response("\ufeff" + imports.problems_csv(b), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="skipped-rows-{b.kind}.csv"'})


@router.post("/{batch_id}/undo")
def undo(batch_id: str, request: Request, current: CurrentUser = Depends(Admin),
         hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    b = _batch(db, hospital, batch_id)
    if b.status != "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "This import was already undone")
    name = actor_names(db, [SimpleNamespace(user_id=current.id)]).get(current.id) or hospital.hospital_name
    out = imports.undo(db, b, name)
    write_audit(db, user_id=current.id, role=current.role, action="records.import_undone", request=request)
    return {**out, "batch": imports.batch_row(b)}


# ----------------------------------------------------------- old reports and files -- #
def _items(raw: str) -> list[dict]:
    try:
        v = json.loads(raw or "[]")
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file details are not valid")
    if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file details are not valid")
    return v


@router.post("/documents/check")
def documents_check(request: Request, items: str = Form(...), by: str = Form("patient_number"),
                    date_order: str = Form("dmy"), current: CurrentUser = Depends(Admin),
                    hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """Who each file is for, or why it can't come in. Only the names and details are sent; nothing is saved."""
    ratelimit.check(request, "imports", current.id, per_ip=(30, 60), per_id=(60, 10 * 60))
    try:
        return imports.check_documents(db, hospital.id, _items(items), by, date_order)
    except imports.ImportError_ as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    finally:
        db.rollback()


@router.post("/documents")
async def documents_add(request: Request, items: str = Form(...), by: str = Form("patient_number"),
                        date_order: str = Form("dmy"), batch_id: str | None = Form(None),
                        files: list[UploadFile] = File(...), current: CurrentUser = Depends(Admin),
                        hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """A few files at a time. The first call starts the upload; send its id with the next ones."""
    ratelimit.check(request, "import-files", current.id, per_ip=(120, 60), per_id=(400, 10 * 60))
    if len(files) > imports.DOC_FILES_PER_CALL:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Send at most {imports.DOC_FILES_PER_CALL} files at a time")
    got = []
    for f in files:
        got.append((f.filename or "file", await f.read(imports.services.MAX_UPLOAD_BYTES + 1)))
    name = actor_names(db, [SimpleNamespace(user_id=current.id)]).get(current.id) or hospital.hospital_name
    try:
        out = imports.add_documents(db, hospital_id=hospital.id, user_id=current.id, user_name=name, batch_id=batch_id,
                                    items=_items(items), files=got, by=by, order=date_order)
    except imports.ImportError_ as e:
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    if not batch_id:
        write_audit(db, user_id=current.id, role=current.role, action="records.imported", request=request)
    return out


# ------------------------------------------------------------------ telling patients -- #
@router.get("/{batch_id}/notify")
def notify_preview(batch_id: str, current: CurrentUser = Depends(Admin),
                   hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """How many patients would be told, and what they would read."""
    return imports.notify_preview(db, _batch(db, hospital, batch_id), hospital)


@router.post("/{batch_id}/notify")
def notify(batch_id: str, request: Request, current: CurrentUser = Depends(Admin),
           hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    b = _batch(db, hospital, batch_id)
    if b.status != "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "This import was undone")
    if b.notified_date:
        raise HTTPException(status.HTTP_409_CONFLICT, "These patients were already told")
    ratelimit.check(request, "import-notify", current.id, per_ip=(10, 60), per_id=(20, 10 * 60))
    out = imports.notify(db, b, hospital)
    write_audit(db, user_id=current.id, role=current.role, action="records.import_patients_told", request=request)
    return {**out, "batch": imports.batch_row(b)}
