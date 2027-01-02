// Public developer documentation: how a hospital's software connects to CareMyBit.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Nav, Footer } from "./landing";
import "../landing.css";

const API = (import.meta.env.VITE_API_URL || window.location.origin).replace(/\/+$/, "");
const BASE = `${API}/fhir/r4`;
const H = `-H "Authorization: Bearer $HP_KEY"`;
const HJ = `\\
  ${H} \\
  -H "Content-Type: application/fhir+json"`;

function Code({ children, label = "bash" }) {
  const [copied, setCopied] = useState(false);
  const copy = () => { navigator.clipboard?.writeText(children); setCopied(true); setTimeout(() => setCopied(false), 1400); };
  return (
    <div className="dv-code">
      <div className="dv-code-bar"><span>{label}</span><button onClick={copy}>{copied ? "Copied ✓" : "Copy"}</button></div>
      <pre><code>{children}</code></pre>
    </div>
  );
}

const TOC = [
  ["overview", "Overview"],
  ["auth", "1. Authenticate"],
  ["patient", "2. Find the patient"],
  ["consent", "3. Ask for consent"],
  ["read", "4. Read the history"],
  ["write", "5. Send records"],
  ["migrate", "Old records"],
  ["resources", "Resources"],
  ["rules", "Privacy rules"],
  ["errors", "Errors & limits"],
];

const RESOURCES = [
  ["Patient", "CareMyBit citizen", "read · search · create"],
  ["Encounter", "Visit (OPD, emergency, admission)", "read · search · create"],
  ["Condition", "Diagnosis", "read · search · create"],
  ["MedicationRequest", "Prescription line (grouped by groupIdentifier)", "read · search · create"],
  ["Procedure", "Surgery, implants as focalDevice", "read · search · create"],
  ["DiagnosticReport", "Lab / imaging report, PDF in presentedForm", "read · search · create"],
  ["Immunization", "Vaccination", "read · search · create"],
  ["AllergyIntolerance", "Allergy", "read · search · create"],
  ["DocumentReference", "Any file: discharge summary, scan…", "read · search · create"],
  ["Consent", "The patient's permission for your hospital", "read · search · $verify-otp"],
  ["Binary", "File content of a document or report", "read"],
  ["Organization", "Hospital", "read"],
];

const TX = `{
  "resourceType": "Bundle",
  "type": "transaction",
  "entry": [
    {
      "fullUrl": "urn:uuid:visit-1",
      "request": { "method": "POST", "url": "Encounter" },
      "resource": {
        "resourceType": "Encounter", "status": "finished",
        "class": { "code": "EMER" },
        "subject": { "reference": "Patient/PATIENT_ID" },
        "reasonCode": [{ "text": "Chest pain" }],
        "period": { "start": "2026-12-08T10:30:00+05:30" }
      }
    },
    {
      "request": { "method": "POST", "url": "Condition" },
      "resource": {
        "resourceType": "Condition",
        "subject": { "reference": "Patient/PATIENT_ID" },
        "code": { "text": "Unstable angina" }
      }
    },
    {
      "request": { "method": "POST", "url": "MedicationRequest" },
      "resource": {
        "resourceType": "MedicationRequest", "status": "active", "intent": "order",
        "subject": { "reference": "Patient/PATIENT_ID" },
        "groupIdentifier": { "value": "YOUR-RX-1001" },
        "medicationCodeableConcept": { "text": "Aspirin 75 mg" },
        "dosageInstruction": [{ "text": "1 tablet", "timing": { "code": { "text": "once daily" } } }]
      }
    }
  ]
}`;

function useActiveSection() {
  const [active, setActive] = useState("overview");
  useEffect(() => {
    const els = TOC.map(([id]) => document.getElementById(id)).filter(Boolean);
    const obs = new IntersectionObserver((entries) => {
      const vis = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (vis[0]) setActive(vis[0].target.id);
    }, { rootMargin: "-90px 0px -65% 0px" });
    els.forEach((el) => obs.observe(el));
    return () => obs.disconnect();
  }, []);
  return active;
}

