"""Bringing in a hospital's old records (data migration) from Excel (.xlsx) or CSV files.

One file holds one kind of record (patients, visits, medicines, lab results...). The hospital
matches the file's columns to ours, checks the file (a dry run that saves nothing), then brings
it in. Every record that comes in:

* keeps its old date, and is marked as coming from old records (``import_batch_id``);
* sends no notification: a patient must not get 500 alerts in one night;
* never counts as a current medicine or starts a refill reminder, and an old lab report is
  not shown on Home as a new one (its values still go into lab trends);
* can be removed again with Undo, together with the new patients the file created, as long as
  nobody has used those accounts.

Rows that cannot be placed safely are skipped and listed with the reason, never guessed.
A row that is already in CareMyBit (same patient, date and name) is skipped as a duplicate,
so bringing in the same file twice adds nothing.
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import services
from .database import Base
from .models import _now
from .models import (Allergy, Citizen, Disease, Document, Guardianship, Hospital, HospitalPatientNumber, ImportBatch,
                     LabResult, Notification, Prescription, PrescriptionItem, Report, Surgery, User, Vaccination,
                     Visit)

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
KEEP_PROBLEMS = 2000
EXAMPLE = "DELETE THIS EXAMPLE ROW"


class ImportError_(ValueError):
    """The whole file cannot be used (wrong type, too big, no header)."""


# ----------------------------------------------------------------- kinds -- #
@dataclass(frozen=True)
class Field:
    key: str
    label: str
    required: bool = False
    aliases: tuple[str, ...] = ()
    hint: str = ""
    example: str = ""


PATIENT_KEYS = (
    Field("patient_number", "Old patient number", aliases=("mrn", "uhid", "patient id", "patient no", "patient number",
          "reg no", "registration no", "registration number", "hospital no", "op no", "opd no", "ip no", "file no",
          "old patient number", "case no", "pid"), hint="Your old system's patient number (MRN / UHID)",
          example="P-1001"),
    Field("name", "Patient name", aliases=("name", "patient name", "full name", "patient"), example="Example Patient"),
    Field("first_name", "First name", aliases=("first name", "firstname", "given name", "fname")),
    Field("last_name", "Last name", aliases=("last name", "lastname", "surname", "family name", "lname")),
    Field("mobile", "Mobile number", aliases=("mobile", "mobile no", "mobile number", "phone", "phone no",
          "phone number", "contact", "contact no", "contact number", "cell", "mob", "mob no"), example="9000000000"),
    Field("cmb_id", "CareMyBit ID", aliases=("caremybit id", "cmb id", "health id", "healthpass id")),
    Field("aadhaar", "Aadhaar number", aliases=("aadhaar", "aadhar", "aadhaar no", "aadhar no", "aadhaar number",
          "uid", "uidai")),
)

KINDS: dict[str, dict] = {
    "patients": {"label": "Patients", "fields": (
        *PATIENT_KEYS,
        Field("dob", "Date of birth", aliases=("dob", "date of birth", "birth date", "birthdate", "d o b"),
              example="15/08/1980"),
        Field("age", "Age", aliases=("age", "age years", "age yrs"), hint="Used when there is no date of birth"),
        Field("gender", "Gender", aliases=("gender", "sex", "m f"), example="Male"),
        Field("blood_group", "Blood group", aliases=("blood group", "blood", "bg", "blood type"), example="O+"),
    )},
    "visits": {"label": "Visits", "fields": (
        *PATIENT_KEYS,
        Field("date", "Visit date", True, ("date", "visit date", "date of visit", "opd date", "consultation date",
              "visited on"), example="12/03/2024"),
        Field("reason", "Reason for visit", True, ("reason", "complaint", "chief complaint", "purpose", "diagnosis",
              "presenting complaint", "visit reason"), example="Fever and cough"),
        Field("visit_type", "Visit type", aliases=("type", "visit type", "opd ipd", "department"), example="OPD"),
        Field("doctor", "Doctor", aliases=("doctor", "doctor name", "consultant", "seen by", "dr")),
        Field("notes", "Notes", aliases=("notes", "remarks", "advice", "findings", "description", "comments")),
    )},
    "diagnoses": {"label": "Diagnoses", "fields": (
        *PATIENT_KEYS,
        Field("diagnosis", "Diagnosis", True, ("diagnosis", "disease", "condition", "problem", "illness", "icd",
              "diagnosis name"), example="Type 2 diabetes"),
        Field("date", "Date diagnosed", aliases=("date", "diagnosis date", "date diagnosed", "since", "onset")),
        Field("status", "Status", aliases=("status", "state"), hint="active, chronic or resolved", example="active"),
        Field("notes", "Notes", aliases=("notes", "remarks", "comments")),
    )},
    "medicines": {"label": "Medicines", "fields": (
        *PATIENT_KEYS,
        Field("date", "Prescription date", True, ("date", "prescription date", "rx date", "prescribed on",
              "visit date"), example="12/03/2024"),
        Field("medicine", "Medicine", True, ("medicine", "drug", "medicine name", "drug name", "medication", "brand",
              "tablet"), example="Metformin 500 mg"),
        Field("dose", "Dose", aliases=("dose", "dosage", "strength", "qty"), example="1 tablet"),
        Field("frequency", "How often", aliases=("frequency", "how often", "freq", "times", "schedule"),
              example="Twice daily"),
        Field("duration", "For how long", aliases=("duration", "days", "for how long", "period", "course"),
              example="30 days"),
        Field("instructions", "Instructions", aliases=("instructions", "instruction", "notes", "remarks", "when")),
        Field("diagnosis", "Diagnosis", aliases=("diagnosis", "for", "indication")),
        Field("doctor", "Doctor", aliases=("doctor", "doctor name", "prescribed by", "consultant")),
    )},
    "labs": {"label": "Lab results", "fields": (
        *PATIENT_KEYS,
        Field("date", "Report date", True, ("date", "report date", "test date", "sample date", "collected on",
              "reported on"), example="12/03/2024"),
        Field("report", "Report name", aliases=("report", "report name", "panel", "profile", "investigation",
              "test group"), hint="Results with the same patient, date and report name become one report",
              example="Blood sugar"),
        Field("test", "Test", True, ("test", "test name", "parameter", "analyte", "investigation name"),
              example="Fasting blood sugar"),
        Field("value", "Result", True, ("value", "result", "result value", "observed value", "reading"),
              example="108"),
        Field("unit", "Unit", aliases=("unit", "units", "uom"), example="mg/dL"),
        Field("range", "Normal range", aliases=("range", "normal range", "reference range", "ref range",
              "biological reference interval", "reference"), hint="Like 70-99, <200 or >40", example="70-99"),
        Field("low", "Range low", aliases=("low", "min", "range low", "ref low", "lower limit")),
        Field("high", "Range high", aliases=("high", "max", "range high", "ref high", "upper limit")),
    )},
    "allergies": {"label": "Allergies", "fields": (
        *PATIENT_KEYS,
        Field("allergen", "Allergic to", True, ("allergy", "allergen", "allergic to", "allergies", "drug allergy"),
              example="Penicillin"),
        Field("severity", "Severity", aliases=("severity", "reaction severity", "grade"), example="Severe"),
        Field("notes", "Reaction or notes", aliases=("reaction", "notes", "remarks", "comments")),
    )},
    "vaccines": {"label": "Vaccines", "fields": (
        *PATIENT_KEYS,
        Field("vaccine", "Vaccine", True, ("vaccine", "vaccine name", "immunization", "immunisation", "vaccination"),
              example="Hepatitis B"),
        Field("date", "Date given", True, ("date", "date given", "given on", "vaccination date", "administered on"),
              example="12/03/2024"),
        Field("dose", "Dose number", aliases=("dose", "dose no", "dose number", "dose num"), example="1"),
    )},
    "surgeries": {"label": "Surgeries", "fields": (
        *PATIENT_KEYS,
        Field("surgery", "Surgery", True, ("surgery", "procedure", "operation", "surgery name", "procedure name"),
              example="Appendix removal"),
        Field("date", "Surgery date", True, ("date", "surgery date", "procedure date", "operated on", "date of surgery"),
              example="12/03/2024"),
        Field("outcome", "Outcome", aliases=("outcome", "result", "status")),
        Field("doctor", "Surgeon", aliases=("surgeon", "doctor", "operated by")),
        Field("notes", "Notes", aliases=("notes", "remarks", "comments", "findings")),
    )},
}


def describe() -> list[dict]:
    return [{"kind": k, "label": v["label"],
             "fields": [{"key": f.key, "label": f.label, "required": f.required, "hint": f.hint,
                         "patient": f in PATIENT_KEYS} for f in v["fields"]]} for k, v in KINDS.items()]


def template_csv(kind: str) -> str:
    fields = KINDS[kind]["fields"]
    skip = {"first_name", "last_name", "cmb_id", "aadhaar", "low", "high", "age"}
    cols = [f for f in fields if f.key not in skip]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([f.label for f in cols])
    w.writerow([EXAMPLE if f.key == "name" else f.example for f in cols])
    return out.getvalue()


# --------------------------------------------------------------- reading -- #
def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(h or "").lower()).strip()


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, (datetime, date)):
        return v
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def read_table(filename: str, content: bytes) -> tuple[list[str], list[list]]:
    """(headers, rows) from a .xlsx or .csv file. Raises ImportError_ for a file it cannot use."""
    name = (filename or "").lower()
    if len(content) > MAX_BYTES:
        raise ImportError_("This file is bigger than 5 MB. Split it into smaller files.")
    if not content:
        raise ImportError_("This file is empty.")
    if name.endswith(".xls"):
        raise ImportError_("Old Excel files (.xls) can't be read. In Excel, choose Save As → Excel Workbook (.xlsx) or CSV.")
    if name.endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl  # defusedxml, when installed, makes openpyxl refuse dangerous XML
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception:
            raise ImportError_("This Excel file can't be opened. Save it again as .xlsx or CSV.")
        raw = []
        for ws in wb.worksheets:
            raw = [[_cell(v) for v in r] for r in ws.iter_rows(values_only=True)]
            if any(any(c != "" for c in r) for r in raw):
                break
        wb.close()
    elif name.endswith((".csv", ".txt", ".tsv")):
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = content.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        raw = [[_cell(v) for v in r] for r in csv.reader(io.StringIO(text), dialect)]
    else:
        raise ImportError_("Use an Excel file (.xlsx) or a CSV file.")
    raw = [r for r in raw if any(c != "" for c in r)]
    if not raw:
        raise ImportError_("This file has no rows.")
    headers, seen = [], {}
    for i, h in enumerate(raw[0]):
        h = str(h).strip() if h != "" else f"Column {i + 1}"
        seen[h] = seen.get(h, 0) + 1
        headers.append(h if seen[h] == 1 else f"{h} ({seen[h]})")
    rows = [r + [""] * (len(headers) - len(r)) for r in raw[1:]]
    if len(rows) > MAX_ROWS:
        raise ImportError_(f"This file has {len(rows):,} rows. Bring in at most {MAX_ROWS:,} rows at a time: split the file.")
    return headers, rows


def suggest(kind: str, headers: list[str]) -> dict[str, str | None]:
    """Our field -> the file's column, by name. Each column is used once."""
    used, out = set(), {}
    normed = {h: _norm(h) for h in headers}
    for f in KINDS[kind]["fields"]:
        names = {_norm(f.label), _norm(f.key), *(_norm(a) for a in f.aliases)}
        pick = next((h for h in headers if h not in used and normed[h] in names), None)
        out[f.key] = pick
        if pick:
            used.add(pick)
    return out


