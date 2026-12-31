from datetime import date, datetime, timedelta, timezone

"""Startup data script, run before the API starts (see render.yaml).

- Optional one-off wipe: RESET_ALL_DATA_TOKEN (runs once per distinct value).
- SEED_DEMO_DATA (on in development, off in production by default) loads one
  demo account per role plus sample records. In production it needs
  DEMO_PASSWORD (12+ chars) for every demo staff account, and it never creates
  a demo platform admin: the read-only "government" account stands in.
- Production always creates the real admin from ADMIN_EMAIL / ADMIN_PASSWORD
  when no admin exists yet.
"""
from app.config import settings
from app.database import Base, SessionLocal, engine, init_db
from app import services
from app.models import (
    Address, AppMeta, Allergy, Appointment, AuditLog, Certificate, Citizen, ConsentRecord,
    Department, Disease, Doctor, Document, EmergencyContact, FamilyHistory,
    FamilyMember, Hospital, Implant, Notification, Nurse, Organization, Prescription,
    PrescriptionItem, Report, Role, Surgery, User, Vaccination, VerificationLog,
    VerificationRequest, Visit,
)
from app.security import hash_password


def _issue_cert(db, citizen, hospital, doctor, ctype, title, details, expiry=None, issue=None):
    number = services.gen_certificate_number(db, ctype)
    sig = services.sign_certificate(number, citizen.id, ctype)
    cert = Certificate(
        certificate_number=number, citizen_id=citizen.id, hospital_id=hospital.id,
        doctor_id=doctor.id, certificate_type=ctype, title=title, details=details,
        issue_date=issue or date.today(), expiry_date=expiry, signature=sig,
        qr_payload=services.build_qr_payload(number, sig, hospital.hospital_code, doctor.doctor_code),
        status="issued",
    )
    db.add(cert)
    db.flush()
    return cert


def _prescription(db, citizen, doctor, hospital, diagnosis, items):
    rx = Prescription(prescription_number=services.gen_prescription_number(db),
                      citizen_id=citizen.id, doctor_id=doctor.id, hospital_id=hospital.id,
                      diagnosis=diagnosis)
    for m in items:
        rx.items.append(PrescriptionItem(**m))
    db.add(rx)
    db.flush()
    return rx


def _report(db, citizen, doctor, hospital, rtype):
    r = Report(report_number=services.gen_report_number(db), citizen_id=citizen.id,
               hospital_id=hospital.id, doctor_id=doctor.id, report_type=rtype, status="final")
    db.add(r)
    db.flush()
    return r


ROLE_NAMES = ["citizen", "doctor", "nurse", "hospital_admin", "verifier", "government", "admin"]
RESET_KEY = "last_reset_token"


def reset_if_requested() -> None:
    """Drop every table and delete every uploaded file, once per token value."""
    token = settings.RESET_ALL_DATA_TOKEN.strip()
    if not token:
        return
    db = SessionLocal()
    try:
        done = db.get(AppMeta, RESET_KEY)
        if done and done.value == token:
            print("[reset] token already used; not wiping again. Remove RESET_ALL_DATA_TOKEN.")
            return
    finally:
        db.close()
    print("[reset] RESET_ALL_DATA_TOKEN is new: deleting ALL data and uploaded files...")
    services.storage.wipe_all()
    Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    try:
        db.add(AppMeta(key=RESET_KEY, value=token))
        db.commit()
    finally:
        db.close()
    print("[reset] done. Remove RESET_ALL_DATA_TOKEN from the environment.")


def ensure_admin() -> None:
    db = SessionLocal()
    try:
        if not db.query(Role).first():
            db.add_all(Role(role_name=n) for n in ROLE_NAMES)
            db.commit()
        if db.query(User).filter(User.user_type == "admin").first():
            print("[bootstrap] admin account present.")
            return
        email = settings.ADMIN_EMAIL.strip().lower()
        password = settings.ADMIN_PASSWORD
        if not email or not password:
            print("[bootstrap] WARNING: no admin account. Set ADMIN_EMAIL and ADMIN_PASSWORD, then restart.")
            return
        if len(password) < 12:
            print("[bootstrap] WARNING: ADMIN_PASSWORD must be at least 12 characters; admin not created.")
            return
        if db.query(User).filter(User.email == email).first():
            print(f"[bootstrap] WARNING: {email} already belongs to a non-admin account; admin not created.")
            return
        db.add(User(user_type="admin", email=email, password_hash=hash_password(password), status="active"))
        db.commit()
        print(f"[bootstrap] created admin account {email}.")
    finally:
        db.close()


def run():
    init_db()
    reset_if_requested()
    if settings.seed_demo_data:
        seed_demo()
        seed_demo_extras()
        seed_demo_family()
        seed_demo_scan()
        seed_demo_insurance()
        seed_demo_lab_refills()
        sync_demo_passwords()
    if settings.is_production or not settings.seed_demo_data:
        ensure_admin()


def _demo_passwords() -> dict | None:
    """Development keeps the documented passwords; production uses DEMO_PASSWORD."""
    if not settings.is_production:
        return {"admin": "Admin@12345", "gov": "Gov@12345", "hospital": "Hospital@123",
                "doctor": "Doctor@123", "verifier": "Verify@123"}
    pw = settings.DEMO_PASSWORD
    if len(pw) < 12:
        print("[demo] WARNING: DEMO_PASSWORD (12+ characters) is required to load demo accounts in production.")
        return None
    return {"admin": None, "gov": pw, "hospital": pw, "doctor": pw, "verifier": pw}


