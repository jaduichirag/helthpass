"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import date, datetime

from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ----------------------------- Auth ----------------------------- #
class CitizenRegisterRequest(BaseModel):
    aadhaar_number: str = Field(min_length=12, max_length=12)
    mobile_number: str = Field(min_length=10, max_length=15)
    first_name: str
    last_name: str | None = None
    dob: date | None = None
    gender: str | None = None
    blood_group: str | None = None
    take_over: bool = False   # the number is on an old, unused account and this is my new SIM


class OTPVerifyRequest(BaseModel):
    mobile_number: str
    otp: str
    # registration token returned from /register, holds pending profile
    registration_token: str | None = None


class LoginRequest(BaseModel):
    # identifier = mobile number, healthpass id, or email
    identifier: str = Field(max_length=255)
    password: str | None = Field(default=None, max_length=128)
    otp: str | None = Field(default=None, max_length=10)
    channel: str | None = Field(default=None, max_length=10)   # "email": the code was sent to email
    dob: date | None = None   # asked for an account not used for a long time (recycled numbers)


class RequestOTPRequest(BaseModel):
    identifier: str = Field(max_length=255)
    channel: str | None = Field(default=None, max_length=10)   # "email" for patients who lost their phone


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: str
    user_id: str
    profile_id: str | None = None
    healthpass_id: str | None = None
    name: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str = Field(max_length=2048)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=2048)


class ChangePasswordRequest(BaseModel):
    old_password: str | None = Field(default=None, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


# ----------------------------- Citizen ----------------------------- #
class AddressSchema(ORMModel):
    id: str | None = None
    country: str | None = None
    state: str | None = None
    city: str | None = None
    pincode: str | None = None
    address_line1: str | None = None
    address_line2: str | None = None


class CitizenProfile(ORMModel):
    id: str
    healthpass_id: str
    aadhaar_last4: str | None = None
    first_name: str
    last_name: str | None = None
    dob: date | None = None
    gender: str | None = None
    blood_group: str | None = None
    organ_donor: bool = False
    insurance_info: str | None = None


class CitizenProfileUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    dob: date | None = None
    gender: str | None = None
    blood_group: str | None = None
    organ_donor: bool | None = None
    insurance_info: str | None = None
    address: AddressSchema | None = None


class EmergencyContactSchema(ORMModel):
    id: str | None = None
    name: str
    relationship_type: str | None = None
    mobile_number: str | None = None


class EmergencyProfile(BaseModel):
    blood_group: str | None = None
    allergies: list[str] = []
    critical_diseases: list[str] = []
    current_medications: list[str] = []
    organ_donor: bool = False
    insurance_info: str | None = None
    emergency_contacts: list[EmergencyContactSchema] = []


class FamilyMemberSchema(ORMModel):
    id: str | None = None
    member_healthpass_id: str | None = None
    name: str
    relationship_type: str
    access_granted: bool = False


# ----------------------------- Medical ----------------------------- #
class DiseaseSchema(ORMModel):
    id: str | None = None
    citizen_id: str | None = None
    disease_name: str
    diagnosis_date: date | None = None
    status: str = "active"
    notes: str | None = None
    hospital_id: str | None = None
    import_batch_id: str | None = None
    doctor_id: str | None = None


class AllergySchema(ORMModel):
    id: str | None = None
    allergen: str
    severity: str | None = None
    notes: str | None = None
    hospital_id: str | None = None
    import_batch_id: str | None = None


class PrescriptionItemSchema(ORMModel):
    id: str | None = None
    medicine_name: str
    dosage: str | None = None
    frequency: str | None = None
    duration: str | None = None
    instructions: str | None = None


class PrescriptionCreate(BaseModel):
    citizen_id: str
    diagnosis: str | None = None
    notes: str | None = None
    items: list[PrescriptionItemSchema] = []


class PrescriptionSchema(ORMModel):
    id: str
    prescription_number: str
    citizen_id: str
    doctor_id: str | None = None
    hospital_id: str | None = None
    import_batch_id: str | None = None
    diagnosis: str | None = None
    notes: str | None = None
    prescription_date: datetime
    items: list[PrescriptionItemSchema] = []


class ImplantSchema(ORMModel):
    id: str | None = None
    implant_type: str
    manufacturer: str | None = None
    serial_number: str | None = None


class SurgeryCreate(BaseModel):
    citizen_id: str
    surgery_name: str
    surgery_type: str | None = None
    department: str | None = None
    outcome: str | None = None
    notes: str | None = None
    surgery_date: datetime | None = None
    implants: list[ImplantSchema] = []


class SurgerySchema(ORMModel):
    id: str
    citizen_id: str
    surgery_name: str
    surgery_type: str | None = None
    department: str | None = None
    outcome: str | None = None
    status: str
    notes: str | None = None
    surgery_date: datetime
    hospital_id: str | None = None
    import_batch_id: str | None = None
    doctor_id: str | None = None
    implants: list[ImplantSchema] = []


class LabResultIn(BaseModel):
    test: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=60)
    unit: str | None = Field(default=None, max_length=30)
    low: float | None = None
    high: float | None = None


