"""SQLAlchemy ORM models for CareMyBit (Phase-1 MVP core tables).

Maps to SRS Part 7 (Database Design). UUID primary keys are stored as strings
so the schema is portable between SQLite (local) and PostgreSQL (production).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Identity / RBAC
# --------------------------------------------------------------------------- #
class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_type: Mapped[str] = mapped_column(String(50), index=True)
    mobile_number: Mapped[str | None] = mapped_column(String(15), index=True)
    email: Mapped[str | None] = mapped_column(String(255), index=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active")
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_login: Mapped[datetime | None] = mapped_column(DateTime)
    # Bumped to end every session of this user (password change, "sign out
    # everywhere", suspension). Tokens carry the version they were issued with.
    token_version: Mapped[int | None] = mapped_column(Integer, default=0)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Citizen asked to delete the account; it is erased 30 days later unless cancelled.
    deletion_requested_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Settings that follow the person to every device: the app language, and small
    # screen choices such as the getting-started checklist (JSON, see /account/preferences).
    language: Mapped[str | None] = mapped_column(String(5))
    ui_prefs: Mapped[str | None] = mapped_column(Text)


class OtpCode(Base):
    """One-time codes waiting to be typed in. Kept in the database (not in memory) so a
    restart or a second server never loses a code; only a keyed hash is stored."""
    __tablename__ = "otp_codes"
    identifier: Mapped[str] = mapped_column(String(120), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class RevokedToken(Base):
    """Single tokens ended by logout or refresh rotation, kept until they expire."""
    __tablename__ = "revoked_tokens"
    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    role_name: Mapped[str] = mapped_column(String(100), unique=True)


class Permission(Base):
    __tablename__ = "permissions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    permission_name: Mapped[str] = mapped_column(String(255), unique=True)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id"))
    permission_id: Mapped[str] = mapped_column(ForeignKey("permissions.id"))


class FeatureToggle(Base):
    """Admin-controlled on/off switch for a platform feature (SRS 74, 157)."""
    __tablename__ = "feature_toggles"
    feature_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class AppMeta(Base):
    """Small key/value store for operational markers (e.g. last data reset)."""
    __tablename__ = "app_meta"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


# --------------------------------------------------------------------------- #
# Citizen master data
# --------------------------------------------------------------------------- #
class Citizen(Base):
    __tablename__ = "citizens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    healthpass_id: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    aadhaar_encrypted: Mapped[str | None] = mapped_column(Text)
    aadhaar_last4: Mapped[str | None] = mapped_column(String(4))
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    dob: Mapped[datetime | None] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String(20))
    blood_group: Mapped[str | None] = mapped_column(String(10))
    organ_donor: Mapped[bool] = mapped_column(Boolean, default=False)
    insurance_info: Mapped[str | None] = mapped_column(Text)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # Set when the record came in with "Bring in old records" (an ImportBatch): no notification
    # was sent, the app shows "From old records", and Undo removes it.
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)

    user: Mapped[User] = relationship()


class CitizenPhoto(Base):
    """The patient's own photo for the health card and the hospital desk: a JPEG
    re-drawn by the server (no metadata), at most 480 x 600 px."""
    __tablename__ = "citizen_photos"
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), primary_key=True)
    jpeg: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Address(Base):
    __tablename__ = "addresses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    country: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    pincode: Mapped[str | None] = mapped_column(String(20))
    address_line1: Mapped[str | None] = mapped_column(Text)
    address_line2: Mapped[str | None] = mapped_column(Text)


class EmergencyContact(Base):
    __tablename__ = "emergency_contacts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    relationship_type: Mapped[str | None] = mapped_column(String(50))
    mobile_number: Mapped[str | None] = mapped_column(String(15))


class FamilyMember(Base):
    """A family link owned by `citizen_id`. If the relative is a registered
    CareMyBit citizen, `member_citizen_id` is set. `shared_scope` controls how
    much of the OWNER's data this relative may view (none/emergency/summary/full)."""
    __tablename__ = "family_members"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    member_citizen_id: Mapped[str | None] = mapped_column(ForeignKey("citizens.id"), index=True)
    member_healthpass_id: Mapped[str | None] = mapped_column(String(50))
    member_aadhaar_last4: Mapped[str | None] = mapped_column(String(4))
    name: Mapped[str] = mapped_column(String(200))
    relationship_type: Mapped[str] = mapped_column(String(50))
    shared_scope: Mapped[str] = mapped_column(String(20), default="none")
    access_granted: Mapped[bool] = mapped_column(Boolean, default=False)
    # The owner lets doctors treating this relative see the NAMES of the owner's
    # long-term conditions, as family medical history. Nothing else.
    share_history: Mapped[bool | None] = mapped_column(Boolean, default=False)


class Guardianship(Base):
    """`guardian_citizen_id` looks after `ward_citizen_id`: a child, or an elder
    without a phone. The guardian can open the ward's records and receives their
    OTPs while the ward has no phone of their own. Under 18 only the guardian can
    end it; from 18, once the ward has their own phone, the ward decides to stay
    connected (the link becomes an ordinary family connection) or to leave."""
    __tablename__ = "guardianships"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    ward_citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    guardian_citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    relationship_type: Mapped[str] = mapped_column(String(50))  # what the ward is to the guardian: Son, Mother...
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | ended
    ended_reason: Mapped[str | None] = mapped_column(String(50))
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    ended_date: Mapped[datetime | None] = mapped_column(DateTime)