# ------------------------------------------------------------ cleaning -- #
_DMY = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y")
_MDY = ("%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y", "%m/%d/%y", "%m-%d-%y", "%m.%d.%y")
_ANY = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%d-%B-%Y", "%b %d %Y", "%B %d %Y",
        "%d %b %y", "%d-%b-%y", "%Y%m%d")


def parse_date(v, order: str = "dmy", today: date | None = None) -> date | None:
    """A date as old systems write it. Raises ValueError for a value that isn't one."""
    today = today or date.today()
    if v in ("", None):
        return None
    if isinstance(v, datetime):
        d = v.date()
    elif isinstance(v, date):
        d = v
    else:
        s = re.sub(r"\s+", " ", str(v).strip().replace(",", " ")).strip()
        s = re.sub(r"[ T]\d{1,2}:\d{2}(:\d{2})?( ?[AaPp][Mm])?$", "", s).strip()
        d = None
        if re.fullmatch(r"\d{5}(\.0+)?", s) and 20000 <= float(s) <= 80000:      # an Excel day number
            d = date(1899, 12, 30) + timedelta(days=int(float(s)))
        else:
            for fmt in (_MDY if order == "mdy" else _DMY) + _ANY:
                try:
                    d = datetime.strptime(s, fmt).date()
                    break
                except ValueError:
                    continue
        if d is None:
            raise ValueError(f"\"{v}\" is not a date")
    if d.year < 1900 or d > today + timedelta(days=1):
        raise ValueError(f"\"{v}\" is not a possible date")
    return d