class RefillAnswer(BaseModel):
    action: Literal["refilled", "stopped"]
    days: int | None = Field(default=None, ge=1, le=365)


class ReportCreate(BaseModel):
    citizen_id: str
    report_type: str
    file_path: str | None = None
    results: list[LabResultIn] = Field(default_factory=list, max_length=80)


class ReportSchema(ORMModel):
    id: str
    report_number: str
    citizen_id: str
    report_type: str
    status: str
    file_path: str | None = None
    report_date: datetime
    hospital_id: str | None = None
    import_batch_id: str | None = None


class VaccinationSchema(ORMModel):
    id: str | None = None
    citizen_id: str | None = None
    vaccine_name: str
    dose_number: int | None = None
    vaccination_date: date | None = None
    next_due_date: date | None = None
    hospital_id: str | None = None
    import_batch_id: str | None = None


# ----------------------------- Certificates ----------------------------- #
class CertificateCreate(BaseModel):
    citizen_id: str
    certificate_type: str
    title: str | None = None
    details: str | None = None
    issue_date: date | None = None
    expiry_date: date | None = None


class CertificateSchema(ORMModel):
    id: str
    certificate_number: str
    citizen_id: str
    hospital_id: str | None = None
    doctor_id: str | None = None
    certificate_type: str
    title: str | None = None
    details: str | None = None
    issue_date: date | None = None
    expiry_date: date | None = None
    status: str
    qr_payload: str | None = None
    created_date: datetime


# ----------------------------- Consent / Verification ----------------------------- #
class ConsentCreate(BaseModel):
    organization_id: str | None = None
    grantee_label: str | None = None
    consent_type: str  # one_time/24h/7d/30d/permanent
    purpose: str | None = None
    scope: str | None = None


class ConsentSchema(ORMModel):
    id: str
    grantee_label: str | None = None
    organization_id: str | None = None
    consent_type: str
    purpose: str | None = None
    scope: str | None = None
    start_date: datetime
    end_date: datetime | None = None
    status: str


class VerificationRequestCreate(BaseModel):
    healthpass_id: str | None = None
    citizen_id: str | None = None
    requester_label: str | None = None
    request_type: str
    purpose: str | None = None


class VerificationRequestSchema(ORMModel):
    id: str
    citizen_id: str | None = None
    requester_label: str | None = None
    request_type: str
    purpose: str | None = None
    status: str
    created_date: datetime


class QRVerifyRequest(BaseModel):
    qr_payload: str | None = None
    certificate_number: str | None = None


class VerificationResult(BaseModel):
    result: str  # valid/invalid/expired/revoked/suspended
    certificate_number: str | None = None
    certificate_type: str | None = None
    title: str | None = None
    issuing_hospital: str | None = None
    issuing_doctor: str | None = None
    issue_date: date | None = None
    expiry_date: date | None = None
    citizen_name: str | None = None
    verified_at: datetime
    # True when the checker is not signed in: the name is masked and the type,
    # title and doctor (which can reveal a condition) are left out.
    masked: bool = False


class PatientVerifyResult(BaseModel):
    result: str
    name: str | None = None
    age: int | None = None
    gender: str | None = None
    healthpass_id: str | None = None
    healthpass_status: str | None = None


# ----------------------------- Hospital / Doctor ----------------------------- #
class HospitalRegisterRequest(BaseModel):
    hospital_name: str
    registration_number: str | None = None
    state: str | None = None
    city: str | None = None
    address: str | None = None
    contact_number: str | None = None
    email: EmailStr
    gst_number: str | None = None
    pan_number: str | None = None
    nabh_number: str | None = None
    admin_password: str = Field(min_length=10, max_length=128)


