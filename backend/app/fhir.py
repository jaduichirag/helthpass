"""FHIR R4 mapping between CareMyBit tables and FHIR resources.

CareMyBit table      FHIR resource
-------------------   -----------------------------------------------
Citizen               Patient
Hospital              Organization
Visit                 Encounter
Disease               Condition
PrescriptionItem      MedicationRequest   (groupIdentifier = prescription number)
Surgery (+Implant)    Procedure
Report                DiagnosticReport    (presentedForm -> Binary)
Vaccination           Immunization
Allergy               AllergyIntolerance
Document              DocumentReference   (attachment -> Binary)
CareAccess            Consent

Every clinical resource carries the "recorded-by" extension naming the hospital
that wrote it, so a hospital can always see where a record came from.
"""
from __future__ import annotations

import base64
import binascii
from datetime import date, datetime, timezone
from typing import Any

from fastapi import HTTPException

from . import services

from .models import (
    Allergy,
    CareAccess,
    Citizen,
    Disease,
    Doctor,
    Document,
    Hospital,
    Implant,
    Prescription,
    PrescriptionItem,
    Report,
    Surgery,
    Vaccination,
    Visit,
)

SID_HEALTHPASS = "https://caremybit.in/fhir/sid/healthpass-id"
SID_AADHAAR = "https://caremybit.in/fhir/sid/aadhaar"
SID_PRESCRIPTION = "https://caremybit.in/fhir/sid/prescription-number"
SID_REPORT = "https://caremybit.in/fhir/sid/report-number"
SID_HOSPITAL = "https://caremybit.in/fhir/sid/hospital-code"
EXT = "https://caremybit.in/fhir/StructureDefinition/"
# The same identifiers under the app's earlier name, still accepted in searches.
OLD_SID_HEALTHPASS = "https://healthpass.in/fhir/sid/healthpass-id"
OLD_SID_AADHAAR = "https://healthpass.in/fhir/sid/aadhaar"
EXT_RECORDED_BY = EXT + "recorded-by"
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024

CLINICAL_TYPES = (
    "Encounter", "Condition", "MedicationRequest", "Procedure", "DiagnosticReport",
    "Immunization", "AllergyIntolerance", "DocumentReference",
)


class FhirError(HTTPException):
    """Raised for FHIR errors; rendered as an OperationOutcome."""

    def __init__(self, status_code: int, diagnostics: str, code: str = "invalid"):
        super().__init__(status_code, diagnostics)
        self.issue_code = code


def outcome(diagnostics: str, code: str = "invalid", severity: str = "error") -> dict:
    return {"resourceType": "OperationOutcome",
            "issue": [{"severity": severity, "code": code, "diagnostics": diagnostics}]}


# ------------------------------------------------------------------ helpers -- #
def _iso(v: date | datetime | None) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v.isoformat().replace("+00:00", "Z")
    return v.isoformat()


def parse_datetime(v: Any, field: str) -> datetime | None:
    if v in (None, ""):
        return None
    try:
        if isinstance(v, str) and len(v) == 10:
            return datetime.fromisoformat(v).replace(tzinfo=timezone.utc)
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        raise FhirError(400, f"{field}: not a valid FHIR date/dateTime: {v!r}")


def parse_date(v: Any, field: str) -> date | None:
    dt = parse_datetime(v, field)
    return dt.date() if dt else None


def text_of(concept: Any) -> str | None:
    """Readable text from a CodeableConcept: .text, else first coding display/code."""
    if not isinstance(concept, dict):
        return None
    if concept.get("text"):
        return str(concept["text"]).strip()
    for c in concept.get("coding") or []:
        if c.get("display") or c.get("code"):
            return str(c.get("display") or c.get("code")).strip()
    return None


def concept(text: str | None) -> dict | None:
    return {"text": text} if text else None


def notes_of(resource: dict) -> str | None:
    parts = [n.get("text") for n in resource.get("note") or [] if isinstance(n, dict) and n.get("text")]
    return "\n".join(parts) or None