def clean_mobile(v) -> str | None:
    digits = re.sub(r"\D", "", str(v or ""))
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    return digits if len(digits) == 10 and digits[0] in "6789" else None


_TITLES = {"mr", "mrs", "ms", "miss", "smt", "shri", "shree", "sri", "dr", "master", "baby", "kumari", "km", "md"}


def name_parts(first: str, last: str | None = None) -> tuple[str, str | None]:
    words = [w for w in re.split(r"\s+", f"{first or ''} {last or ''}".strip()) if w]
    while words and _norm(words[0]) in _TITLES and len(words) > 1:
        words.pop(0)
    if not words:
        return "", None
    if last:
        n_last = len(re.split(r"\s+", last.strip()))
        if len(words) > n_last:
            return " ".join(words[:-n_last]).title(), " ".join(words[-n_last:]).title()
    return words[0].title(), (" ".join(words[1:]).title() or None)


def same_person(a_first: str, a_last: str | None, b_first: str, b_last: str | None) -> bool:
    a1, b1 = _norm(name_parts(a_first, a_last)[0]), _norm(name_parts(b_first, b_last)[0])
    if not a1 or not b1:
        return False
    if a1 == b1:
        return True
    full = lambda f, l: _norm(" ".join(name_parts(f, l)[i] or "" for i in (0, 1)))  # noqa: E731
    return full(a_first, a_last) == full(b_first, b_last)


def clean_gender(v) -> str | None:
    s = _norm(v)
    if s in ("m", "male", "man", "boy", "purush"):
        return "Male"
    if s in ("f", "female", "woman", "girl", "stree", "mahila"):
        return "Female"
    if s in ("o", "other", "others", "transgender", "t", "tg"):
        return "Other"
    return None


def clean_blood(v) -> str | None:
    s = str(v or "").upper().replace(" ", "")
    for word, sign in (("POSITIVE", "+"), ("NEGATIVE", "-"), ("+VE", "+"), ("-VE", "-"), ("POS", "+"), ("NEG", "-")):
        s = s.replace(word, sign)
    m = re.fullmatch(r"(AB|A|B|O)([+-])", s)
    return f"{m.group(1)}{m.group(2)}" if m else None


def parse_range(v) -> tuple[float | None, float | None]:
    s = str(v or "").replace("–", "-").replace("—", "-").replace(" to ", "-").strip()
    num = r"(\d+(?:\.\d+)?)"
    if m := re.fullmatch(rf"{num}\s*-\s*{num}.*", s):
        return float(m.group(1)), float(m.group(2))
    if m := re.fullmatch(rf"(?:<|<=|≤|up ?to|below)\s*{num}.*", s, re.I):
        return None, float(m.group(1))
    if m := re.fullmatch(rf"(?:>|>=|≥|above)\s*{num}.*", s, re.I):
        return float(m.group(1)), None
    return None, None


def _num(v) -> float | None:
    try:
        return float(str(v).strip()) if str(v).strip() else None
    except ValueError:
        return None


def clean_status(v) -> str:
    s = _norm(v)
    if s in ("resolved", "cured", "inactive", "past", "healed", "recovered", "old", "closed"):
        return "resolved"
    if s in ("chronic", "long term", "lifelong", "ongoing"):
        return "chronic"
    return "active"


def _at_noon(d: date) -> datetime:
    """Old records have a date, no time: noon keeps the day the same in every time zone shown."""
    return datetime.combine(d, time(12, 0))


# ------------------------------------------------------------- matching -- #
class Skip(Exception):
    """This row can't be brought in safely: the reason is shown to the hospital."""


class Duplicate(Exception):
    """This row is already in CareMyBit."""


