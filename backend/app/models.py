"""SQLAlchemy ORM models for HealthPass (Phase-1 MVP core tables).

Maps to SRS Part 7 (Database Design). UUID primary keys are stored as strings
so the schema is portable between SQLite (local) and PostgreSQL (production).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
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

    user: Mapped[User] = relationship()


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
    HealthPass citizen, `member_citizen_id` is set. `shared_scope` controls how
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
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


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


class Allergy(Base):
    __tablename__ = "allergies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    allergen: Mapped[str] = mapped_column(String(255))
    severity: Mapped[str | None] = mapped_column(String(50))
    notes: Mapped[str | None] = mapped_column(Text)
    # Added later: set when a hospital records the allergy (NULL = entered by the citizen).
    hospital_id: Mapped[str | None] = mapped_column(String(36))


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


class Vaccination(Base):
    __tablename__ = "vaccinations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    citizen_id: Mapped[str] = mapped_column(ForeignKey("citizens.id"), index=True)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    vaccine_name: Mapped[str] = mapped_column(String(255))
    dose_number: Mapped[int | None] = mapped_column(Integer)
    vaccination_date: Mapped[datetime | None] = mapped_column(Date)
    next_due_date: Mapped[datetime | None] = mapped_column(Date)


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


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(String(36), index=True)
    actor_role: Mapped[str | None] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(255))
    target_citizen_id: Mapped[str | None] = mapped_column(String(36), index=True)
    ip_address: Mapped[str | None] = mapped_column(String(100))
    device_info: Mapped[str | None] = mapped_column(Text)
    created_date: Mapped[datetime] = mapped_column(DateTime, default=_now)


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


# --------------------------------------------------------------------------- #
# Hospital interoperability: patient-consented access + integration API keys
# --------------------------------------------------------------------------- #
class CareAccess(Base):
    """A hospital's permission to see a patient's records written by OTHER hospitals.

    A hospital always sees the patient's identity and the records it wrote itself.
    The full cross-hospital history needs one of these, granted by the patient:
      - method "otp":         the patient reads out an OTP sent to their mobile at the desk
      - method "app":         the patient approves the request in the HealthPass app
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
