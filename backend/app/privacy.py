"""A patient's rights over their data (India's DPDP Act 2023): a full copy, and erasure.

export_zip()  builds a ZIP with everything CareMyBit holds about the patient:
              my-data.json (machine-readable), summary.html (readable), the uploaded files.
purge_due()   erases accounts whose waiting period is over: at least 30 days, longer if a hospital
              that treated the patient keeps records longer (6 months, 1 or 5 years, or never).
Security logs (who opened the record, when) are kept without the person's details.
"""
from __future__ import annotations

import html
import json
import logging
import os
import tempfile
import zipfile
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from . import services
from .database import Base
from .models import CareNotice
from .models import (
    AuditLog, Bill, BillItem, CareAccess, Certificate, Citizen, Doctor, Document, FamilyMember, Hospital,
    IdempotencyRecord, ImagingInstance, ImagingStudy, Implant, Notification, Prescription,
    Payment, PrescriptionItem, Report, Surgery, User, VerificationLog, VerificationRequest,
)

log = logging.getLogger("caremybit.privacy")

GRACE = timedelta(days=30)
MAX_FILES_BYTES = 150 * 1024 * 1024  # files beyond this stay downloadable one by one in the app
HIDDEN = {"password_hash", "aadhaar_encrypted", "file_path", "key_hash", "poll_hash", "citizen_id",
          "uploaded_by_user_id", "created_by_user_id", "requested_by_user_id", "paired_by_user_id"}

# (section name, model, readable title) in the order they appear in the summary
SECTIONS = [
    ("addresses", "Address", "Addresses"),
    ("emergency_contacts", "EmergencyContact", "Emergency contacts"),
    ("family_members", "FamilyMember", "Family"),
    ("family_history", "FamilyHistory", "Family medical history"),
    ("allergies", "Allergy", "Allergies"),
    ("diseases", "Disease", "Conditions"),
    ("prescriptions", "Prescription", "Prescriptions"),
    ("surgeries", "Surgery", "Surgeries"),
    ("reports", "Report", "Reports"),
    ("vaccinations", "Vaccination", "Vaccinations"),
    ("certificates", "Certificate", "Certificates"),
    ("visits", "Visit", "Visits"),
    ("vitals", "VitalSigns", "Vital signs"),
    ("admissions", "Admission", "Hospital stays"),
    ("referrals", "Referral", "Referrals"),
    ("appointments", "Appointment", "Appointments"),
    ("bills", "Bill", "Bills and payments"),
    ("documents", "Document", "Uploaded files"),
    ("scans", "ImagingStudy", "Scans (DICOM)"),
    ("sharing_consents", "ConsentRecord", "Sharing and consents"),
    ("hospital_access", "CareAccess", "Hospital access to your records"),
    ("verification_requests", "VerificationRequest", "Verification requests"),
]


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _model(name: str):
    for m in Base.registry.mappers:
        if m.class_.__name__ == name:
            return m.class_
    raise KeyError(name)