@dataclass
class Run:
    db: Session
    hospital_id: str
    user_id: str | None
    kind: str
    batch_id: str
    order: str = "dmy"
    new_patients: int = 0
    matched: set = field(default_factory=set)
    # Per-file groups: one prescription per patient+date+doctor, one report per patient+date+name.
    groups: dict = field(default_factory=dict)

    # --- finding the patient ---
    def _by_mobile(self, mobile: str) -> list[Citizen]:
        out = []
        for c in (self.db.query(Citizen).join(User, User.id == Citizen.user_id)
                  .filter(User.mobile_number == mobile, User.deletion_requested_at.is_(None))):
            out.append(c)
            for g in self.db.query(Guardianship).filter(Guardianship.guardian_citizen_id == c.id,
                                                        Guardianship.status == "active"):
                w = self.db.get(Citizen, g.ward_citizen_id)
                if w and w not in out:
                    out.append(w)
        return out

    def find(self, v: dict) -> Citizen | None:
        """The patient this row is about, or None when the row names no one we know.
        Raises Skip when the row points at someone, but not clearly enough to be sure."""
        first, last = name_parts(v.get("first_name") or v.get("name") or "", v.get("last_name") or None)
        if v.get("cmb_id"):
            c = (self.db.query(Citizen).filter(func.upper(Citizen.healthpass_id) == services.card_id(v["cmb_id"]))
                 .first())
            if not c:
                raise Skip(f"No patient has the CareMyBit ID {v['cmb_id']}")
            return c
        if v.get("patient_number"):
            m = (self.db.query(HospitalPatientNumber)
                 .filter(HospitalPatientNumber.hospital_id == self.hospital_id,
                         HospitalPatientNumber.number == v["patient_number"]).first())
            if m:
                return self.db.get(Citizen, m.citizen_id)
        if v.get("aadhaar"):
            digits = re.sub(r"\D", "", v["aadhaar"])
            if not services.aadhaar.verify(digits):
                raise Skip(f"The Aadhaar number {v['aadhaar']} is not valid")
            for c in self.db.query(Citizen).filter(Citizen.aadhaar_last4 == digits[-4:]):
                if services.aadhaar.matches(c.aadhaar_encrypted, digits):
                    return c
            if self.kind != "patients" and not v.get("mobile"):
                raise Skip("No patient has this Aadhaar number. Bring in the patients file first.")
        if v.get("mobile"):
            mobile = clean_mobile(v["mobile"])
            if not mobile:
                raise Skip(f"\"{v['mobile']}\" is not a 10-digit mobile number")
            people = self._by_mobile(mobile)
            if people:
                if not first:
                    if len(people) == 1:
                        return people[0]
                    raise Skip(f"{len(people)} patients use this mobile number. Add the patient's name to the file.")
                same = [c for c in people if same_person(first, last, c.first_name, c.last_name)]
                if len(same) == 1:
                    return same[0]
                if len(same) > 1:
                    raise Skip("More than one patient with this mobile number has this name. "
                               "Use their CareMyBit ID or old patient number.")
                names = ", ".join(f"{c.first_name} {c.last_name or ''}".strip() for c in people[:3])
                raise Skip(f"This mobile number belongs to {names}, not {first} {last or ''}".strip()
                           + ". Check the name, or add them as a family member of that patient.")
        if self.kind == "patients":
            return None
        if v.get("patient_number"):
            raise Skip(f"No patient has the old patient number {v['patient_number']}. Bring in the patients file first.")
        if v.get("mobile") or v.get("aadhaar"):
            raise Skip("No patient found with this mobile number. Bring in the patients file first.")
        raise Skip("This row doesn't say who the patient is: add a mobile number, old patient number, "
                   "CareMyBit ID or Aadhaar number.")

    # --- one row ---
    def row(self, v: dict) -> str:
        """Brings in one row. Returns "added", "new" (added, with a new patient) or "matched" (patients file)."""
        if (v.get("name") or v.get("first_name") or "").strip().upper().startswith(EXAMPLE):
            raise Skip("Example row from the template")
        for f in KINDS[self.kind]["fields"]:
            if f.required and not str(v.get(f.key) or "").strip():
                raise Skip(f"{f.label} is empty")
        if self.kind == "patients":
            return self._patient(v)
        c = self.find(v)
        self.matched.add(c.id)
        getattr(self, "_" + self.kind)(c, v)
        return "added"

    def _date(self, v: dict, key: str = "date", required: bool = True) -> date | None:
        try:
            d = parse_date(v.get(key), self.order)
        except ValueError as e:
            raise Skip(str(e))
        if d is None and required:
            raise Skip("The date is empty")
        return d

    def _patient(self, v: dict) -> str:
        first, last = name_parts(v.get("first_name") or v.get("name") or "", v.get("last_name") or None)
        number = (v.get("patient_number") or "").strip()[:60] or None
        c = self.find(v)
        if c is None:
            if not first:
                raise Skip("The patient's name is empty")
            mobile = clean_mobile(v.get("mobile"))
            if not mobile:
                raise Skip("A new patient needs a 10-digit mobile number: it is how they sign in to CareMyBit")
            if self.db.query(User.id).filter(User.mobile_number == mobile).first():
                raise Skip("This mobile number is already used by another CareMyBit account (staff or a closed "
                           "account). Give the patient's own number.")
            dob = self._date(v, "dob", required=False)
            if dob is None and str(v.get("age") or "").strip():
                age = _num(v["age"])
                if age is None or not 0 <= age <= 120:
                    raise Skip(f"\"{v['age']}\" is not an age")
                t = date.today()
                dob = date(t.year - int(age), 7, 1)
            aadhaar = re.sub(r"\D", "", v.get("aadhaar") or "")
            user = User(user_type="citizen", mobile_number=mobile, status="active")
            self.db.add(user)
            self.db.flush()
            c = Citizen(user_id=user.id, healthpass_id=services.gen_healthpass_id(self.db),
                        aadhaar_encrypted=services.aadhaar.encrypt(aadhaar) if aadhaar else None,
                        aadhaar_last4=services.aadhaar.last4(aadhaar) if aadhaar else None,
                        first_name=first[:100], last_name=(last or None) and last[:100], dob=dob,
                        gender=clean_gender(v.get("gender")), blood_group=clean_blood(v.get("blood_group")),
                        import_batch_id=self.batch_id)
            self.db.add(c)
            self.db.flush()
            result = "new"
            self.new_patients += 1
        else:
            result = "matched"
        linked = False
        if number:
            have = (self.db.query(HospitalPatientNumber)
                    .filter(HospitalPatientNumber.hospital_id == self.hospital_id,
                            HospitalPatientNumber.number == number).first())
            if have and have.citizen_id != c.id:
                raise Skip(f"The old patient number {number} is already used for another patient")
            if not have:
                self.db.add(HospitalPatientNumber(hospital_id=self.hospital_id, citizen_id=c.id, number=number,
                                                  import_batch_id=self.batch_id))
                self.db.flush()
                linked = True
        if result == "matched" and not linked:
            raise Duplicate()
        self.matched.add(c.id)
        return result

    def _visits(self, c: Citizen, v: dict) -> None:
        d = self._date(v)
        reason = v["reason"][:255]
        if (self.db.query(Visit.id).filter(Visit.citizen_id == c.id, func.date(Visit.visit_date) == d,
                                           func.lower(Visit.reason) == reason.lower()).first()):
            raise Duplicate()
        notes = "\n".join(x for x in (v.get("notes"), v.get("doctor") and f"Doctor: {v['doctor']}") if x) or None
        self.db.add(Visit(citizen_id=c.id, hospital_id=self.hospital_id, visit_type=(v.get("visit_type") or "OPD")[:50],
                          reason=reason, description=notes, visit_date=_at_noon(d), created_by_user_id=self.user_id,
                          import_batch_id=self.batch_id))
        self.db.flush()

    def _diagnoses(self, c: Citizen, v: dict) -> None:
        d = self._date(v, required=False)
        name = v["diagnosis"][:255]
        q = self.db.query(Disease.id).filter(Disease.citizen_id == c.id, func.lower(Disease.disease_name) == name.lower())
        if q.filter(Disease.diagnosis_date == d if d else Disease.diagnosis_date.is_(None)).first():
            raise Duplicate()
        self.db.add(Disease(citizen_id=c.id, hospital_id=self.hospital_id, disease_name=name, diagnosis_date=d,
                            status=clean_status(v.get("status")), notes=v.get("notes") or None,
                            import_batch_id=self.batch_id))
        self.db.flush()

    def _medicines(self, c: Citizen, v: dict) -> None:
        d = self._date(v)
        med = v["medicine"][:255]
        dup = (self.db.query(PrescriptionItem.id).join(Prescription, Prescription.id == PrescriptionItem.prescription_id)
               .filter(Prescription.citizen_id == c.id, func.date(Prescription.prescription_date) == d,
                       func.lower(PrescriptionItem.medicine_name) == med.lower()).first())
        if dup:
            raise Duplicate()
        key = ("rx", c.id, d, (v.get("doctor") or "").lower())
        rx = self.groups.get(key)
        if rx is None:
            rx = Prescription(prescription_number=services.gen_prescription_number(self.db), citizen_id=c.id,
                              hospital_id=self.hospital_id, diagnosis=v.get("diagnosis") or None,
                              notes=f"Doctor: {v['doctor']}" if v.get("doctor") else None,
                              prescription_date=_at_noon(d), import_batch_id=self.batch_id)
            self.db.add(rx)
            self.db.flush()
            self.groups[key] = rx
        self.db.add(PrescriptionItem(prescription_id=rx.id, medicine_name=med, dosage=(v.get("dose") or None),
                                     frequency=v.get("frequency") or None, duration=v.get("duration") or None,
                                     instructions=v.get("instructions") or None))
        self.db.flush()

    def _labs(self, c: Citizen, v: dict) -> None:
        d = self._date(v)
        name = (v.get("report") or "Lab")[:100]
        test = v["test"][:120]
        dup = (self.db.query(LabResult.id).join(Report, Report.id == LabResult.report_id)
               .filter(Report.citizen_id == c.id, func.date(Report.report_date) == d,
                       func.lower(Report.report_type) == name.lower(),
                       func.lower(LabResult.test_name) == test.lower()).first())
        if dup:
            raise Duplicate()
        low, high = _num(v.get("low")), _num(v.get("high"))
        if low is None and high is None and v.get("range"):
            low, high = parse_range(v["range"])
        key = ("rpt", c.id, d, name.lower())
        rpt = self.groups.get(key)
        if rpt is None:
            rpt = Report(report_number=services.gen_report_number(self.db), citizen_id=c.id,
                         hospital_id=self.hospital_id, report_type=name, status="final", report_date=_at_noon(d),
                         import_batch_id=self.batch_id)
            self.db.add(rpt)
            self.db.flush()
            self.groups[key] = rpt
            self.groups[("n", rpt.id)] = 0
        n = self.groups[("n", rpt.id)]
        self.groups[("n", rpt.id)] = n + 1
        self.db.add(LabResult(report_id=rpt.id, citizen_id=c.id, test_name=test, value=str(v["value"])[:60],
                              unit=(v.get("unit") or None), ref_low=low, ref_high=high, sort=n))
        self.db.flush()

    def _allergies(self, c: Citizen, v: dict) -> None:
        name = v["allergen"][:255]
        if self.db.query(Allergy.id).filter(Allergy.citizen_id == c.id,
                                            func.lower(Allergy.allergen) == name.lower()).first():
            raise Duplicate()
        self.db.add(Allergy(citizen_id=c.id, allergen=name, severity=(v.get("severity") or None),
                            notes=v.get("notes") or None, hospital_id=self.hospital_id, import_batch_id=self.batch_id))
        self.db.flush()

    def _vaccines(self, c: Citizen, v: dict) -> None:
        d = self._date(v)
        name = v["vaccine"][:255]
        if self.db.query(Vaccination.id).filter(Vaccination.citizen_id == c.id, Vaccination.vaccination_date == d,
                                                func.lower(Vaccination.vaccine_name) == name.lower()).first():
            raise Duplicate()
        dose = _num(v.get("dose"))
        self.db.add(Vaccination(citizen_id=c.id, hospital_id=self.hospital_id, vaccine_name=name,
                                dose_number=int(dose) if dose and dose.is_integer() and 0 < dose < 20 else None,
                                vaccination_date=d, import_batch_id=self.batch_id))
        self.db.flush()

    def _surgeries(self, c: Citizen, v: dict) -> None:
        d = self._date(v)
        name = v["surgery"][:255]
        if self.db.query(Surgery.id).filter(Surgery.citizen_id == c.id, func.date(Surgery.surgery_date) == d,
                                            func.lower(Surgery.surgery_name) == name.lower()).first():
            raise Duplicate()
        notes = "\n".join(x for x in (v.get("notes"), v.get("doctor") and f"Surgeon: {v['doctor']}") if x) or None
        self.db.add(Surgery(citizen_id=c.id, hospital_id=self.hospital_id, surgery_name=name,
                            outcome=v.get("outcome") or None, notes=notes, status="completed",
                            surgery_date=_at_noon(d), import_batch_id=self.batch_id))
        self.db.flush()


