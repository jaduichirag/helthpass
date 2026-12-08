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
SQLAlchemy, moving to **PostgreSQL** (e.g. Supabase) is a one‑line change in `.env`
(`DATABASE_URL=...`). Uploaded files go to local disk, or to **Supabase Storage**
when it is configured. External integrations (Aadhaar, OTP/SMS, email) are clearly
marked **mocks** that are swappable for real providers without changing call sites.
See **§5 Deploying** for Render + Supabase.

---

## 1. Quick start

### Backend (FastAPI)
Needs **Python 3.11 – 3.13**.
```bash
cd backend
python -m venv .venv
# Windows:  .venv\Scripts\activate     macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS/Linux: cp .env.example .env
python seed.py                  # creates healthpass.db + demo data (prints logins)
uvicorn app.main:app --reload   # API on http://localhost:8000
```
- All API routes live under **`/api/v1/...`** (e.g. `POST /api/v1/auth/login`).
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

## 2. Demo accounts (local development only)

Created by `seed.py` when `ENV=development`. **They are never created in
production**, where startup creates only your own admin account (§5.4).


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
  services.py      MOCK Aadhaar/OTP/email, file storage (local or Supabase),
                   REAL id/QR/signing
  routers/         auth, citizens, medical, certificates, consent,
                   verification, hospital, admin
seed.py            demo data (idempotent: skips if already seeded)
render.yaml        Render Blueprint (backend + frontend)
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

## 5. Deploying (Render + Supabase)

Production layout: **Supabase** holds the PostgreSQL database and uploaded files
(Supabase Storage); **Render** runs two services from this repo — the FastAPI
backend as a **Web Service** and the React frontend as a **Static Site**.

### 5.1 Supabase
1. **Database URL** — Project → **Connect** → *Transaction pooler* (port **6543**).
   Copy the URI and put your database password in it. Paste it as‑is; the app
   converts `postgres://` / `postgresql://` to the driver it needs. (Use the
   pooler, not the direct `db.<ref>.supabase.co` host — that one is IPv6‑only.)
2. **Storage bucket** — Storage → **New bucket** → name `documents`, keep it
   **private** (files are served only through the API, which enforces RBAC and
   consent).
3. **Service key** — Project Settings → **API Keys** → `service_role` (secret).
   Only ever put it in Render's environment variables, never in the frontend
   or in git.

Tables are created automatically on first start; no SQL needs running.

### 5.2 Render — option A: Blueprint (both services at once)
Dashboard → **New → Blueprint** → pick this repo. `render.yaml` creates
`healthpass-api` and `healthpass-web`; fill in the values it asks for (table below).

### 5.2 Render — option B: create the two services by hand

**Backend → New → Web Service**

| Setting | Value |
|---|---|
| Root Directory | `backend` |
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `python seed.py && uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/api/v1/health` |

**Frontend → New → Static Site**

| Setting | Value |
|---|---|
| Root Directory | `frontend` |
| Build Command | `npm ci && npm run build` |
| Publish Directory | `dist` |
| Redirects/Rewrites | Rewrite `/*` → `/index.html` (so page refreshes work) |

### 5.3 Environment variables

**Backend (`healthpass-api`)**

| Key | Value |
|---|---|
| `PYTHON_VERSION` | `3.12.8` |
| `DATABASE_URL` | Supabase pooler URI from 5.1 |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `SUPABASE_SERVICE_KEY` | `service_role` key from 5.1 |
| `SUPABASE_BUCKET` | `documents` |
| `CORS_ORIGINS` | frontend URL, e.g. `https://healthpass-web.onrender.com` |
| `JWT_SECRET`, `CERT_SIGNING_SECRET` | long random values, 32+ characters (Render: *Generate*) |
| `AADHAAR_ENCRYPTION_KEY` | long random value (Render: *Generate*). **Set once, never change**: stored Aadhaar numbers can only be read with it |
| `ENV` | `production` |
| `DEMO_OTP` | `true` until an SMS gateway is added (see note below) |
| `ADMIN_EMAIL` | your admin login email |
| `ADMIN_PASSWORD` | your admin password, 12+ characters |