DEMO_STAFF_EMAILS = (
    "city.hospital@caremybit.in", "sunrise.clinic@caremybit.in", "dr.sharma@cityhospital.in",
    "dr.verma@cityhospital.in", "nurse.asha@cityhospital.in", "reception@cityhospital.in",
    "airport@caremybit.in", "claims@acmeinsure.in", "gov@caremybit.in", "suraksha.health@caremybit.in",
)


def sync_demo_passwords():
    """Demo accounts get their password once, when they are created. So that changing
    DEMO_PASSWORD on the server takes effect, every start in production sets the demo
    staff accounts to the current DEMO_PASSWORD (only those whose password differs).
    Never touches the real platform admin or anyone else's account."""
    if not settings.is_production:
        return
    pw = _demo_passwords()
    if pw is None:
        return
    from app.security import verify_password
    db = SessionLocal()
    try:
        changed = 0
        for u in db.query(User).filter(User.email.in_(DEMO_STAFF_EMAILS), User.user_type != "admin"):
            if not u.password_hash or not verify_password(pw["hospital"], u.password_hash):
                u.password_hash = hash_password(pw["hospital"])
                changed += 1
        db.commit()
        if changed:
            print(f"[demo] {changed} demo account(s) now use the current DEMO_PASSWORD.")
    finally:
        db.close()



def seed_demo_family():
    """Ravi looks after his son Aarav (9, no phone) and his mother Kamla (72, no phone):
    Aarav's vaccination card is up to date apart from the Td due at 10; Kamla takes medicines
    for diabetes and blood pressure, with reminders that come to Ravi. Added once; safe on
    every start."""
    from datetime import date as _date
    from app import familycare as fc
    from app.models import Guardianship, MedicineReminder
    db = SessionLocal()
    try:
        ravi = db.query(Citizen).join(User, User.id == Citizen.user_id).filter(User.mobile_number == "9990000001").first()
        city = db.query(Hospital).filter(Hospital.email == "city.hospital@caremybit.in").first()
        sharma = db.query(Doctor).filter(Doctor.email == "dr.sharma@cityhospital.in").first()
        if not ravi or not city:
            return
        mine = {db.get(Citizen, g.ward_citizen_id).first_name for g in db.query(Guardianship).filter(
            Guardianship.guardian_citizen_id == ravi.id)}
        today = fc.today_ist()

        def ward(first, dob, gender, blood, rel):
            u = User(user_type="citizen", mobile_number=None, status="active")
            db.add(u); db.flush()
            c = Citizen(user_id=u.id, healthpass_id=services.gen_healthpass_id(db), first_name=first,
                        last_name="Patel", dob=dob, gender=gender, blood_group=blood)
            db.add(c); db.flush()
            db.add(Guardianship(ward_citizen_id=c.id, guardian_citizen_id=ravi.id, relationship_type=rel))
            db.add(FamilyMember(citizen_id=ravi.id, member_citizen_id=c.id, member_healthpass_id=c.healthpass_id,
                                name=f"{first} Patel", relationship_type=rel, shared_scope="none",
                                access_granted=False, share_history=True))
            db.add(EmergencyContact(citizen_id=c.id, name="Ravi Patel", relationship_type="Son" if rel == "Mother" else "Father",
                                    mobile_number="9990000001"))
            db.add(EmergencyContact(citizen_id=c.id, name="Meera Patel", relationship_type="Daughter-in-law" if rel == "Mother" else "Mother",
                                    mobile_number="9990000002"))
            return c

        if "Aarav" not in mine:
            # He turns 10 in six days, so the Td vaccine is coming up.
            dob = fc._add_months(today, -120) + timedelta(days=6)
            a = ward("Aarav", dob, "Male", "O+", "Son")
            db.add(Allergy(citizen_id=a.id, allergen="Peanuts", severity="mild"))
            for code, name, dose, (n, unit), until_m, note in fc.SCHEDULE:
                if code in fc.OPTIONAL or code in ("td10", "td16") or (code in fc.BORN_FROM and dob < fc.BORN_FROM[code]):
                    continue
                db.add(Vaccination(citizen_id=a.id, hospital_id=city.id, vaccine_name=fc.label(code), dose_number=dose,
                                   vaccination_date=fc._due(dob, n, unit) + timedelta(days=3)))
        if "Kamla" not in mine:
            k = ward("Kamla", _date(today.year - 72, 8, 14), "Female", "B+", "Mother")
            db.add(Allergy(citizen_id=k.id, allergen="Sulfa drugs", severity="severe"))
            db.add(Disease(citizen_id=k.id, hospital_id=city.id, disease_name="Type 2 diabetes", status="active",
                           diagnosis_date=_date(today.year - 9, 3, 1)))
            db.add(Disease(citizen_id=k.id, hospital_id=city.id, disease_name="High blood pressure", status="active",
                           diagnosis_date=_date(today.year - 6, 11, 20)))
            rx = Prescription(prescription_number=services.gen_prescription_number(db), citizen_id=k.id,
                              doctor_id=sharma.id if sharma else None, hospital_id=city.id,
                              diagnosis="Type 2 diabetes, high blood pressure: review in 3 months",
                              prescription_date=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=12))
            items = [("Metformin", "500 mg", "1-0-1", "Ongoing", "After food"),
                     ("Amlodipine", "5 mg", "Once daily", "Ongoing", "Morning"),
                     ("Atorvastatin", "10 mg", "At night", "Ongoing", None)]
            for name, dose, freq, dur, ins in items:
                rx.items.append(PrescriptionItem(medicine_name=name, dosage=dose, frequency=freq, duration=dur,
                                                 instructions=ins))
            db.add(rx); db.flush()
            # Ravi set up reminders for the first two; the third is waiting in "From prescriptions".
            for it in rx.items[:2]:
                db.add(MedicineReminder(citizen_id=k.id, medicine_name=it.medicine_name, dose=it.dosage,
                                        times=",".join(fc.parse_frequency(it.frequency)), instructions=it.instructions,
                                        start_date=today - timedelta(days=12), prescription_item_id=it.id,
                                        created_by_user_id=ravi.user_id,
                                        created_date=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=12)))
        db.commit()
    finally:
        db.close()