def _val(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


class _Names:
    def __init__(self, db: Session):
        self.db, self.h, self.d = db, {}, {}

    def hospital(self, hid):
        if hid not in self.h:
            h = self.db.get(Hospital, hid)
            self.h[hid] = h.hospital_name if h else None
        return self.h[hid]

    def doctor(self, did):
        if did not in self.d:
            d = self.db.get(Doctor, did)
            self.d[did] = f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None
        return self.d[did]


def _row(obj, names: _Names) -> dict:
    out = {}
    for col in sa_inspect(obj).mapper.column_attrs:
        k = col.key
        if k in HIDDEN:
            continue
        v = getattr(obj, k)
        if k == "hospital_id" and v:
            out["hospital"] = names.hospital(v)
        elif k == "doctor_id" and v:
            out["doctor"] = names.doctor(v)
        if k == "note_data" and v:
            try:
                v = json.loads(v)
            except ValueError:
                pass
        out[k] = _val(v)
    return out


def collect(db: Session, citizen: Citizen) -> tuple[dict, list[tuple[str, str]]]:
    """Everything about the patient, and the stored files to add: [(path in zip, storage path)]."""
    names = _Names(db)
    user = db.get(User, citizen.user_id)
    profile = _row(citizen, names)
    profile.pop("aadhaar_last4", None)
    profile.update({"aadhaar": f"XXXX XXXX {citizen.aadhaar_last4}" if citizen.aadhaar_last4 else None,
                    "mobile_number": user.mobile_number if user else None,
                    "email": user.email if user else None,
                    "account_created": _val(user.created_date) if user else None})
    data: dict = {"exported_at": _now().isoformat() + "Z", "profile": profile}
    files: list[tuple[str, str]] = []
    for key, model_name, _ in SECTIONS:
        M = _model(model_name)
        rows = db.query(M).filter(M.citizen_id == citizen.id).all()
        out = []
        for r in rows:
            d = _row(r, names)
            if isinstance(r, Prescription):
                d["medicines"] = [_row(i, names) for i in db.query(PrescriptionItem).filter(PrescriptionItem.prescription_id == r.id)]
            elif isinstance(r, Surgery):
                d["implants"] = [_row(i, names) for i in db.query(Implant).filter(Implant.surgery_id == r.id)]
            elif isinstance(r, Bill):
                d["items"] = [_row(i, names) for i in db.query(BillItem).filter(BillItem.bill_id == r.id)]
                d["payments"] = [_row(i, names) for i in db.query(Payment).filter(Payment.bill_id == r.id)]
            elif isinstance(r, ImagingStudy):
                d["note"] = "Scan images are not in this download (they can be very large). View them in the CareMyBit app."
            if isinstance(r, Document) and r.file_path:
                f = f"files/documents/{r.id[:8]}-{os.path.basename(r.filename or 'file')}"
                files.append((f, r.file_path)); d["file_in_download"] = f
            elif isinstance(r, Report) and r.file_path:
                f = f"files/reports/{r.id[:8]}-{os.path.basename(r.file_path)}"
                files.append((f, r.file_path)); d["file_in_download"] = f
            out.append(d)
        data[key] = out
    data["notifications"] = [_row(n, names) for n in db.query(Notification).filter(Notification.user_id == citizen.user_id)
                             .order_by(Notification.created_date.desc()).limit(1000)]
    data["access_log"] = [
        {"when": _val(a.created_date), "action": a.action, "by_role": a.actor_role,
         "hospital": names.hospital(a.hospital_id) if a.hospital_id else None}
        for a in db.query(AuditLog).filter(AuditLog.target_citizen_id == citizen.id)
        .order_by(AuditLog.created_date.desc()).limit(5000)]
    return data, files


def _label(k: str) -> str:
    return k.replace("_", " ").capitalize()


def _cell(v) -> str:
    if v is None or v == "" or v == []:
        return '<span class="m">—</span>'
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, list):
        if v and isinstance(v[0], dict):
            if {"label", "value"} <= set(v[0]):
                return "<br>".join(f"<b>{html.escape(str(x.get('label')))}:</b> {html.escape(str(x.get('value') or '—'))}" for x in v)
            return "<br>".join(", ".join(f"{html.escape(_label(k))}: {html.escape(str(x[k]))}" for k in x
                                         if k not in ("id",) and not k.endswith("_id") and x[k] not in (None, "")) for x in v)
        return html.escape(", ".join(map(str, v)))
    return html.escape(str(v))


def summary_html(data: dict) -> str:
    p = data["profile"]
    name = f"{p.get('first_name') or ''} {p.get('last_name') or ''}".strip()
    titles = {k: t for k, _, t in SECTIONS} | {"notifications": "Notifications", "access_log": "Who opened your records"}
    parts = [f"""<!doctype html><html><head><meta charset="utf-8"><title>CareMyBit data — {html.escape(name)}</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;max-width:1000px;margin:24px auto;padding:0 16px;color:#1b2a3a}}
h1{{margin-bottom:0}}h2{{margin-top:32px;border-bottom:1px solid #dde3ea;padding-bottom:4px}}
table{{border-collapse:collapse;width:100%;margin:8px 0 16px}}td,th{{border:1px solid #e3e8ee;padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:#f4f7fa;width:220px;font-weight:600}}.m{{color:#97a3b1}}.card{{margin-bottom:14px}}</style></head><body>
<h1>Your CareMyBit data</h1><p class="m">{html.escape(name)} · CareMyBit ID {html.escape(str(p.get('healthpass_id')))} · exported {html.escape(data['exported_at'][:16].replace('T', ' '))} UTC</p>
<p>This is a readable copy of everything CareMyBit holds about you. The same data is in <b>my-data.json</b> for use in other apps,
and your uploaded files are in the <b>files</b> folder.</p><h2>Profile</h2><table>"""]
    for k, v in p.items():
        if k != "id":
            parts.append(f"<tr><th>{html.escape(_label(k))}</th><td>{_cell(v)}</td></tr>")
    parts.append("</table>")
    for key in [k for k, _, _ in SECTIONS] + ["notifications", "access_log"]:
        rows = data.get(key) or []
        parts.append(f"<h2>{html.escape(titles[key])} ({len(rows)})</h2>")
        if not rows:
            parts.append('<p class="m">Nothing here.</p>')
            continue
        for r in rows:
            parts.append('<table class="card">')
            for k, v in r.items():
                if k == "id" or k.endswith("_id"):
                    continue
                parts.append(f"<tr><th>{html.escape(_label(k))}</th><td>{_cell(v)}</td></tr>")
            parts.append("</table>")
    parts.append("</body></html>")
    return "".join(parts)