**Frontend (`healthpass-web`)**

| Key | Value |
|---|---|
| `VITE_API_URL` | backend URL, e.g. `https://healthpass-api.onrender.com` |

`VITE_API_URL` is baked in at build time — after changing it, redeploy the
static site. After the backend URL or frontend URL changes, update
`CORS_ORIGINS` / `VITE_API_URL` to match.

> **About `DEMO_OTP`:** there is no real SMS gateway yet. With `DEMO_OTP=true`
> the citizen OTP is always `123456`: anyone who knows a citizen's mobile number
> can log in as them, so use only synthetic data. With `DEMO_OTP=false` the OTP
> is random and is not sent anywhere, so citizens cannot log in until an SMS
> provider is wired into `services.otp`.

### 5.4 What production mode does

With `ENV=production` the backend:

- **refuses to start** unless `JWT_SECRET`, `CERT_SIGNING_SECRET` and
  `AADHAAR_ENCRYPTION_KEY` are strong, `DATABASE_URL` is PostgreSQL and Supabase
  Storage is configured (the log lists what is missing);
- **never loads demo data**: on first start it creates only the admin account
  from `ADMIN_EMAIL` / `ADMIN_PASSWORD`, if no admin exists. Changing
  `ADMIN_PASSWORD` later does not change an existing admin's password;
- **hides the API docs** (`/api/docs`); set `ENABLE_API_DOCS=true` to show them;
- **rate-limits login, OTP and registration** (10 attempts per account per
  15 minutes, 30 per IP per minute);
- encrypts Aadhaar numbers with **AES-256-GCM**.

**Demo accounts in production** (optional, for showing the platform): set
`SEED_DEMO_DATA=true` and `DEMO_PASSWORD` (12+ characters) and deploy. Startup
loads the same sample hospital, doctor, verifiers and citizens as in §2, but
every staff account uses `DEMO_PASSWORD` (the §2 passwords are never used in
production), and **no demo platform admin is created**: `gov@healthpass.in` is a
read-only regulator that can view the admin pages but cannot approve, suspend or
change settings. Citizens log in with the demo OTP. Your real admin from
`ADMIN_EMAIL` is still created. Remove `SEED_DEMO_DATA` to stop it re-adding
demo data after a wipe.

**Wiping all data** (e.g. to clear demo data): set `RESET_ALL_DATA_TOKEN` to any
new value (such as today's date) and deploy. On start it deletes every table and
every uploaded file once, records the value so restarts don't wipe again, then
continues normally. Remove the variable afterwards.

Render's free plan sleeps when idle, so the first request after a pause can take
30–60 s.

---

## 6. Moving toward production (next phases)

The structure is deliberately production‑shaped. Recommended path:

1. **Database** — add Alembic migrations (tables are currently created with
   `create_all`, which adds new tables but never alters existing ones).
2. **Real integrations** — replace the three mocks in `services.py` (UIDAI
   Aadhaar, an SMS gateway, SES/SMTP email).
3. **Hardening** — rotate secrets via a secrets manager, add refresh-token
   revocation, MFA for staff, and move the in-memory rate limits and OTP store
   to Redis before running more than one backend instance.
4. **Remaining SRS modules** — insurance/employer/university verification workflows,
   analytics & government dashboards, fraud-detection engine, React Native apps.
5. **Infra** — Docker + Kubernetes, Redis cache, RabbitMQ events, Elasticsearch
   search, Datadog monitoring, CI/CD (all specified in SRS Part 9).

---

## 7. Notes

- This is a functional MVP scaffold, **not** a clinically certified or
  security-audited system. Do not use with real patient data until the production
  hardening above (and a formal security/compliance review) is complete.
- All sample data is synthetic.
