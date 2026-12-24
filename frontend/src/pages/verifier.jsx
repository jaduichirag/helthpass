import { useState } from "react";
import { api } from "../api";
import { useData } from "../hooks";
import { Badge, PageTitle, Empty, Modal, GettingStarted, PageLoader } from "../components";

export function VerifierVerify() {
  const dash = useData("/verifications/dashboard");
  const [cert, setCert] = useState("");
  const [hp, setHp] = useState("");
  const [certResult, setCertResult] = useState(null);
  const [patient, setPatient] = useState(null);
  const [full, setFull] = useState(null);
  const [fullMsg, setFullMsg] = useState("");
  const [err, setErr] = useState("");

  const verifyCert = async (e) => {
    e.preventDefault(); setErr(""); setCertResult(null);
    try { setCertResult(await api.post("/verify/certificate", { certificate_number: cert.trim() })); }
    catch (e) { setErr(e.message); }
  };
  const verifyPatient = async (e) => {
    e.preventDefault(); setErr(""); setPatient(null); setFull(null); setFullMsg("");
    try { setPatient(await api.post(`/verify/patient?healthpass_id=${encodeURIComponent(hp.trim())}`, {})); }
    catch (e) { setErr(e.message); }
  };
  const viewFull = async () => {
    setFull(null); setFullMsg("");
    try { setFull(await api.get(`/verify/patient/${encodeURIComponent(hp.trim())}/full`)); }
    catch (e) { setFullMsg(e.message); }
  };

  return (
    <>
      <PageTitle title="Verification" />
      <GettingStarted role="verifier" />
      {!dash.data && !dash.error && <PageLoader />}
      {dash.data && (
        <div className="grid">
          <div className="card"><div className="stat">{dash.data.total}</div><div className="stat-label">Total checks</div></div>
          <div className="card"><div className="stat" style={{ color: "var(--green)" }}>{dash.data.valid}</div><div className="stat-label">Valid</div></div>
          <div className="card"><div className="stat" style={{ color: "var(--red)" }}>{dash.data.invalid}</div><div className="stat-label">Invalid</div></div>
          <div className="card"><div className="stat" style={{ color: "var(--amber)" }}>{dash.data.expired}</div><div className="stat-label">Expired</div></div>
        </div>
      )}
      {err && <div className="error">{err}</div>}
      <div className="grid section-gap" style={{ gridTemplateColumns: "1fr 1fr" }}>
        <div className="card">
          <h3>Verify a certificate</h3>
          <form onSubmit={verifyCert}>
            <label>Certificate number / QR payload</label>
            <input value={cert} onChange={(e) => setCert(e.target.value)} placeholder="MF-2026-000001" />
            <button className="btn section-gap">Verify</button>
          </form>
          {certResult && (
            <table className="section-gap"><tbody>
              <tr><th>Result</th><td><Badge status={certResult.result} /></td></tr>
              {certResult.result !== "invalid" && <>
                <tr><th>Type</th><td>{certResult.certificate_type}</td></tr>
                <tr><th>Holder</th><td>{certResult.citizen_name}</td></tr>
                <tr><th>Hospital</th><td>{certResult.issuing_hospital}</td></tr>
                <tr><th>Expires</th><td>{certResult.expiry_date || "—"}</td></tr>
              </>}
            </tbody></table>
          )}
        </div>
        <div className="card">
          <h3>Verify a patient identity</h3>
          <p className="muted" style={{ fontSize: 13 }}>Returns only name, age, gender & status — no medical data.</p>
          <form onSubmit={verifyPatient}>
            <label>CareMyBit ID</label>
            <input value={hp} onChange={(e) => setHp(e.target.value)} placeholder="CMB-IND-GJ-2026-00000001" />
            <button className="btn section-gap">Verify identity</button>
          </form>
          {patient && (
            <>
              <table className="section-gap"><tbody>
                <tr><th>Result</th><td><Badge status={patient.result} /></td></tr>
                {patient.result === "valid" && <>
                  <tr><th>Name</th><td>{patient.name}</td></tr>
                  <tr><th>Age</th><td>{patient.age}</td></tr>
                  <tr><th>Gender</th><td>{patient.gender}</td></tr>
                </>}
              </tbody></table>
              {patient.result === "valid" && (
                <button className="btn secondary section-gap" onClick={viewFull}>View full record (needs consent)</button>
              )}
            </>
          )}
          {fullMsg && <div className="error" style={{ marginTop: 10 }}>{fullMsg}</div>}
        </div>
      </div>

      {full && (
        <div className="card section-gap">
          <h3>Full record — {full.profile.name}</h3>
          <table><tbody>
            <tr><th>CareMyBit ID</th><td>{full.profile.healthpass_id}</td><th>Aadhaar</th><td>{full.profile.aadhaar}</td></tr>
            <tr><th>Age / Gender</th><td>{full.profile.age} · {full.profile.gender}</td><th>Blood group</th><td>{full.profile.blood_group}</td></tr>
            <tr><th>Address</th><td colSpan={3}>{full.profile.address || "—"}</td></tr>
            <tr><th>Insurance</th><td colSpan={3}>{full.profile.insurance || "—"}</td></tr>
          </tbody></table>

          <h4 className="section-gap">Visits</h4>
          {full.visits.length ? (
            <table><thead><tr><th>Date</th><th>Type</th><th>Reason</th><th>Notes</th></tr></thead>
              <tbody>{full.visits.map((v, i) => <tr key={i}><td>{new Date(v.date).toLocaleString()}</td><td>{v.type}</td><td>{v.reason}</td><td>{v.description || "—"}</td></tr>)}</tbody></table>
          ) : <Empty text="No visits." />}

          <h4 className="section-gap">Diseases</h4>
          <p>{full.diseases.map((d) => `${d.name} (${d.status})`).join(", ") || "—"}</p>
          <h4>Surgeries</h4>
          <p>{full.surgeries.map((s) => s.name).join(", ") || "—"}</p>
          <h4>Allergies</h4>
          <p>{full.allergies.join(", ") || "—"}</p>

          <h4 className="section-gap">Documents</h4>
          {full.documents.length ? (
            <table><thead><tr><th>Category</th><th>Title</th><th></th></tr></thead>
              <tbody>{full.documents.map((d) => (
                <tr key={d.id}><td>{d.category}</td><td>{d.title || d.filename}</td>
                  <td><button className="btn secondary" onClick={() => api.download(`/documents/${d.id}/download`, d.filename).catch((e) => alert(e.message))}>⬇</button></td></tr>
              ))}</tbody></table>
          ) : <Empty text="No documents." />}
        </div>
      )}
    </>
  );
}