def ext_value(resource: dict, name: str, kind: str = "valueString"):
    for e in resource.get("extension") or []:
        if e.get("url") == EXT + name:
            return e.get(kind)
    return None


def ref_id(reference: Any, rtype: str) -> str | None:
    """'Patient/123' -> '123'."""
    if isinstance(reference, dict):
        reference = reference.get("reference")
    if not isinstance(reference, str):
        return None
    if "/" not in reference:
        return None
    t, _, rid = reference.rstrip("/").rpartition("/")
    t = t.rsplit("/", 1)[-1]
    return rid if t == rtype else None


def decode_attachment(att: dict, field: str) -> tuple[bytes, str, str]:
    if not isinstance(att, dict) or not att.get("data"):
        raise FhirError(400, f"{field}.data (base64) is required")
    try:
        content = base64.b64decode(att["data"], validate=True)
    except (binascii.Error, ValueError):
        raise FhirError(400, f"{field}.data is not valid base64")
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise FhirError(413, f"{field} is larger than {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB", "too-costly")
    title = services.clean_filename(att.get("title") or "document")
    try:
        ctype = services.check_upload(content, title if "." in title else title + _EXT.get(att.get("contentType"), ""))
    except ValueError as e:
        raise FhirError(400, f"{field}: {e}")
    return content, ctype, title


_EXT = {"text/plain": ".txt", "text/csv": ".csv", "application/msword": ".doc",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx"}


def _null_free(d: Any) -> Any:
    if isinstance(d, dict):
        return {k: _null_free(v) for k, v in d.items() if v not in (None, [], {}, "")}
    if isinstance(d, list):
        return [_null_free(x) for x in d if x not in (None, [], {})]
    return d


class Names:
    """Small per-request cache for hospital / doctor names."""

    def __init__(self, db):
        self.db = db
        self._h: dict = {}
        self._d: dict = {}

    def hospital(self, hid):
        if not hid:
            return None
        if hid not in self._h:
            self._h[hid] = self.db.get(Hospital, hid)
        return self._h[hid]

    def doctor(self, did):
        if not did:
            return None
        if did not in self._d:
            self._d[did] = self.db.get(Doctor, did)
        return self._d[did]


def _recorded_by(names: Names, hid) -> list:
    h = names.hospital(hid)
    if not h:
        return []
    return [{"url": EXT_RECORDED_BY,
             "valueReference": {"reference": f"Organization/{h.id}", "display": h.hospital_name}}]


def _doctor_ref(names: Names, did):
    d = names.doctor(did)
    if not d:
        return None
    return {"reference": f"Practitioner/{d.id}", "display": f"Dr. {d.first_name} {d.last_name or ''}".strip()}


def _patient_ref(citizen_id: str) -> dict:
    return {"reference": f"Patient/{citizen_id}"}


def _meta(names: Names, hid) -> dict:
    return {"source": f"#hospital-{hid}" if hid else "#patient"}


# ------------------------------------------------------------------ Patient -- #
_GENDER_OUT = {"male": "male", "m": "male", "female": "female", "f": "female", "other": "other"}
_GENDER_IN = {"male": "Male", "female": "Female", "other": "Other"}


def patient(c: Citizen) -> dict:
    return _null_free({
        "resourceType": "Patient",
        "id": c.id,
        "identifier": [{"use": "official", "system": SID_HEALTHPASS, "value": c.healthpass_id}],
        "active": True,
        "name": [{"use": "official", "family": c.last_name, "given": [c.first_name]}],
        "gender": _GENDER_OUT.get((c.gender or "").lower(), "unknown"),
        "birthDate": _iso(c.dob),
        "extension": [{"url": EXT + "blood-group", "valueString": c.blood_group}] if c.blood_group else None,
    })


def patient_input(res: dict) -> dict:
    """Fields to register a patient from a FHIR Patient."""
    aadhaar = next((i.get("value") for i in res.get("identifier") or []
                    if i.get("system") in (SID_AADHAAR, OLD_SID_AADHAAR)), None)
    name = (res.get("name") or [{}])[0]
    given = " ".join(name.get("given") or []) or None
    phone = next((t.get("value") for t in res.get("telecom") or []
                  if t.get("system") == "phone" and t.get("value")), None)
    if not aadhaar:
        raise FhirError(400, f"Patient.identifier with system {SID_AADHAAR} (12-digit Aadhaar) is required")
    if not given:
        raise FhirError(400, "Patient.name[0].given is required")
    if not phone:
        raise FhirError(400, "Patient.telecom with system 'phone' (mobile number) is required")
    blood = ext_value(res, "blood-group")
    return {
        "aadhaar_number": "".join(ch for ch in str(aadhaar) if ch.isdigit()),
        "mobile_number": "".join(ch for ch in str(phone) if ch.isdigit())[-10:],
        "first_name": given,
        "last_name": name.get("family"),
        "dob": parse_date(res.get("birthDate"), "Patient.birthDate"),
        "gender": _GENDER_IN.get(res.get("gender") or ""),
        "blood_group": blood,
    }


def organization(h: Hospital) -> dict:
    return _null_free({
        "resourceType": "Organization",
        "id": h.id,
        "identifier": [{"system": SID_HOSPITAL, "value": h.hospital_code}] if h.hospital_code else None,
        "active": h.status == "approved",
        "type": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/organization-type",
                              "code": "prov", "display": "Healthcare Provider"}]}],
        "name": h.hospital_name,
        "address": [{"city": h.city, "state": h.state, "country": "IN"}] if (h.city or h.state) else None,
    })


