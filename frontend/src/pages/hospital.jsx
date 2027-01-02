import { useEffect, useState } from "react";
import { MobileInput, isMobile } from "../mobile";
import { useNavigate, useParams, Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { Badge, PageTitle, Empty, Modal, ActivityFeed, GettingStarted, PageLoader, toast, Icon } from "../components";
import { AccessPanel, SourceTag } from "./interop";
import { VisitInvites, VitalsForm, AdmitForm, ReferralForm, VisitForm, FrontDeskPanel, fmtTime, DischargeModal } from "./operations";
import { MoveModal } from "./beds";
import { ScanList, ScanUploadForm } from "./imaging";
import { PatientCover } from "./insurance";
import { LabReportForm } from "./lab";
import { useSetup } from "../setup";
import { QrScanner, ScanButton } from "../qr/QrScanner";
import { DeskMobileButton } from "./contact";
import { parseScan, findPatientByScan } from "../qr/parse";
import { t } from "../i18n";
import { ReportStatus } from "./selfreport";
const tr = t;   // for places where "t" is a local name

function Loading({ q }) { return q.loading ? <PageLoader /> : q.error ? <div className="error">{q.error}</div> : null; }

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}


const STAFF_ROLE = { nurse: "Nurse", receptionist: "Reception" };
const QSTATUS = { scheduled: "Booked", waiting: "Waiting", in_consultation: "With doctor" };

export function HospitalDashboard() {
  const q = useData("/hospitals/dashboard");
  const { has, can } = useSetup();
  if (q.loading || q.error) return <><PageTitle title="Dashboard" /><Loading q={q} /></>;
  const d = q.data;
  const role = d.role;
  const isDoctor = !!d.me;
  const staff = d.staff;
  const hospitalPending = d.hospital.status !== "approved";
  const doctorPending = isDoctor && d.me.status !== "approved";
  const locked = hospitalPending || doctorPending;
  const qn = d.queue || {};
  const first = (n) => (n || "").split(" ")[0];
  const title = isDoctor ? `${greeting()}, ${d.me.name}` : staff ? `${greeting()}, ${first(staff.name)}` : d.hospital.name;
  const sub = isDoctor ? `${d.me.specialization || "Doctor"} · ${d.hospital.name}${d.me.visiting ? " (visiting)" : ""}`
    : staff ? `${STAFF_ROLE[staff.role]}${staff.department ? ` · ${staff.department}` : ""} · ${d.hospital.name}` : `Hospital code ${d.hospital.code || "—"}`;
  const actions = [
    [ "/h/appointments", "calendar", isDoctor ? "My queue" : "Queue and bookings", t("{n} waiting", { n: qn.waiting || 0 })],
    ...(can("patients.register") ? [["/h/register-patient", "user", "New patient", t("Register at the desk")]] : []),
    ...(has("inpatients") ? [["/h/beds", "bed", "Beds", (d.inpatients === 1 ? t("1 in-patient") : t("{n} in-patients", { n: d.inpatients || 0 }))]] : []),
    ...(has("billing") && can("billing.make") ? [["/h/billing", "bill", "New bill", t("Charge or take payment")]] : []),
    ...(role === "hospital_admin" ? [["/h/staff", "patients", "Staff", (d.active_doctors === 1 ? t("1 doctor") : t("{n} doctors", { n: d.active_doctors || 0 }))]] : []),
    ...(has("referrals") ? [["/h/referrals", "share", "Referrals", d.referrals_in ? t("{n} new", { n: d.referrals_in }) : t("Send or receive")]] : []),
  ].slice(0, 4);
  const needs = [
    ...(d.referrals_in ? [["/h/referrals", (d.referrals_in === 1 ? t("1 referral received, not yet seen") : t("{n} referrals received, not yet seen", { n: d.referrals_in }))]] : []),
    ...(role === "hospital_admin" && d.pending_doctors ? [["/h/staff", (d.pending_doctors === 1 ? t("1 doctor waiting for verification") : t("{n} doctors waiting for verification", { n: d.pending_doctors }))]] : []),
    ...(qn.waiting ? [["/h/appointments", (qn.waiting === 1 ? t("1 patient waiting") : t("{n} patients waiting", { n: qn.waiting }))]] : []),
  ];
  return (
    <>
      <div className="dash-head">
        <div><h1>{title}</h1><p className="muted">{sub}</p></div>
        <Badge status={isDoctor ? d.me.status : staff ? staff.status : d.hospital.status} />
      </div>

      {hospitalPending && (
        <div className="alert-strip">
          <div><b>Your hospital is {d.hospital.status === "pending" ? "under review" : d.hospital.status}.</b>{" "}
            {d.hospital.status === "pending"
              ? "The CareMyBit team checks every hospital before it can open patient records. This usually takes 1–2 working days. Meanwhile you can add your departments, staff and visit-note formats."
              : "Patient records are locked. Contact the CareMyBit team to resolve this."}</div>
        </div>
      )}
      {!hospitalPending && doctorPending && (
        <div className="alert-strip">
          <div><b>Your doctor account is {d.me.status === "pending" ? "awaiting verification" : d.me.status}.</b>{" "}
            Patient records unlock once the platform verifies your medical registration. Ask your hospital admin if this takes long.</div>
        </div>
      )}

      {isDoctor && d.invites > 0 && <VisitInvites onChange={q.reload} />}

      <GettingStarted role={role} done={{
        departments: d.departments > 0,
        doctors: d.active_doctors + d.pending_doctors > 0,
        staff: d.staff_count > 0,
        patient: d.recent_patients.length > 0,
        records: isDoctor && d.records_added_30d > 0,
      }} />

      <h2 className="today-ask">{t("Who is the patient?")}</h2>
      <TodayFind />

      <div className="today-acts">
        {actions.map(([to, icon, label, note]) => (
          <Link key={to + label} to={to} className="today-act">
            <Icon name={icon} size={24} /><b>{t(label)}</b><span>{note}</span>
          </Link>
        ))}
      </div>

      <div className="dash-cols section-gap">
        <div className="card">
          <div className="card-head"><h3>{t(isDoctor ? "Waiting for me" : "Waiting now")}</h3><Link to="/h/appointments">{t("Whole queue")}</Link></div>
          {d.today.length ? (
            <ul className="today-q">
              {d.today.map((a) => (
                <li key={a.id}>
                  <span className="today-token">{a.token_number ? a.token_number : fmtTime(a.scheduled_at)}</span>
                  <div>
                    <b>{a.patient?.name || t("Patient")}</b>
                    <small>{[!isDoctor && (a.doctor?.name || t("No doctor yet")), a.reason || a.department, t(QSTATUS[a.status])].filter(Boolean).join(" · ")}</small>
                  </div>
                  {a.patient && !locked && <Link className="btn sm" to={`/h/patients/${a.patient.citizen_id}`}>{t("Open")}</Link>}
                </li>
              ))}
            </ul>
          ) : <div className="list-empty">{t(role === "receptionist" ? "No one waiting. Add a walk-in from the queue." : "No one waiting right now.")}</div>}
        </div>
        <div className="side-stack">
          {needs.length > 0 && (
            <div className="card">
              <h3>{t("Needs you")}</h3>
              <ul className="today-needs">{needs.map(([to, text]) => <li key={to + text}><Link to={to}>{text}</Link></li>)}</ul>
            </div>
          )}
          <div className="card">
            <h3>{t("Recently opened")}</h3>
            {d.recent_patients.length ? (
              <ul className="mini-list">
                {d.recent_patients.map((p) => (
                  <li key={p.citizen_id}>
                    {locked ? <b>{p.name}</b> : <Link to={`/h/patients/${p.citizen_id}`}><b>{p.name}</b></Link>}
                    <small>{p.healthpass_id}</small>
                  </li>
                ))}
              </ul>
            ) : <p className="muted" style={{ margin: 0, fontSize: 13.5 }}>{t("Patients you open will be listed here for quick access.")}</p>}
          </div>
        </div>
      </div>
    </>
  );
}