def seed_demo_extras():
    """Demo staff added after the first release: a nurse and a receptionist at City
    General, its starter visit-note formats, and Dr. Sharma visiting Sunrise Clinic.
    Safe to run on every start: each piece is added only if missing."""
    import json
    from app.models import DoctorAffiliation, NoteTemplate, StaffMember
    from app.routers.clinical import STARTERS
    pw = _demo_passwords()
    if pw is None:
        return
    db = SessionLocal()
    try:
        city = db.query(Hospital).filter(Hospital.email == "city.hospital@caremybit.in").first()
        if not city:
            return
        for role, email, first, last, dept, shift in (
                ("nurse", "nurse.asha@cityhospital.in", "Asha", "Desai", "General ward", "Morning"),
                ("receptionist", "reception@cityhospital.in", "Kiran", "Mehta", "OPD front desk", "Morning")):
            if db.query(User).filter(User.email == email).first():
                continue
            u = User(user_type=role, email=email, password_hash=hash_password(pw["doctor"]), status="active")
            db.add(u)
            db.flush()
            db.add(StaffMember(user_id=u.id, hospital_id=city.id, role=role, first_name=first, last_name=last,
                               department=dept, shift=shift, email=email))
        if not db.query(NoteTemplate).filter(NoteTemplate.hospital_id == city.id).first():
            for i, (name, dept, fields) in enumerate(STARTERS):
                db.add(NoteTemplate(hospital_id=city.id, name=name, department=dept, fields=json.dumps(fields),
                                    is_default=(i == 0)))
        from app.models import FeeItem
        from app.routers.billing import STARTER_FEES
        if not db.query(FeeItem).filter(FeeItem.hospital_id == city.id).first():
            for name, cat, price in STARTER_FEES:
                db.add(FeeItem(hospital_id=city.id, name=name, category=cat, price_paise=price * 100))
        from app.models import Bed, Ward
        from app.routers.beds import STARTER as WARDS, WardBody, _add_beds
        if not db.query(Ward).filter(Ward.hospital_id == city.id).first():
            for i, d in enumerate(WARDS):
                body = WardBody(**d)
                w = Ward(hospital_id=city.id, name=body.name, category=body.category, floor=body.floor,
                         daily_rate=body.daily_rate, sort_order=i)
                db.add(w); db.flush()
                _add_beds(db, city, w, body)
            db.flush()
            last = db.query(Bed).filter(Bed.hospital_id == city.id, Bed.label == "G-12").first()
            if last:
                last.status = "maintenance"
        sharma = db.query(Doctor).filter(Doctor.email == "dr.sharma@cityhospital.in").first()
        sunrise = db.query(Hospital).filter(Hospital.email == "sunrise.clinic@caremybit.in").first()
        if sharma and sunrise and not db.query(DoctorAffiliation).filter(
                DoctorAffiliation.doctor_id == sharma.id, DoctorAffiliation.hospital_id == sunrise.id).first():
            db.add(DoctorAffiliation(doctor_id=sharma.id, hospital_id=sunrise.id, schedule="Saturdays, 10 am – 1 pm",
                                     status="active"))
        db.commit()
    finally:
        db.close()


def seed_demo_scan():
    """A demo CT (a drawn phantom, not a real patient) on Ravi's record, so the scan
    viewer has something to open. Added once; a failure never blocks start-up."""
    if _demo_passwords() is None:
        return
    from app.models import ImagingInstance, ImagingStudy
    db = SessionLocal()
    try:
        city = db.query(Hospital).filter(Hospital.email == "city.hospital@caremybit.in").first()
        ravi = (db.query(Citizen).join(User, User.id == Citizen.user_id)
                .filter(User.mobile_number == "9990000001").first())
        if not city or not ravi or db.query(ImagingStudy).filter(ImagingStudy.citizen_id == ravi.id).first():
            return
        import json
        import uuid
        from app import imaging
        from app.demo_scan import ct_series
        sharma = db.query(Doctor).filter(Doctor.email == "dr.sharma@cityhospital.in").first()
        files = ct_series(32, size=256, description="CT Chest (demo phantom)")
        st = ImagingStudy(citizen_id=ravi.id, hospital_id=city.id, doctor_id=sharma.id if sharma else None,
                          uploaded_by_name="Dr. Anil Sharma", description="CT chest (demo)", modality="CT",
                          body_part="CHEST", notes="Demo scan: a drawn phantom, not a real patient.", status="uploading")
        db.add(st)
        db.flush()
        total = 0
        for content in files:
            h = imaging.read_header(content)
            path = services.storage.save(f"imaging/{st.id}", f"{uuid.uuid4().hex}.dcm", content, "application/dicom")
            db.add(ImagingInstance(study_id=st.id, sop_uid=h["sop_uid"], series_uid=h["series_uid"],
                                   series_number=h["series_number"], series_description=h["series_description"],
                                   modality=h["modality"], instance_number=h["instance_number"],
                                   slice_location=h["slice_location"], rows=h["rows"], cols=h["cols"],
                                   frames=h["frames"], transfer_syntax=h["transfer_syntax"],
                                   size_bytes=len(content), file_path=path))
            total += len(content)
            st.study_uid, st.study_date = h["study_uid"], "2026-12-24"
        st.instance_count, st.series_count, st.total_bytes = len(files), 1, total
        st.dicom_names = json.dumps(["PATEL RAVI"])
        st.status, st.completed_at = "ready", datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
        print(f"Demo scan added for Ravi ({len(files)} images).")
    except Exception as e:  # noqa: BLE001 - the demo scan is optional
        db.rollback()
        print(f"Demo scan skipped: {e}")
    finally:
        db.close()