class HospitalSchema(ORMModel):
    id: str
    hospital_code: str | None = None
    hospital_name: str
    registration_number: str | None = None
    state: str | None = None
    city: str | None = None
    status: str
    email: str | None = None
    created_date: datetime


class DoctorCreate(BaseModel):
    first_name: str
    last_name: str | None = None
    registration_number: str | None = None
    specialization: str | None = None
    qualification: str | None = None
    experience: str | None = None
    email: EmailStr | None = None
    mobile: str | None = None


class DoctorSchema(ORMModel):
    id: str
    doctor_code: str | None = None
    hospital_id: str | None = None
    registration_number: str | None = None
    first_name: str
    last_name: str | None = None
    specialization: str | None = None
    qualification: str | None = None
    experience: str | None = None
    email: str | None = None
    mobile: str | None = None
    status: str
    # Only in the response to creating the doctor: shown once to the hospital admin.
    temporary_password: str | None = None


class DepartmentSchema(ORMModel):
    id: str | None = None
    department_name: str
    head_doctor: str | None = None
    location: str | None = None
    status: str = "active"


class NurseSchema(ORMModel):
    id: str | None = None
    name: str
    registration_number: str | None = None
    department: str | None = None
    mobile: str | None = None
    email: str | None = None
    shift: str | None = None
    status: str = "active"


class AppointmentSchema(ORMModel):
    id: str | None = None
    citizen_id: str
    doctor_id: str | None = None
    department: str | None = None
    scheduled_at: datetime | None = None
    status: str = "scheduled"


class PatientSearchResult(BaseModel):
    citizen_id: str
    healthpass_id: str
    name: str
    age: int | None = None
    gender: str | None = None
    looked_after_by: str | None = None   # e.g. "Ravi Patel (Father)" for a child without a phone


# ----------------------------- Admin / misc ----------------------------- #
class ApprovalAction(BaseModel):
    action: str  # approve/reject/suspend/blacklist/request_info
    reason: str | None = None


class NotificationSchema(ORMModel):
    id: str
    title: str
    message: str | None = None
    category: str | None = None
    status: str
    created_date: datetime


class AuditLogSchema(ORMModel):
    id: str
    user_id: str | None = None
    actor_role: str | None = None
    actor_name: str | None = None
    action: str
    target_citizen_id: str | None = None
    target_name: str | None = None
    ip_address: str | None = None
    created_date: datetime


class MessageResponse(BaseModel):
    message: str
    detail: str | None = None


# ----------------------------- Visits ----------------------------- #
class NoteValue(BaseModel):
    label: str = Field(max_length=200)
    value: str | None = Field(default=None, max_length=5000)


class VisitCreate(BaseModel):
    citizen_id: str
    visit_type: str = Field(default="OPD", max_length=50)
    reason: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=10000)
    visit_date: datetime | None = None
    follow_up_date: date | None = None
    appointment_id: str | None = None
    template_id: str | None = None
    note: list[NoteValue] | None = None


class ConsultVitals(BaseModel):
    bp_systolic: int | None = Field(default=None, ge=40, le=300)
    bp_diastolic: int | None = Field(default=None, ge=20, le=200)
    pulse: int | None = Field(default=None, ge=20, le=250)
    temperature_f: float | None = Field(default=None, ge=85, le=115)
    spo2: int | None = Field(default=None, ge=40, le=100)
    weight_kg: float | None = Field(default=None, gt=0, le=400)
    blood_sugar: int | None = Field(default=None, ge=10, le=1000)
    sugar_type: str | None = Field(default=None, max_length=20)


class ConsultCreate(BaseModel):
    """The whole visit in one go: complaint, vitals, diagnosis, medicines, tests, advice, follow-up."""
    citizen_id: str
    appointment_id: str | None = None
    complaint: str | None = Field(default=None, max_length=2000)
    diagnosis: str | None = Field(default=None, max_length=1000)
    vitals: ConsultVitals | None = None
    medicines: list[PrescriptionItemSchema] = Field(default_factory=list, max_length=40)
    tests: list[str] = Field(default_factory=list, max_length=40)
    advice: str | None = Field(default=None, max_length=5000)
    follow_up_date: date | None = None
    allergy_checked: bool = False   # the doctor saw the allergy warning and still wants this medicine