# --------------------------------------------------------------- the run -- #
def run(db: Session, *, hospital_id: str, user_id: str | None, user_name: str | None, kind: str, filename: str,
        headers: list[str], rows: list[list], mapping: dict[str, str | None], order: str = "dmy",
        save: bool = False) -> dict:
    """Checks (save=False: nothing is kept) or brings in (save=True) one file."""
    if kind not in KINDS:
        raise ImportError_("Choose what the file holds")
    fields = KINDS[kind]["fields"]
    col = {k: headers.index(h) for k, h in (mapping or {}).items() if h in headers and k in {f.key for f in fields}}
    missing = [f.label for f in fields if f.required and f.key not in col]
    if missing:
        raise ImportError_("Match these to a column first: " + ", ".join(missing))
    keys = {"patient_number", "name", "first_name", "mobile", "cmb_id", "aadhaar"}
    if not keys & set(col):
        raise ImportError_("Match at least one column that says who the patient is: mobile number, "
                           "old patient number, CareMyBit ID, Aadhaar number or name")
    batch = ImportBatch(hospital_id=hospital_id, created_by_user_id=user_id, created_by_name=user_name, kind=kind,
                        filename=(filename or "file")[:255], rows=len(rows))
    db.add(batch)
    db.flush()
    r = Run(db=db, hospital_id=hospital_id, user_id=user_id, kind=kind, batch_id=batch.id,
            order="mdy" if order == "mdy" else "dmy")
    counts = {"added": 0, "new": 0, "matched": 0, "duplicates": 0, "skipped": 0}
    problems, preview = [], []
    for i, raw in enumerate(rows):
        v = {k: (raw[j] if isinstance(raw[j], (date, datetime)) else str(raw[j]).strip()) for k, j in col.items()}
        line = i + 2   # spreadsheet row number: row 1 is the header
        try:
            result = r.row(v)
            counts[result] += 1
            if len(preview) < 10:
                preview.append({"row": line, "result": result, **{k: _show(x) for k, x in v.items()}})
        except Duplicate:
            counts["duplicates"] += 1
        except Skip as e:
            counts["skipped"] += 1
            if len(problems) < KEEP_PROBLEMS:
                problems.append({"row": line, "reason": str(e), "values": dict(zip(headers, (_show(x) for x in raw)))})
    added = counts["added"] + counts["new"]
    result = {"kind": kind, "rows": len(rows), "added": added, "new_patients": r.new_patients,
              "matched": counts["matched"], "patients": len(r.matched), "duplicates": counts["duplicates"],
              "skipped": counts["skipped"], "problems": problems, "preview": preview}
    if not save:
        db.rollback()
        return result
    batch.added, batch.new_patients, batch.skipped = added + counts["matched"], r.new_patients, counts["skipped"]
    batch.problems = json.dumps(problems, ensure_ascii=False, default=str)
    db.commit()
    result["id"] = batch.id
    return result