class FamilyHistory(Base):
    """Self-reported family / hereditary medical history."""
    __tablename__ = "family_history"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    relation: Mapped[str] = mapped_column(String(50))
    condition: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="living")
    notes: Mapped[str | None] = mapped_column(Text)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


# --------------------------------------------------------------------------- #
# Hospitals / Doctors / Departments
# --------------------------------------------------------------------------- #
class Hospital(Base):
    __tablename__ = "hospitals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_code: Mapped[str | None] = mapped_column(String(50), unique=True, index=True)
    hospital_name: Mapped[str] = mapped_column(String(255))
    registration_number: Mapped[str | None] = mapped_column(String(100))
    gst_number: Mapped[str | None] = mapped_column(String(100))
    pan_number: Mapped[str | None] = mapped_column(String(100))
    nabh_number: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    address: Mapped[str | None] = mapped_column(Text)
    contact_number: Mapped[str | None] = mapped_column(String(15))
    email: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(50), default="pending")
    admin_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    # How long a patient's records are kept after they ask to delete their account:
    # 30d | 6m | 1y | 5y | never. The longest among the patient's hospitals applies.
    record_retention: Mapped[str | None] = mapped_column(String(10))
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # SHA-256 of the secret in the waiting-room screen's link; empty when the screen is off.
    display_key_hash: Mapped[str | None] = mapped_column(String(64))
    # Features on/off and what each staff role may do (JSON; see hospital_setup.py).
    setup: Mapped[str | None] = mapped_column(Text)
    # Branding: a small PNG logo (base64, re-drawn on upload), colour and print lines.
    logo_png: Mapped[str | None] = mapped_column(Text)
    brand_color: Mapped[str | None] = mapped_column(String(7))
    tagline: Mapped[str | None] = mapped_column(String(120))
    website: Mapped[str | None] = mapped_column(String(120))
    print_footer: Mapped[str | None] = mapped_column(String(240))


class HospitalDocument(Base):
    __tablename__ = "hospital_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    document_type: Mapped[str] = mapped_column(String(100))
    file_path: Mapped[str | None] = mapped_column(Text)
    uploaded_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    department_name: Mapped[str] = mapped_column(String(200))
    head_doctor: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(50), default="active")


class Doctor(Base):
    __tablename__ = "doctors"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"), index=True)
    doctor_code: Mapped[str | None] = mapped_column(String(50), unique=True, index=True)
    registration_number: Mapped[str | None] = mapped_column(String(100))
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    specialization: Mapped[str | None] = mapped_column(String(100))
    qualification: Mapped[str | None] = mapped_column(String(200))
    experience: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    mobile: Mapped[str | None] = mapped_column(String(15))
    status: Mapped[str] = mapped_column(String(50), default="pending")
    # The hospital a visiting doctor is working at right now (None = home hospital).
    active_hospital_id: Mapped[str | None] = mapped_column(String(36))


class DoctorAffiliation(Base):
    """A verified doctor also working at another hospital (visiting consultant).
    The hospital invites by doctor code; the doctor accepts before it is active."""
    __tablename__ = "doctor_affiliations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"), index=True)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    schedule: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="invited")  # invited/active/declined/ended
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime)


class StaffMember(Base):
    """Hospital staff other than doctors, with their own login: nurses and receptionists."""
    __tablename__ = "staff_members"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    role: Mapped[str] = mapped_column(String(30))  # nurse / receptionist
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    department: Mapped[str | None] = mapped_column(String(200))
    shift: Mapped[str | None] = mapped_column(String(50))
    registration_number: Mapped[str | None] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(255))
    mobile: Mapped[str | None] = mapped_column(String(15))
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Nurse(Base):
    __tablename__ = "nurses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    registration_number: Mapped[str | None] = mapped_column(String(100))
    department: Mapped[str | None] = mapped_column(String(200))
    mobile: Mapped[str | None] = mapped_column(String(15))
    email: Mapped[str | None] = mapped_column(String(255))
    shift: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(50), default="active")


# --------------------------------------------------------------------------- #
# Medical data
# --------------------------------------------------------------------------- #
class Disease(Base):
    __tablename__ = "diseases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    doctor_id: Mapped[str | None] = mapped_column(ForeignKey("doctors.id"))
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    disease_name: Mapped[str] = mapped_column(String(255))
    diagnosis_date: Mapped[datetime | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(50), default="active")
    notes: Mapped[str | None] = mapped_column(Text)
    # Set when the record came in with "Bring in old records" (an ImportBatch): no notification
    # was sent, the app shows "From old records", and Undo removes it.
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)


class Allergy(Base):
    __tablename__ = "allergies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    allergen: Mapped[str] = mapped_column(String(255))
    severity: Mapped[str | None] = mapped_column(String(50))
    notes: Mapped[str | None] = mapped_column(Text)
    # Added later: set when a hospital records the allergy (NULL = entered by the citizen).
    hospital_id: Mapped[str | None] = mapped_column(String(36))
    # Set when the record came in with "Bring in old records" (an ImportBatch): no notification
    # was sent, the app shows "From old records", and Undo removes it.
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)


