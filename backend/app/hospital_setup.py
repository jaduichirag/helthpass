"""Each hospital's own setup: which features it uses, and what each staff role may do.

A one-doctor clinic has no TV screen, nurses or in-patient ward, and its doctor also
does reception and billing; a big hospital splits the work. The hospital admin picks
a template (solo doctor, doctor + reception, small hospital, full hospital) and can
then turn features on or off and tick what doctors, nurses and reception may do.

Some rules are fixed and can't be changed here: only doctors and nurses see medical
records, only doctors prescribe, and only the hospital admin manages staff and setup.
A hospital that never opened its setup gets the "full" template: everything works as before.
"""
from __future__ import annotations

import json

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from .database import get_db
from .deps import HOSPITAL_ROLES, CurrentUser, get_current_user, staff_hospital
from .models import Hospital

STAFF_ROLES = ("doctor", "nurse", "receptionist")

# key, label, what it covers
FEATURES = [
    ("billing", "Billing", "Bills, payments, receipts, day totals and the price list"),
    ("insurance", "Insurance claims", "Cashless approvals and claims with insurance companies"),
    ("tv", "TV screens", "Token numbers on a waiting-room TV"),
    ("inpatients", "In-patients", "Admit, beds and discharge"),
    ("referrals", "Referrals", "Send patients to other hospitals and receive them"),
    ("scans", "Scans (DICOM)", "Upload and view CT, MRI and X-ray images"),
    ("note_formats", "Visit-note formats", "Your own designs for visit notes"),
    ("api", "API access", "API keys and FHIR for other hospital software"),
]
FEATURE_KEYS = [k for k, _, _ in FEATURES]

# key, label, feature it belongs to (None: always there)
PERMS = [
    ("queue.manage", "Book appointments, add walk-ins, check in and change the queue", None),
    ("patients.register", "Register new patients", None),
    ("records.vitals", "Record vitals (BP, pulse, sugar, weight)", None),
    ("beds.manage", "Give beds, move patients between beds, mark beds clean", "inpatients"),
    ("billing.make", "Make bills, take payments, see day totals", "billing"),
    ("billing.refund", "Give refunds", "billing"),
    ("prices.edit", "Change the price list", "billing"),
    ("insurance.claims", "Insurance desk: ask insurers for approval and send claims", "insurance"),
    ("records.approve", "Approve or reject reports patients say came from this hospital", None),
]
PERM_KEYS = [k for k, _, _ in PERMS]

# Fixed by CareMyBit for patients' safety and privacy.
LOCKED = [
    ("See patients' medical records", "Doctors and nurses (with the patient's consent for other hospitals' records)"),
    ("Write visit notes, upload reports and scans", "Doctors and nurses"),
    ("Prescriptions, diagnoses, admissions, surgeries and certificates", "Doctors"),
    ("Staff, hospital setup, TV screens and API keys", "Hospital admin"),
]

_DEFAULT_PERMS = {
    "doctor": ["queue.manage", "patients.register", "records.vitals", "beds.manage", "records.approve"],
    "nurse": ["queue.manage", "patients.register", "records.vitals", "beds.manage"],
    "receptionist": ["queue.manage", "patients.register", "billing.make", "beds.manage", "insurance.claims"],
}
_ALL_ON = {k: True for k in FEATURE_KEYS}

TEMPLATES = {
    "solo": {
        "label": "One doctor", "who": "A doctor working alone",
        "about": "The doctor does everything: queue, vitals, notes, bills and prices. No TV, nurses or ward.",
        "features": {**_ALL_ON, "tv": False, "inpatients": False, "scans": False, "api": False},
        "perms": {**_DEFAULT_PERMS, "doctor": PERM_KEYS[:]},
    },
    "clinic": {
        "label": "Doctor + reception", "who": "One or a few doctors with a receptionist",
        "about": "Reception runs the queue, takes vitals and bills; doctors see patients. No TV or ward.",
        "features": {**_ALL_ON, "tv": False, "inpatients": False, "scans": False, "api": False},
        "perms": {**_DEFAULT_PERMS, "receptionist": ["queue.manage", "patients.register", "records.vitals", "billing.make", "beds.manage",
                                                    "insurance.claims"]},
    },
    "small": {
        "label": "Small hospital", "who": "Doctors, nurses and reception",
        "about": "Nurses take vitals, reception bills, doctors treat. TV screens and a ward if you have them.",
        "features": {**_ALL_ON, "api": False},
        "perms": {k: v[:] for k, v in _DEFAULT_PERMS.items()},
    },
    "full": {
        "label": "Full hospital", "who": "Departments, wards, scans and other software",
        "about": "Everything on, including API access for your lab or hospital software.",
        "features": dict(_ALL_ON),
        "perms": {k: v[:] for k, v in _DEFAULT_PERMS.items()},
    },
}