def seed_demo_insurance():
    """Two made-up insurers: Suraksha Health works in CareMyBit (log in as
    suraksha.health@caremybit.in), Arogya Insure gets claims by email. Ravi's family is
    covered by both; City General is cashless with both, and Ravi's knee surgery claim is
    waiting for Suraksha's answer. Added once; safe on every start."""
    import json
    from app import insurance as ins
    from app.models import Claim, ClaimEvent, Guardianship, InsurancePolicy, InsuranceTieUp, Organization
    pw = _demo_passwords()
    if pw is None:
        return
    db = SessionLocal()
    try:
        email = "suraksha.health@caremybit.in"
        org = db.query(Organization).filter(Organization.email == email).first()
        if not org:
            u = User(user_type="verifier", email=email, password_hash=hash_password(pw["verifier"]), status="active")
            db.add(u); db.flush()
            org = Organization(name="Suraksha Health", org_type="insurance", registration_number="DEMO-IRDAI-0001",
                               email=email, authorized_representative="Claims team", admin_user_id=u.id, status="approved")
            db.add(org); db.flush()
        city = db.query(Hospital).filter(Hospital.email == "city.hospital@caremybit.in").first()
        ravi = db.query(Citizen).join(User, User.id == Citizen.user_id).filter(User.mobile_number == "9990000001").first()
        if not city or not ravi:
            db.commit()
            return
        if not db.query(InsuranceTieUp).filter(InsuranceTieUp.hospital_id == city.id).first():
            db.add(InsuranceTieUp(hospital_id=city.id, insurer_org_id=org.id, insurer_name=org.name,
                                  claims_email=email, cashless=True, added_by="insurer"))
            db.add(InsuranceTieUp(hospital_id=city.id, insurer_name="Arogya Insure",
                                  claims_email="claims@arogya-insure.example", cashless=True))
        pol = db.query(InsurancePolicy).filter(InsurancePolicy.citizen_id == ravi.id,
                                               InsurancePolicy.policy_number == "SH-2291-7730").first()
        if pol:
            if pol.room_rent_limit_paise is None and pol.copay_percent is None and pol.deductible_paise is None:
                pol.room_rent_limit_paise, pol.copay_percent = 4000_00, 10  # demo rules, so a claim shows the sums
            _demo_fresh_claim(db, ins, ravi, city, org, email, pol)
            db.commit()
            return
        today = date.today()
        wards = {db.get(Citizen, g.ward_citizen_id).first_name: g.ward_citizen_id
                 for g in db.query(Guardianship).filter(Guardianship.guardian_citizen_id == ravi.id)}
        start = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
        pol = InsurancePolicy(citizen_id=ravi.id, insurer_org_id=org.id, insurer_name=org.name,
                              policy_number="SH-2291-7730", plan_name="Family Care Plus", policy_type="family",
                              sum_insured_paise=500000_00, used_paise=80000_00, valid_from=start,
                              room_rent_limit_paise=4000_00, copay_percent=10,
                              valid_to=date(start.year + 1, 3, 31),
                              members=json.dumps([w for n, w in wards.items() if n == "Aarav"]))
        db.add(pol)
        if "Kamla" in wards:
            db.add(InsurancePolicy(citizen_id=wards["Kamla"], insurer_name="Arogya Insure", policy_number="AI-SR-55120",
                                   plan_name="Senior Citizen Plan", sum_insured_paise=300000_00, valid_from=start,
                                   valid_to=date(start.year + 1, 3, 31)))
        db.flush()
        own = sorted(ins.hospital_record_ids(db, ravi.id, city.id))[:3]
        now = ins.utcnow()
        c = Claim(claim_number=ins.new_number(db), hospital_id=city.id, citizen_id=ravi.id, policy_id=pol.id,
                  insurer_org_id=org.id, insurer_name=org.name, channel="app", claims_email=email, kind="cashless",
                  diagnosis="Knee ligament tear: keyhole (arthroscopic) repair",
                  treatment="Planned surgery with 2 nights in the general ward.", estimate_paise=85000_00,
                  attachments=json.dumps(own), status="preauth", stage="preauth",
                  consent_at=now - timedelta(minutes=14), consent_by="Ravi Patel",
                  deadline_at=now + timedelta(minutes=46), created_by_name="Kiran Mehta",
                  created_at=now - timedelta(minutes=20), updated_at=now - timedelta(minutes=12))
        db.add(c); db.flush()
        for mins, actor, name, action, text, amt in (
                (20, "hospital", "Kiran Mehta", "created", "Claim started: knee ligament tear · cashless", 85000_00),
                (14, "patient", "Ravi Patel", "allowed", "Allowed sharing these papers with Suraksha Health", None),
                (12, "hospital", "Kiran Mehta", "sent_preauth", "Approval request sent to Suraksha Health in CareMyBit", 85000_00)):
            db.add(ClaimEvent(claim_id=c.id, at=now - timedelta(minutes=mins), actor=actor, actor_name=name,
                              action=action, text=text, amount_paise=amt))
        db.commit()
    finally:
        db.close()