class Prescription(Base):
    __tablename__ = "prescriptions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    prescription_number: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    doctor_id: Mapped[str | None] = mapped_column(ForeignKey("doctors.id"))
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    diagnosis: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    prescription_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # Set when the record came in with "Bring in old records" (an ImportBatch): no notification
    # was sent, the app shows "From old records", and Undo removes it.
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)
    items: Mapped[list[PrescriptionItem]] = relationship(
        back_populates="prescription", cascade="all, delete-orphan"
    )


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    prescription_id: Mapped[str] = mapped_column(ForeignKey("prescriptions.id"), index=True)
    medicine_name: Mapped[str] = mapped_column(String(255))
    dosage: Mapped[str | None] = mapped_column(String(100))
    frequency: Mapped[str | None] = mapped_column(String(100))
    duration: Mapped[str | None] = mapped_column(String(100))
    instructions: Mapped[str | None] = mapped_column(Text)
    prescription: Mapped[Prescription] = relationship(back_populates="items")


class Surgery(Base):
    __tablename__ = "surgeries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    doctor_id: Mapped[str | None] = mapped_column(ForeignKey("doctors.id"))
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    surgery_name: Mapped[str] = mapped_column(String(255))
    surgery_type: Mapped[str | None] = mapped_column(String(100))
    department: Mapped[str | None] = mapped_column(String(100))
    outcome: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(50), default="completed")
    notes: Mapped[str | None] = mapped_column(Text)
    surgery_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # Set when the record came in with "Bring in old records" (an ImportBatch): no notification
    # was sent, the app shows "From old records", and Undo removes it.
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)
    implants: Mapped[list[Implant]] = relationship(
        back_populates="surgery", cascade="all, delete-orphan"
    )


class Implant(Base):
    __tablename__ = "implants"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    surgery_id: Mapped[str] = mapped_column(ForeignKey("surgeries.id"), index=True)
    implant_type: Mapped[str] = mapped_column(String(255))
    manufacturer: Mapped[str | None] = mapped_column(String(255))
    serial_number: Mapped[str | None] = mapped_column(String(255))
    surgery: Mapped[Surgery] = relationship(back_populates="implants")


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    report_number: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    doctor_id: Mapped[str | None] = mapped_column(ForeignKey("doctors.id"))
    report_type: Mapped[str] = mapped_column(String(100))
    file_path: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(50), default="final")
    report_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # Set when the record came in with "Bring in old records" (an ImportBatch): no notification
    # was sent, the app shows "From old records", and Undo removes it.
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)


class LabResult(Base):
    """One line on a lab report: test, value, unit and the lab's normal range."""
    __tablename__ = "lab_results"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    report_id: Mapped[str] = mapped_column(ForeignKey("reports.id"), index=True)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    test_name: Mapped[str] = mapped_column(String(120))
    value: Mapped[str] = mapped_column(String(60))
    unit: Mapped[str | None] = mapped_column(String(30))
    ref_low: Mapped[float | None] = mapped_column(Float)
    ref_high: Mapped[float | None] = mapped_column(Float)
    sort: Mapped[int] = mapped_column(Integer, default=0)


class MedicineRefill(Base):
    """The patient's answer to a refill reminder: bought more (until when), or the doctor stopped it."""
    __tablename__ = "medicine_refills"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    prescription_item_id: Mapped[str] = mapped_column(String(36), index=True, unique=True)
    until: Mapped[date | None] = mapped_column(Date)
    stopped: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Vaccination(Base):
    __tablename__ = "vaccinations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    vaccine_name: Mapped[str] = mapped_column(String(255))
    dose_number: Mapped[int | None] = mapped_column(Integer)
    vaccination_date: Mapped[datetime | None] = mapped_column(Date)
    next_due_date: Mapped[datetime | None] = mapped_column(Date)
    # Set when the record came in with "Bring in old records" (an ImportBatch): no notification
    # was sent, the app shows "From old records", and Undo removes it.
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)


# --------------------------------------------------------------------------- #
# Certificates + verification
# --------------------------------------------------------------------------- #
class Certificate(Base):
    __tablename__ = "certificates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    certificate_number: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    doctor_id: Mapped[str | None] = mapped_column(ForeignKey("doctors.id"))
    certificate_type: Mapped[str] = mapped_column(String(100))
    title: Mapped[str | None] = mapped_column(String(255))
    details: Mapped[str | None] = mapped_column(Text)
    issue_date: Mapped[datetime | None] = mapped_column(Date)
    expiry_date: Mapped[datetime | None] = mapped_column(Date)
    signature: Mapped[str | None] = mapped_column(Text)
    qr_payload: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(50), default="issued")
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Organization(Base):
    """Verifier organizations: airports, insurers, employers, universities, govt."""
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255))
    org_type: Mapped[str] = mapped_column(String(100))
    registration_number: Mapped[str | None] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(255))
    mobile: Mapped[str | None] = mapped_column(String(15))
    address: Mapped[str | None] = mapped_column(Text)
    authorized_representative: Mapped[str | None] = mapped_column(String(200))
    admin_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(50), default="pending")


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"))
    grantee_label: Mapped[str | None] = mapped_column(String(255))
    consent_type: Mapped[str] = mapped_column(String(50))
    purpose: Mapped[str | None] = mapped_column(String(255))
    scope: Mapped[str | None] = mapped_column(String(255))
    start_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    end_date: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(50), default="active")