README = """Your CareMyBit data
===================

summary.html   Open in any web browser: a readable copy of everything we hold about you.
my-data.json   The same data in a standard machine-readable format, to move to another app.
files/         The documents and reports uploaded to your record.

Scan images (CT, MRI, X-ray in DICOM format) are not included because they can be very large.
You can view them in the CareMyBit app.

Keep this file safe: it contains your medical information.
"""


def export_zip(db: Session, citizen: Citizen) -> str:
    """Write the ZIP to a temporary file and return its path (the caller deletes it)."""
    data, files = collect(db, citizen)
    fd, path = tempfile.mkstemp(prefix="caremybit-export-", suffix=".zip")
    os.close(fd)
    total, skipped = 0, []
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for arc, stored in files:
            content = None
            try:
                content = services.storage.load(stored)
            except services.StorageError:
                content = None
            if content is None or total + len(content) > MAX_FILES_BYTES:
                skipped.append(arc)
                continue
            total += len(content)
            z.writestr(arc, content)
        if skipped:
            data["files_not_included"] = {"files": skipped,
                                          "why": "Missing from storage or over the download size limit. Download them one by one in the app."}
        from .models import CitizenPhoto
        photo = db.get(CitizenPhoto, citizen.id)
        if photo:
            z.writestr("photo.jpg", photo.jpeg)
        z.writestr("my-data.json", json.dumps(data, indent=2, ensure_ascii=False, default=str))
        z.writestr("summary.html", summary_html(data))
        z.writestr("README.txt", README)
    return path


# ------------------------------------------------------------------ erasure
RETENTION = {"30d": 30, "6m": 182, "1y": 365, "5y": 1826, "never": None}
RETENTION_LABEL = {"30d": "30 days", "6m": "6 months", "1y": "1 year", "5y": "5 years", "never": "Never delete"}


def retention(db: Session, citizen: Citizen) -> dict:
    """How long this patient's records are kept after a deletion request: at least 30 days,
    or the longest period set by any hospital that holds records about them."""
    hids: set[str] = set()
    for m in Base.registry.mappers:
        M = m.class_
        cols = M.__table__.c
        if "citizen_id" in cols and "hospital_id" in cols and cols.citizen_id.foreign_keys:
            hids |= {h for (h,) in db.query(M.hospital_id).filter(M.citizen_id == citizen.id).distinct() if h}
    best_key, best_days, by = "30d", GRACE.days, []
    for h in db.query(Hospital).filter(Hospital.id.in_(hids)).all() if hids else []:
        key = h.record_retention or "30d"
        days = RETENTION.get(key, GRACE.days)
        longer = days is None and best_days is not None or (days is not None and best_days is not None and days > best_days)
        if longer:
            best_key, best_days, by = key, days, [h.hospital_name]
        elif key == best_key and key != "30d":
            by.append(h.hospital_name)
    return {"key": best_key, "days": best_days, "label": RETENTION_LABEL[best_key], "set_by": by}


def delete_on(db: Session, user: User, citizen: Citizen | None = None) -> datetime | None:
    """When the records will be erased; None if not requested or kept forever."""
    if not user.deletion_requested_at:
        return None
    citizen = citizen or db.query(Citizen).filter(Citizen.user_id == user.id).first()
    days = retention(db, citizen)["days"] if citizen else GRACE.days
    return None if days is None else user.deletion_requested_at + timedelta(days=days)