def _show(x) -> str:
    if isinstance(x, datetime):
        return x.strftime("%d/%m/%Y")
    if isinstance(x, date):
        return x.strftime("%d/%m/%Y")
    return str(x)


# ------------------------------------------------------------------ undo -- #
def _uses(db: Session, citizen_id: str) -> int:
    """Rows anywhere that point at this patient (records, opens, links)."""
    n = 0
    for m in Base.registry.mappers:
        M = m.class_
        if M in (Citizen, HospitalPatientNumber):
            continue
        for colname in ("citizen_id", "target_citizen_id", "ward_citizen_id", "guardian_citizen_id",
                        "member_citizen_id"):
            if colname in M.__table__.c:
                n += db.query(M).filter(M.__table__.c[colname] == citizen_id).count()
    return n


def undo(db: Session, batch: ImportBatch, user_name: str | None) -> dict:
    """Removes what this file added. New patients go too, unless they signed in or have other records."""
    bid = batch.id
    removed = 0
    rx = [x for (x,) in db.query(Prescription.id).filter(Prescription.import_batch_id == bid)]
    if rx:
        db.query(PrescriptionItem).filter(PrescriptionItem.prescription_id.in_(rx)).delete(synchronize_session=False)
    rp = [x for (x,) in db.query(Report.id).filter(Report.import_batch_id == bid)]
    if rp:
        db.query(LabResult).filter(LabResult.report_id.in_(rp)).delete(synchronize_session=False)
    for d in db.query(Document).filter(Document.import_batch_id == bid).all():
        services.storage.delete(d.file_path)
        db.delete(d)
        removed += 1
    for M in (Visit, Disease, Allergy, Prescription, Report, Vaccination, Surgery):
        removed += db.query(M).filter(M.import_batch_id == bid).delete(synchronize_session=False)
    db.query(HospitalPatientNumber).filter(HospitalPatientNumber.import_batch_id == bid).delete(synchronize_session=False)
    db.flush()
    gone = kept = 0
    for c in db.query(Citizen).filter(Citizen.import_batch_id == bid).all():
        user = db.get(User, c.user_id)
        if (user and user.last_login) or _uses(db, c.id):
            kept += 1
            continue
        db.query(HospitalPatientNumber).filter(HospitalPatientNumber.citizen_id == c.id).delete(synchronize_session=False)
        db.delete(c)
        db.flush()
        if user:
            db.delete(user)
        gone += 1
    batch.status = "undone"
    batch.undone_date = _now()
    batch.undone_by_name = user_name
    db.commit()
    return {"removed": removed, "patients_removed": gone, "patients_kept": kept}


