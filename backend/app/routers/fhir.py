"""CareMyBit FHIR R4 integration API — how hospital software connects.

Base URL:  {API}/fhir/r4
Auth:      Authorization: Bearer hp_live_...   (created by the hospital admin in the portal)
Format:    application/fhir+json; errors are OperationOutcome resources.

Flow for a hospital system (HIS / EMR / LIS):
  1. Find the patient:            GET  Patient?identifier=<CareMyBit ID>  (or ?phone=)
     or register a new one:       POST Patient
  2. Ask for the full history:    POST Patient/{id}/$request-access  (otp | app | break_glass)
     with OTP, confirm it:        POST Consent/{id}/$verify-otp
  3. Read the history:            GET  Patient/{id}/$everything
  4. Send what you did:           POST Encounter | Condition | MedicationRequest | Procedure |
                                       DiagnosticReport | Immunization | AllergyIntolerance |
                                       DocumentReference   (or several at once in a transaction Bundle)
Without consent a hospital still sees the patient's identity and its own records.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Callable

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import care_access, fhir, ratelimit, services
from ..database import get_db
from ..deps import write_audit
from ..fhir import FhirError, Names
from ..models import (
    Allergy,
    CareAccess,
    Citizen,
    Disease,
    Document,
    Hospital,
    HospitalApiKey,
    Notification,
    Prescription,
    PrescriptionItem,
    Report,
    Surgery,
    User,
    Vaccination,
    Visit,
)
from .api_keys import hash_key

router = APIRouter(prefix="/fhir/r4", tags=["FHIR R4"])

FHIR_JSON = "application/fhir+json"
KEY_RATE = (300, 60)  # requests per key per minute


class FhirResponse(JSONResponse):
    media_type = FHIR_JSON


def base_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}/fhir/r4/"


# ------------------------------------------------------------------- auth -- #
@dataclass
class Client:
    key: HospitalApiKey
    hospital: Hospital
    request: Request
    db: Session
    names: Names = field(init=False)

    def __post_init__(self):
        self.names = Names(self.db)

    @property
    def base(self) -> str:
        return base_url(self.request)

    def require(self, scope: str) -> None:
        if scope not in self.key.scopes.split():
            raise FhirError(403, f"This API key does not have the '{scope}' scope", "forbidden")

    def audit(self, action: str, citizen_id: str | None = None) -> None:
        write_audit(self.db, user_id=self.key.created_by_user_id, role="hospital_api",
                    action=f"fhir.{action} [key {self.key.key_prefix}…]", request=self.request,
                    target_citizen_id=citizen_id)


def client(request: Request, db: Session = Depends(get_db)) -> Client:
    auth = request.headers.get("authorization", "")
    raw = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not raw.startswith("hp_"):
        raise FhirError(401, "Send your hospital API key as 'Authorization: Bearer hp_live_...'", "login")
    key = db.query(HospitalApiKey).filter(HospitalApiKey.key_hash == hash_key(raw)).first()
    if not key or key.revoked_date is not None:
        raise FhirError(401, "Unknown or revoked API key", "login")
    hospital = db.get(Hospital, key.hospital_id)
    if not hospital or hospital.status != "approved":
        raise FhirError(403, "Hospital is not approved or is suspended", "forbidden")
    from ..hospital_setup import feature_on
    if not feature_on(hospital, "api"):
        raise FhirError(403, "API access is turned off for this hospital (Hospital setup)", "forbidden")
    if not ratelimit._allow(f"fhir-key:{key.id}", *KEY_RATE):
        raise FhirError(429, f"Rate limit: {KEY_RATE[0]} requests per minute per key", "throttled")
    now = datetime.now(timezone.utc)
    last = key.last_used.replace(tzinfo=timezone.utc) if key.last_used and not key.last_used.tzinfo else key.last_used
    if not last or (now - last).total_seconds() > 60:
        key.last_used = now
        db.commit()
    return Client(key, hospital, request, db)


async def read_json(request: Request) -> dict:
    try:
        body = json.loads(await request.body() or b"{}")
    except ValueError:
        raise FhirError(400, "Body is not valid JSON", "structure")
    if not isinstance(body, dict):
        raise FhirError(400, "Body must be a JSON object", "structure")
    return body


def ok(resource: dict, status_code: int = 200, location: str | None = None) -> FhirResponse:
    headers = {"Location": location} if location else None
    return FhirResponse(resource, status_code=status_code, headers=headers)


def get_patient(c: Client, pid: str) -> Citizen:
    citizen = c.db.get(Citizen, pid)
    if not citizen:
        raise FhirError(404, f"Patient/{pid} not found", "not-found")
    return citizen


def _param(body: dict, name: str):
    """Value of a Parameters resource parameter, or a plain JSON field."""
    if body.get("resourceType") == "Parameters":
        for p in body.get("parameter") or []:
            if p.get("name") == name:
                for k, v in p.items():
                    if k.startswith("value"):
                        return v
        return None
    return body.get(name)


# ------------------------------------------------------- record registry -- #
@dataclass
class Kind:
    model: type
    patient_field: str  # FHIR field that references the patient
    to_fhir: Callable
    hospital_of: Callable = lambda row: row.hospital_id


def _rx_rows(db: Session, citizen_id: str):
    out = []
    for rx in db.query(Prescription).filter(Prescription.citizen_id == citizen_id).order_by(
            Prescription.prescription_date.desc()):
        out.extend((item, rx) for item in rx.items)
    return out


def _to_fhir(c: Client, rtype: str, row) -> dict:
    n = c.names
    if rtype == "Encounter":
        return fhir.encounter(row, n)
    if rtype == "Condition":
        return fhir.condition(row, n)
    if rtype == "MedicationRequest":
        item, rx = row
        return fhir.medication_request(item, rx, n)
    if rtype == "Procedure":
        return fhir.procedure(row, n)
    if rtype == "DiagnosticReport":
        return fhir.diagnostic_report(row, n, c.base)
    if rtype == "Immunization":
        return fhir.immunization(row, n)
    if rtype == "AllergyIntolerance":
        return fhir.allergy_intolerance(row, n)
    if rtype == "DocumentReference":
        return fhir.document_reference(row, n, c.base)
    raise FhirError(404, f"Resource type {rtype} is not supported", "not-supported")


_MODELS = {"Encounter": (Visit, Visit.visit_date), "Condition": (Disease, Disease.diagnosis_date),
           "Procedure": (Surgery, Surgery.surgery_date), "DiagnosticReport": (Report, Report.report_date),
           "Immunization": (Vaccination, Vaccination.vaccination_date), "AllergyIntolerance": (Allergy, None),
           "DocumentReference": (Document, Document.created_date)}


def _rows(c: Client, rtype: str, citizen_id: str) -> list:
    if rtype == "MedicationRequest":
        return _rx_rows(c.db, citizen_id)
    model, order = _MODELS[rtype]
    q = c.db.query(model).filter(model.citizen_id == citizen_id)
    if order is not None:
        q = q.order_by(order.desc())
    return q.all()


def _row_hospital(rtype: str, row) -> str | None:
    return row[1].hospital_id if rtype == "MedicationRequest" else row.hospital_id


def _row_id(rtype: str, row) -> str:
    return row[1].id if rtype == "MedicationRequest" else row.id


def _visible(c: Client, citizen_id: str, rtype: str) -> tuple[list[dict], int]:
    full, shared = care_access.access(c.db, citizen_id, c.hospital.id)
    shown, hidden = [], 0
    for row in _rows(c, rtype, citizen_id):
        if care_access.can_see(_row_hospital(rtype, row), c.hospital.id, full, _row_id(rtype, row), shared):
            shown.append(_to_fhir(c, rtype, row))
        else:
            hidden += 1
    return shown, hidden


def _access_tag(c: Client, citizen_id: str, hidden: int) -> list[dict]:
    full = care_access.has_full_access(c.db, citizen_id, c.hospital.id)
    tag = {"system": fhir.EXT + "access", "code": "full" if full else "own-records-only",
           "display": "Full history (patient consent active)" if full else
           f"Only this hospital's records; {hidden} record(s) from other hospitals need patient consent"}
    return [tag]


def _check_type(rtype: str) -> None:
    if rtype not in fhir.CLINICAL_TYPES:
        raise FhirError(404, f"Resource type {rtype} is not supported here", "not-supported")


# ------------------------------------------------------------- capability -- #
@router.get("/metadata")
def capability_statement(request: Request):
    clinical = [{"type": t, "interaction": [{"code": "read"}, {"code": "search-type"}, {"code": "create"}],
                 "searchParam": [{"name": "patient", "type": "reference"}]} for t in fhir.CLINICAL_TYPES]
    return ok({
        "resourceType": "CapabilityStatement",
        "status": "active",
        "date": date.today().isoformat(),
        "kind": "instance",
        "software": {"name": "CareMyBit FHIR API", "version": "1.0"},
        "implementation": {"description": "CareMyBit national health record — hospital integration API",
                           "url": base_url(request).rstrip("/")},
        "fhirVersion": "4.0.1",
        "format": ["application/fhir+json"],
        "rest": [{
            "mode": "server",
            "security": {"description": "Authorization: Bearer <hospital API key>. Records from other "
                                        "hospitals need the patient's consent (Patient/$request-access)."},
            "resource": [
                {"type": "Patient", "interaction": [{"code": "read"}, {"code": "search-type"}, {"code": "create"}],
                 "searchParam": [{"name": "identifier", "type": "token"}, {"name": "phone", "type": "token"}],
                 "operation": [{"name": "everything", "definition": "http://hl7.org/fhir/OperationDefinition/Patient-everything"},
                               {"name": "request-access", "definition": fhir.EXT + "request-access"}]},
                {"type": "Consent", "interaction": [{"code": "read"}, {"code": "search-type"}],
                 "operation": [{"name": "verify-otp", "definition": fhir.EXT + "verify-otp"}]},
                {"type": "Organization", "interaction": [{"code": "read"}]},
                {"type": "Binary", "interaction": [{"code": "read"}]},
                *clinical,
            ],
            "interaction": [{"code": "transaction"}],
        }],
    })


# ---------------------------------------------------------------- Patient -- #
@router.get("/Patient")
def search_patient(identifier: str | None = None, phone: str | None = None, c: Client = Depends(client)):
    c.require("read")
    if not identifier and not phone:
        raise FhirError(400, "Search by identifier=<CareMyBit ID> or phone=<mobile number>")
    q = c.db.query(Citizen)
    if identifier:
        value = identifier.split("|", 1)[1] if "|" in identifier else identifier
        system = identifier.split("|", 1)[0] if "|" in identifier else None
        if system and system not in (fhir.SID_HEALTHPASS, fhir.OLD_SID_HEALTHPASS):
            raise FhirError(400, f"Only identifier system {fhir.SID_HEALTHPASS} can be searched")
        q = q.filter(Citizen.healthpass_id == services.card_id(value))
    if phone:
        digits = "".join(ch for ch in phone if ch.isdigit())[-10:]
        if len(digits) < 10:
            raise FhirError(400, "phone must be a full mobile number")
        q = q.join(User, User.id == Citizen.user_id).filter(
            or_(User.mobile_number == digits, User.mobile_number.like(f"%{digits}")))
    found = q.limit(10).all()
    c.audit("patient.search")
    return ok(fhir.bundle([fhir.patient(p) for p in found], c.base))


@router.post("/Patient")
async def create_patient(request: Request, c: Client = Depends(client)):
    c.require("write")
    res = await read_json(request)
    if res.get("resourceType") != "Patient":
        raise FhirError(400, "resourceType must be Patient")
    citizen, created = _create_patient(c, res)
    c.db.commit()
    c.audit("patient.created" if created else "patient.matched", citizen.id)
    return ok(fhir.patient(citizen), 201 if created else 200, f"{c.base}Patient/{citizen.id}")


def _create_patient(c: Client, res: dict) -> tuple[Citizen, bool]:
    data = fhir.patient_input(res)
    if not services.aadhaar.verify(data["aadhaar_number"]):
        raise FhirError(400, "Aadhaar number is not valid")
    last4 = services.aadhaar.last4(data["aadhaar_number"])
    for existing in c.db.query(Citizen).filter(Citizen.aadhaar_last4 == last4).all():
        if services.aadhaar.matches(existing.aadhaar_encrypted, data["aadhaar_number"]):
            return existing, False
    if len(data["mobile_number"]) != 10:
        raise FhirError(400, "Patient.telecom phone must be a 10-digit mobile number")
    user = User(user_type="citizen", mobile_number=data["mobile_number"], status="active")
    c.db.add(user)
    c.db.flush()
    citizen = Citizen(user_id=user.id, healthpass_id=services.gen_healthpass_id(c.db),
                      aadhaar_encrypted=services.aadhaar.encrypt(data["aadhaar_number"]), aadhaar_last4=last4,
                      first_name=data["first_name"], last_name=data["last_name"], dob=data["dob"],
                      gender=data["gender"], blood_group=data["blood_group"])
    c.db.add(citizen)
    c.db.flush()
    return citizen, True


@router.get("/Patient/{pid}")
def read_patient(pid: str, c: Client = Depends(client)):
    c.require("read")
    citizen = get_patient(c, pid)
    c.audit("patient.read", citizen.id)
    return ok(fhir.patient(citizen))


@router.get("/Patient/{pid}/$everything")
def patient_everything(pid: str, _type: str | None = None, c: Client = Depends(client)):
    c.require("read")
    citizen = get_patient(c, pid)
    types = [t.strip() for t in _type.split(",")] if _type else list(fhir.CLINICAL_TYPES)
    for t in types:
        if t != "Patient":
            _check_type(t)
    entries, hidden = [fhir.patient(citizen)], 0
    for t in types:
        if t == "Patient":
            continue
        shown, h = _visible(c, citizen.id, t)
        entries.extend(shown)
        hidden += h
    c.audit("patient.everything", citizen.id)
    return ok(fhir.bundle(entries, c.base, tags=_access_tag(c, citizen.id, hidden)))


@router.post("/Patient/{pid}/$request-access")
async def request_access(pid: str, request: Request, c: Client = Depends(client)):
    c.require("read")
    citizen = get_patient(c, pid)
    body = await read_json(request)
    method = _param(body, "method") or "otp"
    grant = care_access.request_access(c.db, citizen=citizen, hospital=c.hospital, method=method,
                                       reason=_param(body, "reason"), days=_param(body, "days"),
                                       user_id=c.key.created_by_user_id, via="api")
    c.audit(f"care_access.requested:{method}", citizen.id)
    return ok(fhir.consent(grant, c.names), 201, f"{c.base}Consent/{grant.id}")


# ---------------------------------------------------------------- Consent -- #
@router.post("/Consent/{cid}/$verify-otp")
async def verify_otp(cid: str, request: Request, c: Client = Depends(client)):
    c.require("read")
    grant = c.db.get(CareAccess, cid)
    if not grant or grant.hospital_id != c.hospital.id:
        raise FhirError(404, f"Consent/{cid} not found", "not-found")
    body = await read_json(request)
    code = _param(body, "otp")
    if not code:
        raise FhirError(400, "Parameter 'otp' is required")
    grant = care_access.verify_otp(c.db, grant=grant, hospital=c.hospital, code=str(code))
    c.audit("care_access.granted:otp", grant.citizen_id)
    return ok(fhir.consent(grant, c.names))


@router.get("/Consent/{cid}")
def read_consent(cid: str, c: Client = Depends(client)):
    c.require("read")
    grant = c.db.get(CareAccess, cid)
    if not grant or grant.hospital_id != c.hospital.id:
        raise FhirError(404, f"Consent/{cid} not found", "not-found")
    return ok(fhir.consent(care_access._refresh(c.db, grant), c.names))


@router.get("/Consent")
def search_consent(patient: str | None = None, c: Client = Depends(client)):
    c.require("read")
    q = c.db.query(CareAccess).filter(CareAccess.hospital_id == c.hospital.id)
    if patient:
        q = q.filter(CareAccess.citizen_id == (fhir.ref_id(patient, "Patient") or patient))
    grants = q.order_by(CareAccess.requested_at.desc()).limit(100).all()
    return ok(fhir.bundle([fhir.consent(care_access._refresh(c.db, g), c.names) for g in grants], c.base))


# --------------------------------------------------- Organization / Binary -- #
@router.get("/Organization/{oid}")
def read_organization(oid: str, c: Client = Depends(client)):
    c.require("read")
    h = c.db.get(Hospital, oid)
    if not h:
        raise FhirError(404, f"Organization/{oid} not found", "not-found")
    return ok(fhir.organization(h))


@router.get("/Binary/{bid}")
def read_binary(bid: str, c: Client = Depends(client)):
    c.require("read")
    doc = c.db.get(Document, bid)
    if not doc:
        raise FhirError(404, f"Binary/{bid} not found", "not-found")
    full, shared = care_access.access(c.db, doc.citizen_id, c.hospital.id)
    if not care_access.can_see(doc.hospital_id, c.hospital.id, full, doc.id, shared):
        raise FhirError(403, "This file is from another hospital; the patient's consent is required", "forbidden")
    content = services.storage.load(doc.file_path)
    if content is None:
        raise FhirError(410, "File no longer available", "deleted")
    c.audit("binary.read", doc.citizen_id)
    return Response(content, media_type=doc.content_type or "application/octet-stream")


# ------------------------------------------------------- clinical: search -- #
@router.get("/{rtype}")
def search_type(rtype: str, patient: str | None = None, subject: str | None = None, c: Client = Depends(client)):
    c.require("read")
    _check_type(rtype)
    ref = patient or subject
    if not ref:
        raise FhirError(400, f"Search {rtype} with patient=<Patient id>", "required")
    citizen = get_patient(c, fhir.ref_id(ref, "Patient") or ref)
    shown, hidden = _visible(c, citizen.id, rtype)
    c.audit(f"{rtype}.search", citizen.id)
    return ok(fhir.bundle(shown, c.base, tags=_access_tag(c, citizen.id, hidden)))


@router.get("/{rtype}/{rid}")
def read_resource(rtype: str, rid: str, c: Client = Depends(client)):
    c.require("read")
    _check_type(rtype)
    if rtype == "MedicationRequest":
        item = c.db.get(PrescriptionItem, rid)
        row = (item, c.db.get(Prescription, item.prescription_id)) if item else None
        citizen_id = row[1].citizen_id if row else None
    else:
        row = c.db.get(_MODELS[rtype][0], rid)
        citizen_id = row.citizen_id if row else None
    if not row:
        raise FhirError(404, f"{rtype}/{rid} not found", "not-found")
    full, shared = care_access.access(c.db, citizen_id, c.hospital.id)
    if not care_access.can_see(_row_hospital(rtype, row), c.hospital.id, full, _row_id(rtype, row), shared):
        raise FhirError(403, "This record is from another hospital; the patient's consent is required", "forbidden")
    c.audit(f"{rtype}.read", citizen_id)
    return ok(_to_fhir(c, rtype, row))


# ------------------------------------------------------- clinical: create -- #
_NOTICE = {
    "Encounter": ("Visit recorded", lambda r: f"{r.visit_type} visit — {r.reason}"),
    "Condition": ("Diagnosis recorded", lambda r: r.disease_name),
    "MedicationRequest": ("New prescription", lambda r: f"{r[0].medicine_name} ({r[1].prescription_number})"),
    "Procedure": ("Surgery recorded", lambda r: r.surgery_name),
    "DiagnosticReport": ("New report", lambda r: f"{r.report_type} report"),
    "Immunization": ("Vaccination recorded", lambda r: r.vaccine_name),
    "AllergyIntolerance": ("Allergy recorded", lambda r: r.allergen),
    "DocumentReference": ("New document", lambda r: r.title or r.filename),
}


def _create(c: Client, rtype: str, res: dict, rx_groups: dict) -> tuple[object, Citizen]:
    """Create one clinical record (flush only; caller commits)."""
    if res.get("resourceType") != rtype:
        raise FhirError(400, f"resourceType must be {rtype}")
    pfield = "patient" if rtype in ("Immunization", "AllergyIntolerance") else "subject"
    citizen = get_patient(c, fhir.subject_id(res, pfield))
    hid, db = c.hospital.id, c.db

    if rtype == "Encounter":
        d = fhir.encounter_input(res)
        row = Visit(citizen_id=citizen.id, hospital_id=hid, visit_type=d["visit_type"], reason=d["reason"],
                    description=d["description"], visit_date=d["visit_date"] or datetime.now(timezone.utc),
                    created_by_user_id=c.key.created_by_user_id)
    elif rtype == "Condition":
        d = fhir.condition_input(res)
        row = Disease(citizen_id=citizen.id, hospital_id=hid, disease_name=d["disease_name"], status=d["status"],
                      diagnosis_date=d["diagnosis_date"] or date.today(), notes=d["notes"])
    elif rtype == "MedicationRequest":
        d = fhir.medication_input(res)
        rx = None
        if d["group"]:
            rx = rx_groups.get((citizen.id, d["group"])) or db.query(Prescription).filter(
                Prescription.prescription_number == d["group"], Prescription.hospital_id == hid,
                Prescription.citizen_id == citizen.id).first()
        if rx is None:
            rx = Prescription(prescription_number=services.gen_prescription_number(db), citizen_id=citizen.id,
                              hospital_id=hid, diagnosis=d["diagnosis"], notes=d["notes"],
                              prescription_date=d["authored"] or datetime.now(timezone.utc))
            db.add(rx)
            db.flush()
        if d["group"]:
            rx_groups[(citizen.id, d["group"])] = rx
        item = PrescriptionItem(prescription_id=rx.id, medicine_name=d["medicine_name"], dosage=d["dosage"],
                                frequency=d["frequency"], duration=d["duration"], instructions=d["instructions"])
        db.add(item)
        db.flush()
        db.refresh(rx)
        return (item, rx), citizen
    elif rtype == "Procedure":
        d = fhir.procedure_input(res)
        row = Surgery(citizen_id=citizen.id, hospital_id=hid, surgery_name=d["surgery_name"],
                      surgery_type=d["surgery_type"], department=d["department"], outcome=d["outcome"],
                      notes=d["notes"], status=d["status"],
                      surgery_date=d["surgery_date"] or datetime.now(timezone.utc))
        row.implants.extend(d["implants"])
    elif rtype == "DiagnosticReport":
        d = fhir.report_input(res)
        file_path = None
        if d["attachment"]:
            doc = _store_document(c, citizen, *d["attachment"], category="Lab Report", description=d["report_type"])
            file_path = f"document:{doc.id}"
        row = Report(report_number=services.gen_report_number(db), citizen_id=citizen.id, hospital_id=hid,
                     report_type=d["report_type"], status=d["status"], file_path=file_path,
                     report_date=d["report_date"] or datetime.now(timezone.utc))
    elif rtype == "Immunization":
        d = fhir.immunization_input(res)
        row = Vaccination(citizen_id=citizen.id, hospital_id=hid, vaccine_name=d["vaccine_name"],
                          dose_number=d["dose_number"], vaccination_date=d["vaccination_date"] or date.today(),
                          next_due_date=d["next_due_date"])
    elif rtype == "AllergyIntolerance":
        d = fhir.allergy_input(res)
        row = Allergy(citizen_id=citizen.id, hospital_id=hid, allergen=d["allergen"], severity=d["severity"],
                      notes=d["notes"])
    elif rtype == "DocumentReference":
        d = fhir.document_input(res)
        row = _store_document(c, citizen, d["content"], d["content_type"], d["filename"],
                              category=d["category"], description=d["description"])
        return row, citizen
    else:
        raise FhirError(404, f"Resource type {rtype} is not supported", "not-supported")
    db.add(row)
    db.flush()
    return row, citizen


def _store_document(c: Client, citizen: Citizen, content: bytes, content_type: str, filename: str,
                    *, category: str, description: str | None) -> Document:
    safe_name = f"{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{filename}"
    path = services.storage.save("documents", safe_name, content, content_type)
    doc = Document(citizen_id=citizen.id, hospital_id=c.hospital.id, uploaded_by_user_id=c.key.created_by_user_id,
                   uploader_role="hospital_api", category=category, title=filename, description=description,
                   filename=filename, content_type=content_type, file_path=path, size_bytes=len(content))
    c.db.add(doc)
    c.db.flush()
    return doc


def _notify(c: Client, rtype: str, row, citizen: Citizen) -> None:
    title, msg = _NOTICE[rtype]
    c.db.add(Notification(user_id=citizen.user_id, title=title,
                          message=f"{msg(row)} — added by {c.hospital.hospital_name}", category="record"))


@router.post("/{rtype}")
async def create_resource(rtype: str, request: Request, c: Client = Depends(client)):
    c.require("write")
    _check_type(rtype)
    res = await read_json(request)
    try:
        row, citizen = _create(c, rtype, res, {})
        _notify(c, rtype, row, citizen)
        c.db.commit()
    except Exception:
        c.db.rollback()
        raise
    out = _to_fhir(c, rtype, row)
    c.audit(f"{rtype}.created", citizen.id)
    return ok(out, 201, f"{c.base}{rtype}/{out['id']}")


# ------------------------------------------------------------ transaction -- #
def _replace_refs(obj, mapping: dict):
    if isinstance(obj, dict):
        return {k: _replace_refs(v, mapping) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_replace_refs(v, mapping) for v in obj]
    if isinstance(obj, str) and obj in mapping:
        return mapping[obj]
    return obj


@router.post("")
@router.post("/")
async def transaction(request: Request, c: Client = Depends(client)):
    """Transaction Bundle: all entries are created, or none are.
    Entries may reference earlier ones by their fullUrl (urn:uuid:...)."""
    c.require("write")
    body = await read_json(request)
    if body.get("resourceType") != "Bundle" or body.get("type") != "transaction":
        raise FhirError(400, "POST to the base URL takes a Bundle with type 'transaction'")
    entries = body.get("entry") or []
    if not entries or len(entries) > 200:
        raise FhirError(400, "A transaction needs 1-200 entries")
    mapping: dict[str, str] = {}
    rx_groups: dict = {}
    created: list[tuple[str, object, Citizen, bool]] = []
    try:
        for i, entry in enumerate(entries):
            req = entry.get("request") or {}
            res = _replace_refs(entry.get("resource") or {}, mapping)
            rtype = res.get("resourceType")
            if (req.get("method") or "POST").upper() != "POST":
                raise FhirError(400, f"entry[{i}]: only POST (create) is supported in transactions",
                                "not-supported")
            if rtype == "Patient":
                row, is_new = _create_patient(c, res)
                citizen = row
            else:
                _check_type(rtype or "")
                row, citizen = _create(c, rtype, res, rx_groups)
                _notify(c, rtype, row, citizen)
                is_new = True
            rid = row.id if rtype != "MedicationRequest" else row[0].id
            if entry.get("fullUrl"):
                mapping[entry["fullUrl"]] = f"{rtype}/{rid}"
            created.append((rtype, row, citizen, is_new))
        c.db.commit()
    except FhirError as e:
        c.db.rollback()
        raise FhirError(e.status_code, f"Transaction rolled back: {e.detail}", e.issue_code)
    except Exception:
        c.db.rollback()
        raise

    out_entries = []
    for rtype, row, citizen, is_new in created:
        res = fhir.patient(row) if rtype == "Patient" else _to_fhir(c, rtype, row)
        out_entries.append({
            "fullUrl": f"{c.base}{rtype}/{res['id']}",
            "resource": res,
            "response": {"status": "201 Created" if is_new else "200 OK",
                         "location": f"{rtype}/{res['id']}"},
        })
    for rtype, _row, citizen, _ in created:
        c.audit(f"{rtype}.created(transaction)", citizen.id)
    return ok({"resourceType": "Bundle", "type": "transaction-response", "entry": out_entries})