class VerificationRequest(Base):
    __tablename__ = "verification_requests"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str | None] = mapped_column(ForeignKey("citizens.id"), index=True)
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"))
    requester_label: Mapped[str | None] = mapped_column(String(255))
    request_type: Mapped[str] = mapped_column(String(100))
    purpose: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(50), default="pending")
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


class VerificationLog(Base):
    __tablename__ = "verification_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    request_id: Mapped[str | None] = mapped_column(ForeignKey("verification_requests.id"))
    certificate_id: Mapped[str | None] = mapped_column(ForeignKey("certificates.id"))
    organization_label: Mapped[str | None] = mapped_column(String(255))
    verifier_user_id: Mapped[str | None] = mapped_column(String(36))
    certificate_type: Mapped[str | None] = mapped_column(String(100))
    result: Mapped[str] = mapped_column(String(50))
    ip_address: Mapped[str | None] = mapped_column(String(100))
    verification_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


# --------------------------------------------------------------------------- #
# Security / system
# --------------------------------------------------------------------------- #
class Appointment(Base):
    __tablename__ = "appointments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    doctor_id: Mapped[str | None] = mapped_column(ForeignKey("doctors.id"))
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    department: Mapped[str | None] = mapped_column(String(100))
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(50), default="scheduled")
    # Queue: scheduled -> waiting (checked in, has a token) -> in_consultation -> completed;
    # or cancelled / no_show.
    reason: Mapped[str | None] = mapped_column(String(255))
    kind: Mapped[str | None] = mapped_column(String(20))  # booked / walk_in
    token_number: Mapped[int | None] = mapped_column(Integer)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    updated_date: Mapped[datetime | None] = mapped_column(DateTime)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(String(36), index=True)
    actor_role: Mapped[str | None] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(255))
    target_citizen_id: Mapped[str | None] = mapped_column(String(36), index=True)
    # The hospital the staff member was working at (visiting doctors work at several).
    hospital_id: Mapped[str | None] = mapped_column(String(36), index=True)
    ip_address: Mapped[str | None] = mapped_column(String(100))
    device_info: Mapped[str | None] = mapped_column(Text)
    # The sign-in it happened in (the "sid" of the token), so the log can be read login by login.
    session_id: Mapped[str | None] = mapped_column(String(32), index=True)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    title: Mapped[str] = mapped_column(String(255))
    message: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(50), default="unread")
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Visit(Base):
    """A clinical encounter — date/time, reason ('what they came for'), description."""
    __tablename__ = "visits"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"), index=True)
    doctor_id: Mapped[str | None] = mapped_column(ForeignKey("doctors.id"), index=True)
    visit_type: Mapped[str] = mapped_column(String(50), default="OPD")
    reason: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    visit_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    follow_up_date: Mapped[datetime | None] = mapped_column(Date)
    appointment_id: Mapped[str | None] = mapped_column(String(36))
    # Hospital visit-note format used, and the filled-in note as JSON
    # [{"label": ..., "value": ...}] (a snapshot, so later format edits don't change it).
    template_id: Mapped[str | None] = mapped_column(String(36))
    template_name: Mapped[str | None] = mapped_column(String(200))
    note_data: Mapped[str | None] = mapped_column(Text)
    # Set when the record came in with "Bring in old records" (an ImportBatch): no notification
    # was sent, the app shows "From old records", and Undo removes it.
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)


class Document(Base):
    """Any uploaded file: medical record, scan, prescription PDF, discharge summary."""
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    doctor_id: Mapped[str | None] = mapped_column(ForeignKey("doctors.id"))
    uploaded_by_user_id: Mapped[str | None] = mapped_column(String(36))
    uploader_role: Mapped[str | None] = mapped_column(String(50))
    category: Mapped[str] = mapped_column(String(100), default="Medical Record")
    title: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(120))
    file_path: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # Set when the file came from a hospital's old system (Bring in old records): it keeps
    # its old date, is marked "From old records" and can be undone with the rest of the batch.
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)
    # A report the patient added themselves. None: added by a hospital.
    #   "self"     no hospital named (or one not on CareMyBit): labelled Self-reported
    #   "pending"  sent to claimed_hospital_id to approve
    #   "approved" that hospital confirmed it (hospital_id is then set to it)
    #   "rejected" that hospital said no (review_reason); the patient keeps their copy
    patient_status: Mapped[str | None] = mapped_column(String(20), index=True)
    claimed_hospital_id: Mapped[str | None] = mapped_column(String(36), index=True)
    claimed_hospital_name: Mapped[str | None] = mapped_column(String(255))
    reviewed_by_user_id: Mapped[str | None] = mapped_column(String(36))
    reviewed_by_name: Mapped[str | None] = mapped_column(String(200))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_reason: Mapped[str | None] = mapped_column(Text)
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime)


