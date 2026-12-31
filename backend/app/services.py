"""Mock external services and core utilities.

In this local build the following are stubbed/mocked (clearly marked) and are
designed to be swapped for real providers later without changing call sites:
  - Aadhaar verification (UIDAI)        -> aadhaar.verify()
  - OTP / SMS gateway                   -> otp.send()/otp.verify()
  - Email gateway                       -> email.send()
  - File storage: Supabase Storage if configured, else local disk -> storage.save()/load()

Real, non-mocked utilities: ID generation, QR codes, HMAC certificate signing,
Aadhaar field encryption.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import qrcode
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import func
from sqlalchemy.orm import Session

from .config import settings

# --------------------------------------------------------------------------- #
# OTP / SMS  (MOCK)
# --------------------------------------------------------------------------- #
# Codes live in the otp_codes table, hashed with the app secret, so they survive a
# restart and work across several servers. Each new code replaces the last one.
OTP_MAX_ATTEMPTS = 5
OTP_TTL_SECONDS = 300
_DEV_OTP = "123456"  # in development the OTP is always printed and 123456 works


def _otp_hash(identifier: str, code: str) -> str:
    return hmac.new(settings.JWT_SECRET.encode(), f"{identifier}:{code}".encode(), "sha256").hexdigest()


def _naive_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class _OTPService:
    @staticmethod
    def _session(db):
        # Use the request's own session (one connection per request, no SQLite
        # lock); open one only when called from outside a request.
        from contextlib import nullcontext
        from .database import SessionLocal
        return nullcontext(db) if db is not None else SessionLocal()

    def send(self, identifier: str, db=None) -> str:
        from .models import OtpCode
        otp = _DEV_OTP if settings.demo_otp else f"{secrets.randbelow(1_000_000):06d}"
        now = _naive_utc()
        with self._session(db) as db:
            # Tidy up codes nobody used first, so the table stays small. (Doing this after
            # loading this number's old code deleted it under our feet: the update then
            # matched no row and sending a new OTP crashed.)
            db.query(OtpCode).filter(OtpCode.expires_at < now).delete(synchronize_session=False)
            db.flush()
            row = db.get(OtpCode, identifier, populate_existing=True)
            if row is None:
                row = OtpCode(identifier=identifier)
                db.add(row)
            row.code_hash, row.attempts, row.created_at = _otp_hash(identifier, otp), 0, now
            row.expires_at = datetime.fromtimestamp(now.timestamp() + OTP_TTL_SECONDS)
            db.commit()
        # MOCK SMS gateway: never log a real OTP; there is nothing to log in demo mode.
        print(f"[MOCK SMS] OTP requested for ...{identifier[-4:]} (valid 5 min)")
        return otp

    def verify(self, identifier: str, otp: str, db=None) -> bool:
        if settings.demo_otp and otp == _DEV_OTP:
            return True
        if not otp:
            return False
        from .models import OtpCode
        with self._session(db) as db:
            row = db.get(OtpCode, identifier)
            if not row:
                return False
            if _naive_utc() > row.expires_at:
                db.delete(row); db.commit()
                return False
            if hmac.compare_digest(row.code_hash, _otp_hash(identifier, str(otp).strip())):
                db.delete(row); db.commit()
                return True
            # Five wrong guesses burn the code; the user must request a new one.
            row.attempts = (row.attempts or 0) + 1
            if row.attempts >= OTP_MAX_ATTEMPTS:
                db.delete(row)
            db.commit()
            return False


otp = _OTPService()


# --------------------------------------------------------------------------- #
# Aadhaar verification (MOCK) + encryption (REAL)
# --------------------------------------------------------------------------- #
class _AadhaarService:
    def verify(self, aadhaar_number: str) -> bool:
        """Mock UIDAI check. Accepts any 12-digit numeric Aadhaar."""
        return aadhaar_number.isdigit() and len(aadhaar_number) == 12

    _V2 = "v2:"

    @staticmethod
    def _key() -> bytes:
        material = settings.AADHAAR_ENCRYPTION_KEY or ("dev-aadhaar:" + settings.JWT_SECRET)
        return hashlib.sha256(material.encode()).digest()

    def encrypt(self, aadhaar_number: str) -> str:
        """AES-256-GCM with a random nonce. Aadhaar is NEVER stored in plain
        text (SRS 155). Output differs on every call, so compare with matches()."""
        nonce = os.urandom(12)
        ct = AESGCM(self._key()).encrypt(nonce, aadhaar_number.encode(), b"aadhaar")
        return self._V2 + base64.b64encode(nonce + ct).decode()

    def decrypt(self, stored: str | None) -> str | None:
        if not stored:
            return None
        try:
            if stored.startswith(self._V2):
                raw = base64.b64decode(stored[len(self._V2):])
                return AESGCM(self._key()).decrypt(raw[:12], raw[12:], b"aadhaar").decode()
            # Legacy demo format: XOR with a key derived from JWT_SECRET.
            key = hashlib.sha256(settings.JWT_SECRET.encode()).digest()
            data = base64.b64decode(stored)
            keystream = (key * (len(data) // len(key) + 1))[: len(data)]
            return bytes(b ^ k for b, k in zip(data, keystream)).decode()
        except Exception:
            return None

    def matches(self, stored: str | None, aadhaar_number: str) -> bool:
        plain = self.decrypt(stored)
        return plain is not None and hmac.compare_digest(plain, aadhaar_number)

    def last4(self, aadhaar_number: str) -> str:
        return aadhaar_number[-4:]


aadhaar = _AadhaarService()


# --------------------------------------------------------------------------- #
# Email: Brevo or Resend over HTTPS when a key is set, else the server log only
# --------------------------------------------------------------------------- #
# Made-up addresses in the demo data. Some are on real domains that belong to
# other people, so they are never mailed, whatever is set up.
_NEVER_MAIL_DOMAINS = (".example", ".test", ".invalid", "cityhospital.in", "acmeinsure.in")


class _EmailService:
    @property
    def provider(self) -> str:
        if not settings.EMAIL_FROM:
            return ""
        if settings.BREVO_API_KEY:
            return "brevo"
        if settings.RESEND_API_KEY:
            return "resend"
        return ""

    @property
    def real(self) -> bool:
        return bool(self.provider)

    @staticmethod
    def _skip(to: str) -> bool:
        from seed import DEMO_STAFF_EMAILS  # imported here: seed imports this module
        addr = (to or "").strip().lower()
        if "@" not in addr or addr in DEMO_STAFF_EMAILS:
            return True
        domain = addr.rsplit("@", 1)[1]
        return any(domain.endswith(d) if d.startswith(".") else (domain == d or domain.endswith("." + d))
                   for d in _NEVER_MAIL_DOMAINS)

    def send(self, to: str, subject: str, body: str) -> bool:
        """Send a plain-text email. Returns True when the provider accepted it.
        Never raises: a failed email must not undo the action that sent it."""
        import json
        import urllib.request
        if not self.real or self._skip(to):
            print(f"[EMAIL not sent{'' if self.real else ': no email service set up'}] to={to} subject={subject!r}\n{body}\n")
            return False
        if self.provider == "brevo":
            url, headers = "https://api.brevo.com/v3/smtp/email", {"api-key": settings.BREVO_API_KEY}
            payload = {"sender": {"email": settings.EMAIL_FROM, "name": settings.EMAIL_FROM_NAME},
                       "to": [{"email": to}], "subject": subject, "textContent": body}
        else:
            url, headers = "https://api.resend.com/emails", {"Authorization": f"Bearer {settings.RESEND_API_KEY}"}
            payload = {"from": f"{settings.EMAIL_FROM_NAME} <{settings.EMAIL_FROM}>", "to": [to],
                       "subject": subject, "text": body}
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                     headers={**headers, "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                ok = 200 <= r.status < 300
        except Exception as e:  # network error or the provider refused it
            detail = getattr(e, "read", lambda: b"")()[:300]
            print(f"[EMAIL failed via {self.provider}] to={to} subject={subject!r}: {e} {detail!r}")
            return False
        print(f"[EMAIL sent via {self.provider}] to={to} subject={subject!r}")
        return ok


email = _EmailService()


# --------------------------------------------------------------------------- #
# File storage: Supabase Storage when configured, else local disk (dev)
# --------------------------------------------------------------------------- #
SUPABASE_PREFIX = "supabase://"


class StorageError(Exception):
    pass


class _StorageService:
    """save() returns a path string stored in the DB; load() reads it back.

    Paths are either a local filesystem path (dev) or
    ``supabase://<bucket>/<key>`` (production, private bucket accessed with the
    service-role key — files are only ever served through the API, which does
    the RBAC / consent checks).
    """

    def save(self, category: str, filename: str, content: bytes,
             content_type: str | None = None) -> str:
        ts = datetime.now(timezone.utc).strftime("%Y/%m")
        if settings.use_supabase_storage:
            key = f"{category}/{ts}/{_safe_key(filename)}"
            self._supabase("POST", key, content,
                           {"Content-Type": content_type or "application/octet-stream",
                            "x-upsert": "true"})
            return f"{SUPABASE_PREFIX}{settings.SUPABASE_BUCKET}/{key}"
        folder = os.path.join(settings.FILE_STORAGE_DIR, category, ts)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, filename)
        with open(path, "wb") as f:
            f.write(content)
        return path

    def load(self, path: str) -> bytes | None:
        """Return file bytes, or None if the file no longer exists."""
        if path.startswith(SUPABASE_PREFIX):
            bucket, _, key = path[len(SUPABASE_PREFIX):].partition("/")
            return self._supabase("GET", key, bucket=bucket)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            return f.read()

    def delete(self, path: str) -> None:
        """Remove a stored file; a file that is already gone is fine."""
        try:
            if path.startswith(SUPABASE_PREFIX):
                bucket, _, key = path[len(SUPABASE_PREFIX):].partition("/")
                self._supabase("DELETE", key, bucket=bucket)
            elif os.path.exists(path):
                os.remove(path)
        except (StorageError, OSError):
            pass

    def _supabase(self, method: str, key: str, data: bytes | None = None,
                  headers: dict | None = None, bucket: str | None = None) -> bytes | None:
        if not settings.use_supabase_storage:
            raise StorageError("Supabase Storage is not configured")
        bucket = bucket or settings.SUPABASE_BUCKET
        path = f"object/{urllib.parse.quote(bucket)}/{urllib.parse.quote(key)}"
        code, body = self._call(method, path, data, headers)
        if method == "POST" and code >= 400 and b"bucket not found" in body.lower():
            # First upload to a fresh project: create the bucket (private) and retry.
            self._create_bucket(bucket)
            code, body = self._call(method, path, data, headers)
        if code < 400:
            return body
        if method == "GET" and code in (400, 404):
            return None  # Supabase answers 400/404 for a missing object
        raise StorageError(f"Supabase Storage {method} failed: {code} {body[:500]!r}")

    def wipe_all(self) -> None:
        """Delete every uploaded file (used by the one-off data reset)."""
        if settings.use_supabase_storage:
            bucket = urllib.parse.quote(settings.SUPABASE_BUCKET)
            code, body = self._call("POST", f"bucket/{bucket}/empty", b"{}",
                                    {"Content-Type": "application/json"})
            if code >= 400 and b"not found" not in body.lower():
                raise StorageError(f"Could not empty bucket: {code} {body[:500]!r}")
        elif os.path.isdir(settings.FILE_STORAGE_DIR):
            import shutil
            shutil.rmtree(settings.FILE_STORAGE_DIR)

    def _create_bucket(self, bucket: str) -> None:
        payload = json.dumps({"id": bucket, "name": bucket, "public": False}).encode()
        code, body = self._call("POST", "bucket", payload, {"Content-Type": "application/json"})
        # 409 / "already exists" just means another worker created it first.
        if code >= 400 and b"already exists" not in body.lower() and code != 409:
            raise StorageError(f"Could not create Supabase bucket {bucket!r}: {code} {body[:500]!r}")
        print(f"[storage] created private Supabase bucket {bucket!r}")

    def _call(self, method: str, path: str, data: bytes | None,
              headers: dict | None) -> tuple[int, bytes]:
        """One Storage API request; returns (status, body) instead of raising."""
        url = f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/{path}"
        k = settings.SUPABASE_SERVICE_KEY
        both = {"apikey": k, "Authorization": f"Bearer {k}"}
        # Legacy service_role keys are JWTs and go in both headers. New
        # sb_secret_ keys are not JWTs; Supabase expects them in `apikey` only,
        # but fall back to both headers if Storage insists on Authorization.
        attempts = [{"apikey": k}, both] if k.startswith("sb_") else [both]
        for i, auth in enumerate(attempts):
            req = urllib.request.Request(url, data=data, method=method,
                                         headers={**auth, **(headers or {})})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as e:
                body = e.read()
                low = body.lower()
                auth_problem = e.code in (401, 403) or (
                    e.code == 400 and any(w in low for w in (b"authoriz", b"jws", b"jwt")))
                if auth_problem and i + 1 < len(attempts):
                    continue
                return e.code, body
        raise AssertionError("unreachable")


# --------------------------------------------------------------------------- #
# Upload checks: only document and image types, recognised by their content
# (not by the name or the Content-Type the client sends), at most 10 MB.
# HTML, SVG and scripts are refused so a stored file can never run in a browser.
# --------------------------------------------------------------------------- #
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def sniff_file_type(content: bytes, filename: str = "") -> str | None:
    head = content[:16]
    name = (filename or "").lower()
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if content[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc"):
        return "image/heic"
    if len(content) > 132 and content[128:132] == b"DICM":
        return "application/dicom"
    if head.startswith(b"PK\x03\x04") and name.endswith(".docx"):
        return _DOCX
    if head.startswith(b"\xd0\xcf\x11\xe0") and name.endswith(".doc"):
        return "application/msword"
    if name.endswith((".txt", ".csv")):
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            return None
        if "<" in text[:2048] and any(t in text[:2048].lower() for t in ("<html", "<script", "<svg", "<!doctype")):
            return None
        return "text/csv" if name.endswith(".csv") else "text/plain"
    return None


def check_upload(content: bytes, filename: str = "") -> str:
    """Return the trusted content type, or raise ValueError with a user-facing reason."""
    if not content:
        raise ValueError("The file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("The file is larger than 10 MB")
    kind = sniff_file_type(content, filename)
    if not kind:
        raise ValueError("Only PDF, image (JPG, PNG, WEBP, HEIC), DICOM, Word or text files are allowed")
    return kind


def clean_filename(filename: str | None) -> str:
    name = re.sub(r"[\x00-\x1f\\/:*?\"<>|]+", "_", (filename or "document")).strip(" .")
    return (name or "document")[:200]


def _safe_key(filename: str) -> str:
    """Supabase object keys reject many characters; keep it to a safe set."""
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._")
    return base or "file"


storage = _StorageService()


# --------------------------------------------------------------------------- #
# ID generation (REAL)
# --------------------------------------------------------------------------- #
def _seq(db: Session, model, column) -> int:
    return (db.query(func.count(column)).scalar() or 0) + 1


def _free(db: Session, model, field, make, n: int) -> str:
    """make(n), or the next number not in use. Numbers come from the row count, so once rows
    are removed (an undone import, an erased account) the count can point at a number in use."""
    for _ in range(100000):
        value = make(n)
        if not db.query(field).filter(field == value).first():
            return value
        n += 1
    raise RuntimeError("No free number")


ID_PREFIX = "CMB"           # CareMyBit IDs: CMB-IND-GJ-2026-00000001
CARD_QR_PREFIX = "CAREMYBIT:"


def card_id(text: str | None) -> str:
    """A CareMyBit ID as typed or scanned. Old cards (HEALTHPASS:HP-...) still work."""
    t = (text or "").strip().upper()
    for p in (CARD_QR_PREFIX, "HEALTHPASS:"):
        if t.startswith(p):
            t = t[len(p):].strip()
    if t.startswith("HP-"):
        t = ID_PREFIX + t[2:]
    return t


def gen_healthpass_id(db: Session, state_code: str = "GJ") -> str:
    from .models import Citizen

    n = _seq(db, Citizen, Citizen.id)
    year = datetime.now().year
    return _free(db, Citizen, Citizen.healthpass_id,
                 lambda k: f"{ID_PREFIX}-{settings.COUNTRY_CODE}-{state_code}-{year}-{k:08d}", n)


def gen_hospital_code(db: Session, state_code: str = "GUJ") -> str:
    from .models import Hospital

    n = _seq(db, Hospital, Hospital.id)
    return f"HSP-{state_code}-{n:04d}"


def gen_doctor_code(db: Session, state_code: str = "GUJ") -> str:
    from .models import Doctor

    n = _seq(db, Doctor, Doctor.id)
    year = datetime.now().year
    return f"DOC-{state_code}-{year}-{n:03d}"


def gen_prescription_number(db: Session) -> str:
    from .models import Prescription

    n = _seq(db, Prescription, Prescription.id)
    year = datetime.now().year
    return _free(db, Prescription, Prescription.prescription_number, lambda k: f"RX-{year}-{k:06d}", n)


def gen_report_number(db: Session) -> str:
    from .models import Report

    n = _seq(db, Report, Report.id)
    year = datetime.now().year
    return _free(db, Report, Report.report_number, lambda k: f"RPT-{year}-{k:06d}", n)


def gen_certificate_number(db: Session, cert_type: str) -> str:
    from .models import Certificate

    prefix = "".join(w[0] for w in cert_type.split()[:3]).upper()[:3] or "CRT"
    n = _seq(db, Certificate, Certificate.id)
    return f"{prefix}-{datetime.now().year}-{n:06d}"


# --------------------------------------------------------------------------- #
# Certificate signing + QR (REAL)
# --------------------------------------------------------------------------- #
def sign_certificate(certificate_number: str, citizen_id: str, cert_type: str) -> str:
    """Detached HMAC-SHA256 digital signature over canonical certificate fields."""
    msg = f"{certificate_number}|{citizen_id}|{cert_type}".encode()
    return hmac.new(settings.CERT_SIGNING_SECRET.encode(), msg, hashlib.sha256).hexdigest()


def verify_signature(certificate_number: str, citizen_id: str, cert_type: str, signature: str) -> bool:
    expected = sign_certificate(certificate_number, citizen_id, cert_type)
    return hmac.compare_digest(expected, signature or "")


def build_qr_payload(certificate_number: str, signature: str, hospital_code: str | None, doctor_code: str | None) -> str:
    payload = {
        "v": 1,
        "cert": certificate_number,
        "sig": signature[:32],  # truncated signature reference; full sig validated server-side
        "hsp": hospital_code,
        "doc": doctor_code,
        "ts": int(time.time()),
    }
    return json.dumps(payload, separators=(",", ":"))


def qr_png_base64(data: str) -> str:
    """Return a base64-encoded PNG data URI for the given payload string."""
    img = qrcode.make(data)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _qr_reader(data: str):
    from reportlab.lib.utils import ImageReader

    img = qrcode.make(data)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


# --------------------------------------------------------------------------- #
# PDF generation (REAL) — health card, doctor card, prescription
# --------------------------------------------------------------------------- #
BLUE = (0.18, 0.43, 0.84)


# The patient health card lives in healthcard.py (two-sided, ID-1 size).


def doctor_card_pdf(doctor, hospital=None) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    x, y, cw, ch = 60, h - 300, w - 120, 210
    c.setFillColorRGB(0.12, 0.32, 0.62)
    c.roundRect(x, y, cw, ch, 14, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(x + 22, y + ch - 34, "CareMyBit — Doctor ID")
    name = f"Dr. {doctor.first_name} {doctor.last_name or ''}".strip()
    rows = [
        ("Name", name),
        ("Doctor ID", doctor.doctor_code or "—"),
        ("Registration", doctor.registration_number or "—"),
        ("Specialization", doctor.specialization or "—"),
        ("Hospital", hospital.hospital_name if hospital else "—"),
        ("Status", doctor.status),
    ]
    ty = y + ch - 64
    for label, val in rows:
        c.setFont("Helvetica", 8)
        c.drawString(x + 22, ty, label.upper())
        c.setFont("Helvetica-Bold", 12)
        c.drawString(x + 22, ty - 14, str(val)[:46])
        ty -= 26
    c.drawImage(_qr_reader(f"CMB-DOCTOR:{doctor.doctor_code}"),
                x + cw - 140, y + 30, width=110, height=110)
    c.showPage()
    c.save()
    return buf.getvalue()


def prescription_pdf(rx, citizen, doctor=None, hospital=None) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFillColorRGB(*BLUE)
    c.rect(0, h - 70, w, 70, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(50, h - 45, hospital.hospital_name if hospital else "CareMyBit")
    c.setFont("Helvetica", 9)
    c.drawString(50, h - 60, "Digital Prescription")

    c.setFillColorRGB(0.1, 0.15, 0.2)
    y = h - 100
    c.setFont("Helvetica", 10)
    c.drawString(50, y, f"Prescription #: {rx.prescription_number}")
    c.drawRightString(w - 50, y, f"Date: {rx.prescription_date:%d-%b-%Y}")
    y -= 18
    c.drawString(50, y, f"Patient: {citizen.first_name} {citizen.last_name or ''}  ({citizen.healthpass_id})")
    y -= 16
    if doctor:
        c.drawString(50, y, f"Doctor: Dr. {doctor.first_name} {doctor.last_name or ''}  [{doctor.doctor_code or ''}]")
        y -= 16
    if rx.diagnosis:
        c.drawString(50, y, f"Diagnosis: {rx.diagnosis}")
        y -= 16

    y -= 10
    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, y, "Medicines")
    y -= 6
    c.line(50, y, w - 50, y)
    y -= 18
    c.setFont("Helvetica-Bold", 9)
    for label, dx in [("Medicine", 50), ("Dosage", 240), ("Frequency", 330), ("Duration", 450)]:
        c.drawString(dx, y, label)
    y -= 4
    c.line(50, y, w - 50, y)
    y -= 16
    c.setFont("Helvetica", 9)
    for it in rx.items:
        c.drawString(50, y, (it.medicine_name or "")[:32])
        c.drawString(240, y, (it.dosage or "")[:14])
        c.drawString(330, y, (it.frequency or "")[:18])
        c.drawString(450, y, (it.duration or "")[:16])
        y -= 16
        if it.instructions:
            c.setFont("Helvetica-Oblique", 8)
            c.drawString(60, y, f"↳ {it.instructions[:90]}")
            c.setFont("Helvetica", 9)
            y -= 14

    c.setFillColorRGB(0.4, 0.45, 0.5)
    c.setFont("Helvetica", 8)
    c.drawString(50, 60, "Generated by CareMyBit. This is a digitally generated prescription.")
    c.showPage()
    c.save()
    return buf.getvalue()
