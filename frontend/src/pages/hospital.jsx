import { useState } from "react";
import { useNavigate, useParams, Link } from "react-router-dom";
import { api } from "../api";
import { useData } from "../hooks";
import { Badge, PageTitle, Empty, Modal } from "../components";
import { AccessPanel, SourceTag } from "./interop";

function Loading({ q }) { return q.loading ? <div className="card">Loading…</div> : q.error ? <div className="error">{q.error}</div> : null; }

export function HospitalDashboard() {
  const q = useData("/hospitals/dashboard");
  if (q.loading || q.error) return <><PageTitle title="Hospital Dashboard" /><Loading q={q} /></>;
  const d = q.data;
  return (
    <>
      <PageTitle title={d.hospital.name}>
        <Badge status={d.hospital.status} />
      </PageTitle>
      <div className="grid">
        <div className="card"><div className="stat">{d.active_doctors}</div><div className="stat-label">Active doctors</div></div>
        <div className="card"><div className="stat">{d.pending_doctors}</div><div className="stat-label">Pending doctors</div></div>
        <div className="card"><div className="stat">{d.departments}</div><div className="stat-label">Departments</div></div>
        <div className="card"><div className="stat">{d.todays_appointments}</div><div className="stat-label">Today's appointments</div></div>
        <div className="card"><div className="stat">{d.surgeries}</div><div className="stat-label">Surgeries</div></div>
        <div className="card"><div className="stat">{d.certificates_issued}</div><div className="stat-label">Certificates issued</div></div>
      </div>
      <div className="card section-gap">
        <h3>Quick actions</h3>
        <div className="row tight">
          <Link className="btn" to="/h/patients">Find a patient</Link>
          <Link className="btn secondary" to="/h/register-patient">Register new patient</Link>
        </div>
        <p className="muted" style={{ fontSize: 13 }}>Hospital code: {d.hospital.code || "—"}</p>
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
          <div style={{ flex: 3 }}><label>HealthPass ID / Name / Mobile / Aadhaar last 4</label>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ravi or HP-IND-GJ-..." /></div>
          <button className="btn">Search</button>
        </form>
      </div>
      {err && <div className="error">{err}</div>}
      {results && (results.length ? (
        <div className="card section-gap"><table>
          <thead><tr><th>Name</th><th>HealthPass ID</th><th>Age</th><th>Gender</th><th></th></tr></thead>
          <tbody>{results.map((p) => (
            <tr key={p.citizen_id}><td>{p.name}</td><td>{p.healthpass_id}</td><td>{p.age ?? "—"}</td><td>{p.gender}</td>
              <td><Link className="btn secondary" to={`/h/patients/${p.citizen_id}`}>Open</Link></td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No matching patients." />)}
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
          <p className="muted" style={{ fontSize: 12 }}>If the Aadhaar already exists, the existing HealthPass account is linked instead of duplicated.</p>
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

export function PatientProfile() {
  const { id } = useParams();
  const q = useData(`/hospitals/patients/${id}`);
  const [modal, setModal] = useState(null); // disease/report/vaccination/prescription/surgery/certificate
  if (q.loading || q.error) return <><PageTitle title="Patient" /><Loading q={q} /></>;
  const d = q.data;
  const p = d.profile;
  return (
    <>
      <PageTitle title={`${p.first_name} ${p.last_name || ""}`}>
        <Link className="btn ghost" to="/h/patients">Back</Link>
      </PageTitle>
      <div className="card">
        <table><tbody>
          <tr><th>HealthPass ID</th><td>{p.healthpass_id}</td><th>Age</th><td>{d.age ?? "—"}</td></tr>
          <tr><th>Gender</th><td>{p.gender || "—"}</td><th>Blood group</th><td>{p.blood_group || "—"}</td></tr>
        </tbody></table>
        <div className="row tight section-gap">
          <button className="btn" onClick={() => setModal("visit")}>+ Visit</button>
          <button className="btn" onClick={() => setModal("prescription")}>+ Prescription</button>
          <button className="btn" onClick={() => setModal("disease")}>+ Diagnosis</button>
          <button className="btn" onClick={() => setModal("surgery")}>+ Surgery</button>
          <button className="btn" onClick={() => setModal("report")}>+ Report</button>
          <button className="btn" onClick={() => setModal("vaccination")}>+ Vaccination</button>
          <button className="btn secondary" onClick={() => setModal("certificate")}>+ Certificate</button>
          <button className="btn secondary" onClick={() => setModal("document")}>⬆ Upload Document</button>
        </div>
      </div>

      {d.access && <AccessPanel citizenId={id} access={d.access} onChange={q.reload} />}

      <div className="card section-gap">
        <h3>Visit history</h3>
        {d.visits?.length ? (
          <table><thead><tr><th>Date &amp; time</th><th>Type</th><th>Reason</th><th>Notes</th><th>Recorded by</th></tr></thead>
            <tbody>{d.visits.map((v) => (
              <tr key={v.id}><td>{v.visit_date ? new Date(v.visit_date).toLocaleString() : "—"}</td>
                <td><span className="badge blue">{v.visit_type}</span></td><td>{v.reason}</td><td>{v.description || "—"}</td><td><SourceTag row={v} /></td></tr>
            ))}</tbody></table>
        ) : <Empty text="No visits recorded." />}
      </div>

      <div className="card section-gap">
        <h3>Documents</h3>
        {d.documents?.length ? (
          <table><thead><tr><th>Category</th><th>Title</th><th>File</th><th>Uploaded</th><th>Recorded by</th><th></th></tr></thead>
            <tbody>{d.documents.map((doc) => (
              <tr key={doc.id}><td>{doc.category}</td><td>{doc.title || "—"}</td><td>{doc.filename}</td>
                <td>{new Date(doc.created_date).toLocaleDateString()}</td><td><SourceTag row={doc} /></td>
                <td><button className="btn secondary" onClick={() => api.download(`/documents/${doc.id}/download`, doc.filename)}>⬇</button></td></tr>
            ))}</tbody></table>
        ) : <Empty text="No documents uploaded." />}
      </div>

      <Section title="Diagnoses" rows={d.diseases} cols={[["disease_name","Condition"],["status","Status"],["diagnosis_date","Date"]]} />
      <Section title="Prescriptions" rows={d.prescriptions} cols={[["prescription_number","Number"],["diagnosis","Diagnosis"]]} />
      <Section title="Surgeries" rows={d.surgeries} cols={[["surgery_name","Surgery"],["outcome","Outcome"]]} />
      <Section title="Reports" rows={d.reports} cols={[["report_number","Number"],["report_type","Type"]]} />
      <Section title="Vaccinations" rows={d.vaccinations} cols={[["vaccine_name","Vaccine"],["dose_number","Dose"],["vaccination_date","Date"]]} />
      <Section title="Certificates" rows={d.certificates} cols={[["certificate_type","Type"],["certificate_number","Number"],["status","Status"]]} />
      {d.access?.full_access && <Section title="Allergies" rows={d.allergies} cols={[["allergen","Allergen"],["severity","Severity"],["notes","Notes"]]} />}

      {modal && <RecordModal kind={modal} citizenId={id} onClose={() => { setModal(null); q.reload(); }} />}
    </>
  );
}

function Section({ title, rows, cols }) {
  return (
    <div className="card section-gap">
      <h3>{title}</h3>
      {rows?.length ? (
        <table><thead><tr>{cols.map(([k, l]) => <th key={k}>{l}</th>)}<th>Recorded by</th></tr></thead>
          <tbody>{rows.map((r, i) => <tr key={r.id || i}>{cols.map(([k]) => <td key={k}>{k === "status" ? <Badge status={r[k]} /> : (r[k] ?? "—")}</td>)}<td>{r.hospital_name ? <SourceTag row={r} /> : <span className="muted small">Patient</span>}</td></tr>)}</tbody></table>
      ) : <Empty text={`No ${title.toLowerCase()}.`} />}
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
  const add = async () => { setErr(""); try { await api.post("/hospitals/doctors", form); setForm({ first_name: "", last_name: "", specialization: "", registration_number: "", email: "" }); q.reload(); } catch (e) { setErr(e.message); } };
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
        <p className="muted" style={{ fontSize: 12 }}>New doctors are <b>pending</b> platform-admin verification (default login password: Doctor@123).</p>
      </div>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card section-gap"><table>
          <thead><tr><th>Name</th><th>Code</th><th>Specialization</th><th>Reg.</th><th>Status</th></tr></thead>
          <tbody>{q.data.map((d) => <tr key={d.id}><td>Dr. {d.first_name} {d.last_name}</td><td>{d.doctor_code}</td><td>{d.specialization}</td><td>{d.registration_number}</td><td><Badge status={d.status} /></td></tr>)}</tbody>
        </table></div>
      ) : <Empty text="No doctors yet." />)}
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
      ) : <Empty text="No departments." />)}
    </>
  );
}

export function HospitalActivity() {
  const q = useData("/hospitals/activity");
  return (
    <>
      <PageTitle title="Hospital &amp; Doctor Activity">
        <button className="btn secondary" onClick={() => api.download("/hospitals/doctors/me/card", "DoctorCard.pdf").catch((e) => alert(e.message))}>⬇ My Doctor ID Card</button>
      </PageTitle>
      <p className="muted">Combined work history — everything this hospital's staff has recorded, with timestamps.</p>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>When</th><th>Action</th><th>Patient</th><th>HealthPass ID</th><th>By</th></tr></thead>
          <tbody>{q.data.map((a, i) => (
            <tr key={i}><td>{new Date(a.date).toLocaleString()}</td><td>{a.action}</td>
              <td>{a.patient_name || "—"}</td><td>{a.patient_healthpass_id || "—"}</td><td>{a.actor_role}</td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No activity yet." />)}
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
