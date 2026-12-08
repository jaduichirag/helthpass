// Public developer documentation: how a hospital's software connects to HealthPass.
import { useState } from "react";
import { Link } from "react-router-dom";
import { Nav } from "./landing";
import "../landing.css";

const API = (import.meta.env.VITE_API_URL || window.location.origin).replace(/\/+$/, "");
const BASE = `${API}/fhir/r4`;

function Code({ children, lang = "bash" }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="dv-code">
      <button onClick={() => { navigator.clipboard?.writeText(children); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>
        {copied ? "Copied" : "Copy"}
      </button>
      <pre data-lang={lang}><code>{children}</code></pre>
    </div>
  );
}

const STEPS = [
  ["Get an API key", "Your hospital admin opens Integration → API Keys in the HealthPass portal and creates a key for your HIS/EMR. It is shown once; store it as a secret."],
  ["Find the patient", "Search by HealthPass ID or mobile number. New patient? Register them with Aadhaar and mobile; an existing record is matched, never duplicated."],
  ["Ask for consent", "Without consent you see the patient's identity and your own records. To see other hospitals' records, ask: OTP at the desk, approval in the app, or emergency break-glass."],
  ["Read the full history", "Patient/$everything returns visits, diagnoses, medicines, procedures, reports, vaccinations, allergies and documents from every hospital, each tagged with who recorded it."],
  ["Send what you did", "Post each encounter, diagnosis, prescription, report or document as it happens, or many at once in a transaction. The patient is notified and the next hospital will see it."],
];

const MAP = [
  ["Patient", "HealthPass citizen", "read, search (identifier, phone), create"],
  ["Encounter", "Visit (OPD, emergency, admission…)", "create, read, search"],
  ["Condition", "Diagnosis / disease", "create, read, search"],
  ["MedicationRequest", "Prescription line; groupIdentifier = prescription number", "create, read, search"],
  ["Procedure", "Surgery, with implants as focalDevice", "create, read, search"],
  ["DiagnosticReport", "Lab / imaging report; PDF in presentedForm", "create, read, search"],
  ["Immunization", "Vaccination", "create, read, search"],
  ["AllergyIntolerance", "Allergy", "create, read, search"],
  ["DocumentReference", "Any file: discharge summary, scan…", "create, read, search"],
  ["Consent", "Patient's permission for your hospital", "read, search, $verify-otp"],
  ["Binary", "File content of a document or report", "read"],
  ["Organization", "Hospital", "read"],
];

export function Developers() {
  const tx = `{
  "resourceType": "Bundle",
  "type": "transaction",
  "entry": [
    {
      "fullUrl": "urn:uuid:visit-1",
      "request": { "method": "POST", "url": "Encounter" },
      "resource": {
        "resourceType": "Encounter",
        "status": "finished",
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
        "code": { "text": "Unstable angina" },
        "onsetDateTime": "2026-12-08"
      }
    },
    {
      "request": { "method": "POST", "url": "MedicationRequest" },
      "resource": {
        "resourceType": "MedicationRequest",
        "status": "active", "intent": "order",
        "subject": { "reference": "Patient/PATIENT_ID" },
        "groupIdentifier": { "value": "YOUR-RX-1001" },
        "medicationCodeableConcept": { "text": "Aspirin 75 mg" },
        "dosageInstruction": [{ "text": "1 tablet", "timing": { "code": { "text": "once daily" } } }]
      }
    }
  ]
}`;
  return (
    <div className="lp dv">
      <Nav />
      <section className="dv-hero">
        <div className="lp-wrap">
          <span className="lp-eyebrow">For hospital IT teams</span>
          <h1>Connect your hospital to HealthPass</h1>
          <p className="lp-lead">
            One national record for every patient. Your hospital software reads a patient's history from every
            other hospital, with the patient's permission, and sends back what your doctors record. Built on
            <b> HL7 FHIR R4</b>, the global standard for health data exchange and the one used by India's ABDM.
          </p>
          <div className="dv-base"><span>Base URL</span><code>{BASE}</code></div>
          <div className="lp-hero-cta">
            <Link className="lp-btn lp-btn-primary" to="/register-hospital">Register your hospital</Link>
            <Link className="lp-btn lp-btn-ghost" to="/login">Hospital admin log in</Link>
          </div>
        </div>
      </section>

      <section className="lp-section">
        <div className="lp-wrap">
          <h2 className="dv-h2">When a patient moves from one hospital to another</h2>
          <div className="dv-journey">
            <div className="dv-hosp">
              <b>Hospital A</b><span>Treats Ravi for a heart condition</span>
              <ul><li>Visit: chest pain</li><li>Diagnosis: angina</li><li>Prescription: aspirin</li><li>ECG report (PDF)</li></ul>
              <em>Sent to HealthPass by Hospital A's HIS, or typed into the portal</em>
            </div>
            <div className="dv-arrow"><div>HealthPass ID<br />HP-IND-GJ-…</div><span>→</span><small>One record, every hospital adds to it</small></div>
            <div className="dv-hosp">
              <b>Hospital B</b><span>Ravi arrives months later, in another city</span>
              <ul><li>Finds Ravi by HealthPass ID</li><li>Ravi reads out the OTP sent to his phone</li><li>Sees Hospital A's records, marked “recorded by Hospital A”</li><li>Adds its own visit, which Hospital A will see next time</li></ul>
              <em>Without Ravi's OK, Hospital B sees only his identity and its own records</em>
            </div>
          </div>
        </div>
      </section>

      <section className="lp-section lp-soft">
        <div className="lp-wrap">
          <h2 className="dv-h2">How integration works</h2>
          <ol className="dv-steps">
            {STEPS.map(([t, d], i) => <li key={t}><span>{i + 1}</span><div><b>{t}</b><p>{d}</p></div></li>)}
          </ol>
        </div>
      </section>

      <section className="lp-section">
        <div className="lp-wrap dv-doc">
          <h2 className="dv-h2">Quick start</h2>

          <h3>1. Authenticate</h3>
          <p>Every call carries your hospital's API key. Keys have <code>read</code> and/or <code>write</code> scope and can be revoked any time from the portal.</p>
          <Code>{`export HP_KEY="hp_live_..."     # from Integration → API Keys
curl ${BASE}/metadata          # capability statement, no key needed`}</Code>

          <h3>2. Find or register the patient</h3>
          <Code>{`curl -H "Authorization: Bearer $HP_KEY" \\
  "${BASE}/Patient?identifier=https://healthpass.in/fhir/sid/healthpass-id|HP-IND-GJ-2026-00000001"

# or by mobile number
curl -H "Authorization: Bearer $HP_KEY" "${BASE}/Patient?phone=9990000001"

# new patient (an existing Aadhaar returns the existing record, 200 instead of 201)
curl -X POST -H "Authorization: Bearer $HP_KEY" -H "Content-Type: application/fhir+json" \\
  ${BASE}/Patient -d '{
  "resourceType": "Patient",
  "identifier": [{ "system": "https://healthpass.in/fhir/sid/aadhaar", "value": "123412341234" }],
  "name": [{ "given": ["Asha"], "family": "Kumar" }],
  "gender": "female", "birthDate": "1990-01-02",
  "telecom": [{ "system": "phone", "value": "9820012345" }]
}'`}</Code>

          <h3>3. Ask the patient for access</h3>
          <p>
            <b>method</b> is <code>otp</code> (code texted to the patient, they read it out), <code>app</code> (patient approves
            in the HealthPass app) or <code>break_glass</code> (emergency: 24 hours, reason required, patient notified).
            The answer is a <code>Consent</code> resource: <code>proposed</code> until the patient agrees, then <code>active</code>.
          </p>
          <Code>{`curl -X POST -H "Authorization: Bearer $HP_KEY" -H "Content-Type: application/fhir+json" \\
  ${BASE}/Patient/PATIENT_ID/\\$request-access -d '{
  "resourceType": "Parameters",
  "parameter": [
    { "name": "method", "valueCode": "otp" },
    { "name": "reason", "valueString": "Cardiology admission" },
    { "name": "days",   "valueInteger": 30 }
  ]
}'

# the patient reads out the code
curl -X POST -H "Authorization: Bearer $HP_KEY" -H "Content-Type: application/fhir+json" \\
  ${BASE}/Consent/CONSENT_ID/\\$verify-otp -d '{
  "resourceType": "Parameters", "parameter": [{ "name": "otp", "valueString": "123456" }]
}'`}</Code>

          <h3>4. Read the full history</h3>
          <p>
            Returns a <code>Bundle</code>. <code>meta.tag</code> says <code>full</code> or <code>own-records-only</code>. Each record has a
            <code> recorded-by</code> extension naming the hospital that wrote it. Narrow it with <code>_type</code>, or search one type
            with <code>?patient=</code>.
          </p>
          <Code>{`curl -H "Authorization: Bearer $HP_KEY" "${BASE}/Patient/PATIENT_ID/\\$everything"
curl -H "Authorization: Bearer $HP_KEY" "${BASE}/Patient/PATIENT_ID/\\$everything?_type=Condition,MedicationRequest"
curl -H "Authorization: Bearer $HP_KEY" "${BASE}/DiagnosticReport?patient=PATIENT_ID"
curl -H "Authorization: Bearer $HP_KEY" -o report.pdf "${BASE}/Binary/DOCUMENT_ID"`}</Code>

          <h3>5. Send what your doctors recorded</h3>
          <p>
            Post one resource at a time, or several in a <b>transaction</b>: all are saved or none are. Entries can point to
            each other with <code>urn:uuid</code> full URLs. Medicines with the same <code>groupIdentifier</code> become one prescription.
            Files go in base64 (<code>DocumentReference.content.attachment.data</code> or <code>DiagnosticReport.presentedForm</code>, up to 10 MB).
          </p>
          <Code lang="json">{tx}</Code>
          <Code>{`curl -X POST -H "Authorization: Bearer $HP_KEY" -H "Content-Type: application/fhir+json" \\
  ${BASE} -d @bundle.json`}</Code>

          <h3>What maps to what</h3>
          <div className="dv-table"><table>
            <thead><tr><th>FHIR resource</th><th>In HealthPass</th><th>Supported</th></tr></thead>
            <tbody>{MAP.map(([r, m, s]) => <tr key={r}><td><code>{r}</code></td><td>{m}</td><td>{s}</td></tr>)}</tbody>
          </table></div>

          <h3>Rules that protect patients</h3>
          <ul className="dv-rules">
            <li>Without consent you get the patient's identity and the records <b>your</b> hospital wrote. Nothing else.</li>
            <li>Consent is per hospital and expires (1 to 365 days). The patient can revoke it at any time from the app.</li>
            <li>Break-glass is for emergencies only: it lasts 24 hours, needs a reason, and the patient is told immediately.</li>
            <li>Every read and write is written to the audit log with your key, and appears in the patient's access log.</li>
            <li>The patient is notified whenever a hospital adds something to their record.</li>
          </ul>

          <h3>Errors and limits</h3>
          <p>
            Errors are FHIR <code>OperationOutcome</code> resources with the usual HTTP status: <code>401</code> bad or revoked key,
            <code> 403</code> missing scope or consent, <code>404</code> unknown resource, <code>400</code> invalid input (a failed transaction
            is fully rolled back). Each key may make 300 requests a minute (<code>429</code> beyond that).
          </p>
        </div>
      </section>

      <footer className="lp-footer">
        <div className="lp-wrap lp-copy">© {new Date().getFullYear()} HealthPass · <Link to="/">Home</Link> · <Link to="/register-hospital">Register a hospital</Link></div>
      </footer>
    </div>
  );
}
