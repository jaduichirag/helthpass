# CareMyBit — Digital Health Identity Platform (Phase‑1 MVP)

> *Every bit of your health, in one place.*

A production‑structured, runnable implementation of the **HealthPass SRS** (the app's original name), built to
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
| Doctor | `dr.sharma@cityhospital.in` | `Doctor@123` (doctors added later get a random one-time password) |
| Nurse (City General) | `nurse.asha@cityhospital.in` | `Doctor@123` |
| Receptionist (City General) | `reception@cityhospital.in` | `Doctor@123` |
| Verifier (Airport) | `airport@healthpass.in` | `Verify@123` |
| Citizen — Ravi Patel | CareMyBit ID printed by seed, e.g. `HP-IND-GJ-2026-00000001` | OTP **`123456`** |
| Citizen — Meera Shah | second printed CareMyBit ID | OTP **`123456`** |

> Citizens log in with **mobile number or CareMyBit ID + OTP**. In development the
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

**Cross‑cutting:** CareMyBit/Hospital/Doctor ID generation, HMAC certificate
signing + signature verification, QR generation, Aadhaar field encryption + masking
(`XXXX‑XXXX‑1234`), full audit trail, consent expiry, notifications.

**Files, visits, cards & full record (v1.1):**

- **Document upload/download** — doctors/hospitals upload any file (medical
  records, scans, prescription PDFs, discharge summaries) for a patient; citizens
  list and download their own; verifiers download only with active consent.
- **Scans (DICOM)**: doctors and nurses upload a whole scan folder or CD (X-ray, CT,
  MRI, ultrasound…) in one go. The browser skips non-image files, uploads in
  retryable batches and shows the patient name read from the files before saving.
  The built-in viewer scrolls through slices, changes contrast by dragging, has CT
  presets (lung, bone, brain…), zoom, pan, invert, cine and distance measurement.
  The server decodes JPEG, JPEG-LS, JPEG 2000 and RLE scans. The patient views them
  from Medical history; other hospitals need the patient's consent, as for every
  record. Limits: `IMAGING_MAX_FILE_MB` (50) per file, `IMAGING_MAX_STUDY_MB`
  (1024) per scan. Scans count against your storage plan.
- **Offline mode (hospital staff)**: when the internet drops, pages already opened
  on that computer keep showing (kept per user for 24 hours, cleared at log-out), and
  the app itself still opens (service worker). Check-ins, queue changes, vitals, visit
  notes, admissions, discharges and referrals can be saved offline; they are sent in
  order when the server answers again, each with an `Idempotency-Key` (never applied
  twice) and `X-Offline-At` (the time it really happened, if within 72 hours).
  Changes the server refuses are listed for staff to retry or discard.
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

**Waiting-room TVs (pairing with a code):**

- On the TV's browser open `<site>/tv`. It shows a 6-digit code (valid 10 minutes).
- The hospital admin goes to *Hospital → TV screens → Add TV*, types the code, names the TV
  and chooses what it shows (all doctors, one department or one doctor) and the
  announcement language (English or Hindi). The TV switches to the token board by itself.
- Each TV gets its own secret key (only a hash is stored). The list shows which TVs are
  online (checked in within 90 s); a TV can be edited or removed on its own, and a removed
  TV goes straight back to showing a new code. TVs show token numbers only, never names.
- Browsers can't search the local network for TVs, so pairing by code is how TVs are added.
  The older single secret link still works (*TV screens → Use a single link instead*).

**Hospital setup (fits a one-doctor clinic or a big hospital):**

- Templates: *One doctor* (the doctor does everything), *Doctor + reception*, *Small hospital*, *Full hospital*.
- Features on/off per hospital: billing, TV screens, in-patients, referrals, scans, visit-note formats, API access.
  Turned off = gone from every menu and refused by the server (`app/hospital_setup.py`).
- Who may do what, per role (doctor / nurse / reception): the queue, registering patients, vitals, bills,
  refunds, prices. Fixed rules stay: medical records for doctors and nurses only, prescriptions for doctors only,
  staff and setup for the hospital admin. Hospitals that never open setup keep the full template.
- *Calling panel* on the queue (opens by itself when there's no TV): each doctor's current and next token, and
  *Call* says "Token number 8, please go to Doctor Sharma" aloud on the desk computer (never the patient's name).

**Billing at reception:**

- Price list per hospital (consultations, tests, scans, procedures, medicines, beds) with a one-click starter list;
  a doctor can have their own consultation fee. Only the hospital admin changes prices.
- Bills from the queue (*Bill* next to the patient, consultation fee pre-filled) or the billing desk, also for
  people without a CareMyBit account. Discounts need a reason. Bill numbers per hospital and financial year
  (`BILL-2627-000001`).
- Payments by cash, UPI, card or other, part payments, refunds (admin only, with a reason) and cancelling
  (before any money is taken). Printable receipt on the hospital's letterhead with its GSTIN.
- Day totals by payment method, staff member (cash to hand over) and type; printable. Works offline: bills and
  payments are queued and numbered when the internet is back.
- Patients see their bills and receipts under *Bills*. Bills are kept when a patient deletes their account (tax
  records), without the link to the account. Amounts are stored in paise.

**Install as an app (PWA):**

- `manifest.json`, app icons (normal, maskable, Apple) and home-screen shortcuts (health card, history, queue).
  The installed app opens at `/app`, which goes to the user's dashboard or the login page.
- *Install app* button in the top bar and on the website (Chrome, Edge, Android); iPhone/iPad users get the
  Safari *Add to Home Screen* steps. The button hides once installed.
- Works with no internet: the service worker keeps the app's files, icons and the Inter font. A patient's own
  records (health card, history, prescriptions, reports, certificates, documents list, family, sharing) are saved
  on their phone in the background and kept up to 30 days; hospital staff pages are kept 24 hours. Everything is
  cleared at log-out. A *new version is ready → Refresh* note appears when an update arrives.

**Patient data rights, privacy pages and loading screens:**

- Public **Privacy policy** (`/privacy`) and **Terms of use** (`/terms`), written for India's DPDP Act 2023 and
  linked from the home page, registration and the My data page. Set `PRIVACY_CONTACT_EMAIL` on the backend to show
  the Grievance Officer contact. **Have a lawyer review both pages before real patients sign up.**
- Patients: *My data → Download my data* gives a ZIP with `my-data.json`, a readable `summary.html` and the
  uploaded documents (scan images stay in the app). *Delete my account* (confirmed by OTP) closes the account at
  once (hidden from search, other hospitals lose access, all sessions end); the records are kept for a waiting
  period and then erased by an hourly job. Security logs remain without personal details.
- Waiting period: at least 30 days; each hospital admin picks 30 days, 6 months, 1 year, 5 years or never under
  *Hospital → Record keeping*, and the longest among the patient's hospitals applies. The patient can cancel any
  time before it ends.
- A start-up splash, page loaders, a thin progress bar and a "server is waking up" note when the server is slow.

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

## 4a. How hospitals are connected

Every hospital writes to the same patient record, keyed by the CareMyBit ID. Each record keeps the
hospital that wrote it, shown as **Recorded by** in the portal and as the `recorded-by` extension in the API.

**Who sees what**

| Viewer | Sees |
|---|---|
| Any approved hospital | Patient identity (name, CareMyBit ID, age, gender, blood group) and **its own** records |
| Hospital with patient consent | The full history from every hospital, until the consent expires or the patient revokes it |
| Patient | Everything, plus who has access (**Hospital Access** page) |

**How a hospital gets consent** (`backend/app/care_access.py`)

- **OTP at the desk:** an OTP goes to the patient's mobile, the patient reads it out, staff type it in.
- **In-app approval:** the patient gets a notification and approves or declines under *Hospital Access*.
- **Break-glass:** for emergencies. It needs a reason, lasts 24 hours, and the patient is notified right away.

Consent lasts 1–365 days (30 by default). Every view and change is audited. Hospitals can always *add*
records, and the patient is notified each time.

**When a patient moves:** hospital B finds the patient by CareMyBit ID and asks for access. Hospital B then
sees hospital A's visits, diagnoses, prescriptions, reports and documents, each labelled with its source.
Whatever hospital B adds, hospital A sees on the patient's next visit there.

**Integration API (FHIR R4)**, for hospitals with their own HIS or EMR (`backend/app/routers/fhir.py`):

- Base URL: `{API}/fhir/r4`.
- Auth: `Authorization: Bearer hp_live_…`. A hospital admin creates keys under *Integration → API Keys*. Only a hash of each key is stored, and keys can be revoked at any time.
- Endpoints:
  - `GET metadata`
  - `GET/POST Patient`
  - `POST Patient/{id}/$request-access`
  - `POST Consent/{id}/$verify-otp`
  - `GET Patient/{id}/$everything`
  - `GET/POST` for Encounter, Condition, MedicationRequest, Procedure, DiagnosticReport, Immunization, AllergyIntolerance and DocumentReference
  - `GET Binary/{id}`
  - Transaction `Bundle` (all-or-nothing)
- Errors come back as `OperationOutcome`. The rate limit is 300 requests per minute per key.
- Full guide with curl examples: the public **/developers** page of the frontend.

Tests: `pip install -r requirements-dev.txt && pytest` (in `backend/`).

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

### 5.5 Security controls (all environments)

| Level | Control |
|-------|---------|
| **Who you are** | OTPs expire in 5 min and are burned after 5 wrong tries · passwords: 10+ characters with letters and numbers, bcrypt · rate limits on login, OTP, refresh, registration and patient search, plus a 600 requests/min ceiling per IP · `request-otp` gives the same answer whether or not an account exists |
| **Sessions** | 30-minute access tokens, refresh tokens that work once (rotated) · logout revokes the device's tokens · **Sign out of all devices**, a password change and a suspension end every session at once · the web app signs out after 15 min idle (staff) or 30 min (citizens) |
| **What you can open** | Hospital staff see patient data only once the hospital is approved, and doctors only once verified · other hospitals' records need the patient's consent · patient search needs an exact CareMyBit ID, mobile or Aadhaar, or a name of 3+ letters, and returns at most 10 · doctors get a random one-time password, shown once |
| **Data** | Aadhaar AES-256-GCM, also inside the registration token · signed certificates · uploads are checked by their bytes (PDF, images, DICOM, Word, text; no HTML/SVG/scripts), at most 10 MB, filenames cleaned · requests over 16 MB refused |
| **Transport & browser** | API: HSTS, `nosniff`, `X-Frame-Options: DENY`, `Content-Security-Policy: default-src 'none'`, `Cache-Control: no-store` on all data, strict CORS methods/headers · web app: CSP, HSTS and frame blocking via the static site headers in `render.yaml` |
| **Audit** | sign-ins, failed sign-ins, password changes, searches, record views and downloads are logged with the client IP and device; each user sees their own on the **Security** page |

**Not yet covered**: with `DEMO_OTP=true` every OTP is `123456`, so anyone who
knows a patient's mobile number can sign in as them, and any approved hospital
can grant itself access with the desk OTP. Connect an SMS gateway in
`services.otp` and set `DEMO_OTP=false` before real patients use the system.
Also still to do: MFA for staff, and Redis for rate limits and the OTP store
when running more than one backend instance.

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
3. **Hardening** — a real SMS gateway (then `DEMO_OTP=false`), MFA for staff,
   secrets in a secrets manager, and the in-memory rate limits and OTP store in
   Redis before running more than one backend instance (see §5.5).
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