// The big "Who is the patient?" box on Today: type and press Enter, or scan the card.
function TodayFind() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [scan, setScan] = useState(false);
  const [err, setErr] = useState("");
  const scanned = async (text) => {
    setScan(false); setErr("");
    const s = parseScan(text);
    if (s.kind === "share" || s.kind === "patient") { nav(`/h/patients?q=${encodeURIComponent(s.kind === "share" ? text : s.id)}`); return; }
    try { const r = await findPatientByScan(api, text, t); if (r.patient) nav(`/h/patients/${r.patient.citizen_id}`); else setErr(r.error); }
    catch (x) { setErr(x.message); }
  };
  return (
    <>
      <form className="today-find" role="search" onSubmit={(e) => { e.preventDefault(); if (q.trim().length >= 3) nav(`/h/patients?q=${encodeURIComponent(q.trim())}`); }}>
        <label className="today-box">
          <Icon name="search" size={22} />
          <span className="sr-only">{t("Find a patient")}</span>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Name, mobile number, CareMyBit ID, Aadhaar or share code")} autoComplete="off" />
        </label>
        <button type="button" className="btn today-scan" onClick={() => setScan(true)}><Icon name="scan" size={20} />{t("Scan card")}</button>
      </form>
      {scan && <QrScanner title={t("Scan the patient's health card")} hint={t("Point the camera at the QR code on the patient's CareMyBit card or phone.")}
        onResult={scanned} onClose={() => setScan(false)} />}
      {err && <div className="error">{err}</div>}
    </>
  );
}