# ------------------------------------------------------------------ Consent -- #
_CONSENT_STATUS = {"pending": "proposed", "active": "active", "rejected": "rejected",
                   "revoked": "inactive", "expired": "inactive"}


def consent(g: CareAccess, names: Names) -> dict:
    h = names.hospital(g.hospital_id)
    return _null_free({
        "resourceType": "Consent",
        "id": g.id,
        "status": _CONSENT_STATUS.get(g.status, "inactive"),
        "scope": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/consentscope",
                              "code": "patient-privacy"}]},
        "category": [{"coding": [{"system": "http://loinc.org", "code": "59284-0", "display": "Patient Consent"}]}],
        "patient": _patient_ref(g.citizen_id),
        "dateTime": _iso(g.requested_at),
        "organization": [{"reference": f"Organization/{g.hospital_id}",
                          "display": h.hospital_name if h else None}],
        "policyRule": {"text": "CareMyBit care access: full cross-hospital history for the treating hospital"},
        "provision": {"type": "permit", "period": {"start": _iso(g.decided_at), "end": _iso(g.expires_at)}},
        "extension": [
            {"url": EXT + "care-access-method", "valueCode": g.method},
            {"url": EXT + "care-access-status", "valueCode": g.status},
            {"url": EXT + "care-access-reason", "valueString": g.reason} if g.reason else None,
        ],
    })


# ------------------------------------------------------------- clinical out -- #
_VISIT_CLASS = {"opd": ("AMB", "ambulatory"), "follow-up": ("AMB", "ambulatory"),
                "emergency": ("EMER", "emergency"), "admission": ("IMP", "inpatient encounter"),
                "ipd": ("IMP", "inpatient encounter")}
_CLASS_TO_VISIT = {"AMB": "OPD", "EMER": "Emergency", "IMP": "Admission"}


def encounter(v: Visit, names: Names) -> dict:
    code, display = _VISIT_CLASS.get((v.visit_type or "").lower(), ("AMB", "ambulatory"))
    h = names.hospital(v.hospital_id)
    return _null_free({
        "resourceType": "Encounter", "id": v.id, "meta": _meta(names, v.hospital_id),
        "extension": _recorded_by(names, v.hospital_id)
        + ([{"url": EXT + "visit-description", "valueString": v.description}] if v.description else []),
        "status": "finished",
        "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": code, "display": display},
        "type": [{"text": v.visit_type}],
        "subject": _patient_ref(v.citizen_id),
        "participant": [{"individual": _doctor_ref(names, v.doctor_id)}] if v.doctor_id else None,
        "period": {"start": _iso(v.visit_date)},
        "reasonCode": [{"text": v.reason}],
        "serviceProvider": {"reference": f"Organization/{h.id}", "display": h.hospital_name} if h else None,
    })