# A new claim for the live demo, waiting for Ravi to allow sharing, whenever he has none
# still at the start (so each demo can run the whole flow). Capped so they never pile up.
_DEMO_CLAIMS = (("Appendicitis: keyhole removal of the appendix", "Emergency surgery, 2 nights in the general ward.", 65000_00),
                ("Gallstones: keyhole gallbladder removal", "Planned surgery, 1 night in the general ward.", 72000_00),
                ("Kidney stone: laser removal", "Day-care procedure under spinal anaesthesia.", 48000_00),
                ("Cataract surgery, right eye", "Day-care procedure with a lens implant.", 35000_00))


def _demo_fresh_claim(db, ins, ravi, city, org, email, pol):
    import json
    from app.models import Claim
    mine = db.query(Claim).filter(Claim.citizen_id == ravi.id).all()
    if any(c.status in ("consent", "preauth", "query") for c in mine) or len(mine) >= 12:
        return None
    diag, treat, est = _DEMO_CLAIMS[len(mine) % len(_DEMO_CLAIMS)]
    own = sorted(ins.hospital_record_ids(db, ravi.id, city.id))[:3]
    c = Claim(claim_number=ins.new_number(db), hospital_id=city.id, citizen_id=ravi.id, policy_id=pol.id,
              insurer_org_id=org.id, insurer_name=org.name, channel="app", claims_email=email, kind="cashless",
              diagnosis=diag, treatment=treat, estimate_paise=est, attachments=json.dumps(own),
              created_by_name="Kiran Mehta", status="consent", stage="preauth")
    db.add(c); db.flush()
    ins.event(db, c, "hospital", "Kiran Mehta", "created", f"Claim started: {diag} · cashless", est)
    ins.notify_patient(db, c, f"{city.hospital_name} wants to send your papers to {org.name}",
                       f"For {diag}. Open Insurance to see what's sent and tap Allow.")
    return c