# --------------------------------------------------------------------------- #
# Hospital interoperability: patient-consented access + integration API keys
# --------------------------------------------------------------------------- #
class CareAccess(Base):
    """A hospital's permission to see a patient's records written by OTHER hospitals.

    A hospital always sees the patient's identity and the records it wrote itself.
    The full cross-hospital history needs one of these, granted by the patient:
      - method "otp":         the patient reads out an OTP sent to their mobile at the desk
      - method "app":         the patient approves the request in the CareMyBit app
      - method "break_glass": emergency access without the patient (short, reason required,
                              patient notified, audited)
    status: pending | active | rejected | revoked | expired
    """
    __tablename__ = "care_access"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    requested_by_user_id: Mapped[str | None] = mapped_column(String(36))
    requested_via: Mapped[str] = mapped_column(String(20), default="portal")  # portal | api
    method: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    duration_days: Mapped[int] = mapped_column(Integer, default=30)
    requested_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    # "full" (or empty, for older rows): every record; "emergency": allergies, conditions and contacts only.
    scope: Mapped[str | None] = mapped_column(String(20), default="full")
    # Set for access given with a share code ("this visit" = 24 hours); else duration_days applies.
    duration_hours: Mapped[int | None] = mapped_column(Integer)
    # scope "some": a JSON list of the record ids the patient picked.
    items: Mapped[str | None] = mapped_column(Text)


class ShareCode(Base):
    """A short code (and QR) a patient makes to let one hospital see their records.

    The patient picks what (full, emergency, or some records) and for how long. The code works once,
    for 10 minutes; the hospital that types or scans it gets a CareAccess grant.
    Only a hash of the code is stored."""
    __tablename__ = "share_codes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64), index=True)
    scope: Mapped[str] = mapped_column(String(20), default="full")
    hours: Mapped[int] = mapped_column(Integer, default=24)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    grant_id: Mapped[str | None] = mapped_column(String(36))
    items: Mapped[str | None] = mapped_column(Text)   # scope "some": JSON list of record ids


class HospitalApiKey(Base):
    """Secret key a hospital's own software (HIS / EMR / LIS) uses to call the FHIR API.

    Only a SHA-256 hash is stored; the key itself is shown once when created.
    scopes: space-separated, from "read write".
    """
    __tablename__ = "hospital_api_keys"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    key_prefix: Mapped[str] = mapped_column(String(20))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    scopes: Mapped[str] = mapped_column(String(100), default="read write")
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_used: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_date: Mapped[datetime | None] = mapped_column(DateTime)


# --------------------------------------------------------------------------- #
# Clinical additions: vitals, admissions, referrals, visit-note formats
# --------------------------------------------------------------------------- #
class VitalSigns(Base):
    __tablename__ = "vitals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    doctor_id: Mapped[str | None] = mapped_column(String(36))
    appointment_id: Mapped[str | None] = mapped_column(String(36))
    recorded_by_user_id: Mapped[str | None] = mapped_column(String(36))
    recorded_by_name: Mapped[str | None] = mapped_column(String(200))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    bp_systolic: Mapped[int | None] = mapped_column(Integer)
    bp_diastolic: Mapped[int | None] = mapped_column(Integer)
    pulse: Mapped[int | None] = mapped_column(Integer)
    temperature_f: Mapped[float | None] = mapped_column(Float)
    spo2: Mapped[int | None] = mapped_column(Integer)
    resp_rate: Mapped[int | None] = mapped_column(Integer)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    height_cm: Mapped[float | None] = mapped_column(Float)
    blood_sugar: Mapped[int | None] = mapped_column(Integer)
    sugar_type: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)


class Admission(Base):
    __tablename__ = "admissions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"), index=True)
    doctor_id: Mapped[str | None] = mapped_column(String(36))
    admitted_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    ward: Mapped[str | None] = mapped_column(String(100))
    bed: Mapped[str | None] = mapped_column(String(50))
    reason: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="admitted")  # admitted / discharged
    discharged_at: Mapped[datetime | None] = mapped_column(DateTime)
    discharge_condition: Mapped[str | None] = mapped_column(String(100))
    discharge_summary: Mapped[str | None] = mapped_column(Text)
    discharge_advice: Mapped[str | None] = mapped_column(Text)
    warning_signs: Mapped[str | None] = mapped_column(Text)  # when to come back at once, shown on the patient's Home
    follow_up_date: Mapped[datetime | None] = mapped_column(Date)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    # The bed the patient is in now (ward and bed above keep the names, for history).
    bed_id: Mapped[str | None] = mapped_column(String(36), index=True)


class Ward(Base):
    """A ward or room type: General ward, Semi-private, Private, ICU, NICU..."""
    __tablename__ = "wards"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(30), default="general")
    floor: Mapped[str | None] = mapped_column(String(50))
    daily_rate: Mapped[int | None] = mapped_column(Integer)      # rupees per day, shown to staff
    notes: Mapped[str | None] = mapped_column(String(255))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Bed(Base):
    """One bed. A private room is a room with one bed; a general ward has many."""
    __tablename__ = "beds"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    ward_id: Mapped[str] = mapped_column(ForeignKey("wards.id"), index=True)
    label: Mapped[str] = mapped_column(String(50))
    room: Mapped[str | None] = mapped_column(String(50))
    features: Mapped[str | None] = mapped_column(String(255))   # e.g. "Oxygen, Monitor"
    # available / occupied / cleaning / maintenance / reserved
    status: Mapped[str] = mapped_column(String(20), default="available", index=True)
    admission_id: Mapped[str | None] = mapped_column(String(36), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class BedMove(Base):
    """Every bed a patient was given or moved to, with who asked and why."""
    __tablename__ = "bed_moves"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    admission_id: Mapped[str] = mapped_column(String(36), index=True)
    citizen_id: Mapped[str] = mapped_column(String(36), index=True)
    from_bed_id: Mapped[str | None] = mapped_column(String(36))
    to_bed_id: Mapped[str | None] = mapped_column(String(36))
    from_label: Mapped[str | None] = mapped_column(String(160))
    to_label: Mapped[str | None] = mapped_column(String(160))
    requested_by: Mapped[str | None] = mapped_column(String(20))  # doctor / patient / hospital
    reason: Mapped[str | None] = mapped_column(String(255))
    moved_by_user_id: Mapped[str | None] = mapped_column(String(36))
    moved_by_name: Mapped[str | None] = mapped_column(String(160))
    moved_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Referral(Base):
    __tablename__ = "referrals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"), index=True)  # referring
    doctor_id: Mapped[str | None] = mapped_column(String(36))
    to_hospital_id: Mapped[str | None] = mapped_column(String(36), index=True)  # if on CareMyBit
    to_name: Mapped[str] = mapped_column(String(255))
    to_department: Mapped[str | None] = mapped_column(String(200))
    to_doctor: Mapped[str | None] = mapped_column(String(200))
    reason: Mapped[str] = mapped_column(Text)
    urgency: Mapped[str] = mapped_column(String(20), default="routine")  # routine / urgent / emergency
    status: Mapped[str] = mapped_column(String(20), default="sent")  # sent / seen / closed
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))