class VisitSchema(ORMModel):
    id: str
    citizen_id: str
    hospital_id: str | None = None
    doctor_id: str | None = None
    visit_type: str
    reason: str
    description: str | None = None
    visit_date: datetime
    follow_up_date: date | None = None
    appointment_id: str | None = None
    template_name: str | None = None
    # decorated at serialization time by the router:
    hospital_name: str | None = None
    doctor_name: str | None = None
    note: list[dict] = []


# ----------------------------- Documents ----------------------------- #
class DocumentSchema(ORMModel):
    id: str
    citizen_id: str
    hospital_id: str | None = None
    doctor_id: str | None = None
    uploader_role: str | None = None
    category: str
    title: str | None = None
    description: str | None = None
    filename: str
    content_type: str | None = None
    size_bytes: int | None = None
    created_date: datetime
    import_batch_id: str | None = None
    patient_status: str | None = None
    claimed_hospital_name: str | None = None
    review_reason: str | None = None
    reviewed_by_name: str | None = None


# ----------------------------- Timeline / full record ----------------------------- #
class TimelineEntry(BaseModel):
    kind: str          # visit/prescription/surgery/report/diagnosis/certificate/vaccination/document
    title: str
    description: str | None = None
    date: datetime
    hospital: str | None = None
    doctor: str | None = None
    ref_id: str | None = None
    # Extra labelled lines (a visit note in the hospital's format, vitals readings...).
    details: list[dict] | None = None
    printable: bool = False
    # Medicines on a prescription, for the Records page.
    items: list[dict] | None = None
    # Lab results with what each one means (lab reports).
    results: list[dict] | None = None
    # Brought in from the hospital's old system (Bring in old records).
    imported: bool = False
    # A report the patient added: self | pending | approved | rejected (with the hospital's reason).
    patient_status: str | None = None
    review_reason: str | None = None


class ActivityEntry(BaseModel):
    action: str
    actor_name: str | None = None
    patient_name: str | None = None
    patient_healthpass_id: str | None = None
    actor_role: str | None = None
    date: datetime


# ----------------------------- Family ----------------------------- #
RELATIONSHIPS = [
    "Father", "Mother", "Grandfather", "Grandmother", "Husband", "Wife",
    "Son", "Daughter", "Brother", "Sister", "Guardian", "Other",
]
SHARE_SCOPES = ["none", "emergency", "summary", "full"]


class FamilyAddRequest(BaseModel):
    aadhaar_number: str = Field(min_length=12, max_length=12)
    relationship: str
    name: str | None = None
    shared_scope: str = "none"  # how much of MY data this relative may see
    share_history: bool = False  # doctors treating them may see the names of my long-term conditions


class FamilyAccessUpdate(BaseModel):
    shared_scope: str  # none/emergency/summary/full
    share_history: bool | None = None


class FamilyMemberOut(BaseModel):
    id: str
    name: str
    relationship: str
    member_healthpass_id: str | None = None
    linked: bool = False           # true if relative has a CareMyBit account
    shared_scope: str = "none"     # what I share with them
    share_history: bool = False


class SharedWithMe(BaseModel):
    link_id: str
    owner_name: str
    owner_healthpass_id: str
    relationship: str              # how the owner labelled me
    shared_scope: str


class FamilyHistoryEntry(BaseModel):
    id: str | None = None
    relation: str
    condition: str
    status: str = "living"
    notes: str | None = None
    created_date: datetime | None = None


# ----------------------------- Hospital staff ----------------------------- #
class StaffCreate(BaseModel):
    role: str = Field(pattern="^(nurse|receptionist)$")
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    email: EmailStr
    mobile: str | None = Field(default=None, max_length=15)
    department: str | None = Field(default=None, max_length=200)
    shift: str | None = Field(default=None, max_length=50)
    registration_number: str | None = Field(default=None, max_length=100)


class StaffSchema(ORMModel):
    id: str
    role: str
    first_name: str
    last_name: str | None = None
    email: str | None = None
    mobile: str | None = None
    department: str | None = None
    shift: str | None = None
    registration_number: str | None = None
    status: str
    temporary_password: str | None = None


class VisitingInvite(BaseModel):
    doctor_code: str = Field(min_length=3, max_length=50)
    registration_number: str = Field(min_length=1, max_length=100)
    schedule: str | None = Field(default=None, max_length=200)


