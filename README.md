# HealthPass — Digital Health Identity Platform (Phase‑1 MVP)

> *One Person. One Medical Identity.*

A production‑structured, runnable implementation of the **HealthPass SRS**, built to
the document's specified stack (**FastAPI + PostgreSQL + React**, JWT auth, RBAC,
consent‑driven access, QR/certificate verification).

This delivery is the **Phase‑1 "Foundation MVP"** defined in SRS §199 — a complete,
working backend + four web portals — architected so the remaining enterprise modules
(insurance/employer/university verification, analytics engine, government dashboard,
AI fraud detection, mobile apps) slot in without rework.

The database runs locally on **SQLite** for zero‑setup. Because the code uses
SQLAlchemy, moving to **PostgreSQL** for production is a one‑line change in `.env`
(`DATABASE_URL=...`). External integrations (Aadhaar, OTP/SMS, email, S3) are clearly
marked **mocks** that are swappable for real providers without changing call sites.

---

## 1. Quick start

### Backend (FastAPI)
```bash
cd backend
python -m venv .venv
# Windows:  .venv\Scripts\activate     macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS/Linux: cp .env.example .env
python seed.py                  # creates healthpass.db + demo data (prints logins)
uvicorn app.main:app --reload   # API on http://localhost:8000
```
- Interactive API docs (Swagger): **http://localhost:8000/api/docs**
- ReDoc: **http://localhost:8000/api/redoc**

### Frontend (React + Vite)
```bash
cd frontend
npm install
npm run dev                     # app on http://localhost:5173 (proxies /api -> :8000)
```
Open **http://localhost:5173**.

---

## 2. Demo accounts (created by `seed.py`)

| Role | Login | Password / OTP |
|------|-------|----------------|
| Platform Admin | `admin@healthpass.in` | `Admin@12345` |
| Government | `gov@healthpass.in` | `Gov@12345` |
| Hospital Admin | `city.hospital@healthpass.in` | `Hospital@123` |
| Doctor | `dr.sharma@cityhospital.in` | `Doctor@123` |
| Verifier (Airport) | `airport@healthpass.in` | `Verify@123` |
| Citizen — Ravi Patel | HealthPass ID printed by seed, e.g. `HP-IND-GJ-2026-00000001` | OTP **`123456`** |
| Citizen — Meera Shah | second printed HealthPass ID | OTP **`123456`** |

> Citizens log in with **mobile number or HealthPass ID + OTP**. In development the
> OTP is always **`123456`** (and printed to the backend console).

Sample certificate to try on the **public verification** page: `MF-2026-000001`.

---

## 3. What's implemented

**Four portals** (SRS Parts 3–6), all role‑gated via RBAC + JWT:

- **Citizen portal** — registration (Aadhaar + OTP), dashboard, profile, medical
  history, diseases, prescriptions, surgeries (+ implants), reports, vaccinations,
  certificates (with QR), emergency profile, family members, **consent management**,
  verification requests, notifications, **access logs** (transparency).
- **Hospital portal** — dashboard, patient search & registration, patient profile
  workspace, doctor / department / nurse management, appointments, and creation of
  prescriptions, diagnoses, surgeries, lab reports, vaccinations and **digitally
  signed certificates with QR**.
- **Verification portal** — public QR / certificate validation, patient identity
  verification (name/age/gender only — no medical data), consent‑based access
  requests, verification history & dashboard.
- **Admin & Regulatory portal** — hospital / doctor / verifier approval workflows,
  user management (suspend/activate), audit logs, platform analytics.

**Cross‑cutting:** HealthPass/Hospital/Doctor ID generation, HMAC certificate
signing + signature verification, QR generation, Aadhaar field encryption + masking
(`XXXX‑XXXX‑1234`), full audit trail, consent expiry, notifications.

**Files, visits, cards & full record (v1.1):**

- **Document upload/download** — doctors/hospitals upload any file (medical
  records, scans, prescription PDFs, discharge summaries) for a patient; citizens
  list and download their own; verifiers download only with active consent.
- **Visit / encounter history** — every visit records **date/time + reason
  ("what they came for") + description**, shown on the citizen *Medical History*
  timeline and the hospital patient view.
- **Combined hospital + doctor activity** — `/h/activity` shows everything the
  hospital's staff recorded, timestamped, with the patient involved.
- **Verifier full record** — full citizen details (profile, address, visits,
  diagnoses, documents) — **consent‑gated** (403 without an active consent).
- **PDF cards & prescriptions** — downloadable **Health Card** (QR + name +
  address + key details) for citizens, a **Doctor ID card**, and **prescription
  PDFs** (reportlab‑generated).