export function Developers() {
  const active = useActiveSection();
  return (
    <div className="lp dv">
      <Nav />

      {/* Hero */}
      <section className="dv-hero">
        <div className="lp-wrap dv-hero-grid">
          <div>
            <span className="lp-eyebrow">For hospital IT teams</span>
            <h1>Connect your hospital to CareMyBit</h1>
            <p className="lp-lead">
              Read a patient's history from every hospital, with their permission, and send back what your doctors
              record. A standard <b>HL7 FHIR R4</b> API, the format used by India's ABDM.
            </p>
            <div className="lp-hero-cta">
              <Link className="lp-btn lp-btn-primary lp-btn-lg" to="/register-hospital">Register your hospital</Link>
              <a className="lp-btn lp-btn-ghost lp-btn-lg" href="#auth">Read the quick start</a>
            </div>
          </div>
          <div className="dv-term" aria-hidden="true">
            <div className="dv-term-bar"><i /><i /><i /><span>FHIR R4</span></div>
            <pre>
<span className="c"># full history, with the patient's consent</span>{"\n"}
<span className="k">GET</span> /fhir/r4/Patient/<span className="v">{"{id}"}</span>/$everything{"\n\n"}
<span className="c">200 OK · application/fhir+json</span>{"\n"}
{"{"} <span className="s">"resourceType"</span>: <span className="s">"Bundle"</span>,{"\n"}
{"  "}<span className="s">"meta"</span>: {"{"} <span className="s">"tag"</span>: [{"{"} <span className="s">"code"</span>: <span className="v">"full"</span> {"}"}] {"}"},{"\n"}
{"  "}<span className="s">"entry"</span>: [ Encounter, Condition,{"\n"}
{"    "}MedicationRequest, DiagnosticReport, … ] {"}"}
            </pre>
            <div className="dv-term-base"><span>Base URL</span><code>{BASE}</code></div>
          </div>
        </div>
      </section>

      {/* Patient journey */}
      <section className="dv-journey-sec">
        <div className="lp-wrap">
          <h2 className="dv-h2">When a patient moves to another hospital</h2>
          <div className="dv-flow">
            <div className="dv-flow-step">
              <span className="dv-flow-n">1</span>
              <b>Hospital A records care</b>
              <p>Visit, diagnosis, prescription and ECG report are sent to Ravi's CareMyBit ID by Hospital A's software or portal.</p>
            </div>
            <div className="dv-flow-step">
              <span className="dv-flow-n">2</span>
              <b>Ravi says yes</b>
              <p>At Hospital B he reads out the OTP sent to his phone, or taps Approve in the app. Without that, B sees only his identity.</p>
            </div>
            <div className="dv-flow-step">
              <span className="dv-flow-n">3</span>
              <b>Hospital B sees everything</b>
              <p>Every record shows "recorded by Hospital A". What B adds goes to the same history for the next hospital.</p>
            </div>
          </div>
        </div>
      </section>

      {/* Docs */}
      <section className="dv-docs">
        <div className="lp-wrap dv-docs-grid">
          <aside className="dv-toc">
            <div className="dv-toc-title">On this page</div>
            {TOC.map(([id, label]) => <a key={id} href={`#${id}`} className={active === id ? "on" : ""}>{label}</a>)}
          </aside>

          <div className="dv-doc">
            <section id="overview">
              <h2>Overview</h2>
              <div className="dv-facts">
                <div><small>Base URL</small><code>{BASE}</code></div>
                <div><small>Format</small><span>FHIR R4 · JSON</span></div>
                <div><small>Auth</small><span>Bearer API key</span></div>
                <div><small>Rate limit</small><span>300 requests / min / key</span></div>
              </div>
              <p>Without consent, your hospital sees the patient's identity and the records <b>you</b> wrote. With consent,
                you see their history from every hospital. You can always add new records; the patient is notified.</p>
            </section>

            <section id="auth">
              <h2>1. Authenticate</h2>
              <p>Your hospital admin creates a key under <b>Integration → API Keys</b> in the portal. It is shown once, has
                <code>read</code> and/or <code>write</code> scope, and can be revoked at any time.</p>
              <Code>{`export HP_KEY="hp_live_..."
export HP="${BASE}"

curl $HP/metadata        # capability statement, no key needed`}</Code>
            </section>

            <section id="patient">
              <h2>2. Find or register the patient</h2>
              <p>Search by CareMyBit ID or mobile number. Registering an Aadhaar that already exists returns the existing patient.</p>
              <Code>{`curl ${H} "$HP/Patient?identifier=CMB-IND-GJ-2026-00000001"
curl ${H} "$HP/Patient?phone=9990000001"`}</Code>
              <Code label="new patient">{`curl -X POST $HP/Patient ${HJ} \\
  -d '{
  "resourceType": "Patient",
  "identifier": [{ "system": "https://caremybit.in/fhir/sid/aadhaar", "value": "123412341234" }],
  "name": [{ "given": ["Asha"], "family": "Kumar" }],
  "gender": "female", "birthDate": "1990-01-02",
  "telecom": [{ "system": "phone", "value": "9820012345" }]
}'`}</Code>
            </section>

            <section id="consent">
              <h2>3. Ask the patient for access</h2>
              <div className="dv-methods">
                <div><b>otp</b><span>A code is texted to the patient. They read it out at the desk.</span></div>
                <div><b>app</b><span>The patient approves in the CareMyBit app.</span></div>
                <div className="warn"><b>break_glass</b><span>Emergency only. 24 hours, reason required, patient notified.</span></div>
              </div>
              <p>You get back a <code>Consent</code>: <code>proposed</code> until the patient agrees, then <code>active</code>.</p>
              <Code>{`curl -X POST $HP/Patient/PATIENT_ID/\\$request-access ${HJ} \\
  -d '{
  "resourceType": "Parameters",
  "parameter": [
    { "name": "method", "valueCode": "otp" },
    { "name": "reason", "valueString": "Cardiology admission" },
    { "name": "days",   "valueInteger": 30 }
  ]
}'

# the patient reads out the code
curl -X POST $HP/Consent/CONSENT_ID/\\$verify-otp ${HJ} \\
  -d '{
  "resourceType": "Parameters", "parameter": [{ "name": "otp", "valueString": "123456" }]
}'`}</Code>
            </section>

            <section id="read">
              <h2>4. Read the full history</h2>
              <p>A <code>Bundle</code> whose <code>meta.tag</code> is <code>full</code> or <code>own-records-only</code>.
                Each record has a <code>recorded-by</code> extension naming the hospital that wrote it.</p>
              <Code>{`curl ${H} "$HP/Patient/PATIENT_ID/\\$everything"
curl ${H} "$HP/Patient/PATIENT_ID/\\$everything?_type=Condition,MedicationRequest"
curl ${H} "$HP/DiagnosticReport?patient=PATIENT_ID"
curl ${H} -o report.pdf "$HP/Binary/DOCUMENT_ID"`}</Code>
            </section>

            <section id="write">
              <h2>5. Send what your doctors recorded</h2>
              <p>Post one resource, or several in a <b>transaction</b>: all are saved or none are. Medicines sharing a
                <code>groupIdentifier</code> become one prescription. Files go in base64, up to 10 MB.</p>
              <Code>{`curl -X POST $HP/Condition ${HJ} \\
  -d '{
  "resourceType": "Condition",
  "subject": { "reference": "Patient/PATIENT_ID" },
  "code": { "text": "Hypertension" }
}'

curl -X POST $HP ${HJ} \\
  -d @bundle.json     # transaction`}</Code>
              <details className="dv-details">
                <summary>Example transaction bundle (visit + diagnosis + prescription)</summary>
                <Code label="bundle.json">{TX}</Code>
              </details>
            </section>

            <section id="migrate">
              <h2>Moving records from your old system</h2>
              <p>Use the API for care that happens <b>from now on</b>. For years of history already in your old
                software, use <b>Bring in old records</b> in the portal instead (hospital admin → More → Bring in old records).</p>
              <div className="dv-methods">
                <div><b>API</b><span>New visits, prescriptions and reports, as they happen. The patient is notified each time.</span></div>
                <div><b>Excel / CSV</b><span>Old history in one go: patients, visits, diagnoses, medicines, lab results, allergies, vaccines, surgeries.</span></div>
                <div><b>Old reports</b><span>Scanned PDFs and photos of old reports, up to 200 at a time. Each file name says whose it is.</span></div>
                <div><b>Undo</b><span>Every file brought in can be undone as a whole. API writes can't be undone that way.</span></div>
                <div><b>Patient uploads</b><span>Patients can add old reports themselves. Those naming your hospital wait in Approvals until staff confirm or reject them. Only confirmed ones become your hospital's records.</span></div>
              </div>
              <ul className="dv-checks">
                <li>Export each kind of record from your HIS as Excel (.xlsx) or CSV, up to 5 MB and 5,000 rows a file. Templates are on the page.</li>
                <li>Bring in the patients file first, with your old patient number (MRN / UHID). Later files find the patient by that number.</li>
                <li>Columns are matched by name and can be changed. <b>Check the file</b> shows what will happen and saves nothing.</li>
                <li>Patients are matched by old patient number, CareMyBit ID, Aadhaar, or mobile plus name. Unclear rows are skipped with a reason, never guessed.</li>
                <li>Old records keep their dates, are marked "From old records", send the patient no alerts, start no refill reminders and never show as current medicines.</li>
                <li>Old report files: name each one <code>MRN_DD-MM-YYYY_title.pdf</code> (or start with the mobile number or CareMyBit ID). PDF, JPG, PNG, WEBP or HEIC, up to 10 MB each.</li>
                <li>When everything is in, <b>Tell patients</b> sends each patient of a file one message, in the app and by email, once.</li>
              </ul>
              <p>Don't load old history through the API: each write notifies the patient and is treated as new care.</p>
            </section>

            <section id="resources">
              <h2>Supported resources</h2>
              <div className="dv-res">
                {RESOURCES.map(([r, m, s]) => (
                  <div key={r}><code>{r}</code><span>{m}</span><small>{s}</small></div>
                ))}
              </div>
            </section>

            <section id="rules">
              <h2>Rules that protect patients</h2>
              <ul className="dv-checks">
                <li>Without consent: the patient's identity and your own records, nothing else.</li>
                <li>Consent is per hospital, lasts 1–365 days, and the patient can revoke it any time.</li>
                <li>Break-glass lasts 24 hours, needs a reason, and the patient is told immediately.</li>
                <li>Every read and write is audited with your key and shows in the patient's access log.</li>
                <li>The patient is notified whenever a hospital adds to their record, except for old records brought in from a file.</li>
              </ul>
            </section>

            <section id="errors">
              <h2>Errors &amp; limits</h2>
              <p>Errors are FHIR <code>OperationOutcome</code> resources.</p>
              <div className="dv-errors">
                <div><b>400</b><span>Invalid input. A failed transaction is fully rolled back.</span></div>
                <div><b>401</b><span>Missing, unknown or revoked API key.</span></div>
                <div><b>403</b><span>Key lacks the scope, or the record needs the patient's consent.</span></div>
                <div><b>404</b><span>Unknown resource or unsupported type.</span></div>
                <div><b>429</b><span>More than 300 requests a minute on one key.</span></div>
              </div>
            </section>
          </div>
        </div>
      </section>

      <section className="dv-cta">
        <div className="lp-wrap dv-cta-inner">
          <div>
            <h2>Ready to connect?</h2>
            <p>Register your hospital. Once approved, your admin can create an API key in minutes.</p>
          </div>
          <div className="dv-cta-btns">
            <Link className="lp-btn lp-btn-white lp-btn-lg" to="/register-hospital">Register your hospital</Link>
            <Link className="lp-btn lp-btn-outline-white lp-btn-lg" to="/login">Hospital admin log in</Link>
          </div>
        </div>
      </section>

      <Footer />
    </div>
  );
}