def batch_row(b: ImportBatch) -> dict:
    label = DOC_LABEL if b.kind == "documents" else KINDS.get(b.kind, {}).get("label", b.kind)
    return {"id": b.id, "kind": b.kind, "kind_label": label,
            "notified_date": b.notified_date.isoformat() if b.notified_date else None,
            "notified_count": b.notified_count,
            "filename": b.filename, "rows": b.rows, "added": b.added, "new_patients": b.new_patients,
            "skipped": b.skipped, "status": b.status, "created_date": b.created_date.isoformat(),
            "created_by": b.created_by_name, "undone_date": b.undone_date.isoformat() if b.undone_date else None,
            "undone_by": b.undone_by_name}


def problems_csv(b: ImportBatch) -> str:
    rows = json.loads(b.problems or "[]")
    cols: list[str] = []
    for p in rows:
        for k in p["values"]:
            if k not in cols:
                cols.append(k)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Row", "Why it was skipped", *cols])
    for p in rows:
        w.writerow([p["row"], p["reason"], *(p["values"].get(k, "") for k in cols)])
    return out.getvalue()


# --------------------------------------------------------------------------- #
# Old reports and files (PDFs, photos of reports): many files at once. The patient, date
# and title come from each file's name, and the admin can change them before bringing in.
# --------------------------------------------------------------------------- #
DOC_LABEL = "Old reports and files"
DOC_FILES_PER_CALL = 5
DOC_MAX_ITEMS = 200
DOC_CATEGORIES = ("Lab report", "Discharge summary", "Prescription", "Scan report", "Medical Record")
WHO_KEYS = ("patient_number", "mobile", "cmb_id")


def _doc_who(item: dict, by: str) -> dict:
    who = str(item.get("who") or "").strip()
    key = by if by in WHO_KEYS else "patient_number"
    return {key: who, "name": str(item.get("name_hint") or "").strip()} if who else {}


def _doc_item(run: "Run", item: dict, by: str, today: date | None = None) -> tuple[Citizen, date, str, str]:
    """The patient, date, title and type for one file. Raises Skip with the reason."""
    v = _doc_who(item, by)
    if not v:
        raise Skip("The file name doesn't say who the patient is: type their number in")
    c = run.find(v)
    if not str(item.get("date") or "").strip():
        raise Skip("Add the date of the report, so it sits at the right place in the patient's history")
    try:
        d = parse_date(item["date"], run.order, today)
    except ValueError as e:
        raise Skip(str(e))
    title = str(item.get("title") or "").strip()[:255]
    category = item.get("category") if item.get("category") in DOC_CATEGORIES else "Medical Record"
    return c, d, title, category


def _doc_duplicate(db: Session, hospital_id: str, citizen_id: str, filename: str, size: int | None) -> bool:
    q = db.query(Document.id).filter(Document.citizen_id == citizen_id, Document.hospital_id == hospital_id,
                                     Document.filename == services.clean_filename(filename),
                                     Document.import_batch_id.isnot(None))
    if size:
        q = q.filter(Document.size_bytes == int(size))
    return q.first() is not None


def _who_label(c: Citizen) -> str:
    return f"{c.first_name} {(c.last_name or '')[:1]}".strip() + (f" · {c.healthpass_id}" if c.healthpass_id else "")


def check_documents(db: Session, hospital_id: str, items: list[dict], by: str, order: str = "dmy") -> dict:
    """For each file: who it is for, or why it can't come in. Saves nothing."""
    if not items:
        raise ImportError_("Choose the files first")
    if len(items) > DOC_MAX_ITEMS:
        raise ImportError_(f"Bring in at most {DOC_MAX_ITEMS} files at a time")
    run = Run(db=db, hospital_id=hospital_id, user_id=None, kind="documents", batch_id="", order=order)
    out, ok, patients = [], 0, set()
    for i, item in enumerate(items):
        name = str(item.get("name") or "")
        try:
            if int(item.get("size") or 0) > services.MAX_UPLOAD_BYTES:
                raise Skip("This file is bigger than 10 MB")
            c, d, title, category = _doc_item(run, item, by)
            if _doc_duplicate(db, hospital_id, c.id, name, item.get("size")):
                raise Skip("Already brought in for this patient")
            ok += 1
            patients.add(c.id)
            out.append({"i": i, "ok": True, "patient": _who_label(c), "date": d.isoformat(),
                        "title": title or None, "category": category})
        except Skip as e:
            out.append({"i": i, "ok": False, "reason": str(e)})
    return {"files": len(items), "ready": ok, "patients": len(patients), "skipped": len(items) - ok, "results": out}