class NoteTemplate(Base):
    """A hospital's own visit-note format: an ordered list of fields (JSON)."""
    __tablename__ = "note_templates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    department: Mapped[str | None] = mapped_column(String(200))
    fields: Mapped[str] = mapped_column(Text, default="[]")
    is_default: Mapped[bool | None] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_date: Mapped[datetime | None] = mapped_column(DateTime)


class ImagingStudy(Base):
    """One uploaded scan (X-ray, CT, MRI, ultrasound…): the DICOM images a hospital
    uploaded for a patient in one go, grouped into series for the viewer."""
    __tablename__ = "imaging_studies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"), index=True)
    doctor_id: Mapped[str | None] = mapped_column(ForeignKey("doctors.id"))
    uploaded_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    uploaded_by_name: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(String(255))
    notes: Mapped[str | None] = mapped_column(Text)
    modality: Mapped[str | None] = mapped_column(String(50))
    body_part: Mapped[str | None] = mapped_column(String(100))
    study_date: Mapped[str | None] = mapped_column(String(10))
    study_uid: Mapped[str | None] = mapped_column(String(128))
    dicom_names: Mapped[str | None] = mapped_column(Text)  # JSON list: patient names found in the files
    status: Mapped[str] = mapped_column(String(20), default="uploading")  # uploading | ready
    series_count: Mapped[int | None] = mapped_column(Integer, default=0)
    instance_count: Mapped[int | None] = mapped_column(Integer, default=0)
    total_bytes: Mapped[int | None] = mapped_column(Integer, default=0)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class ImagingInstance(Base):
    """One DICOM file (one slice, or a multi-frame clip) of an ImagingStudy."""
    __tablename__ = "imaging_instances"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    study_id: Mapped[str] = mapped_column(ForeignKey("imaging_studies.id"), index=True)
    sop_uid: Mapped[str] = mapped_column(String(128))
    series_uid: Mapped[str] = mapped_column(String(128))
    series_number: Mapped[int | None] = mapped_column(Integer)
    series_description: Mapped[str | None] = mapped_column(String(255))
    modality: Mapped[str | None] = mapped_column(String(20))
    instance_number: Mapped[int | None] = mapped_column(Integer)
    slice_location: Mapped[float | None] = mapped_column(Float)
    rows: Mapped[int | None] = mapped_column(Integer)
    cols: Mapped[int | None] = mapped_column(Integer)
    frames: Mapped[int | None] = mapped_column(Integer, default=1)
    transfer_syntax: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    file_path: Mapped[str] = mapped_column(Text)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


class IdempotencyRecord(Base):
    """The answer to a write sent with an Idempotency-Key, so a retry (for example a
    change saved offline and sent again after a dropped connection) is not applied twice."""
    __tablename__ = "idempotency_records"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(String(36))
    method: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(255))
    status_code: Mapped[int] = mapped_column(Integer)
    body: Mapped[str | None] = mapped_column(Text)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)


class DisplayScreen(Base):
    """A waiting-room TV paired with a code. Only a hash of its secret key is stored."""
    __tablename__ = "display_screens"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    doctor_id: Mapped[str | None] = mapped_column(String(36))    # show one doctor only
    department: Mapped[str | None] = mapped_column(String(100))  # or one department only
    lang: Mapped[str | None] = mapped_column(String(5), default="en")      # first language (older TVs)
    langs: Mapped[str | None] = mapped_column(String(64))                  # e.g. "en,hi,gu": shown in turn
    lang_seconds: Mapped[int | None] = mapped_column(Integer, default=10)  # how long each language stays
    key_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | removed
    paired_by_user_id: Mapped[str | None] = mapped_column(String(36))
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    hospital: Mapped[Hospital] = relationship()


class ScreenPairing(Base):
    """A TV showing a 6-digit code and waiting to be added by the hospital admin."""
    __tablename__ = "screen_pairings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    code: Mapped[str] = mapped_column(String(6), index=True)
    poll_hash: Mapped[str] = mapped_column(String(64), index=True)
    screen_id: Mapped[str | None] = mapped_column(String(36))
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