class SwitchHospital(BaseModel):
    hospital_id: str


# ----------------------------- Appointment queue ----------------------------- #
class AppointmentCreate(BaseModel):
    citizen_id: str
    doctor_id: str | None = None
    department: str | None = Field(default=None, max_length=100)
    scheduled_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=255)
    walk_in: bool = False


class AppointmentUpdate(BaseModel):
    doctor_id: str | None = None
    department: str | None = Field(default=None, max_length=100)
    scheduled_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)


class AppointmentStatus(BaseModel):
    action: str = Field(pattern="^(check_in|start|complete|cancel|no_show|reopen)$")
    note: str | None = Field(default=None, max_length=500)


# ----------------------------- Clinical additions ----------------------------- #
class VitalsCreate(BaseModel):
    citizen_id: str
    appointment_id: str | None = None
    bp_systolic: int | None = Field(default=None, ge=40, le=300)
    bp_diastolic: int | None = Field(default=None, ge=20, le=200)
    pulse: int | None = Field(default=None, ge=20, le=250)
    temperature_f: float | None = Field(default=None, ge=85, le=115)
    spo2: int | None = Field(default=None, ge=40, le=100)
    resp_rate: int | None = Field(default=None, ge=4, le=80)
    weight_kg: float | None = Field(default=None, gt=0, le=400)
    height_cm: float | None = Field(default=None, gt=20, le=260)
    blood_sugar: int | None = Field(default=None, ge=10, le=1000)
    sugar_type: str | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=2000)


class VitalsSchema(ORMModel):
    id: str
    recorded_at: datetime
    recorded_by_name: str | None = None
    bp_systolic: int | None = None
    bp_diastolic: int | None = None
    pulse: int | None = None
    temperature_f: float | None = None
    spo2: int | None = None
    resp_rate: int | None = None
    weight_kg: float | None = None
    height_cm: float | None = None
    blood_sugar: int | None = None
    sugar_type: str | None = None
    notes: str | None = None
    hospital_id: str | None = None


class AdmissionCreate(BaseModel):
    citizen_id: str
    reason: str = Field(min_length=1, max_length=255)
    ward: str | None = Field(default=None, max_length=100)
    bed: str | None = Field(default=None, max_length=50)
    admitted_at: datetime | None = None
    doctor_id: str | None = None
    bed_id: str | None = None


class DischargeBody(BaseModel):
    discharge_condition: str | None = Field(default=None, max_length=100)
    discharge_summary: str = Field(min_length=1, max_length=20000)
    discharge_advice: str | None = Field(default=None, max_length=5000)
    warning_signs: str | None = Field(default=None, max_length=2000)
    follow_up_date: date | None = None


class AdmissionSchema(ORMModel):
    id: str
    citizen_id: str
    hospital_id: str | None = None
    doctor_id: str | None = None
    admitted_at: datetime
    ward: str | None = None
    bed: str | None = None
    bed_id: str | None = None
    reason: str
    status: str
    discharged_at: datetime | None = None
    discharge_condition: str | None = None
    discharge_summary: str | None = None
    discharge_advice: str | None = None
    follow_up_date: date | None = None


class ReferralCreate(BaseModel):
    citizen_id: str
    to_hospital_id: str | None = None
    to_name: str | None = Field(default=None, max_length=255)
    to_department: str | None = Field(default=None, max_length=200)
    to_doctor: str | None = Field(default=None, max_length=200)
    reason: str = Field(min_length=1, max_length=5000)
    urgency: str = Field(default="routine", pattern="^(routine|urgent|emergency)$")


class ReferralSchema(ORMModel):
    id: str
    citizen_id: str
    hospital_id: str | None = None
    doctor_id: str | None = None
    to_hospital_id: str | None = None
    to_name: str
    to_department: str | None = None
    to_doctor: str | None = None
    reason: str
    urgency: str
    status: str
    created_date: datetime


class TemplateField(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    type: str = Field(default="textarea", pattern="^(text|textarea|number|select|checkbox|date)$")
    options: list[str] | None = None
    unit: str | None = Field(default=None, max_length=20)
    required: bool = False
    hint: str | None = Field(default=None, max_length=200)


class NoteTemplateBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    department: str | None = Field(default=None, max_length=200)
    fields: list[TemplateField] = Field(min_length=1, max_length=40)
    is_default: bool = False