def add_documents(db: Session, *, hospital_id: str, user_id: str | None, user_name: str | None,
                  batch_id: str | None, items: list[dict], files: list[tuple[str, bytes]], by: str,
                  order: str = "dmy") -> dict:
    """Brings in a few files (one call of several). The first call makes the batch; the next ones add to it."""
    if len(files) != len(items) or not files:
        raise ImportError_("Each file needs its details")
    if len(files) > DOC_FILES_PER_CALL:
        raise ImportError_(f"Send at most {DOC_FILES_PER_CALL} files at a time")
    if batch_id:
        batch = db.get(ImportBatch, batch_id)
        if not batch or batch.hospital_id != hospital_id or batch.kind != "documents" or batch.status != "done":
            raise ImportError_("This upload can't be added to")
    else:
        batch = ImportBatch(hospital_id=hospital_id, created_by_user_id=user_id, created_by_name=user_name,
                            kind="documents", filename="files", rows=0, added=0, skipped=0, new_patients=0)
        db.add(batch)
        db.flush()
    run = Run(db=db, hospital_id=hospital_id, user_id=user_id, kind="documents", batch_id=batch.id, order=order)
    problems = json.loads(batch.problems or "[]")
    results, added = [], 0
    for item, (fname, content) in zip(items, files):
        name = services.clean_filename(fname)
        try:
            c, d, title, category = _doc_item(run, item, by)
            try:
                ctype = services.check_upload(content, name)
            except ValueError as e:
                raise Skip(str(e))
            if len(content) > services.MAX_UPLOAD_BYTES:
                raise Skip("This file is bigger than 10 MB")
            if _doc_duplicate(db, hospital_id, c.id, name, len(content)):
                raise Skip("Already brought in for this patient")
            path = services.storage.save("documents", f"{datetime.now():%Y%m%d%H%M%S%f}_{name}", content, ctype)
            db.add(Document(citizen_id=c.id, hospital_id=hospital_id, uploaded_by_user_id=user_id,
                            uploader_role="hospital_admin", category=category, title=title or name.rsplit(".", 1)[0],
                            filename=name, content_type=ctype, file_path=path, size_bytes=len(content),
                            created_date=_at_noon(d), import_batch_id=batch.id))
            added += 1
            results.append({"name": name, "ok": True})
        except Skip as e:
            results.append({"name": name, "ok": False, "reason": str(e)})
            if len(problems) < KEEP_PROBLEMS:
                problems.append({"row": name, "reason": str(e),
                                 "values": {"File": name, "Patient": str(item.get("who") or ""),
                                            "Date": str(item.get("date") or ""), "Title": str(item.get("title") or "")}})
    batch.rows += len(files)
    batch.added += added
    batch.skipped += len(files) - added
    batch.problems = json.dumps(problems, ensure_ascii=False)
    batch.filename = f"{batch.rows} file" + ("" if batch.rows == 1 else "s")
    db.commit()
    return {"id": batch.id, "added": added, "skipped": len(files) - added, "results": results,
            "batch": batch_row(batch)}


# --------------------------------------------------------------------------- #
# Telling patients, once, after a file is brought in.
# --------------------------------------------------------------------------- #
_WHAT = ((Visit, "visit", "visits"), (Disease, "diagnosis", "diagnoses"), (Prescription, "prescription", "prescriptions"),
         (Report, "lab report", "lab reports"), (Allergy, "allergy", "allergies"), (Vaccination, "vaccine", "vaccines"),
         (Surgery, "surgery", "surgeries"), (Document, "report or file", "reports and files"))


def _what_for(db: Session, batch_id: str, citizen_id: str) -> str:
    parts = []
    for M, one, many in _WHAT:
        n = db.query(M).filter(M.import_batch_id == batch_id, M.citizen_id == citizen_id).count()
        if n:
            parts.append(f"{n} {one if n == 1 else many}")
    return ", ".join(parts)


def _batch_patients(db: Session, batch: ImportBatch) -> list[Citizen]:
    ids: set[str] = set()
    for M, _, _ in _WHAT:
        ids |= {x for (x,) in db.query(M.citizen_id).filter(M.import_batch_id == batch.id).distinct()}
    ids |= {x for (x,) in db.query(HospitalPatientNumber.citizen_id).filter(HospitalPatientNumber.import_batch_id == batch.id)}
    ids |= {x for (x,) in db.query(Citizen.id).filter(Citizen.import_batch_id == batch.id)}
    out = []
    for i in sorted(ids):
        c = db.get(Citizen, i)
        u = db.get(User, c.user_id) if c else None
        if c and u and not u.deletion_requested_at:
            out.append(c)
    return out


def _message(db: Session, batch: ImportBatch, hospital: Hospital, c: Citizen, for_guardian: bool,
             outside: bool = True) -> tuple[str, str]:
    """outside: for email and SMS, which can say how to sign in; not needed in the app itself."""
    what = _what_for(db, batch.id, c.id)
    whose = f"{c.first_name}'s" if for_guardian else "your"
    if what:
        body = (f"{hospital.hospital_name} brought {whose} records from its old system into CareMyBit: {what}. "
                f"Open Records to see them. They keep their old dates and are marked \"From old records\".")
    else:
        body = (f"{hospital.hospital_name} linked {whose} patient details from its old system to CareMyBit. "
                f"Records it brings in later will appear under Records.")
    user = db.get(User, c.user_id)
    if outside and not for_guardian and user and not user.last_login and user.mobile_number:
        body += f" Sign in with your mobile number ending {user.mobile_number[-4:]} to see them."
    title = f"{hospital.hospital_name} added " + (f"{c.first_name}'s old records" if for_guardian else "your old records")
    return title, body


def notify_preview(db: Session, batch: ImportBatch, hospital: Hospital) -> dict:
    people = _batch_patients(db, batch)
    emails = sum(1 for c in people if (db.get(User, c.user_id).email or "").strip())
    sample = _message(db, batch, hospital, people[0], False)[1] if people else None
    return {"patients": len(people), "with_email": emails, "sample": sample,
            "notified_date": batch.notified_date.isoformat() if batch.notified_date else None}


def notify(db: Session, batch: ImportBatch, hospital: Hospital) -> dict:
    """One message per patient (and to whoever looks after them), in the app and by email if we have one."""
    from . import guardians
    people = _batch_patients(db, batch)
    emails = 0
    for c in people:
        targets = [(c, db.get(User, c.user_id), False)]
        for g in guardians.active_for_ward(db, c.id):
            gc = db.get(Citizen, g.guardian_citizen_id)
            if gc:
                targets.append((gc, db.get(User, gc.user_id), True))
        for _, user, for_guardian in targets:
            if not user:
                continue
            title, body = _message(db, batch, hospital, c, for_guardian, outside=False)
            db.add(Notification(user_id=user.id, title=title, message=body, category="records"))
            if user.mobile_number:
                print(f"[MOCK SMS] to ...{user.mobile_number[-4:]}: old records added")
            title, body = _message(db, batch, hospital, c, for_guardian)
            if (user.email or "").strip() and services.email.send(user.email, title, body):
                emails += 1
    batch.notified_date = _now()
    batch.notified_count = len(people)
    db.commit()
    return {"patients": len(people), "emails": emails}