# --------------------------------------------------------------------------- #
# Billing at reception
# --------------------------------------------------------------------------- #
# Money is stored in paise (whole numbers) so totals never drift by a fraction.
class FeeItem(Base):
    """The hospital's price list: consultation fees, tests, scans, procedures."""
    __tablename__ = "fee_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(30), default="other")
    price_paise: Mapped[int] = mapped_column(Integer, default=0)
    doctor_id: Mapped[str | None] = mapped_column(String(36))  # a doctor's own consultation fee
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Bill(Base):
    """A bill (invoice) for a patient. Kept when the patient deletes their account:
    hospitals must keep their financial records, so only the link to the account goes."""
    __tablename__ = "bills"
    __table_args__ = (UniqueConstraint("hospital_id", "bill_number", name="uq_bill_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    citizen_id: Mapped[str | None] = mapped_column(ForeignKey("citizens.id"), index=True)
    appointment_id: Mapped[str | None] = mapped_column(String(36), index=True)
    doctor_id: Mapped[str | None] = mapped_column(String(36))
    bill_number: Mapped[str] = mapped_column(String(40))
    patient_name: Mapped[str] = mapped_column(String(200))
    patient_ref: Mapped[str | None] = mapped_column(String(60))  # CareMyBit ID or mobile, as billed
    subtotal_paise: Mapped[int] = mapped_column(Integer, default=0)
    discount_paise: Mapped[int] = mapped_column(Integer, default=0)
    discount_reason: Mapped[str | None] = mapped_column(String(200))
    total_paise: Mapped[int] = mapped_column(Integer, default=0)
    paid_paise: Mapped[int] = mapped_column(Integer, default=0)      # payments minus refunds
    status: Mapped[str] = mapped_column(String(20), default="unpaid")  # unpaid/partly_paid/paid/refunded/cancelled
    note: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    created_by_name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancel_reason: Mapped[str | None] = mapped_column(String(255))


class BillItem(Base):
    __tablename__ = "bill_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.id"), index=True)
    fee_item_id: Mapped[str | None] = mapped_column(String(36))
    description: Mapped[str] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(30))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price_paise: Mapped[int] = mapped_column(Integer, default=0)
    amount_paise: Mapped[int] = mapped_column(Integer, default=0)


class Payment(Base):
    """Money received for a bill, or given back (a refund has kind 'refund')."""
    __tablename__ = "payments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    bill_id: Mapped[str] = mapped_column(ForeignKey("bills.id"), index=True)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10), default="payment")  # payment / refund
    amount_paise: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(20), default="cash")  # cash / upi / card / other
    reference: Mapped[str | None] = mapped_column(String(100))
    note: Mapped[str | None] = mapped_column(String(255))
    received_by_user_id: Mapped[str | None] = mapped_column(String(36))
    received_by_name: Mapped[str | None] = mapped_column(String(200))
    paid_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)


# --------------------------------------------------------------------------- #
# Family care: medicine reminders and reminders already sent
# --------------------------------------------------------------------------- #
class MedicineReminder(Base):
    """A medicine someone takes on a schedule. Whoever looks after them (a guardian) and the
    person themselves, if they have their own login, see today's doses and get told when
    one is missed."""
    __tablename__ = "medicine_reminders"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    medicine_name: Mapped[str] = mapped_column(String(255))
    dose: Mapped[str | None] = mapped_column(String(100))          # "500 mg", "1 tablet"
    times: Mapped[str] = mapped_column(String(100))                # "08:00,20:00" (India time)
    instructions: Mapped[str | None] = mapped_column(String(255))  # "after food"
    start_date: Mapped[datetime] = mapped_column(Date)
    end_date: Mapped[datetime | None] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    prescription_item_id: Mapped[str | None] = mapped_column(String(36))
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