export function VerifierRequests() {
  const reqs = useData("/verifications/requests");
  const [form, setForm] = useState({ healthpass_id: "", request_type: "Implant Certificate", purpose: "" });
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [result, setResult] = useState(null);

  const submit = async (e) => {
    e.preventDefault(); setMsg(""); setErr("");
    try {
      await api.post("/verifications/request", form);
      setMsg("Request sent to the citizen for consent.");
      setForm({ ...form, healthpass_id: "" });
      reqs.reload();
    } catch (e) { setErr(e.message); }
  };
  const viewResult = async (id) => {
    try { setResult(await api.get(`/verifications/requests/${id}/result`)); }
    catch (e) { alert(e.message); }
  };

  return (
    <>
      <PageTitle title="Request Access" />
      <p className="muted">Ask a citizen to approve sharing a specific certificate / verification. They control consent — once approved, view the result here.</p>
      {msg && <div className="success">{msg}</div>}
      {err && <div className="error">{err}</div>}
      <div className="card" style={{ maxWidth: 560 }}>
        <form onSubmit={submit}>
          <label>Citizen CareMyBit ID</label>
          <input value={form.healthpass_id} onChange={(e) => setForm({ ...form, healthpass_id: e.target.value })} placeholder="CMB-IND-GJ-..." required />
          <label>Verification type</label>
          <select value={form.request_type} onChange={(e) => setForm({ ...form, request_type: e.target.value })}>
            {["Implant Certificate","Medical Fitness","Disability","Surgery Certificate","Vaccination Record"].map(t => <option key={t}>{t}</option>)}
          </select>
          <label>Purpose</label>
          <input value={form.purpose} onChange={(e) => setForm({ ...form, purpose: e.target.value })} placeholder="e.g. Airport security screening" />
          <button className="btn section-gap">Send request</button>
        </form>
      </div>

      <div className="card section-gap">
        <h3>My requests</h3>
        {reqs.loading ? <PageLoader /> : reqs.error ? <div className="error">{reqs.error}</div> : (
          reqs.data && reqs.data.length ? (
            <table><thead><tr><th>Citizen</th><th>CareMyBit ID</th><th>Type</th><th>Purpose</th><th>Status</th><th></th></tr></thead>
              <tbody>{reqs.data.map((r) => (
                <tr key={r.id}>
                  <td>{r.citizen_name || "—"}</td><td>{r.healthpass_id || "—"}</td><td>{r.request_type}</td>
                  <td>{r.purpose || "—"}</td><td><Badge status={r.status} /></td>
                  <td><button className="btn secondary" onClick={() => viewResult(r.id)}>View</button></td>
                </tr>
              ))}</tbody></table>
          ) : <Empty text="No requests yet. Send one above; the person approves it on their phone." />
        )}
      </div>

      {result && (
        <Modal title={`Request: ${result.request_type}`} onClose={() => setResult(null)}>
          <table><tbody>
            <tr><th>Citizen</th><td>{result.citizen_name} ({result.healthpass_id})</td></tr>
            <tr><th>Status</th><td><Badge status={result.status} /></td></tr>
            {result.purpose && <tr><th>Purpose</th><td>{result.purpose}</td></tr>}
          </tbody></table>
          {result.access === "granted" ? (
            <>
              <div className="success section-gap">Access granted — here is what you requested.</div>
              <table><tbody>
                <tr><th>Name</th><td>{result.patient.name}</td></tr>
                <tr><th>Age / Gender</th><td>{result.patient.age} · {result.patient.gender}</td></tr>
              </tbody></table>
              <h4 className="section-gap">Certificates</h4>
              {result.certificates.length ? (
                <table><thead><tr><th>Type</th><th>Number</th><th>Expires</th><th>Result</th></tr></thead>
                  <tbody>{result.certificates.map((c, i) => (
                    <tr key={i}><td>{c.certificate_type}</td><td>{c.certificate_number}</td><td>{c.expiry_date || "—"}</td><td><Badge status={c.result} /></td></tr>
                  ))}</tbody></table>
              ) : <Empty text="No matching certificates." />}
            </>
          ) : (
            <div className={result.access === "pending" ? "card" : "error"} style={{ marginTop: 12 }}>
              {result.message}
            </div>
          )}
        </Modal>
      )}
    </>
  );
}

export function VerifierHistory() {
  const q = useData("/verifications");
  return (
    <>
      <PageTitle title="Verification History" />
      {q.loading ? <PageLoader /> : q.error ? <div className="error">{q.error}</div> : (
        q.data.length ? (
          <div className="card"><table>
            <thead><tr><th>Type</th><th>Result</th><th>Organization</th><th>IP</th><th>When</th></tr></thead>
            <tbody>{q.data.map((l) => <tr key={l.id}><td>{l.certificate_type || "—"}</td><td><Badge status={l.result} /></td><td>{l.organization || "—"}</td><td>{l.ip_address || "—"}</td><td>{new Date(l.verified_at).toLocaleString()}</td></tr>)}</tbody>
          </table></div>
        ) : <Empty text="No checks yet. Verify a certificate to get started." />
      )}
    </>
  );
}
