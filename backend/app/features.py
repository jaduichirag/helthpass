"""Feature catalog + route→feature map for admin-controlled RBAC toggles
(SRS 16 Access Control Matrix, 74 Role Management, 157 Permission Matrix).

The admin can enable/disable each feature for the role(s) that use it. Toggles
are stored in the `feature_toggles` table; a missing row means ENABLED (default
on). The `admin` role always bypasses enforcement so it can never lock itself out.
"""
import re

# key, human label, module/role group, roles it applies to
FEATURE_CATALOG = [
    # Citizen
    {"key": "citizen.health_card", "label": "Download health card (PDF)", "module": "Citizen", "roles": ["citizen"]},
    {"key": "citizen.timeline", "label": "View medical history timeline", "module": "Citizen", "roles": ["citizen"]},
    {"key": "citizen.documents", "label": "View / download own documents", "module": "Citizen", "roles": ["citizen"]},
    {"key": "citizen.prescription_pdf", "label": "Download prescription PDF", "module": "Citizen", "roles": ["citizen"]},
    {"key": "citizen.consent", "label": "Grant consent to organizations", "module": "Citizen", "roles": ["citizen"]},
    {"key": "citizen.family", "label": "Family management & sharing", "module": "Citizen", "roles": ["citizen"]},
    # Hospital / Doctor
    {"key": "hospital.register_patient", "label": "Register patients", "module": "Hospital & Doctor", "roles": ["hospital_admin", "doctor", "nurse"]},
    {"key": "hospital.create_prescription", "label": "Create prescriptions", "module": "Hospital & Doctor", "roles": ["doctor", "hospital_admin"]},
    {"key": "hospital.create_surgery", "label": "Record surgeries", "module": "Hospital & Doctor", "roles": ["doctor", "hospital_admin"]},
    {"key": "hospital.generate_certificate", "label": "Generate certificates", "module": "Hospital & Doctor", "roles": ["doctor", "hospital_admin"]},
    {"key": "hospital.upload_document", "label": "Upload patient documents", "module": "Hospital & Doctor", "roles": ["hospital_admin", "doctor", "nurse"]},
    {"key": "hospital.record_visit", "label": "Record patient visits", "module": "Hospital & Doctor", "roles": ["hospital_admin", "doctor", "nurse"]},
    {"key": "hospital.manage_doctors", "label": "Add / manage doctors", "module": "Hospital & Doctor", "roles": ["hospital_admin"]},
    # Verifier
    {"key": "verifier.verify_certificate", "label": "Verify certificates / QR", "module": "Verifier", "roles": ["verifier"]},
    {"key": "verifier.verify_patient", "label": "Verify patient identity", "module": "Verifier", "roles": ["verifier"]},
    {"key": "verifier.request_access", "label": "Request access from citizens", "module": "Verifier", "roles": ["verifier"]},
    {"key": "verifier.full_record", "label": "View full record (with consent)", "module": "Verifier", "roles": ["verifier"]},
]

FEATURE_KEYS = {f["key"] for f in FEATURE_CATALOG}

# (HTTP method, path regex, feature key, applicable roles)
_ROUTE_FEATURES = [
    ("GET", r"^/api/v1/citizens/health-card$", "citizen.health_card", {"citizen"}),
    ("GET", r"^/api/v1/citizens/timeline$", "citizen.timeline", {"citizen"}),
    ("GET", r"^/api/v1/documents$", "citizen.documents", {"citizen"}),
    ("GET", r"^/api/v1/documents/[^/]+/download$", "citizen.documents", {"citizen"}),
    ("GET", r"^/api/v1/prescriptions/[^/]+/pdf$", "citizen.prescription_pdf", {"citizen"}),
    ("POST", r"^/api/v1/consents$", "citizen.consent", {"citizen"}),
    ("POST", r"^/api/v1/family$", "citizen.family", {"citizen"}),
    ("POST", r"^/api/v1/hospitals/patients/register$", "hospital.register_patient", {"hospital_admin", "doctor", "nurse"}),
    ("POST", r"^/api/v1/hospitals/prescriptions$", "hospital.create_prescription", {"doctor", "hospital_admin"}),
    ("POST", r"^/api/v1/hospitals/surgeries$", "hospital.create_surgery", {"doctor", "hospital_admin"}),
    ("POST", r"^/api/v1/hospitals/certificates$", "hospital.generate_certificate", {"doctor", "hospital_admin"}),
    ("POST", r"^/api/v1/documents$", "hospital.upload_document", {"hospital_admin", "doctor", "nurse"}),
    ("POST", r"^/api/v1/visits$", "hospital.record_visit", {"hospital_admin", "doctor", "nurse"}),
    ("POST", r"^/api/v1/hospitals/doctors$", "hospital.manage_doctors", {"hospital_admin"}),
    ("POST", r"^/api/v1/verify/certificate$", "verifier.verify_certificate", {"verifier"}),
    ("POST", r"^/api/v1/verify/qr$", "verifier.verify_certificate", {"verifier"}),
    ("POST", r"^/api/v1/verify/patient$", "verifier.verify_patient", {"verifier"}),
    ("POST", r"^/api/v1/verifications/request$", "verifier.request_access", {"verifier"}),
    ("GET", r"^/api/v1/verify/patient/[^/]+/full$", "verifier.full_record", {"verifier"}),
]

_COMPILED = [(m, re.compile(p), k, roles) for (m, p, k, roles) in _ROUTE_FEATURES]


def match_feature(method: str, path: str, role: str | None) -> str | None:
    """Return the feature key gating this (method, path) for the given role."""
    if not role:
        return None
    for m, rx, key, roles in _COMPILED:
        if m == method and role in roles and rx.match(path):
            return key
    return None
