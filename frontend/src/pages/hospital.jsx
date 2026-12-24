import { useState } from "react";
import { useNavigate, useParams, Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { Badge, PageTitle, Empty, Modal, ActivityFeed, GettingStarted } from "../components";
import { AccessPanel, SourceTag } from "./interop";

function Loading({ q }) { return q.loading ? <div className="card">Loading…</div> : q.error ? <div className="error">{q.error}</div> : null; }

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

function timeOf(v) {
  const d = new Date(String(v).endsWith("Z") ? v : `${v}Z`);
  return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

export function HospitalDashboard() {
  const q = useData("/hospitals/dashboard");
  if (q.loading || q.error) return <><PageTitle title="Dashboard" /><Loading q={q} /></>;
  const d = q.data;
  const isDoctor = !!d.me;
  const hospitalPending = d.hospital.status !== "approved";
  const doctorPending = isDoctor && d.me.status !== "approved";
  const locked = hospitalPending || doctorPending;
  return (
    <>
      <div className="dash-head">
        <div>
          <h1>{isDoctor ? `${greeting()}, ${d.me.name}` : d.hospital.name}</h1>
          <p className="muted">
            {isDoctor ? `${d.me.specialization || "Doctor"} · ${d.hospital.name}` : `Hospital code ${d.hospital.code || "—"}`}
          </p>
        </div>
        <Badge status={isDoctor ? d.me.status : d.hospital.status} />
      </div>

      {hospitalPending && (
        <div className="alert-strip">
          <div><b>Your hospital is {d.hospital.status === "pending" ? "under review" : d.hospital.status}.</b>{" "}
            {d.hospital.status === "pending"
              ? "The CareMyBit team checks every hospital before it can open patient records. This usually takes 1–2 working days. Meanwhile you can add your departments and doctors."
              : "Patient records are locked. Contact the CareMyBit team to resolve this."}</div>
        </div>
      )}
      {!hospitalPending && doctorPending && (
        <div className="alert-strip">
          <div><b>Your doctor account is {d.me.status === "pending" ? "awaiting verification" : d.me.status}.</b>{" "}
            Patient records unlock once the platform verifies your medical registration. Ask your hospital admin if this takes long.</div>
        </div>
      )}

      <GettingStarted role={d.role} done={{
        departments: d.departments > 0,
        doctors: d.active_doctors + d.pending_doctors > 0,
        patient: d.recent_patients.length > 0,
        records: isDoctor && d.records_added_30d > 0,
      }} />

      <div className="tiles tiles-4">
        {isDoctor ? (
          <>
            <Link to="/h/appointments" className="tile"><b>{d.todays_appointments}</b><span>My appointments today</span></Link>
            <div className="tile"><b>{d.records_added_30d}</b><span>Records I added · 30 days</span></div>
            <div className="tile"><b>{d.recent_patients.length}</b><span>Recent patients</span></div>
            <Link to="/h/access" className="tile"><b>→</b><span>Patient access</span></Link>
          </>
        ) : (
          <>
            <Link to="/h/appointments" className="tile"><b>{d.todays_appointments}</b><span>Appointments today</span></Link>
            <Link to="/h/doctors" className="tile"><b>{d.active_doctors}</b><span>Active doctors{d.pending_doctors ? ` · ${d.pending_doctors} pending` : ""}</span></Link>
            <Link to="/h/departments" className="tile"><b>{d.departments}</b><span>Departments</span></Link>
            <div className="tile"><b>{d.certificates_issued}</b><span>Certificates issued</span></div>
          </>
        )}
      </div>

      <div className="dash-cols section-gap">
        <div className="card">
          <div className="card-head"><h3>{isDoctor ? "My appointments today" : "Appointments today"}</h3><Link to="/h/appointments">All</Link></div>
          {d.today.length ? (
            <ul className="appt-list">
              {d.today.map((a, i) => (
                <li key={i}>
                  <time>{timeOf(a.time)}</time>
                  <div>
                    {a.citizen_id && !locked ? <Link to={`/h/patients/${a.citizen_id}`}><b>{a.patient_name}</b></Link> : <b>{a.patient_name || "Patient"}</b>}
                    <small>{[a.department, a.healthpass_id].filter(Boolean).join(" · ")}</small>
                  </div>
                  <Badge status={a.status} />
                </li>
              ))}
            </ul>
          ) : <div className="list-empty">No appointments today.</div>}
        </div>
        <div className="side-stack">
          <div className="card">
            <h3>Quick actions</h3>
            <div className="quick-links">
              <Link to="/h/patients">Find a patient</Link>
              <Link to="/h/register-patient">Register a patient</Link>
              <Link to="/h/access">Patient access</Link>
              <Link to="/help">How-to guides</Link>
            </div>
          </div>
          <div className="card">
            <h3>Recently opened</h3>
            {d.recent_patients.length ? (
              <ul className="mini-list">
                {d.recent_patients.map((p) => (
                  <li key={p.citizen_id}>
                    {locked ? <b>{p.name}</b> : <Link to={`/h/patients/${p.citizen_id}`}><b>{p.name}</b></Link>}
                    <small>{p.healthpass_id}</small>
                  </li>
                ))}
              </ul>
            ) : <p className="muted" style={{ margin: 0, fontSize: 13.5 }}>Patients you open will be listed here for quick access.</p>}
          </div>
        </div>
      </div>
    </>
  );
}

export function PatientSearch() {
  const [q, setQ] = useState("");
  const [results, setResults] = useState(null);
  const [err, setErr] = useState("");
  const search = async (e) => {
    e.preventDefault(); setErr("");
    try { setResults(await api.get(`/hospitals/patients/search?q=${encodeURIComponent(q)}`)); }
    catch (e) { setErr(e.message); }
  };
  return (
    <>
      <PageTitle title="Patient Search" />
      <div className="card">
        <form onSubmit={search} className="row" style={{ alignItems: "flex-end" }}>
          <div style={{ flex: 3 }}><label>CareMyBit ID, mobile number, full Aadhaar, or name (3+ letters)</label>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="HP-IND-GJ-…, 98765 43210 or Ravi" minLength={3} /></div>
          <button className="btn">Search</button>
        </form>
      </div>
      {err && <div className="error">{err}</div>}
      {results && (results.length ? (
        <div className="card section-gap"><table>
          <thead><tr><th>Name</th><th>CareMyBit ID</th><th>Age</th><th>Gender</th><th></th></tr></thead>
          <tbody>{results.map((p) => (
            <tr key={p.citizen_id}><td>{p.name}</td><td>{p.healthpass_id}</td><td>{p.age ?? "—"}</td><td>{p.gender}</td>
              <td><Link className="btn secondary" to={`/h/patients/${p.citizen_id}`}>Open</Link></td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No patient found. Check the ID or number, or register them as a new patient." />)}
      {!results && (
        <p className="muted" style={{ fontSize: 13.5 }}>
          Ask the patient for their CareMyBit ID (on their health card) or mobile number. Without their consent you will see
          their identity and your own hospital's records; you can then request access to their full history.
        </p>
      )}
    </>
  );
}

export function RegisterPatient() {
  const nav = useNavigate();
  const [form, setForm] = useState({ aadhaar_number: "", mobile_number: "", first_name: "", last_name: "", gender: "", blood_group: "" });
  const [err, setErr] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault(); setErr("");
    try { const p = await api.post("/hospitals/patients/register", form); nav(`/h/patients/${p.citizen_id}`); }
    catch (e) { setErr(e.message); }
  };
  return (
    <>
      <PageTitle title="Register Patient" />
      {err && <div className="error">{err}</div>}
      <div className="card" style={{ maxWidth: 640 }}>
        <form onSubmit={submit}>
          <div className="row">
            <div><label>First name</label><input value={form.first_name} onChange={set("first_name")} required /></div>
            <div><label>Last name</label><input value={form.last_name} onChange={set("last_name")} /></div>
          </div>
          <label>Aadhaar (12 digits)</label><input value={form.aadhaar_number} onChange={set("aadhaar_number")} maxLength={12} required />
          <label>Mobile</label><input value={form.mobile_number} onChange={set("mobile_number")} required />
          <div className="row">
            <div><label>Gender</label><select value={form.gender} onChange={set("gender")}><option value="">—</option><option>Male</option><option>Female</option><option>Other</option></select></div>
            <div><label>Blood group</label><select value={form.blood_group} onChange={set("blood_group")}><option value="">—</option>{["O+","O-","A+","A-","B+","B-","AB+","AB-"].map(b=> <option key={b}>{b}</option>)}</select></div>
          </div>
          <button className="btn section-gap">Register & open profile</button>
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
  ["visit", "Visit", "Reason for visit and notes"],
  ["prescription", "Prescription", "Medicines, dose and duration"],
  ["disease", "Diagnosis", "A condition or disease"],
  ["surgery", "Surgery", "Procedure and outcome"],
  ["report", "Lab report", "Blood test, imaging…"],
  ["vaccination", "Vaccination", "Vaccine and dose"],
  ["document", "Document", "Upload a file or scan"],
  ["certificate", "Certificate", "Signed, QR-verifiable"],
];

const dateOf = (v) => (v ? new Date(v) : null);
const fmtD = (v) => (v ? new Date(v).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");

function AddRecordMenu({ onPick }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="menu-wrap">
      <button className="btn" onClick={() => setOpen(!open)}>+ Add record <span className="caret">▾</span></button>
      {open && (<>
        <div className="menu-scrim" onClick={() => setOpen(false)} />
        <div className="menu">
          {ADD_ACTIONS.map(([k, t, d]) => (
            <button key={k} onClick={() => { setOpen(false); onPick(k); }}>
              <b>{t}</b><small>{d}</small>
            </button>
          ))}
        </div>
      </>)}
    </div>
  );
}

function initialsOf(p) {
  return `${(p.first_name || "?")[0]}${(p.last_name || "")[0] || ""}`.toUpperCase();
}

function buildTimeline(d) {
  const items = [];
  const push = (kind, date, title, sub, row) => items.push({ kind, date: dateOf(date), title, sub, row });
  (d.visits || []).forEach((v) => push("Visit", v.visit_date, v.reason, [v.visit_type, v.description].filter(Boolean).join(" · "), v));
  (d.diseases || []).forEach((x) => push("Diagnosis", x.diagnosis_date, x.disease_name, x.status, x));
  (d.prescriptions || []).forEach((x) => push("Prescription", x.prescription_date,
    (x.items || []).map((i) => i.medicine_name).join(", ") || x.prescription_number, x.diagnosis, x));
  (d.surgeries || []).forEach((x) => push("Surgery", x.surgery_date, x.surgery_name, x.outcome, x));
  (d.reports || []).forEach((x) => push("Report", x.report_date, x.report_type, x.report_number, x));
  (d.vaccinations || []).forEach((x) => push("Vaccination", x.vaccination_date, x.vaccine_name, x.dose_number ? `Dose ${x.dose_number}` : "", x));
  (d.documents || []).forEach((x) => push("Document", x.created_date, x.title || x.filename, x.category, x));
  (d.certificates || []).forEach((x) => push("Certificate", x.issue_date || x.created_date, x.certificate_type, x.certificate_number, x));
  return items.sort((a, b) => (b.date || 0) - (a.date || 0));
}

export function PatientProfile() {
  const { id } = useParams();
  const q = useData(`/hospitals/patients/${id}`);
  const [modal, setModal] = useState(null);
  const [tab, setTab] = useState("overview");
  if (q.loading || q.error) return <><PageTitle title="Patient" /><Loading q={q} /></>;
  const d = q.data;
  const p = d.profile;
  const timeline = buildTimeline(d);
  const active = (d.diseases || []).filter((x) => (x.status || "").toLowerCase() !== "resolved");
  const tabs = [
    ["overview", "Overview", null],
    ["visits", "Visits", d.visits?.length],
    ["meds", "Prescriptions", d.prescriptions?.length],
    ["conditions", "Conditions", (d.diseases?.length || 0) + (d.allergies?.length || 0)],
    ["procedures", "Surgeries", d.surgeries?.length],
    ["results", "Reports & files", (d.reports?.length || 0) + (d.documents?.length || 0)],
    ["immun", "Vaccinations", d.vaccinations?.length],
    ["certs", "Certificates", d.certificates?.length],
  ];

  return (
    <>
      <Link to="/h/patients" className="back-link">← Patients</Link>

      <div className="card patient-head">
        <div className="ph-avatar">{initialsOf(p)}</div>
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
        <div className="ph-actions"><AddRecordMenu onPick={setModal} /></div>
      </div>

      {d.access && <AccessPanel citizenId={id} access={d.access} onChange={q.reload} />}

      <div className="ptabs" role="tablist">
        {tabs.map(([k, label, n]) => (
          <button key={k} role="tab" className={tab === k ? "on" : ""} onClick={() => setTab(k)}>
            {label}{n ? <span className="count">{n}</span> : null}
          </button>
        ))}
      </div>

      {tab === "overview" && (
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
                      <div className="tl-title">{e.title}</div>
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
              <h3>Active conditions</h3>
              {active.length ? <div className="pill-list">{active.map((x) => <span key={x.id}>{x.disease_name}</span>)}</div>
                : <p className="muted small">None recorded{d.access?.full_access ? "" : " by your hospital"}.</p>}
            </div>
            <div className="card">
              <h3>Allergies</h3>
              {d.access?.full_access
                ? (d.allergies?.length ? <div className="pill-list warn">{d.allergies.map((a) => <span key={a.id}>{a.allergen}{a.severity ? ` · ${a.severity}` : ""}</span>)}</div>
                  : <p className="muted small">No known allergies.</p>)
                : <p className="muted small">Visible once the patient grants access.</p>}
            </div>
            <div className="card">
              <h3>Current medicines</h3>
              {d.prescriptions?.length ? (
                <ul className="mini-list">{[...d.prescriptions].sort((a, b) => dateOf(b.prescription_date) - dateOf(a.prescription_date))[0].items.map((i) => (
                  <li key={i.id || i.medicine_name}><b>{i.medicine_name}</b><small>{[i.dosage, i.frequency, i.duration].filter(Boolean).join(" · ")}</small></li>
                ))}</ul>
              ) : <p className="muted small">No prescriptions.</p>}
            </div>
          </div>
        </div>
      )}

      {tab === "visits" && <RecordTable rows={d.visits} empty="No visits recorded."
        cols={[["Date", (v) => v.visit_date ? new Date(v.visit_date).toLocaleString() : "—"], ["Type", (v) => <span className="badge blue">{v.visit_type}</span>],
          ["Reason", (v) => v.reason], ["Notes", (v) => v.description || "—"]]} />}
      {tab === "meds" && <RecordTable rows={d.prescriptions} empty="No prescriptions."
        cols={[["Date", (x) => fmtD(x.prescription_date)], ["Number", (x) => x.prescription_number], ["Diagnosis", (x) => x.diagnosis || "—"],
          ["Medicines", (x) => <ul className="mini-list">{(x.items || []).map((i, k) => <li key={k}><b>{i.medicine_name}</b><small>{[i.dosage, i.frequency, i.duration].filter(Boolean).join(" · ")}</small></li>)}</ul>]]} />}
      {tab === "conditions" && (<>
        <RecordTable rows={d.diseases} empty="No conditions recorded."
          cols={[["Condition", (x) => x.disease_name], ["Status", (x) => <Badge status={x.status} />], ["Diagnosed", (x) => fmtD(x.diagnosis_date)], ["Notes", (x) => x.notes || "—"]]} />
        {d.access?.full_access && <RecordTable title="Allergies" rows={d.allergies} empty="No known allergies."
          cols={[["Allergen", (x) => x.allergen], ["Severity", (x) => x.severity || "—"], ["Notes", (x) => x.notes || "—"]]} />}
      </>)}
      {tab === "procedures" && <RecordTable rows={d.surgeries} empty="No surgeries."
        cols={[["Date", (x) => fmtD(x.surgery_date)], ["Surgery", (x) => x.surgery_name], ["Outcome", (x) => x.outcome || "—"],
          ["Implants", (x) => (x.implants || []).map((i) => i.implant_type).join(", ") || "—"]]} />}
      {tab === "results" && (<>
        <RecordTable title="Reports" rows={d.reports} empty="No reports."
          cols={[["Date", (x) => fmtD(x.report_date)], ["Type", (x) => x.report_type], ["Number", (x) => x.report_number], ["Status", (x) => <Badge status={x.status} />]]} />
        <RecordTable title="Documents" rows={d.documents} empty="No documents uploaded."
          cols={[["Uploaded", (x) => fmtD(x.created_date)], ["Title", (x) => x.title || x.filename], ["Category", (x) => x.category],
            ["", (x) => <button className="btn ghost sm" onClick={() => api.download(`/documents/${x.id}/download`, x.filename).catch((e) => alert(e.message))}>Download</button>]]} />
      </>)}
      {tab === "immun" && <RecordTable rows={d.vaccinations} empty="No vaccinations."
        cols={[["Date", (x) => fmtD(x.vaccination_date)], ["Vaccine", (x) => x.vaccine_name], ["Dose", (x) => x.dose_number ?? "—"], ["Next due", (x) => fmtD(x.next_due_date)]]} />}
      {tab === "certs" && <RecordTable rows={d.certificates} empty="No certificates."
        cols={[["Issued", (x) => fmtD(x.issue_date)], ["Type", (x) => x.certificate_type], ["Number", (x) => x.certificate_number], ["Status", (x) => <Badge status={x.status} />]]} />}

      {modal && <RecordModal kind={modal} citizenId={id} onClose={() => { setModal(null); q.reload(); }} />}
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

function RecordModal({ kind, citizenId, onClose }) {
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

export function Doctors() {
  const q = useData("/hospitals/doctors");
  const [form, setForm] = useState({ first_name: "", last_name: "", specialization: "", registration_number: "", email: "" });
  const [err, setErr] = useState("");
  const [created, setCreated] = useState(null);
  const reset = async (d) => {
    if (!window.confirm(`Give Dr. ${d.first_name} a new one-time password? They will be signed out everywhere.`)) return;
    setErr("");
    try { setCreated({ ...(await api.post(`/hospitals/doctors/${d.id}/reset-password`, {})), reset: true }); }
    catch (e) { setErr(e.message); }
  };
  const add = async () => {
    setErr("");
    try {
      const d = await api.post("/hospitals/doctors", form);
      if (d.temporary_password) setCreated(d);
      setForm({ first_name: "", last_name: "", specialization: "", registration_number: "", email: "" });
      q.reload();
    } catch (e) { setErr(e.message); }
  };
  return (
    <>
      <PageTitle title="Doctors" />
      {err && <div className="error">{err}</div>}
      <div className="card">
        <h3>Add doctor</h3>
        <div className="row">
          <input placeholder="First name" value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} />
          <input placeholder="Last name" value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} />
          <input placeholder="Specialization" value={form.specialization} onChange={(e) => setForm({ ...form, specialization: e.target.value })} />
          <input placeholder="Reg. number" value={form.registration_number} onChange={(e) => setForm({ ...form, registration_number: e.target.value })} />
          <input placeholder="Email (login)" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <button className="btn" onClick={add} disabled={!form.first_name}>Add</button>
        </div>
        <p className="muted" style={{ fontSize: 12 }}>New doctors stay <b>pending</b> until the platform admin verifies them, and cannot open patient records until then. Each gets their own one-time password.</p>
      </div>
      {created && (
        <Modal title={created.reset ? "New one-time password" : "Doctor added"} onClose={() => setCreated(null)}>
          <p>Give this one-time password to <b>Dr. {created.first_name} {created.last_name || ""}</b> privately. It is shown only now. They should change it under <b>Security</b> after logging in.</p>
          <div className="secret-box">
            <div><small>Login</small><code>{created.email}</code></div>
            <div><small>One-time password</small><code>{created.temporary_password}</code></div>
          </div>
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
            <button className="btn ghost" onClick={() => navigator.clipboard?.writeText(created.temporary_password)}>Copy password</button>
            <button className="btn" onClick={() => setCreated(null)}>Done</button>
          </div>
        </Modal>
      )}
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card section-gap"><table>
          <thead><tr><th>Name</th><th>Code</th><th>Specialization</th><th>Reg.</th><th>Status</th><th></th></tr></thead>
          <tbody>{q.data.map((d) => <tr key={d.id}><td>Dr. {d.first_name} {d.last_name}</td><td>{d.doctor_code}</td><td>{d.specialization}</td><td>{d.registration_number}</td><td><Badge status={d.status} /></td>
            <td>{d.email && <button className="btn ghost" style={{ padding: "5px 10px", fontSize: 12.5 }} onClick={() => reset(d)}>Reset password</button>}</td></tr>)}</tbody>
        </table></div>
      ) : <Empty text="No doctors yet. Add your first doctor above; they get a one-time password to log in." />)}
    </>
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

export function Appointments() {
  const q = useData("/hospitals/appointments");
  return (
    <>
      <PageTitle title="Appointments" />
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Department</th><th>Scheduled</th><th>Status</th></tr></thead>
          <tbody>{q.data.map((a) => <tr key={a.id}><td>{a.department || "—"}</td><td>{a.scheduled_at ? new Date(a.scheduled_at).toLocaleString() : "—"}</td><td><Badge status={a.status} /></td></tr>)}</tbody>
        </table></div>
      ) : <Empty text="No appointments scheduled." />)}
    </>
  );
}