def seed_demo():
    pw = _demo_passwords()
    if pw is None:
        return
    db = SessionLocal()
    try:
        if db.query(User).filter(User.email == "city.hospital@caremybit.in").first():
            print("Seed data already present. Skipping. (Use an empty database to reseed.)")
            return

        if not db.query(Role).first():
            for name in ROLE_NAMES:
                db.add(Role(role_name=name))

        if pw["admin"]:  # development only: no shared platform admin in production
            db.add(User(user_type="admin", email="admin@caremybit.in",
                        password_hash=hash_password(pw["admin"]), status="active"))
        db.add(User(user_type="government", email="gov@caremybit.in",
                    password_hash=hash_password(pw["gov"]), status="active"))

        # Approved hospital + admin
        hosp_user = User(user_type="hospital_admin", email="city.hospital@caremybit.in",
                         mobile_number="9876500001", password_hash=hash_password(pw["hospital"]),
                         status="active")
        db.add(hosp_user)
        db.flush()
        hospital = Hospital(
            hospital_code="HSP-GUJ-0001", hospital_name="City General Hospital",
            registration_number="GJ-REG-1001", gst_number="24ABCDE1234F1Z5", pan_number="ABCDE1234F",
            nabh_number="NABH-2026-001", state="Gujarat", city="Ahmedabad",
            address="Civil Road, Ahmedabad", contact_number="9876500001",
            email="city.hospital@caremybit.in", admin_user_id=hosp_user.id, status="approved",
        )
        db.add(hospital)
        db.flush()
        db.add_all([
            Department(hospital_id=hospital.id, department_name="Cardiology", head_doctor="Dr. Sharma"),
            Department(hospital_id=hospital.id, department_name="Orthopedics"),
            Department(hospital_id=hospital.id, department_name="General Medicine"),
        ])
        db.add(Nurse(hospital_id=hospital.id, name="Sunita Rao", registration_number="NUR-2201",
                     department="Cardiology", mobile="9876500077", shift="Day", status="active"))

        # PENDING hospital
        ph_user = User(user_type="hospital_admin", email="sunrise.clinic@caremybit.in",
                       mobile_number="9876500002", password_hash=hash_password(pw["hospital"]),
                       status="active")
        db.add(ph_user)
        db.flush()
        db.add(Hospital(hospital_name="Sunrise Clinic", registration_number="GJ-REG-2002",
                        state="Gujarat", city="Surat", email="sunrise.clinic@caremybit.in",
                        contact_number="9876500002", admin_user_id=ph_user.id, status="pending"))

        # Approved doctor
        doc_user = User(user_type="doctor", email="dr.sharma@cityhospital.in",
                        password_hash=hash_password(pw["doctor"]), status="active")
        db.add(doc_user)
        db.flush()
        doctor = Doctor(
            user_id=doc_user.id, hospital_id=hospital.id, doctor_code="DOC-GUJ-2026-001",
            registration_number="MCI-55123", first_name="Anil", last_name="Sharma",
            specialization="Cardiology", qualification="MBBS, MD", experience="12 years",
            email="dr.sharma@cityhospital.in", mobile="9876500010", status="approved",
        )
        db.add(doctor)
        db.flush()

        # PENDING doctor
        db.add(Doctor(hospital_id=hospital.id, doctor_code="DOC-GUJ-2026-002",
                      registration_number="MCI-66234", first_name="Priya", last_name="Verma",
                      specialization="Orthopedics", qualification="MS Ortho", experience="6 years",
                      email="dr.verma@cityhospital.in", mobile="9876500011", status="pending"))

        # Approved verifier (airport)
        ver_user = User(user_type="verifier", email="airport@caremybit.in",
                        password_hash=hash_password(pw["verifier"]), status="active")
        db.add(ver_user)
        db.flush()
        org = Organization(name="Ahmedabad International Airport", org_type="airport",
                           registration_number="AAI-001", email="airport@caremybit.in",
                           admin_user_id=ver_user.id, status="approved")
        db.add(org)
        db.flush()

        # PENDING verifier (insurance)
        ins_user = User(user_type="verifier", email="claims@acmeinsure.in",
                        password_hash=hash_password(pw["verifier"]), status="active")
        db.add(ins_user)
        db.flush()
        db.add(Organization(name="Acme Health Insurance", org_type="insurance",
                            registration_number="IRDAI-7788", email="claims@acmeinsure.in",
                            admin_user_id=ins_user.id, status="pending"))

        # Citizens
        citizens_info = [
            ("111122223333", "9990000001", "Ravi", "Patel", date(1985, 4, 12), "Male", "O+"),
            ("222233334444", "9990000002", "Meera", "Shah", date(1992, 9, 30), "Female", "A+"),
        ]
        created = []
        for aadhaar, mobile, fn, ln, dob, gender, bg in citizens_info:
            cu = User(user_type="citizen", mobile_number=mobile, status="active")
            db.add(cu)
            db.flush()
            c = Citizen(
                user_id=cu.id, healthpass_id=services.gen_healthpass_id(db),
                aadhaar_encrypted=services.aadhaar.encrypt(aadhaar),
                aadhaar_last4=services.aadhaar.last4(aadhaar),
                first_name=fn, last_name=ln, dob=dob, gender=gender, blood_group=bg,
                organ_donor=True, insurance_info="Star Health - Policy SH-99812",
            )
            db.add(c)
            db.flush()
            db.add(Address(citizen_id=c.id, country="India", state="Gujarat", city="Ahmedabad",
                           pincode="380001", address_line1="12 MG Road"))
            db.add(EmergencyContact(citizen_id=c.id, name=fn + " spouse",
                                    relationship_type="Spouse", mobile_number="9990001111"))
            created.append(c)

        ravi, meera = created

        # Ravi: full history
        db.add_all([
            Disease(citizen_id=ravi.id, doctor_id=doctor.id, hospital_id=hospital.id,
                    disease_name="Type 2 Diabetes", diagnosis_date=date(2020, 1, 15), status="active"),
            Disease(citizen_id=ravi.id, doctor_id=doctor.id, hospital_id=hospital.id,
                    disease_name="Hypertension", diagnosis_date=date(2021, 6, 1), status="active"),
            Allergy(citizen_id=ravi.id, allergen="Penicillin", severity="High"),
        ])
        _prescription(db, ravi, doctor, hospital, "Diabetes management", [
            {"medicine_name": "Metformin", "dosage": "500mg", "frequency": "Twice daily", "duration": "90 days"},
            {"medicine_name": "Telmisartan", "dosage": "40mg", "frequency": "Once daily", "duration": "90 days"},
        ])
        surgery = Surgery(citizen_id=ravi.id, doctor_id=doctor.id, hospital_id=hospital.id,
                          surgery_name="Knee Replacement", surgery_type="Orthopedic",
                          department="Orthopedics", outcome="Successful",
                          surgery_date=datetime(2023, 3, 10, tzinfo=timezone.utc))
        surgery.implants.append(Implant(implant_type="Artificial Knee Joint",
                                         manufacturer="OrthoMed", serial_number="OM-KJ-88231"))
        db.add(surgery)
        _report(db, ravi, doctor, hospital, "Blood Test")
        db.add(Vaccination(citizen_id=ravi.id, hospital_id=hospital.id, vaccine_name="COVID-19",
                           dose_number=2, vaccination_date=date(2022, 1, 10)))
        ravi_fit = _issue_cert(db, ravi, hospital, doctor, "Medical Fitness", "Fit for employment",
                               "Patient is medically fit for sedentary work.",
                               expiry=date.today() + timedelta(days=365))
        _issue_cert(db, ravi, hospital, doctor, "Implant Certificate", "Artificial Knee Joint Implant",
                    "Metallic orthopedic implant. May trigger metal detectors.",
                    issue=date(2023, 3, 12))
        db.add(Appointment(citizen_id=ravi.id, doctor_id=doctor.id, hospital_id=hospital.id,
                           department="Cardiology", scheduled_at=datetime.now(timezone.utc),
                           status="scheduled"))

        # Meera: complete lighter history
        db.add(Disease(citizen_id=meera.id, doctor_id=doctor.id, hospital_id=hospital.id,
                       disease_name="Asthma", diagnosis_date=date(2019, 8, 5), status="resolved"))
        db.add(Allergy(citizen_id=meera.id, allergen="Dust mites", severity="Medium"))
        _prescription(db, meera, doctor, hospital, "Seasonal allergy", [
            {"medicine_name": "Cetirizine", "dosage": "10mg", "frequency": "Once daily", "duration": "14 days"},
        ])
        _report(db, meera, doctor, hospital, "X-Ray")
        db.add(Vaccination(citizen_id=meera.id, hospital_id=hospital.id, vaccine_name="Influenza",
                           dose_number=1, vaccination_date=date(2025, 11, 1),
                           next_due_date=date(2026, 11, 1)))
        _issue_cert(db, meera, hospital, doctor, "Medical Fitness", "Fit for travel",
                    "Patient is medically fit to travel.", expiry=date.today() + timedelta(days=180))
        db.add(Appointment(citizen_id=meera.id, doctor_id=doctor.id, hospital_id=hospital.id,
                           department="General Medicine",
                           scheduled_at=datetime.now(timezone.utc) + timedelta(days=2), status="confirmed"))

        # Visits (encounter history with date/time + reason + description)
        db.add_all([
            Visit(citizen_id=ravi.id, hospital_id=hospital.id, doctor_id=doctor.id,
                  visit_type="OPD", reason="Routine diabetes check-up",
                  description="HbA1c reviewed; Metformin continued. BP slightly elevated.",
                  visit_date=datetime(2026, 5, 2, 10, 30, tzinfo=timezone.utc),
                  created_by_user_id=doc_user.id),
            Visit(citizen_id=ravi.id, hospital_id=hospital.id, doctor_id=doctor.id,
                  visit_type="Follow-up", reason="Knee pain review",
                  description="Post knee-replacement follow-up. Healing well.",
                  visit_date=datetime(2026, 6, 10, 16, 0, tzinfo=timezone.utc),
                  created_by_user_id=doc_user.id),
            Visit(citizen_id=meera.id, hospital_id=hospital.id, doctor_id=doctor.id,
                  visit_type="OPD", reason="Cough and breathlessness",
                  description="Seasonal allergy flare. Cetirizine prescribed; chest X-ray ordered.",
                  visit_date=datetime(2026, 6, 12, 9, 15, tzinfo=timezone.utc),
                  created_by_user_id=doc_user.id),
        ])

        # Sample uploaded document (a discharge summary text file) for Ravi
        sample = ("DISCHARGE SUMMARY\nCity General Hospital\n\n"
                  "Patient: Ravi Patel\nProcedure: Knee Replacement\n"
                  "Outcome: Successful. Advised physiotherapy for 6 weeks.\n").encode()
        dpath = services.storage.save("documents", "discharge_summary_ravi.txt", sample, "text/plain")
        db.add(Document(citizen_id=ravi.id, hospital_id=hospital.id, doctor_id=doctor.id,
                        uploaded_by_user_id=doc_user.id, uploader_role="doctor",
                        category="Discharge Summary", title="Knee Replacement — Discharge Summary",
                        description="Post-operative discharge summary",
                        filename="discharge_summary_ravi.txt", content_type="text/plain",
                        file_path=dpath, size_bytes=len(sample)))

        # Family links: Ravi shares FULL with Meera; Meera shares only EMERGENCY with Ravi.
        db.add(FamilyMember(citizen_id=ravi.id, member_citizen_id=meera.id,
                            member_healthpass_id=meera.healthpass_id, member_aadhaar_last4="4444",
                            name="Meera Shah", relationship_type="Wife",
                            shared_scope="full", access_granted=True))
        db.add(FamilyMember(citizen_id=meera.id, member_citizen_id=ravi.id,
                            member_healthpass_id=ravi.healthpass_id, member_aadhaar_last4="3333",
                            name="Ravi Patel", relationship_type="Husband",
                            shared_scope="emergency", access_granted=True))
        db.add_all([
            FamilyHistory(citizen_id=ravi.id, relation="Father", condition="Type 2 Diabetes",
                          status="deceased", notes="Diagnosed at 50"),
            FamilyHistory(citizen_id=ravi.id, relation="Mother", condition="Hypertension",
                          status="living"),
        ])

        # Notifications, consent, verification request
        db.add_all([
            Notification(user_id=ravi.user_id, title="New prescription",
                         message="Prescription issued by City General Hospital", category="prescription"),
            Notification(user_id=ravi.user_id, title="Certificate issued",
                         message="Your Medical Fitness certificate is ready", category="certificate"),
            Notification(user_id=meera.user_id, title="Welcome to CareMyBit",
                         message="Your medical identity is active.", category="info"),
        ])
        db.add(VerificationRequest(citizen_id=ravi.id, organization_id=org.id,
                                   requester_label=org.name, request_type="Implant Certificate",
                                   purpose="Airport security implant verification", status="pending"))
        db.add(ConsentRecord(citizen_id=ravi.id, organization_id=org.id, grantee_label=org.name,
                             consent_type="7d", purpose="Implant verification", scope="implant",
                             end_date=datetime.now(timezone.utc) + timedelta(days=7), status="active"))

        db.flush()
        db.add_all([
            VerificationLog(certificate_id=ravi_fit.id, organization_label=org.name,
                            verifier_user_id=ver_user.id, certificate_type="Medical Fitness",
                            result="valid", ip_address="10.0.0.5"),
            VerificationLog(organization_label=org.name, verifier_user_id=ver_user.id,
                            certificate_type="Disability", result="invalid", ip_address="10.0.0.9"),
        ])
        db.add_all([
            AuditLog(user_id=doc_user.id, actor_role="doctor", action="patient.profile.viewed",
                     target_citizen_id=ravi.id, ip_address="10.0.0.2"),
            AuditLog(user_id=ver_user.id, actor_role="verifier", action="verify.patient",
                     target_citizen_id=ravi.id, ip_address="10.0.0.5"),
            AuditLog(user_id=doc_user.id, actor_role="doctor", action="record.prescription.created",
                     target_citizen_id=meera.id, ip_address="10.0.0.2"),
        ])

        db.commit()

        print("\n=== CareMyBit demo data seeded ===")
        if settings.is_production:
            print("Demo staff accounts use DEMO_PASSWORD (not printed). No demo platform admin.")
            for line in ["Government (read-only): gov@caremybit.in",
                         "Hospital Admin : city.hospital@caremybit.in  (approved)",
                         "Hospital (2)   : sunrise.clinic@caremybit.in (PENDING approval)",
                         "Doctor         : dr.sharma@cityhospital.in    (approved)",
                         "Nurse          : nurse.asha@cityhospital.in",
                         "Reception      : reception@cityhospital.in",
                         "Verifier       : airport@caremybit.in        (approved)",
                         "Verifier (2)   : claims@acmeinsure.in         (PENDING approval)"]:
                print(line)
        else:
            print("Platform Admin : admin@caremybit.in / Admin@12345")
            print("Government     : gov@caremybit.in / Gov@12345")
            print("Hospital Admin : city.hospital@caremybit.in / Hospital@123   (approved)")
            print("Hospital (2)   : sunrise.clinic@caremybit.in / Hospital@123  (PENDING approval)")
            print("Doctor         : dr.sharma@cityhospital.in / Doctor@123       (approved; also visits Sunrise Clinic)")
            print("Nurse          : nurse.asha@cityhospital.in / Doctor@123")
            print("Reception      : reception@cityhospital.in / Doctor@123")
            print("Verifier       : airport@caremybit.in / Verify@123           (approved)")
            print("Verifier (2)   : claims@acmeinsure.in / Verify@123            (PENDING approval)")
        print("Citizen login (OTP = 123456):")
        for c in created:
            print("   " + c.first_name + " " + (c.last_name or "") + "  mobile=" +
                  c.user.mobile_number + "  CareMyBit ID=" + c.healthpass_id)
        print("Family demo: Ravi (Aadhaar 1111 2222 3333) shares FULL with Meera;")
        print("             Meera (Aadhaar 2222 3333 4444) shares EMERGENCY-only with Ravi.")
        print("Sample certificate to verify publicly: " + ravi_fit.certificate_number)
    finally:
        db.close()