_CONDITION_STATUS = {"active": "active", "resolved": "resolved", "chronic": "active",
                     "inactive": "inactive", "remission": "remission", "recurrence": "recurrence"}


def condition(d: Disease, names: Names) -> dict:
    return _null_free({
        "resourceType": "Condition", "id": d.id, "meta": _meta(names, d.hospital_id),
        "extension": _recorded_by(names, d.hospital_id),
        "clinicalStatus": {"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
            "code": _CONDITION_STATUS.get((d.status or "active").lower(), "active")}]},
        "code": {"text": d.disease_name},
        "subject": _patient_ref(d.citizen_id),
        "onsetDateTime": _iso(d.diagnosis_date),
        "recordedDate": _iso(d.diagnosis_date),
        "recorder": _doctor_ref(names, d.doctor_id),
        "note": [{"text": d.notes}] if d.notes else None,
    })


def medication_request(item: PrescriptionItem, rx: Prescription, names: Names) -> dict:
    dosage = {"text": item.dosage, "patientInstruction": item.instructions,
              "timing": {"code": {"text": item.frequency}} if item.frequency else None}
    return _null_free({
        "resourceType": "MedicationRequest", "id": item.id, "meta": _meta(names, rx.hospital_id),
        "extension": _recorded_by(names, rx.hospital_id)
        + ([{"url": EXT + "duration", "valueString": item.duration}] if item.duration else []),
        "status": "active", "intent": "order",
        "groupIdentifier": {"system": SID_PRESCRIPTION, "value": rx.prescription_number},
        "medicationCodeableConcept": {"text": item.medicine_name},
        "subject": _patient_ref(rx.citizen_id),
        "authoredOn": _iso(rx.prescription_date),
        "requester": _doctor_ref(names, rx.doctor_id),
        "reasonCode": [{"text": rx.diagnosis}] if rx.diagnosis else None,
        "note": [{"text": rx.notes}] if rx.notes else None,
        "dosageInstruction": [dosage] if any(dosage.values()) else None,
    })


def procedure(s: Surgery, names: Names) -> dict:
    return _null_free({
        "resourceType": "Procedure", "id": s.id, "meta": _meta(names, s.hospital_id),
        "extension": _recorded_by(names, s.hospital_id)
        + ([{"url": EXT + "department", "valueString": s.department}] if s.department else []),
        "status": "completed" if (s.status or "completed") == "completed" else "in-progress",
        "category": {"text": s.surgery_type} if s.surgery_type else None,
        "code": {"text": s.surgery_name},
        "subject": _patient_ref(s.citizen_id),
        "performedDateTime": _iso(s.surgery_date),
        "performer": [{"actor": _doctor_ref(names, s.doctor_id)}] if s.doctor_id else None,
        "outcome": {"text": s.outcome} if s.outcome else None,
        "note": [{"text": s.notes}] if s.notes else None,
        "focalDevice": [{"manipulated": {"display": " · ".join(
            p for p in (i.implant_type, i.manufacturer, f"SN {i.serial_number}" if i.serial_number else None) if p)}}
            for i in s.implants] or None,
    })


def diagnostic_report(r: Report, names: Names, base: str) -> dict:
    form = None
    if r.file_path and r.file_path.startswith("document:"):
        form = [{"url": f"{base}Binary/{r.file_path.split(':', 1)[1]}", "title": r.report_type}]
    return _null_free({
        "resourceType": "DiagnosticReport", "id": r.id, "meta": _meta(names, r.hospital_id),
        "extension": _recorded_by(names, r.hospital_id),
        "identifier": [{"system": SID_REPORT, "value": r.report_number}],
        "status": r.status if r.status in ("registered", "partial", "preliminary", "final", "amended") else "final",
        "code": {"text": r.report_type},
        "subject": _patient_ref(r.citizen_id),
        "effectiveDateTime": _iso(r.report_date),
        "issued": _iso(r.report_date),
        "presentedForm": form,
    })