export function PatientSearch() {
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const [q, setQ] = useState(sp.get("q") || "");
  const [results, setResults] = useState(null);
  const [err, setErr] = useState("");
  const [scan, setScan] = useState(false);
  const run = async (text) => {
    setErr("");
    const s = parseScan(text);
    if (s.kind === "certificate") { setErr(t("That is a certificate QR, not a patient's health card.")); return; }
    if (s.kind === "share") {
      try {
        const g = await api.post("/care-access/redeem", { code: s.code });
        toast(g.scope === "full" ? t("{name} shared their full records with you", { name: g.patient_name })
          : g.scope === "some" ? t("{name} shared {n} records with you", { name: g.patient_name, n: g.items_count || 0 })
          : t("{name} shared their emergency details with you", { name: g.patient_name }));
        nav(`/h/patients/${g.citizen_id}`);
      } catch (e) { setErr(e.message); }
      return;
    }
    const query = s.kind === "patient" ? s.id : text.trim();
    try {
      const rows = await api.get(`/hospitals/patients/search?q=${encodeURIComponent(query)}`);
      if (s.kind === "patient" && rows.length === 1) { nav(`/h/patients/${rows[0].citizen_id}`); return; }
      setResults(rows);
    } catch (e) { setErr(e.message); }
  };
  const search = (e) => { e.preventDefault(); run(q); };
  useEffect(() => { if (sp.get("q")) run(sp.get("q")); }, []);
  const scanned = (text) => { setScan(false); const s = parseScan(text); if (s.kind === "patient") setQ(s.id); run(text); };
  return (
    <>
      <PageTitle title="Find a patient" />
      <div className="card">
        <form onSubmit={search} className="find-row">
          <div><label htmlFor="ps-q">{t("CareMyBit ID, mobile number, Aadhaar, name, or the patient's 6-digit share code")}</label>
            <input id="ps-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("CMB-IND-GJ-…, 98765 43210, Ravi or 482 913")} minLength={3} autoFocus /></div>
          <button className="btn">{t("Search")}</button>
          <ScanButton onClick={() => setScan(true)} label={t("Scan card or share code")} />
        </form>
      </div>
      {scan && <QrScanner title={t("Scan the patient's health card")} hint={t("Point the camera at the QR code on the patient's CareMyBit card or phone.")}
        onResult={scanned} onClose={() => setScan(false)} />}
      {err && <div className="error">{err}</div>}
      {results && (results.length ? (
        <div className="card section-gap"><table>
          <thead><tr><th>{t("Name")}</th><th>{t("CareMyBit ID")}</th><th>{t("Age")}</th><th>{t("Gender")}</th><th></th></tr></thead>
          <tbody>{results.map((p) => (
            <tr key={p.citizen_id}><td>{p.name}{p.looked_after_by && <small className="muted block">{t("Looked after by {who}", { who: p.looked_after_by })}</small>}</td><td>{p.healthpass_id}</td><td>{p.age ?? "—"}</td><td>{p.gender ? t(p.gender) : ""}</td>
              <td><Link className="btn secondary" to={`/h/patients/${p.citizen_id}`}>{t("Open")}</Link></td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No patient found. Check the ID or number, or register them as a new patient." />)}
      {!results && (
        <p className="muted" style={{ fontSize: 13.5 }}>
          {t("Scan the QR on the patient's health card or share screen, or ask for their CareMyBit ID or mobile number. If the patient made a share code in their app, type it here to open what they shared.")}
        </p>
      )}
    </>
  );
}

export function RegisterPatient() {
  const nav = useNavigate();
  const [form, setForm] = useState({ aadhaar_number: "", mobile_number: new URLSearchParams(window.location.search).get("mobile") || "", first_name: "", last_name: "", gender: "", blood_group: "" });
  const [err, setErr] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault(); setErr("");
    try { const p = await api.post("/hospitals/patients/register", form); nav(`/h/patients/${p.citizen_id}`); }
    catch (e) { setErr(e.message); }
  };
  const [scan, setScan] = useState(false);
  const scanned = async (text) => {
    setScan(false); setErr("");
    try { const r = await findPatientByScan(api, text, t); if (r.patient) nav(`/h/patients/${r.patient.citizen_id}`); else setErr(r.error); }
    catch (x) { setErr(x.message); }
  };
  return (
    <>
      <PageTitle title="Register Patient" />
      <div className="card scan-tip" style={{ maxWidth: 640 }}>
        <div><b>{t("Already has a CareMyBit card?")}</b><div className="muted small">{t("Scan it to open their existing record. No need to register again.")}</div></div>
        <ScanButton onClick={() => setScan(true)} label={t("Scan health card")} />
      </div>
      {scan && <QrScanner title={t("Scan the patient's health card")} onResult={scanned} onClose={() => setScan(false)} />}
      {err && <div className="error">{err}</div>}
      <div className="card" style={{ maxWidth: 640 }}>
        <form onSubmit={submit}>
          <div className="row">
            <div><label>First name</label><input value={form.first_name} onChange={set("first_name")} required /></div>
            <div><label>Last name</label><input value={form.last_name} onChange={set("last_name")} /></div>
          </div>
          <label>Aadhaar (12 digits)</label><input value={form.aadhaar_number} onChange={(e) => setForm({ ...form, aadhaar_number: e.target.value.replace(/\D/g, "").slice(0, 12) })} inputMode="numeric" maxLength={12} required />
          <label>{t("Mobile number")}</label><MobileInput value={form.mobile_number} onChange={(v) => setForm({ ...form, mobile_number: v })} required />
          <div className="row">
            <div><label>Gender</label><select value={form.gender} onChange={set("gender")}><option value="">—</option><option>Male</option><option>Female</option><option>Other</option></select></div>
            <div><label>Blood group</label><select value={form.blood_group} onChange={set("blood_group")}><option value="">—</option>{["O+","O-","A+","A-","B+","B-","AB+","AB-"].map(b=> <option key={b}>{b}</option>)}</select></div>
          </div>
          <button className="btn section-gap" disabled={!isMobile(form.mobile_number) || form.aadhaar_number.replace(/\D/g, "").length !== 12}>Register & open profile</button>
          <p className="muted" style={{ fontSize: 12 }}>If the Aadhaar already exists, the existing CareMyBit account is linked instead of duplicated.</p>
        </form>
      </div>
    </>
  );
}

const RECORD_FORMS = {
  disease: { label: "Add diagnosis", fields: [["disease_name", "Condition", true], ["notes", "Notes", false]] },
  report: { label: "Upload report", fields: [["report_type", "Report type", true]] },
  vaccination: { label: "Add vaccination", fields: [["vaccine_name", "Vaccine", true], ["dose_number", "Dose number", false]] },
};

const ADD_ACTIONS = [
  ["visit", "Visit note", "In your hospital's format, with follow-up"],
  ["vitals", "Vitals", "BP, pulse, temperature, SpO₂, weight"],
  ["prescription", "Prescription", "Medicines, dose and duration"],
  ["disease", "Diagnosis", "A condition or disease"],
  ["surgery", "Surgery", "Procedure and outcome"],
  ["report", "Lab report", "Blood test, imaging…"],
  ["vaccination", "Vaccination", "Vaccine and dose"],
  ["scan", "Scan images (DICOM)", "X-ray, CT, MRI: a whole folder or CD"],
  ["document", "Document", "Upload a PDF, photo or file"],
  ["certificate", "Certificate", "Signed, QR-verifiable"],
  ["admission", "Admission", "Admit to a ward and bed"],
  ["referral", "Referral", "To another doctor or hospital"],
];
// What each role may add (reception adds nothing clinical).
const ADD_BY_ROLE = {
  nurse: ["visit", "vitals", "report", "vaccination", "scan", "document"],
};

const dateOf = (v) => (v ? new Date(v) : null);
const fmtD = (v) => (v ? new Date(v).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");

// Kinds that belong to a feature the hospital can turn off.
const ADD_FEATURE = { scan: "scans", admission: "inpatients", referral: "referrals" };

function AddRecordMenu({ onPick, role, admitted }) {
  const [open, setOpen] = useState(false);
  const { has, can } = useSetup();
  const allowed = ADD_BY_ROLE[role];
  return (
    <div className="menu-wrap">
      <button className="btn" onClick={() => setOpen(!open)}>+ Add record <span className="caret">▾</span></button>
      {open && (<>
        <div className="menu-scrim" onClick={() => setOpen(false)} />
        <div className="menu">
          {ADD_ACTIONS.filter(([k]) => (!allowed || allowed.includes(k)) && (!ADD_FEATURE[k] || has(ADD_FEATURE[k]))
            && (k !== "vitals" || can("records.vitals"))).map(([k, t, d]) => (
            k === "admission" && admitted ? (
              // Already in a bed here: a second admission isn't allowed, so say what to do instead.
              <button key={k} disabled className="menu-off" title={tr("Already admitted here")}>
                <b>{t}</b><small>{tr("Already admitted. Use Move bed or Discharge at the top of this page.")}</small>
              </button>
            ) : (
            <button key={k} onClick={() => { setOpen(false); onPick(k); }}>
              <b>{t}</b><small>{d}</small>
            </button>)
          ))}
        </div>
      </>)}
    </div>
  );
}

export function vitalsLine(x) {
  return [x.bp_systolic && x.bp_diastolic && `BP ${x.bp_systolic}/${x.bp_diastolic}`, x.pulse && `Pulse ${x.pulse}`,
    x.temperature_f && `${x.temperature_f}°F`, x.spo2 && `SpO₂ ${x.spo2}%`, x.resp_rate && `Resp ${x.resp_rate}`,
    x.weight_kg && `${x.weight_kg} kg`, x.height_cm && `${x.height_cm} cm`,
    x.blood_sugar && `Sugar ${x.blood_sugar}${x.sugar_type ? ` (${x.sugar_type.toLowerCase()})` : ""}`].filter(Boolean).join(" · ") || "Vitals";
}

function initialsOf(p) {
  return `${(p.first_name || "?")[0]}${(p.last_name || "")[0] || ""}`.toUpperCase();
}

function buildTimeline(d) {
  const items = [];
  const push = (kind, date, title, sub, row) => items.push({ kind, date: dateOf(date), title, sub, row });
  (d.visits || []).forEach((v) => push("Visit", v.visit_date, v.reason, [v.visit_type, v.doctor_name, v.follow_up_date && `Follow-up ${fmtD(v.follow_up_date)}`].filter(Boolean).join(" · "), v));
  (d.vitals || []).forEach((x) => push("Vitals", x.recorded_at, vitalsLine(x), x.recorded_by_name, x));
  (d.admissions || []).forEach((x) => push("Admission", x.admitted_at, x.reason, [x.ward, x.bed && `Bed ${x.bed}`, x.status === "discharged" && `Discharged ${fmtD(x.discharged_at)}`].filter(Boolean).join(" · "), x));
  (d.referrals || []).forEach((x) => push("Referral", x.created_date, `To ${x.to_name}`, [x.to_department, x.urgency !== "routine" && x.urgency].filter(Boolean).join(" · "), x));
  (d.diseases || []).forEach((x) => push("Diagnosis", x.diagnosis_date, x.disease_name, x.status, x));
  (d.prescriptions || []).forEach((x) => push("Prescription", x.prescription_date,
    (x.items || []).map((i) => i.medicine_name).join(", ") || x.prescription_number, x.diagnosis, x));
  (d.surgeries || []).forEach((x) => push("Surgery", x.surgery_date, x.surgery_name, x.outcome, x));
  (d.reports || []).forEach((x) => push("Report", x.report_date, x.report_type, x.report_number, x));
  (d.vaccinations || []).forEach((x) => push("Vaccination", x.vaccination_date, x.vaccine_name, x.dose_number ? `Dose ${x.dose_number}` : "", x));
  (d.documents || []).forEach((x) => push("Document", x.created_date, x.title || x.filename, x.category, x));
  (d.scans || []).forEach((x) => push("Scan", x.completed_at || x.created_date, x.title, `${x.kind} · ${x.instance_count} images`, x));
  (d.certificates || []).forEach((x) => push("Certificate", x.issue_date || x.created_date, x.certificate_type, x.certificate_number, x));
  return items.sort((a, b) => (b.date || 0) - (a.date || 0));
}

// Who looks after a child or elder without a phone, and where the consent OTP goes.
function CarerNote({ family }) {
  if (!family?.looked_after_by?.length) return null;
  const who = family.looked_after_by.map((g) => `${g.name} (${t(g.relationship)})`).join(", ");
  return (
    <div className="alert-strip soft carer-note">
      <div>{t("Looked after by {who}.", { who })} {family.otp_goes_to ? t("The consent OTP goes to {phone}.", { phone: family.otp_goes_to }) : ""}</div>
    </div>
  );
}

function FamilyHistoryCard({ family }) {
  if (!family || family.history == null) return null;
  return (
    <div className="card section-gap">
      <h3>{t("Family history")}</h3>
      <p className="muted small" style={{ marginTop: 2 }}>{t("Only long-term condition names, from relatives who allowed it, plus what the family wrote themselves.")}</p>
      {family.history.length ? (
        <table><thead><tr><th>{t("Relative")}</th><th>{t("Condition")}</th><th>{t("Source")}</th></tr></thead>
          <tbody>{family.history.map((h, i) => (
            <tr key={i}><td>{h.relative}</td><td>{h.condition}{h.note ? <small className="muted"> · {h.note}</small> : null}</td>
              <td>{h.source === "record" ? <span className="badge blue">{t("Hospital record")}</span> : <span className="badge orange">{t("Written by family")}</span>}</td></tr>
          ))}</tbody></table>
      ) : <p className="muted small">{t("No family history shared yet.")}</p>}
    </div>
  );
}

// Shown at the top of a patient's file while they are admitted here: where they are, and the two
// things staff most often need next, without going to In-patients.
function AdmittedBanner({ d, onChange }) {
  const { session } = useAuth();
  const { can } = useSetup();
  const adm = (d.admissions || []).find((x) => x.own_record && x.status === "admitted");
  const canMove = !!adm && can("beds.manage");
  const board = useData(canMove ? "/hospitals/beds/board" : null);
  const [open, setOpen] = useState(null);
  if (!adm) return null;
  const name = [d.profile?.first_name, d.profile?.last_name].filter(Boolean).join(" ");
  const days = Math.max(1, Math.ceil((Date.now() - new Date(adm.admitted_at.endsWith("Z") ? adm.admitted_at : adm.admitted_at + "Z")) / 864e5));
  const place = [adm.ward, adm.bed && t("Bed {bed}", { bed: adm.bed })].filter(Boolean).join(" · ");
  const canDischarge = ["doctor", "hospital_admin"].includes(session?.role);
  const hasBeds = !!board.data?.wards?.length;
  const done = (ok) => { setOpen(null); if (ok) onChange(); };
  return (
    <div className="adm-banner">
      <div className="adm-ico" aria-hidden="true">🛏️</div>
      <div className="adm-text">
        <b>{t("Admitted here")}{place ? ` · ${place}` : ` · ${t("Waiting for a bed")}`}</b>
        <span>{t("Day {n}", { n: days })}{adm.reason ? ` · ${adm.reason}` : ""}{adm.doctor_name ? ` · ${adm.doctor_name}` : ""}</span>
      </div>
      <div className="adm-acts">
        {canMove && hasBeds && <button className="btn sm ghost" onClick={() => setOpen("move")}>{adm.bed_id ? t("Move bed") : t("Give a bed")}</button>}
        {canDischarge && <button className="btn sm" onClick={() => setOpen("discharge")}>{t("Discharge")}</button>}
      </div>
      {open === "move" && <MoveModal adm={{ ...adm, name, place }} board={board.data} onClose={(ok) => { done(ok); if (ok) board.reload(); }} />}
      {open === "discharge" && <DischargeModal adm={{ ...adm, name }} onClose={done} />}
    </div>
  );
}

export function PatientProfile() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const appt = params.get("appt");
  const { session } = useAuth();
  const q = useData(`/hospitals/patients/${id}`);
  const [modal, setModal] = useState(null);
  const [tabKey, setTab] = useState(params.get("tab") || "overview");
  const { has: hasFeature, can: canDo } = useSetup();
  if (q.loading || q.error) return <><PageTitle title="Patient" /><Loading q={q} /></>;
  const d = q.data;
  const p = d.profile;
  if (d.front_desk) return <FrontDeskProfile d={d} id={id} reload={q.reload} />;
  const latestVitals = d.vitals?.[0];
  const timeline = buildTimeline(d);
  const active = (d.diseases || []).filter((x) => (x.status || "").toLowerCase() !== "resolved");
  // Four tabs; each holds the old sections that belong together.
  const GROUPS = {
    overview: ["overview"],
    visits: ["visits", "stays", "vitals", "procedures"],
    meds: ["meds", "conditions", "immun"],
    files: ["results", "scans", "certs"],
  };
  const PART = {
    visits: ["Visits", d.visits?.length], stays: ["Stays & referrals", (d.admissions?.length || 0) + (d.referrals?.length || 0)],
    vitals: ["Vitals", d.vitals?.length], procedures: ["Surgeries", d.surgeries?.length],
    meds: ["Prescriptions", d.prescriptions?.length], conditions: ["Conditions and allergies", (d.diseases?.length || 0) + (d.allergies?.length || 0)],
    immun: ["Vaccinations", d.vaccinations?.length],
    results: ["Reports & files", (d.reports?.length || 0) + (d.documents?.length || 0)], scans: ["Scans", d.scans?.length], certs: ["Certificates", d.certificates?.length],
  };
  const count = (g) => GROUPS[g].reduce((n, k) => n + (PART[k]?.[1] || 0), 0);
  const tabs = [["overview", "Summary", null], ["visits", "Visits", count("visits")], ["meds", "Medicines", count("meds")], ["files", "Files", count("files")]];
  const groupOf = (k) => Object.keys(GROUPS).find((g) => GROUPS[g].includes(k)) || "overview";
  const tab = groupOf(tabKey);
  const show = (k) => GROUPS[tab].includes(k);
  const Part = ({ k }) => (GROUPS[tab].length > 1 ? <h2 className="part-head">{t(PART[k][0])}{PART[k][1] ? <span className="count">{PART[k][1]}</span> : null}</h2> : null);

  return (
    <>
      <Link to="/h/patients" className="back-link">← Patients</Link>

      <div className="card ph-card">
      <div className="patient-head">
        {d.photo ? <img className="ph-avatar photo" src={d.photo} alt={t("Patient photo")} /> : <div className="ph-avatar">{initialsOf(p)}</div>}
        <div className="ph-main">
          <h1>{p.first_name} {p.last_name || ""}</h1>
          <div className="ph-id">{p.healthpass_id}</div>
          <div className="ph-chips">
            <span>{d.age ?? "—"} yrs</span>
            <span>{p.gender || "Gender —"}</span>
            <span className="blood">{p.blood_group || "Blood group —"}</span>
            {p.organ_donor && <span>Organ donor</span>}
          </div>
        </div>
        <div className="ph-actions">
          {["hospital_admin", "receptionist"].includes(session?.role) && <DeskMobileButton citizenId={id} name={p.first_name} />}
          {["hospital_admin", "doctor", "nurse"].includes(session?.role) && <Link className="btn" to={`/h/consult/${id}${appt ? `?appt=${appt}` : ""}`}>{t("Start visit")}</Link>}
          <AddRecordMenu onPick={setModal} role={session?.role} admitted={(d.admissions || []).some((x) => x.own_record && x.status === "admitted")} />
        </div>
      </div>
      <AdmittedBanner d={d} onChange={q.reload} />
      {d.access && <AccessPanel compact citizenId={id} access={d.access} onChange={q.reload} />}
      </div>
      {appt && (
        <div className="alert-strip info">
          <div><b>{t("In consultation.")}</b> {t("Write up the whole visit on one screen to finish this appointment.")}</div>
          <Link className="btn sm" to={`/h/consult/${id}?appt=${appt}`}>{t("Open the visit")}</Link>
        </div>
      )}

      <CarerNote family={d.family} />
      <FamilyHistoryCard family={d.family} />

      <div className="ptabs ptabs-pills" role="tablist">
        {tabs.map(([k, label, n]) => (
          <button key={k} role="tab" className={tab === k ? "on" : ""} onClick={() => setTab(k)}>
            {t(label)}{n ? <span className="count">{n}</span> : null}
          </button>
        ))}
      </div>

      {show("overview") && (
        <div className="overview-grid">
          <div className="card">
            <h3>Recent activity</h3>
            {timeline.length ? (
              <ul className="timeline">
                {timeline.slice(0, 12).map((e, i) => (
                  <li key={i}>
                    <span className={`tl-dot k-${e.kind.toLowerCase()}`} />
                    <div className="tl-body">
                      <div className="tl-top"><span className="tl-kind">{e.kind}</span><span className="tl-date">{fmtD(e.date)}</span></div>
                      <div className="tl-title">{e.kind === "Scan" ? <Link to={`/scans/${e.row.id}`}>{e.title}</Link> : e.title}</div>
                      {e.sub && <div className="tl-sub">{e.sub}</div>}
                    </div>
                    <SourceTag row={e.row} />
                  </li>
                ))}
              </ul>
            ) : <Empty text="Nothing recorded yet. Use + Add record to start." />}
          </div>
          <div className="side-stack">
            <div className="card">
              <div className="card-head"><h3>Latest vitals</h3>{latestVitals && <span className="muted small">{fmtD(latestVitals.recorded_at)}</span>}</div>
              {latestVitals ? <p className="vitals-line">{vitalsLine(latestVitals)}</p> : <p className="muted small">None recorded{d.access?.full_access ? "" : " by your hospital"}.</p>}
            </div>
            <div className="card">
              <h3>Active conditions</h3>
              {active.length ? <div className="pill-list">{active.map((x) => <span key={x.id}>{x.disease_name}</span>)}</div>
                : <p className="muted small">None recorded{d.access?.full_access ? "" : " by your hospital"}.</p>}
            </div>
            <div className="card">
              <h3>Allergies</h3>
              {d.access?.full_access || d.access?.scope   /* any sharing brings allergies */
                ? (d.allergies?.length ? <div className="pill-list warn">{d.allergies.map((a) => <span key={a.id}>{a.allergen}{a.severity ? ` · ${a.severity}` : ""}{a.import_batch_id ? ` · ${t("from old records, check with patient")}` : ""}</span>)}</div>
                  : <p className="muted small">No known allergies.</p>)
                : <p className="muted small">Visible once the patient grants access.</p>}
            </div>
            {hasFeature("insurance") && canDo("insurance.claims") && <PatientCover citizenId={id} />}
            <div className="card">
              <h3>Current medicines</h3>
              {d.prescriptions?.some((p) => !p.import_batch_id) ? (
                <ul className="mini-list">{[...d.prescriptions].filter((p) => !p.import_batch_id).sort((a, b) => dateOf(b.prescription_date) - dateOf(a.prescription_date))[0].items.map((i) => (
                  <li key={i.id || i.medicine_name}><b>{i.medicine_name}</b><small>{[i.dosage, i.frequency, i.duration].filter(Boolean).join(" · ")}</small></li>
                ))}</ul>
              ) : <p className="muted small">No prescriptions.</p>}
            </div>
          </div>
        </div>
      )}

      {show("visits") && <Part k="visits" />}{show("visits") && (d.visits?.length ? (
        <div className="section-gap-sm visit-cards">
          {d.visits.map((v) => (
            <div key={v.id} className="card visit-card">
              <div className="card-head">
                <div><b>{v.reason}</b><div className="muted small">{fmtD(v.visit_date)} · {v.visit_type}{v.doctor_name ? ` · ${v.doctor_name}` : ""}{v.template_name ? ` · ${v.template_name}` : ""}</div></div>
                <div className="row" style={{ gap: 8, alignItems: "center" }}>
                  {v._pending ? <span className="badge gray">waiting to sync</span> : <><SourceTag row={v} />
                  <Link className="btn sm ghost" to={`/print/visit/${v.id}`}>Print</Link></>}</div>
              </div>
              {v.note?.length > 0 && <dl className="note-dl">{v.note.map((r, i) => <div key={i}><dt>{r.label}</dt><dd>{r.value}</dd></div>)}</dl>}
              {v.description && <p className="small" style={{ whiteSpace: "pre-wrap" }}>{v.description}</p>}
              {v.follow_up_date && <p className="small"><b>Follow-up:</b> {fmtD(v.follow_up_date)}</p>}
            </div>
          ))}
        </div>) : <Empty text="No visits recorded." />)}
      {show("vitals") && <Part k="vitals" />}{show("vitals") && <RecordTable rows={d.vitals} empty="No vitals recorded."
        cols={[["When", (x) => `${fmtD(x.recorded_at)}, ${fmtTime(x.recorded_at)}`], ["BP", (x) => (x.bp_systolic ? `${x.bp_systolic}/${x.bp_diastolic}` : "—")],
          ["Pulse", (x) => x.pulse ?? "—"], ["Temp °F", (x) => x.temperature_f ?? "—"], ["SpO₂", (x) => (x.spo2 ? `${x.spo2}%` : "—")],
          ["Weight", (x) => (x.weight_kg ? `${x.weight_kg} kg` : "—")], ["Sugar", (x) => (x.blood_sugar ? `${x.blood_sugar} ${x.sugar_type || ""}` : "—")],
          ["By", (x) => x.recorded_by_name || "—"]]} />}
      {show("stays") && <Part k="stays" />}{show("stays") && (<>
        <RecordTable title="Admissions" rows={d.admissions} empty="No admissions."
          cols={[["Admitted", (x) => fmtD(x.admitted_at)], ["Reason", (x) => x.reason], ["Ward / bed", (x) => [x.ward, x.bed].filter(Boolean).join(" · ") || "—"],
            ["Status", (x) => (x.status === "discharged" ? <>Discharged {fmtD(x.discharged_at)}<div className="muted small">{x.discharge_condition}</div></> : <span className="badge amber">Admitted</span>)],
            ["Summary", (x) => x.discharge_summary || "—"]]} />
        <RecordTable title="Referrals" rows={d.referrals} empty="No referrals."
          cols={[["Date", (x) => fmtD(x.created_date)], ["To", (x) => <>{x.to_name}<div className="muted small">{[x.to_department, x.to_doctor].filter(Boolean).join(" · ")}</div></>],
            ["Reason", (x) => x.reason], ["Urgency", (x) => x.urgency], ["Status", (x) => x.status]]} />
      </>)}
      {show("meds") && <Part k="meds" />}{show("meds") && <RecordTable rows={d.prescriptions} empty="No prescriptions."
        cols={[["Date", (x) => fmtD(x.prescription_date)], ["Number", (x) => x.prescription_number], ["Diagnosis", (x) => x.diagnosis || "—"],
          ["Medicines", (x) => <ul className="mini-list">{(x.items || []).map((i, k) => <li key={k}><b>{i.medicine_name}</b><small>{[i.dosage, i.frequency, i.duration].filter(Boolean).join(" · ")}</small></li>)}</ul>]]} />}
      {show("conditions") && <Part k="conditions" />}{show("conditions") && (<>
        <RecordTable rows={d.diseases} empty="No conditions recorded."
          cols={[["Condition", (x) => x.disease_name], ["Status", (x) => <Badge status={x.status} />], ["Diagnosed", (x) => fmtD(x.diagnosis_date)], ["Notes", (x) => x.notes || "—"]]} />
        {d.access?.full_access && <RecordTable title="Allergies" rows={d.allergies} empty="No known allergies."
          cols={[["Allergen", (x) => x.allergen], ["Severity", (x) => x.severity || "—"], ["Notes", (x) => x.notes || "—"]]} />}
      </>)}
      {show("procedures") && <Part k="procedures" />}{show("procedures") && <RecordTable rows={d.surgeries} empty="No surgeries."
        cols={[["Date", (x) => fmtD(x.surgery_date)], ["Surgery", (x) => x.surgery_name], ["Outcome", (x) => x.outcome || "—"],
          ["Implants", (x) => (x.implants || []).map((i) => i.implant_type).join(", ") || "—"]]} />}
      {show("results") && <Part k="results" />}{show("results") && (<>
        <RecordTable title="Reports" rows={d.reports} empty="No reports."
          cols={[["Date", (x) => fmtD(x.report_date)], ["Type", (x) => x.report_type], ["Number", (x) => x.report_number], ["Status", (x) => <Badge status={x.status} />]]} />
        <RecordTable title="Documents" rows={d.documents} empty="No documents uploaded."
          cols={[["Date", (x) => fmtD(x.created_date)], ["Title", (x) => <>{x.title || x.filename}{x.imported && <span className="old-rec">{t("From old records")}</span>}
            <ReportStatus status={x.patient_status} hospital={x.claimed_hospital_name || x.hospital_name} /></>], ["Category", (x) => x.category],
            ["", (x) => <button className="btn ghost sm" onClick={() => api.download(`/documents/${x.id}/download`, x.filename).catch((e) => alert(e.message))}>Download</button>]]} />
      </>)}
      {show("scans") && <Part k="scans" />}{show("scans") && (
        <div className="card section-gap-sm">
          <div className="card-head"><h3>Scans</h3>
            {session?.role !== "receptionist" && hasFeature("scans") && <button className="btn sm" onClick={() => setModal("scan")}>Upload scan</button>}</div>
          <ScanList rows={d.scans} empty="No scans yet. Upload X-ray, CT or MRI images from a CD or folder." />
        </div>
      )}
      {show("immun") && <Part k="immun" />}{show("immun") && <RecordTable rows={d.vaccinations} empty="No vaccinations."
        cols={[["Date", (x) => fmtD(x.vaccination_date)], ["Vaccine", (x) => x.vaccine_name], ["Dose", (x) => x.dose_number ?? "—"], ["Next due", (x) => fmtD(x.next_due_date)]]} />}
      {show("certs") && <Part k="certs" />}{show("certs") && <RecordTable rows={d.certificates} empty="No certificates."
        cols={[["Issued", (x) => fmtD(x.issue_date)], ["Type", (x) => x.certificate_type], ["Number", (x) => x.certificate_number], ["Status", (x) => <Badge status={x.status} />]]} />}

      {modal && <RecordModal kind={modal} citizenId={id} appointmentId={appt}
        onClose={(saved) => { if (saved === true && modal === "visit" && appt) setParams({}, { replace: true }); setModal(null); q.reload(); }} />}
    </>
  );
}

function RecordTable({ title, rows, cols, empty }) {
  return (
    <div className="card section-gap-sm">
      {title && <h3>{title}</h3>}
      {rows?.length ? (
        <table><thead><tr>{cols.map(([l], i) => <th key={i}>{l}</th>)}<th>Recorded by</th></tr></thead>
          <tbody>{rows.map((r, i) => (
            <tr key={r.id || i}>{cols.map(([, f], j) => <td key={j}>{f(r)}</td>)}
              <td>{r.hospital_name ? <SourceTag row={r} /> : <span className="muted small">Patient</span>}</td></tr>
          ))}</tbody></table>
      ) : <Empty text={empty} />}
    </div>
  );
}

function RecordModal({ kind, citizenId, appointmentId, onClose }) {
  const NEW = { scan: ["Upload scan images", ScanUploadForm], visit: ["Visit note", VisitForm], vitals: ["Record vitals", VitalsForm], admission: ["Admit patient", AdmitForm], referral: ["Refer patient", ReferralForm], report: ["Lab report", LabReportForm] };
  if (NEW[kind]) {
    const [t, Form] = NEW[kind];
    return <Modal title={t} onClose={onClose}><Form citizenId={citizenId} appointmentId={appointmentId} onDone={onClose} /></Modal>;
  }
  return <ClassicRecordModal kind={kind} citizenId={citizenId} onClose={onClose} />;
}

function ClassicRecordModal({ kind, citizenId, onClose }) {
  const [form, setForm] = useState({});
  const [items, setItems] = useState([{ medicine_name: "", dosage: "", frequency: "", duration: "" }]);
  const [fileObj, setFileObj] = useState(null);
  const [err, setErr] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const save = async () => {
    setErr("");
    try {
      if (kind === "prescription") {
        await api.post("/hospitals/prescriptions", { citizen_id: citizenId, diagnosis: form.diagnosis, notes: form.notes, items: items.filter(i => i.medicine_name) });
      } else if (kind === "surgery") {
        await api.post("/hospitals/surgeries", { citizen_id: citizenId, surgery_name: form.surgery_name, surgery_type: form.surgery_type, department: form.department, outcome: form.outcome, notes: form.notes });
      } else if (kind === "certificate") {
        await api.post("/hospitals/certificates", { citizen_id: citizenId, certificate_type: form.certificate_type || "Medical Fitness", title: form.title, details: form.details, expiry_date: form.expiry_date || null });
      } else if (kind === "visit") {
        await api.post("/visits", { citizen_id: citizenId, visit_type: form.visit_type || "OPD", reason: form.reason, description: form.description });
      } else if (kind === "document") {
        if (!fileObj) { setErr("Please choose a file."); return; }
        const fd = new FormData();
        fd.append("citizen_id", citizenId);
        fd.append("category", form.category || "Medical Record");
        if (form.title) fd.append("title", form.title);
        if (form.description) fd.append("description", form.description);
        fd.append("file", fileObj);
        await api.upload("/documents", fd);
      } else {
        const map = { disease: "/hospitals/diseases", report: "/hospitals/reports", vaccination: "/hospitals/vaccinations" };
        await api.post(map[kind], { citizen_id: citizenId, ...form });
      }
      onClose();
    } catch (e) { setErr(e.message); }
  };

  const titles = { prescription: "New Prescription", surgery: "Record Surgery", certificate: "Generate Certificate",
    disease: "Add Diagnosis", report: "Upload Report", vaccination: "Add Vaccination",
    visit: "Record Visit", document: "Upload Document" };

  return (
    <Modal title={titles[kind]} onClose={onClose}>
      {err && <div className="error">{err}</div>}
      {kind === "visit" && (<>
        <label>Visit type</label>
        <select onChange={set("visit_type")} defaultValue="OPD">
          {["OPD", "Emergency", "Follow-up", "Admission"].map(t => <option key={t}>{t}</option>)}
        </select>
        <label>Reason (what they came for)</label><input onChange={set("reason")} placeholder="e.g. Chest pain" />
        <label>Description / notes</label><textarea onChange={set("description")} placeholder="What was assessed / done" />
      </>)}
      {kind === "document" && (<>
        <label>Category</label>
        <select onChange={set("category")} defaultValue="Medical Record">
          {["Medical Record", "Lab Report", "Prescription", "Discharge Summary", "Scan / Imaging", "Insurance", "Other"].map(t => <option key={t}>{t}</option>)}
        </select>
        <label>Title</label><input onChange={set("title")} placeholder="e.g. MRI Brain report" />
        <label>Description</label><input onChange={set("description")} />
        <label>File</label><input type="file" onChange={(e) => setFileObj(e.target.files[0])} />
      </>)}
      {kind === "prescription" && (
        <>
          <label>Diagnosis</label><input onChange={set("diagnosis")} />
          <label>Medicines</label>
          {items.map((it, idx) => (
            <div className="row" key={idx}>
              <input placeholder="Medicine" value={it.medicine_name} onChange={(e) => { const n=[...items]; n[idx].medicine_name=e.target.value; setItems(n); }} />
              <input placeholder="Dosage" value={it.dosage} onChange={(e) => { const n=[...items]; n[idx].dosage=e.target.value; setItems(n); }} />
              <input placeholder="Frequency" value={it.frequency} onChange={(e) => { const n=[...items]; n[idx].frequency=e.target.value; setItems(n); }} />
              <input placeholder="Duration" value={it.duration} onChange={(e) => { const n=[...items]; n[idx].duration=e.target.value; setItems(n); }} />
            </div>
          ))}
          <button className="btn ghost section-gap" onClick={() => setItems([...items, { medicine_name: "", dosage: "", frequency: "", duration: "" }])}>+ Add medicine</button>
        </>
      )}
      {kind === "surgery" && (<>
        <label>Surgery name</label><input onChange={set("surgery_name")} />
        <div className="row"><div><label>Type</label><input onChange={set("surgery_type")} /></div>
          <div><label>Department</label><input onChange={set("department")} /></div></div>
        <label>Outcome</label><input onChange={set("outcome")} />
      </>)}
      {kind === "certificate" && (<>
        <label>Certificate type</label>
        <select onChange={set("certificate_type")} defaultValue="Medical Fitness">
          {["Medical Fitness","Disability","Implant Certificate","Surgery Certificate","Pregnancy","Blood Group","Chronic Disease"].map(t => <option key={t}>{t}</option>)}
        </select>
        <label>Title</label><input onChange={set("title")} />
        <label>Details</label><textarea onChange={set("details")} />
        <label>Expiry date</label><input type="date" onChange={set("expiry_date")} />
      </>)}
      {RECORD_FORMS[kind] && RECORD_FORMS[kind].fields.map(([k, l]) => (
        <div key={k}><label>{l}</label><input onChange={set(k)} /></div>
      ))}
      <button className="btn section-gap" onClick={save} style={{ width: "100%" }}>Save</button>
    </Modal>
  );
}

export function Departments() {
  const q = useData("/hospitals/departments");
  const [form, setForm] = useState({ department_name: "", head_doctor: "", location: "" });
  const add = async () => { await api.post("/hospitals/departments", form); setForm({ department_name: "", head_doctor: "", location: "" }); q.reload(); };
  return (
    <>
      <PageTitle title="Departments" />
      <div className="card">
        <div className="row">
          <input placeholder="Department name" value={form.department_name} onChange={(e) => setForm({ ...form, department_name: e.target.value })} />
          <input placeholder="Head doctor" value={form.head_doctor} onChange={(e) => setForm({ ...form, head_doctor: e.target.value })} />
          <input placeholder="Location" value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} />
          <button className="btn" onClick={add} disabled={!form.department_name}>Add</button>
        </div>
      </div>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card section-gap"><table>
          <thead><tr><th>Name</th><th>Head</th><th>Location</th><th>Status</th></tr></thead>
          <tbody>{q.data.map((d) => <tr key={d.id}><td>{d.department_name}</td><td>{d.head_doctor || "—"}</td><td>{d.location || "—"}</td><td><Badge status={d.status} /></td></tr>)}</tbody>
        </table></div>
      ) : <Empty text="No departments yet. Add the departments patients visit, like OPD or Cardiology." />)}
    </>
  );
}

export function HospitalActivity() {
  const { session } = useAuth();
  const q = useData("/hospitals/activity");
  return (
    <>
      <PageTitle title="Activity">
        {session?.role === "doctor" && <button className="btn secondary" onClick={() => api.download("/hospitals/doctors/me/card", "DoctorCard.pdf").catch((e) => alert(e.message))}>⬇ My doctor ID card</button>}
      </PageTitle>
      <p className="muted">What your hospital's staff and connected software have done with patient records. Sign-ins are on each person's Security page.</p>
      <Loading q={q} />
      {q.data && (
        <ActivityFeed
          empty="No activity yet. Searches, record views and new records will appear here."
          rows={q.data.map((a) => ({ action: a.action, actor: a.actor_name, patient: a.patient_name, sub: a.patient_healthpass_id, at: a.date }))}
        />
      )}
    </>
  );
}

// Reception's view of a patient: identity, consent status and appointments, never medical records.
function FrontDeskProfile({ d, id, reload }) {
  const p = d.profile;
  return (
    <>
      <Link to="/h/patients" className="back-link">← Patients</Link>
      <div className="card patient-head">
        {d.photo ? <img className="ph-avatar photo" src={d.photo} alt={t("Patient photo")} /> : <div className="ph-avatar">{initialsOf(p)}</div>}
        <div className="ph-main">
          <h1>{p.first_name} {p.last_name || ""}</h1>
          <div className="ph-id">{p.healthpass_id}</div>
          <div className="ph-chips">
            <span>{d.age ?? "—"} yrs</span><span>{p.gender || "Gender —"}</span>
            <span className="blood">{p.blood_group || "Blood group —"}</span>
          </div>
        </div>
        <div className="ph-actions"><DeskMobileButton citizenId={id} name={p.first_name} /></div>
      </div>
      <CarerNote family={d.family} />
      {d.access && <AccessPanel citizenId={id} access={d.access} onChange={reload} />}
      <FrontDeskPanel citizenId={id} patient={{ citizen_id: id, name: `${p.first_name} ${p.last_name || ""}`.trim(), healthpass_id: p.healthpass_id, age: d.age, gender: p.gender }} />
    </>
  );
}