def erase(db: Session, user: User) -> None:
    """Permanently remove a patient's account, records and files."""
    citizen = db.query(Citizen).filter(Citizen.user_id == user.id).first()
    if citizen:
        cid = citizen.id
        paths = [p for (p,) in db.query(Document.file_path).filter(Document.citizen_id == cid)]
        paths += [p for (p,) in db.query(Report.file_path).filter(Report.citizen_id == cid) if p]
        studies = [s for (s,) in db.query(ImagingStudy.id).filter(ImagingStudy.citizen_id == cid)]
        if studies:
            paths += [p for (p,) in db.query(ImagingInstance.file_path).filter(ImagingInstance.study_id.in_(studies))]
            db.query(ImagingInstance).filter(ImagingInstance.study_id.in_(studies)).delete(synchronize_session=False)
        rx = db.query(Prescription.id).filter(Prescription.citizen_id == cid).subquery()
        db.query(PrescriptionItem).filter(PrescriptionItem.prescription_id.in_(rx.select())).delete(synchronize_session=False)
        sx = db.query(Surgery.id).filter(Surgery.citizen_id == cid).subquery()
        db.query(Implant).filter(Implant.surgery_id.in_(sx.select())).delete(synchronize_session=False)
        cx = db.query(Certificate.id).filter(Certificate.citizen_id == cid).subquery()
        vx = db.query(VerificationRequest.id).filter(VerificationRequest.citizen_id == cid).subquery()
        db.query(VerificationLog).filter((VerificationLog.certificate_id.in_(cx.select())) |
                                         (VerificationLog.request_id.in_(vx.select()))).delete(synchronize_session=False)
        # Hospitals must keep their bills (tax law): the bill stays, without the link to this account.
        db.query(Bill).filter(Bill.citizen_id == cid).update({Bill.citizen_id: None}, synchronize_session=False)
        # Other people's family lists keep their entry, without the link to this account.
        db.query(FamilyMember).filter(FamilyMember.member_citizen_id == cid).update(
            {FamilyMember.member_citizen_id: None}, synchronize_session=False)
        from .models import MedicineDose, MedicineReminder
        mr = db.query(MedicineReminder.id).filter(MedicineReminder.citizen_id == cid).subquery()
        db.query(MedicineDose).filter(MedicineDose.reminder_id.in_(mr.select())).delete(synchronize_session=False)
        db.query(CareNotice).filter(CareNotice.key.like(f"%:{cid}:%")).delete(synchronize_session=False)
        for m in Base.registry.mappers:
            M = m.class_
            if M is not Citizen and "citizen_id" in M.__table__.c and M.__table__.c.citizen_id.foreign_keys:
                db.query(M).filter(M.citizen_id == cid).delete(synchronize_session=False)
        db.delete(citizen)
        for p in paths:
            services.storage.delete(p)
    db.query(Notification).filter(Notification.user_id == user.id).delete(synchronize_session=False)
    db.query(IdempotencyRecord).filter(IdempotencyRecord.user_id == user.id).delete(synchronize_session=False)
    user.mobile_number = user.email = user.password_hash = None
    user.status = "deleted"
    user.token_version = (user.token_version or 0) + 1
    db.add(AuditLog(user_id=user.id, actor_role="citizen", action="account.erased"))
    db.commit()


def purge_due(db: Session) -> int:
    now = _now()
    waiting = (db.query(User).filter(User.deletion_requested_at.isnot(None), User.status != "deleted",
                                     User.deletion_requested_at <= now - GRACE).all())
    due = [u for u in waiting if (d := delete_on(db, u)) is not None and d <= now]
    for u in due:
        try:
            erase(db, u)
        except Exception:  # one bad row must not stop the others
            db.rollback()
            log.exception("Could not erase account %s", u.id)
    return len(due)


def revoke_hospital_access(db: Session, citizen: Citizen) -> None:
    db.query(CareAccess).filter(CareAccess.citizen_id == citizen.id, CareAccess.status.in_(("active", "pending"))).update(
        {CareAccess.status: "revoked", CareAccess.decided_at: _now()}, synchronize_session=False)