def immunization(v: Vaccination, names: Names) -> dict:
    return _null_free({
        "resourceType": "Immunization", "id": v.id, "meta": _meta(names, v.hospital_id),
        "extension": _recorded_by(names, v.hospital_id)
        + ([{"url": EXT + "next-due-date", "valueDate": _iso(v.next_due_date)}] if v.next_due_date else []),
        "status": "completed",
        "vaccineCode": {"text": v.vaccine_name},
        "patient": _patient_ref(v.citizen_id),
        "occurrenceDateTime": _iso(v.vaccination_date),
        "protocolApplied": [{"doseNumberPositiveInt": v.dose_number}] if v.dose_number else None,
    })


_SEVERITY = {"mild": "mild", "moderate": "moderate", "severe": "severe"}


def allergy_intolerance(a: Allergy, names: Names) -> dict:
    sev = _SEVERITY.get((a.severity or "").lower())
    return _null_free({
        "resourceType": "AllergyIntolerance", "id": a.id, "meta": _meta(names, a.hospital_id),
        "extension": _recorded_by(names, a.hospital_id),
        "clinicalStatus": {"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical", "code": "active"}]},
        "code": {"text": a.allergen},
        "patient": _patient_ref(a.citizen_id),
        "criticality": "high" if sev == "severe" else ("low" if sev else None),
        "reaction": [{"manifestation": [{"text": a.severity}], "severity": sev}] if sev else None,
        "note": [{"text": a.notes}] if a.notes else None,
    })


def document_reference(d: Document, names: Names, base: str) -> dict:
    return _null_free({
        "resourceType": "DocumentReference", "id": d.id, "meta": _meta(names, d.hospital_id),
        "extension": _recorded_by(names, d.hospital_id),
        "status": "current",
        "type": {"text": d.category},
        "subject": _patient_ref(d.citizen_id),
        "date": _iso(d.created_date),
        "author": [_doctor_ref(names, d.doctor_id)] if d.doctor_id else None,
        "description": d.description or d.title,
        "content": [{"attachment": {"contentType": d.content_type, "url": f"{base}Binary/{d.id}",
                                    "title": d.filename, "size": d.size_bytes}}],
    })


# -------------------------------------------------------------- clinical in -- #
def subject_id(res: dict, field: str = "subject") -> str:
    pid = ref_id(res.get(field), "Patient")
    if not pid:
        raise FhirError(400, f"{res.get('resourceType')}.{field} must reference Patient/<id>")
    return pid


def encounter_input(res: dict) -> dict:
    reason = next((text_of(c) for c in res.get("reasonCode") or [] if text_of(c)), None)
    if not reason:
        raise FhirError(400, "Encounter.reasonCode[0].text (why the patient came) is required")
    vtype = next((text_of(t) for t in res.get("type") or [] if text_of(t)), None)
    if not vtype:
        vtype = _CLASS_TO_VISIT.get((res.get("class") or {}).get("code", ""), "OPD")
    return {"visit_type": vtype[:50], "reason": reason[:255],
            "description": ext_value(res, "visit-description"),
            "visit_date": parse_datetime((res.get("period") or {}).get("start"), "Encounter.period.start")}


def condition_input(res: dict) -> dict:
    name = text_of(res.get("code"))
    if not name:
        raise FhirError(400, "Condition.code.text is required")
    status = None
    for c in (res.get("clinicalStatus") or {}).get("coding") or []:
        status = c.get("code")
    return {"disease_name": name[:255], "status": (status or "active")[:50],
            "diagnosis_date": parse_date(res.get("onsetDateTime") or res.get("recordedDate"), "Condition.onsetDateTime"),
            "notes": notes_of(res)}