**Family (v1.2):**

- **Add family by Aadhaar + relationship** (Father, Mother, Grandmother,
  Grandfather, Husband, Wife, Son, Daughter, Brother, Sister, Guardian, Other).
  If the Aadhaar belongs to a registered citizen, the accounts are linked.
- **Mutual access the owner controls** — each citizen decides how much of *their*
  data a relative may see: **none / emergency / summary / full**. Relatives can
  view each other's records only when allowed; "don't share" simply records the
  family link with no data access.
- **Data restriction enforced** — a relative granted *emergency* access sees only
  blood group / allergies / critical conditions / emergency contacts; *summary*
  adds diseases, prescriptions and certificates; *full* adds surgeries, reports,
  vaccinations, visits, address and documents.
- **Family medical history** — citizens record hereditary / past conditions
  (relation, condition, living/deceased, notes).
- Demo: Ravi shares **full** access with Meera; Meera shares **emergency‑only**
  with Ravi — log in as each to see the difference under *Family → Shared with me*.

**Admin feature permissions (v1.3):**

- New **Admin → Permissions** page lists every feature grouped by role (Citizen,
  Hospital & Doctor, Verifier) with an **ON/OFF** switch.
- Toggling a feature is **enforced platform‑wide**: a disabled feature returns
  `403 "This feature has been disabled by the administrator."` for that role
  (e.g. turn off "Generate certificates" and doctors can no longer issue them).
- The **admin role always bypasses** toggles, so it can never lock itself out.
- Verifier requests now also notify the citizen on arrival and the verifier on
  approval/rejection; once approved the verifier can **view the requested result**
  (the specific certificate(s), with live validity) from *Request Access → View*.

### Backend at a glance
```
backend/app/
  main.py          FastAPI app + router wiring + CORS
  config.py        env-driven settings
  database.py      SQLAlchemy engine/session (SQLite ⇄ PostgreSQL)
  models.py        ~30 ORM tables (SRS Part 7 core)
  schemas.py       Pydantic request/response models
  security.py      bcrypt + JWT (access/refresh)
  deps.py          current-user, RBAC guards, audit helper
  services.py      MOCK Aadhaar/OTP/email/storage + REAL id/QR/signing
  routers/         auth, citizens, medical, certificates, consent,
                   verification, hospital, admin
seed.py            demo data
```

---

## 4. Mapping to the SRS

| SRS area | Where |
|----------|-------|
| Authentication architecture (§10–13) | `routers/auth.py`, `routers/admin.py` |
| Consent management (§14, 29) | `routers/consent.py`, `ConsentRecord` |
| QR / certificate verification (§15, 57‑59, 124) | `routers/verification.py`, `services.sign_certificate` |
| RBAC & access control matrix (§9, 16, 156‑157) | `deps.require_roles`, role‑gated routes |
| Citizen portal pages (§17‑33) | `routers/citizens.py`, `routers/medical.py`, frontend `pages/citizen.jsx` |
| Hospital portal (§34‑52) | `routers/hospital.py`, frontend `pages/hospital.jsx` |
| Admin portal (§69‑84) | `routers/admin.py`, frontend `pages/admin.jsx` |
| Database design (§85‑112) | `app/models.py` |
| API design (§113‑132) | all `routers/*`, Swagger at `/api/docs` |
| Security — encryption/audit/Aadhaar (§151‑170) | `services.py`, `deps.write_audit`, JWT/bcrypt |

---

## 5. Moving toward production (next phases)

The structure is deliberately production‑shaped. Recommended path:

1. **Database** — point `DATABASE_URL` at PostgreSQL 16; add Alembic migrations.
2. **Real integrations** — replace the four mocks in `services.py` (UIDAI Aadhaar,
   an SMS gateway, SES/SMTP email, AWS S3 file storage).
3. **Hardening** — rotate `JWT_SECRET`/`CERT_SIGNING_SECRET` via a secrets manager,
   add refresh-token revocation, rate limiting, MFA enforcement.
4. **Remaining SRS modules** — insurance/employer/university verification workflows,
   analytics & government dashboards, fraud-detection engine, React Native apps.
5. **Infra** — Docker + Kubernetes, Redis cache, RabbitMQ events, Elasticsearch
   search, Datadog monitoring, CI/CD (all specified in SRS Part 9).

---

## 6. Notes

- This is a functional MVP scaffold, **not** a clinically certified or
  security-audited system. Do not use with real patient data until the production
  hardening above (and a formal security/compliance review) is complete.
- All sample data is synthetic.