class MedicineDose(Base):
    """One dose marked as taken or skipped (doses with no row are due, or missed once late)."""
    __tablename__ = "medicine_doses"
    __table_args__ = (UniqueConstraint("reminder_id", "day", "slot", name="uq_medicine_dose"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    reminder_id: Mapped[str] = mapped_column(ForeignKey("medicine_reminders.id"), index=True)
    day: Mapped[datetime] = mapped_column(Date, index=True)
    slot: Mapped[str] = mapped_column(String(5))                   # "08:00"
    status: Mapped[str] = mapped_column(String(10))                # taken | skipped
    marked_by_user_id: Mapped[str | None] = mapped_column(String(36))
    marked_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CareNotice(Base):
    """Remembers which reminder notifications were already sent, so each goes out once."""
    __tablename__ = "care_notices"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


# --------------------------------------------------------------------------- #
# Health insurance: policies, cashless tie-ups and claims
# --------------------------------------------------------------------------- #
class InsurancePolicy(Base):
    """A health insurance policy. One policy can cover a whole family (a family floater):
    `members` lists the CareMyBit people it covers (JSON list of citizen ids)."""
    __tablename__ = "insurance_policies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)  # who holds it
    insurer_org_id: Mapped[str | None] = mapped_column(String(36), index=True)       # insurer on CareMyBit
    insurer_name: Mapped[str] = mapped_column(String(200))
    tpa_name: Mapped[str | None] = mapped_column(String(200))
    policy_number: Mapped[str] = mapped_column(String(80))
    plan_name: Mapped[str | None] = mapped_column(String(200))
    policy_type: Mapped[str] = mapped_column(String(20), default="individual")  # individual / family
    sum_insured_paise: Mapped[int] = mapped_column(Integer, default=0)
    used_paise: Mapped[int] = mapped_column(Integer, default=0)
    # Policy rules used to work out a claim (all optional)
    room_rent_limit_paise: Mapped[int | None] = mapped_column(Integer)   # most the policy pays for the room, per day
    copay_percent: Mapped[int | None] = mapped_column(Integer)           # share of each claim the patient pays
    deductible_paise: Mapped[int | None] = mapped_column(Integer)        # first amount of each claim the patient pays
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    members: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active / removed
    added_by: Mapped[str] = mapped_column(String(20), default="patient")  # patient / hospital
    added_by_hospital_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class InsuranceTieUp(Base):
    """A hospital's agreement with an insurer: cashless treatment, and where claims go
    (into the insurer's CareMyBit screen, or by email when they are not on CareMyBit)."""
    __tablename__ = "insurance_tieups"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    insurer_org_id: Mapped[str | None] = mapped_column(String(36), index=True)
    insurer_name: Mapped[str] = mapped_column(String(200))
    claims_email: Mapped[str | None] = mapped_column(String(255))
    cashless: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active / ended
    added_by: Mapped[str] = mapped_column(String(20), default="hospital")  # hospital / insurer
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Claim(Base):
    """One insurance claim for one hospital stay or treatment.

    Cashless: the hospital asks the insurer for approval (stage 'preauth'), then sends the
    final bill at discharge (stage 'final'); the insurer's share is paid onto the bill.
    Pay and claim back: the same papers, sent after the patient has paid."""
    __tablename__ = "claims"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    claim_number: Mapped[str] = mapped_column(String(40), index=True)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    policy_id: Mapped[str] = mapped_column(String(36), index=True)
    insurer_org_id: Mapped[str | None] = mapped_column(String(36), index=True)
    insurer_name: Mapped[str] = mapped_column(String(200))
    channel: Mapped[str] = mapped_column(String(10), default="email")  # app / email
    claims_email: Mapped[str | None] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(20), default="cashless")  # cashless / reimbursement
    admission_id: Mapped[str | None] = mapped_column(String(36))
    bill_id: Mapped[str | None] = mapped_column(String(36))
    diagnosis: Mapped[str] = mapped_column(String(255))
    treatment: Mapped[str | None] = mapped_column(Text)
    estimate_paise: Mapped[int] = mapped_column(Integer, default=0)
    approved_paise: Mapped[int | None] = mapped_column(Integer)
    final_paise: Mapped[int | None] = mapped_column(Integer)
    settled_paise: Mapped[int | None] = mapped_column(Integer)
    cuts: Mapped[str | None] = mapped_column(Text)  # JSON: the insurer's cuts [{label, amount_paise, reason}]
    attachments: Mapped[str | None] = mapped_column(Text)  # JSON list of record ids
    # consent / preauth / query / approved / final / settled / rejected / cancelled
    status: Mapped[str] = mapped_column(String(20), default="consent", index=True)
    stage: Mapped[str] = mapped_column(String(10), default="preauth")  # preauth / final
    consent_at: Mapped[datetime | None] = mapped_column(DateTime)
    consent_by: Mapped[str | None] = mapped_column(String(200))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_note: Mapped[str | None] = mapped_column(Text)
    reply_token_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    reply_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by_name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ClaimEvent(Base):
    """What happened to a claim, in order: who did what, for the history on every screen."""
    __tablename__ = "claim_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    actor: Mapped[str] = mapped_column(String(20))  # hospital / insurer / patient / system
    actor_name: Mapped[str | None] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    amount_paise: Mapped[int | None] = mapped_column(Integer)


# --------------------------------------------------------------------------- #
# Bringing in a hospital's old records (data migration)
# --------------------------------------------------------------------------- #
class ImportBatch(Base):
    """One file of old records a hospital brought in: what it held, what came in, what was
    skipped and why. Undo removes every record (and every new, unused patient) it added."""
    __tablename__ = "import_batches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    created_by_name: Mapped[str | None] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))
    filename: Mapped[str] = mapped_column(String(255))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    added: Mapped[int] = mapped_column(Integer, default=0)
    new_patients: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    # The skipped rows, as JSON [{"row": 12, "reason": "...", "values": {...}}], for the problems file.
    problems: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="done")   # done | undone
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
    undone_date: Mapped[datetime | None] = mapped_column(DateTime)
    undone_by_name: Mapped[str | None] = mapped_column(String(200))
    # Old records send no alerts. The admin can tell the patients once, afterwards.
    notified_date: Mapped[datetime | None] = mapped_column(DateTime)
    notified_count: Mapped[int | None] = mapped_column(Integer)


class HospitalPatientNumber(Base):
    """The hospital's own patient number (MRN / UHID) from its old system, so later files
    (visits, medicines, lab results) can name the patient the way the old system did."""
    __tablename__ = "hospital_patient_numbers"
    __table_args__ = (UniqueConstraint("hospital_id", "number", name="uq_hospital_patient_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"), index=True)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    number: Mapped[str] = mapped_column(String(60))
    import_batch_id: Mapped[str | None] = mapped_column(String(36), index=True)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)