def medication_input(res: dict) -> dict:
    med = text_of(res.get("medicationCodeableConcept"))
    if not med:
        raise FhirError(400, "MedicationRequest.medicationCodeableConcept.text is required")
    dose = (res.get("dosageInstruction") or [{}])[0]
    duration = ext_value(res, "duration")
    exp = ((res.get("dispenseRequest") or {}).get("expectedSupplyDuration") or {})
    if not duration and exp.get("value"):
        duration = f"{exp.get('value')} {exp.get('unit') or 'days'}"
    return {
        "medicine_name": med[:255],
        "dosage": (dose.get("text") or "")[:100] or None,
        "frequency": (text_of((dose.get("timing") or {}).get("code")) or "")[:100] or None,
        "duration": (duration or "")[:100] or None,
        "instructions": dose.get("patientInstruction"),
        "diagnosis": next((text_of(c) for c in res.get("reasonCode") or [] if text_of(c)), None),
        "notes": notes_of(res),
        "group": (res.get("groupIdentifier") or {}).get("value"),
        "authored": parse_datetime(res.get("authoredOn"), "MedicationRequest.authoredOn"),
    }


def procedure_input(res: dict) -> dict:
    name = text_of(res.get("code"))
    if not name:
        raise FhirError(400, "Procedure.code.text is required")
    implants = []
    for fd in res.get("focalDevice") or []:
        disp = (fd.get("manipulated") or {}).get("display")
        if disp:
            implants.append(Implant(implant_type=disp[:255]))
    return {"surgery_name": name[:255], "surgery_type": text_of(res.get("category")),
            "department": ext_value(res, "department"), "outcome": text_of(res.get("outcome")),
            "notes": notes_of(res),
            "status": "completed" if res.get("status", "completed") == "completed" else "in-progress",
            "surgery_date": parse_datetime(res.get("performedDateTime"), "Procedure.performedDateTime"),
            "implants": implants}


def report_input(res: dict) -> dict:
    name = text_of(res.get("code"))
    if not name:
        raise FhirError(400, "DiagnosticReport.code.text is required")
    form = (res.get("presentedForm") or [None])[0]
    return {"report_type": name[:100], "status": res.get("status") or "final",
            "report_date": parse_datetime(res.get("effectiveDateTime") or res.get("issued"),
                                          "DiagnosticReport.effectiveDateTime"),
            "attachment": decode_attachment(form, "DiagnosticReport.presentedForm[0]") if form else None}


def immunization_input(res: dict) -> dict:
    name = text_of(res.get("vaccineCode"))
    if not name:
        raise FhirError(400, "Immunization.vaccineCode.text is required")
    dose = next((p.get("doseNumberPositiveInt") for p in res.get("protocolApplied") or []
                 if p.get("doseNumberPositiveInt")), None)
    return {"vaccine_name": name[:255], "dose_number": dose,
            "vaccination_date": parse_date(res.get("occurrenceDateTime"), "Immunization.occurrenceDateTime"),
            "next_due_date": parse_date(ext_value(res, "next-due-date", "valueDate"), "next-due-date")}


def allergy_input(res: dict) -> dict:
    name = text_of(res.get("code"))
    if not name:
        raise FhirError(400, "AllergyIntolerance.code.text is required")
    sev = next((r.get("severity") for r in res.get("reaction") or [] if r.get("severity")), None)
    if not sev and res.get("criticality") == "high":
        sev = "severe"
    return {"allergen": name[:255], "severity": sev, "notes": notes_of(res)}


def document_input(res: dict) -> dict:
    content = (res.get("content") or [{}])[0]
    data, ctype, title = decode_attachment(content.get("attachment"), "DocumentReference.content[0].attachment")
    return {"content": data, "content_type": ctype, "filename": title[:255],
            "category": (text_of(res.get("type")) or "Medical Record")[:100],
            "description": res.get("description")}


def bundle(entries: list[dict], base: str, btype: str = "searchset", tags: list | None = None) -> dict:
    return _null_free({
        "resourceType": "Bundle",
        "meta": {"tag": tags} if tags else None,
        "type": btype,
        "total": len(entries) if btype == "searchset" else None,
        "entry": [{"fullUrl": f"{base}{e['resourceType']}/{e['id']}", "resource": e,
                   "search": {"mode": "match"} if btype == "searchset" else None} for e in entries],
    })