def get(hospital: Hospital) -> dict:
    """The hospital's setup, filled in from the full template for anything missing."""
    try:
        saved = json.loads(hospital.setup) if hospital.setup else {}
    except ValueError:
        saved = {}
    base = TEMPLATES["full"]
    features = {k: bool(saved.get("features", {}).get(k, base["features"][k])) for k in FEATURE_KEYS}
    sp = {r: list(v) for r, v in (saved.get("perms") or {}).items()}
    if saved and saved.get("v", 1) < 2:
        # Saved before the insurance desk existed: whoever bills also handles insurance.
        for r, v in sp.items():
            if "billing.make" in v and "insurance.claims" not in v:
                v.append("insurance.claims")
    if saved and saved.get("v", 1) < 3 and "doctor" in sp and "records.approve" not in sp["doctor"]:
        # Saved before patients could send reports for approval: doctors may approve, as by default.
        sp["doctor"].append("records.approve")
    perms = {r: [p for p in PERM_KEYS if p in (sp[r] if r in sp else base["perms"][r])] for r in STAFF_ROLES}
    return {"template": saved.get("template") or ("full" if not saved else "custom"), "features": features, "perms": perms}


def save(hospital: Hospital, template: str | None, features: dict, perms: dict) -> dict:
    clean = {
        "v": 3,
        "template": template if template in TEMPLATES or template == "custom" else "custom",
        "features": {k: bool(features.get(k, True)) for k in FEATURE_KEYS},
        "perms": {r: [p for p in PERM_KEYS if p in (perms.get(r) or [])] for r in STAFF_ROLES},
    }
    hospital.setup = json.dumps(clean)
    return get(hospital)


def feature_on(hospital: Hospital | None, key: str) -> bool:
    return bool(hospital) and get(hospital)["features"].get(key, True)


def can(hospital: Hospital | None, role: str, perm: str) -> bool:
    """May this role do this here? The hospital admin always may (if the feature is on)."""
    if not hospital:
        return False
    s = get(hospital)
    feat = next((f for k, _, f in PERMS if k == perm), None)
    if feat and not s["features"].get(feat, True):
        return False
    if role == "hospital_admin":
        return True
    return perm in s["perms"].get(role, [])


def my_perms(hospital: Hospital | None, role: str) -> list[str]:
    return [p for p in PERM_KEYS if can(hospital, role, p)]


FEATURE_OFF = "{label} is turned off for this hospital. The hospital admin can turn it on under Hospital setup."
NOT_ALLOWED = "Your hospital hasn't allowed your role to do this. Ask your hospital admin (Hospital setup)."


def needs_feature(key: str):
    """Router/endpoint guard: the feature must be on at the user's hospital (staff only)."""
    label = next(l for k, l, _ in FEATURES if k == key)

    def guard(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
        if current.role not in HOSPITAL_ROLES:
            return
        hospital, _ = staff_hospital(db, current.id)
        if hospital and not feature_on(hospital, key):
            raise HTTPException(status.HTTP_403_FORBIDDEN, FEATURE_OFF.format(label=label))
    return guard


def allowed(perm: str):
    """Endpoint guard: hospital staff whose role the hospital lets do this."""
    feat = next((f for k, _, f in PERMS if k == perm), None)

    def guard(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)) -> CurrentUser:
        if current.role not in HOSPITAL_ROLES:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Hospital staff account required")
        hospital, _ = staff_hospital(db, current.id)
        if not hospital:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Hospital not found for this user")
        if feat and not feature_on(hospital, feat):
            label = next(l for k, l, _ in FEATURES if k == feat)
            raise HTTPException(status.HTTP_403_FORBIDDEN, FEATURE_OFF.format(label=label))
        if not can(hospital, current.role, perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_ALLOWED)
        return current
    return guard