def seed_demo_lab_refills():
    """Ravi has a recent lipid and sugar report with results (a few outside the usual range), and his
    mother Kamla's regular medicines run out in 3 days. Both are kept recent on every start, until
    someone answers the refill reminder; the demo then stays as they left it."""
    from app import refills
    from app.models import Guardianship, LabResult, MedicineRefill
    db = SessionLocal()
    try:
        city = db.query(Hospital).filter(Hospital.email == "city.hospital@caremybit.in").first()
        sharma = db.query(Doctor).filter(Doctor.email == "dr.sharma@cityhospital.in").first()
        ravi = db.query(Citizen).join(User, User.id == Citizen.user_id).filter(User.mobile_number == "9990000001").first()
        if not city or not ravi:
            return
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        has = (db.query(Report).join(LabResult, LabResult.report_id == Report.id)
               .filter(Report.citizen_id == ravi.id, Report.report_type == "Lipid profile and blood sugar").first())
        if not has:
            has = Report(report_number=services.gen_report_number(db), citizen_id=ravi.id, hospital_id=city.id,
                         doctor_id=sharma.id if sharma else None, report_type="Lipid profile and blood sugar", status="final")
            db.add(has); db.flush()
            rows = [("Fasting blood sugar", "108", "mg/dL", 70, 99), ("HbA1c", "5.9", "%", 4.0, 5.6),
                    ("Total cholesterol", "224", "mg/dL", None, 200), ("LDL cholesterol", "148", "mg/dL", None, 100),
                    ("HDL cholesterol", "42", "mg/dL", 40, None), ("Triglycerides", "168", "mg/dL", None, 150),
                    ("Haemoglobin", "14.2", "g/dL", 13, 17)]
            for i, (n, v, u, lo, hi) in enumerate(rows):
                db.add(LabResult(report_id=has.id, citizen_id=ravi.id, test_name=n, value=v, unit=u, ref_low=lo, ref_high=hi, sort=i))
        naive = lambda d: d.replace(tzinfo=None) if d and d.tzinfo else d
        if naive(has.report_date) < now - timedelta(days=10):
            has.report_date = now - timedelta(days=1)
        # Two earlier reports, so Lab trends has a story: sugar and cholesterol coming down.
        same = db.query(Report).filter(Report.citizen_id == ravi.id, Report.report_type == "Lipid profile and blood sugar").count()
        if same < 3:
            for days, vals in ((270, ("132", "6.6", "252", "170", "37", "196", "13.8")), (120, ("118", "6.2", "238", "158", "40", "181", "14.0"))):
                old = Report(report_number=services.gen_report_number(db), citizen_id=ravi.id, hospital_id=city.id,
                             doctor_id=sharma.id if sharma else None, report_type="Lipid profile and blood sugar",
                             status="final", report_date=now - timedelta(days=days))
                db.add(old); db.flush()
                rows = [("Fasting blood sugar", "mg/dL", 70, 99), ("HbA1c", "%", 4.0, 5.6), ("Total cholesterol", "mg/dL", None, 200),
                        ("LDL cholesterol", "mg/dL", None, 100), ("HDL cholesterol", "mg/dL", 40, None),
                        ("Triglycerides", "mg/dL", None, 150), ("Haemoglobin", "g/dL", 13, 17)]
                for i, ((n, u, lo, hi), v) in enumerate(zip(rows, vals)):
                    db.add(LabResult(report_id=old.id, citizen_id=ravi.id, test_name=n, value=v, unit=u, ref_low=lo, ref_high=hi, sort=i))
        wards = [db.get(Citizen, g.ward_citizen_id) for g in db.query(Guardianship).filter(
            Guardianship.guardian_citizen_id == ravi.id, Guardianship.status == "active")]
        kamla = next((w for w in wards if w and w.first_name == "Kamla"), None)
        if kamla:
            rx = (db.query(Prescription).filter(Prescription.citizen_id == kamla.id,
                                                Prescription.diagnosis.like("Type 2 diabetes, high blood pressure%"))
                  .order_by(Prescription.prescription_date.desc()).first())
            if rx and not db.query(MedicineRefill).filter(
                    MedicineRefill.prescription_item_id.in_([i.id for i in rx.items])).first():
                left = (naive(rx.prescription_date) + timedelta(days=refills.ONGOING_SUPPLY) - now).days
                if not 1 <= left <= refills.REMIND_DAYS:
                    rx.prescription_date = now - timedelta(days=refills.ONGOING_SUPPLY - 3)
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    run()
