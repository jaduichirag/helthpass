// Hospital-to-hospital sharing: the patient's "Hospital access" page, the access
// panel on a hospital's patient profile, and the hospital's integration API keys.
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { Badge, PageTitle, Empty, Modal, PageLoader, toast, Icon } from "../components";
import { t } from "../i18n";

const METHOD_LABEL = { otp: "OTP at the desk", app: "Approved in app", break_glass: "Emergency (break-glass)", code: "Patient's share code" };
const fmtDate = (s) => (s ? new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");
const fmt = (s) => (s ? `${fmtDate(s)}, ${new Date(s).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}` : "—");

function Loading({ q }) {
  return q.loading ? <PageLoader /> : q.error ? <div className="error">{q.error}</div> : null;
}

// ------------------------------------------------------------------ citizen -- //
export function HospitalAccess({ embedded }) {
  const q = useData("/care-access/mine");
  const [err, setErr] = useState("");
  const act = async (id, action) => {
    setErr("");
    try { await api.post(`/care-access/${id}/${action}`, {}); q.reload(); } catch (e) { setErr(e.message); }
  };
  const all = q.data || [];
  const pending = all.filter((g) => g.status === "pending");
  const active = all.filter((g) => g.status === "active");
  const past = all.filter((g) => !["pending", "active"].includes(g.status));
  return (
    <>
      {!embedded && <PageTitle title="Hospital access" />}
      <div className="card info-card">
        <b>How it works.</b> Every hospital can see your name, CareMyBit ID, blood group and the records it
        wrote itself. To see what <i>other</i> hospitals recorded, it needs your permission: read out the OTP sent
        to your phone at the desk, or approve the request here. In an emergency a hospital can open your history
        for 24 hours without asking; you are told straight away and can revoke it.
      </div>
      {err && <div className="error">{err}</div>}
      <Loading q={q} />

      {pending.length > 0 && (
        <div className="card section-gap">
          <h3>Waiting for your answer</h3>
          <ul className="grant-list">{pending.map((g) => (
            <li key={g.id}>
              <div className="grant-main"><b>{g.hospital_name}</b>{g.hospital_city ? <span className="muted small"> · {g.hospital_city}</span> : null}
                <div className="small">{g.reason || "—"}</div>
                <div className="muted small">Asked {fmt(g.requested_at)} · for {g.duration_days} days</div></div>
              {g.method === "app" ? (
                <div className="row grant-acts">
                  <button className="btn green" onClick={() => act(g.id, "approve")}>Approve</button>
                  <button className="btn danger" onClick={() => act(g.id, "reject")}>Decline</button>
                </div>
              ) : <span className="muted small">Waiting for the OTP at the desk · <a href="#" onClick={(e) => { e.preventDefault(); act(g.id, "revoke"); }}>cancel</a></span>}
            </li>
          ))}</ul>
        </div>
      )}

      <div className="card section-gap">
        <h3>Hospitals that can see your full history</h3>
        {active.length ? (
          <ul className="grant-list">{active.map((g) => (
            <li key={g.id}>
              <div className="grant-main"><b>{g.hospital_name}</b>{" "}
                {g.method === "break_glass" ? <span className="badge red">{METHOD_LABEL[g.method]}</span> : <span className="muted small">{METHOD_LABEL[g.method]}</span>}
                {g.method === "break_glass" && g.reason ? <div className="muted small">Reason: {g.reason}</div> : null}
                <div className="muted small">Since {fmtDate(g.decided_at)} · until {fmtDate(g.expires_at)}</div></div>
              <div className="grant-acts"><button className="btn danger" onClick={() => act(g.id, "revoke")}>Revoke</button></div>
            </li>
          ))}</ul>
        ) : <Empty text="No hospital has access to records from other hospitals right now." />}
      </div>

      {past.length > 0 && (
        <div className="card section-gap">
          <h3>History</h3>
          <table><thead><tr><th>Hospital</th><th>How</th><th>Asked</th><th>Status</th></tr></thead>
            <tbody>{past.map((g) => (
              <tr key={g.id}><td>{g.hospital_name}</td><td>{METHOD_LABEL[g.method]}</td><td>{fmt(g.requested_at)}</td><td><Badge status={g.status} /></td></tr>
            ))}</tbody></table>
        </div>
      )}
    </>
  );
}

// ------------------------------------------------------- hospital: profile -- //
export function AccessPanel({ citizenId, access, onChange, compact }) {
  const [modal, setModal] = useState(false);
  const [code, setCode] = useState(false);
  // One quiet line on the patient file; the share-code box opens only when asked.
  if (compact) {
    if (access.full_access) {
      const g = access.grant;
      return <div className="access-line ok"><Icon name="check" size={16} /><span><b>{t("Full history visible")}</b>{g ? ` · ${t("until {when}", { when: fmt(g.expires_at) })}` : ""}</span></div>;
    }
    return (
      <>
        <div className="access-line">
          <Icon name="lock" size={16} />
          <span>{access.scope === "some"
            ? t("Showing your hospital's records and the {n} records the patient picked.", { n: access.grant?.items_count || 0 })
            : access.hidden_records > 0 ? t("Showing your hospital's records only. {n} more from other hospitals are hidden.", { n: access.hidden_records })
            : t("Showing your hospital's records only.")}</span>
          <button type="button" className="linkbtn" onClick={() => setCode(!code)}>{t("Use a share code")}</button>
          <button type="button" className="linkbtn" onClick={() => setModal(true)}>{t("Ask to see everything")}</button>
        </div>
        {code && <div className="access-code"><ShareCodeBox citizenId={citizenId} onDone={onChange} /></div>}
        {access.scope === "emergency" && <div className="muted small">{t("The patient shared their emergency details: allergies and conditions from every hospital are shown.")}</div>}
        {modal && <RequestAccessModal citizenId={citizenId} onClose={(changed) => { setModal(false); if (changed) onChange(); }} />}
      </>
    );
  }
  if (access.full_access) {
    const g = access.grant;
    return (
      <div className="access-banner ok">
        <div>
          <b>Full history visible</b> — records from every hospital are shown below.
          {g && <span className="muted"> {METHOD_LABEL[g.method]} · until {fmt(g.expires_at)}</span>}
        </div>
      </div>
    );
  }
  return (
    <>
      <div className="access-banner locked">
        <div>
          {access.scope === "some"
            ? <b>{t("Showing {hospital}'s records, the {n} records the patient picked, and their allergies.", { hospital: access.hospital_name, n: access.grant?.items_count || 0 })}</b>
            : <b>Showing only {access.hospital_name}'s records.</b>}{" "}
          {access.hidden_records > 0
            ? <>This patient has <b>{access.hidden_records}</b> record(s) from other hospitals.</>
            : <>Other hospitals' records stay hidden until the patient agrees.</>}
          {" "}Ask the patient for access to see their full history.
        </div>
        <div className="row access-acts">
          <ShareCodeBox citizenId={citizenId} onDone={onChange} />
          <button className="btn" onClick={() => setModal(true)}>{t("Request access")}</button>
        </div>
      </div>
      {access.scope === "emergency" && <div className="muted small" style={{ margin: "-6px 0 12px" }}>{t("The patient shared their emergency details: allergies and conditions from every hospital are shown.")}</div>}
      {modal && <RequestAccessModal citizenId={citizenId} onClose={(changed) => { setModal(false); if (changed) onChange(); }} />}
    </>
  );
}

// The patient made a code in their app: type it here and their records open.
function ShareCodeBox({ citizenId, onDone }) {
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const go = async (e) => {
    e.preventDefault(); setErr("");
    try {
      const g = await api.post("/care-access/redeem", { code });
      if (g.citizen_id !== citizenId) { setErr(t("That code belongs to another patient.")); return; }
      toast(t("{name} shared their records with you", { name: g.patient_name })); setCode(""); onDone();
    } catch (x) { setErr(x.message); }
  };
  return (
    <form className="code-box" onSubmit={go} title={err || undefined}>
      <input value={code} onChange={(e) => setCode(e.target.value.replace(/[^0-9 ]/g, "").slice(0, 7))} inputMode="numeric"
        placeholder={t("Share code")} aria-label={t("Patient's share code")} aria-invalid={!!err} />
      <button className="btn ghost" disabled={code.replace(/\D/g, "").length !== 6}>{t("Open")}</button>
      {err && <span className="code-err" role="alert">{err}</span>}
    </form>
  );
}

function RequestAccessModal({ citizenId, onClose }) {
  const role = useAuth().session?.role;
  const [method, setMethod] = useState("otp");
  const [reason, setReason] = useState("");
  const [days, setDays] = useState(30);
  const [grant, setGrant] = useState(null);
  const [otp, setOtp] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async () => {
    setErr(""); setBusy(true);
    try {
      const g = await api.post("/care-access/request", { citizen_id: citizenId, method, reason, days: Number(days) });
      if (g.status === "active") onClose(true);
      else setGrant(g);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  const verify = async () => {
    setErr(""); setBusy(true);
    try { await api.post(`/care-access/${grant.id}/verify-otp`, { otp }); onClose(true); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  const check = async () => {
    setErr("");
    try {
      const s = await api.get(`/care-access/patient/${citizenId}`);
      if (s.full_access) onClose(true);
      else setErr(s.latest?.status === "rejected" ? "The patient declined this request." : "Not approved yet.");
    } catch (e) { setErr(e.message); }
  };

  return (
    <Modal title="Request access to full history" onClose={() => onClose(false)}>
      {err && <div className="error">{err}</div>}
      {!grant && (<>
        <div className="method-list">
          {[["otp", "Patient is here: send an OTP", "We text a code to the patient's mobile. They read it out and you type it in."],
            ["app", "Ask in the CareMyBit app", "The patient gets a notification and approves or declines from their phone."],
            ["break_glass", "Emergency (break-glass)", "Patient can't respond. Opens the history for 24 hours, logged and reported to the patient."]]
            .filter(([k]) => k !== "break_glass" || role !== "receptionist")
            .map(([k, t, d]) => (
              <label key={k} className={`method ${method === k ? "on" : ""} ${k === "break_glass" ? "danger" : ""}`}>
                <input type="radio" name="method" checked={method === k} onChange={() => setMethod(k)} />
                <div><b>{t}</b><div className="muted small">{d}</div></div>
              </label>
            ))}
        </div>
        <label>{method === "break_glass" ? "Reason (required)" : "Reason (shown to the patient)"}</label>
        <input value={reason} onChange={(e) => setReason(e.target.value)}
          placeholder={method === "break_glass" ? "e.g. Unconscious after road accident" : "e.g. Cardiology follow-up"} />
        {method !== "break_glass" && (<>
          <label>Access for</label>
          <select value={days} onChange={(e) => setDays(e.target.value)}>
            {[[1, "1 day"], [7, "7 days"], [30, "30 days"], [90, "90 days"], [365, "1 year"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </>)}
        <button className={`btn section-gap ${method === "break_glass" ? "danger" : ""}`} style={{ width: "100%" }} onClick={send} disabled={busy}>
          {method === "otp" ? "Send OTP to patient" : method === "app" ? "Send request" : "Open emergency access"}
        </button>
      </>)}
      {grant && grant.method === "otp" && (<>
        <p>An OTP was sent to the patient's registered mobile. Ask them to read it out.</p>
        <label>OTP</label>
        <input value={otp} onChange={(e) => setOtp(e.target.value)} placeholder="6-digit code" maxLength={6} autoFocus />
        <button className="btn section-gap" style={{ width: "100%" }} onClick={verify} disabled={busy || otp.length < 4}>Confirm</button>
      </>)}
      {grant && grant.method === "app" && (<>
        <p>Request sent. The patient will see it in their CareMyBit app under <b>Sharing</b>.</p>
        <button className="btn section-gap" style={{ width: "100%" }} onClick={check}>I've been told it's approved — check now</button>
      </>)}
    </Modal>
  );
}

export function SourceTag({ row }) {
  if (!row || !row.hospital_name) return null;
  const old = row.imported || row.import_batch_id;
  return <>
    <span className={`src-tag ${row.own_record ? "own" : ""}`}>{row.own_record ? t("Your hospital") : row.hospital_name}</span>
    {old && <span className="old-rec" title={t("Brought in from the hospital's old system. No one was alerted.")}>{t("From old records")}</span>}
  </>;
}

// ------------------------------------------------------- hospital: api keys -- //
export function ApiKeys() {
  const q = useData("/hospitals/api-keys");
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState({ read: true, write: true });
  const [created, setCreated] = useState(null);
  const [err, setErr] = useState("");
  const create = async () => {
    setErr("");
    try {
      const k = await api.post("/hospitals/api-keys", { name, scopes: Object.keys(scopes).filter((s) => scopes[s]) });
      setCreated(k); setName(""); q.reload();
    } catch (e) { setErr(e.message); }
  };
  const revoke = async (id) => {
    if (!window.confirm("Revoke this key? Systems using it will stop working immediately.")) return;
    try { await api.del(`/hospitals/api-keys/${id}`); q.reload(); } catch (e) { setErr(e.message); }
  };
  const base = (import.meta.env.VITE_API_URL || window.location.origin).replace(/\/+$/, "") + "/fhir/r4";
  return (
    <>
      <PageTitle title="Integration API keys"><Link className="btn secondary" to="/developers">Developer docs</Link></PageTitle>
      <div className="card info-card">
        Connect your hospital software (HIS, EMR, lab or pharmacy system) to CareMyBit. It sends visits,
        diagnoses, prescriptions and reports as they happen, and reads a patient's history once the patient
        agrees. FHIR R4 base URL: <code>{base}</code>
      </div>
      {err && <div className="error">{err}</div>}
      <div className="card section-gap">
        <h3>Create a key</h3>
        <div className="row" style={{ alignItems: "center" }}>
          <input placeholder="Name, e.g. Main HIS (production)" value={name} onChange={(e) => setName(e.target.value)} style={{ flex: 3 }} />
          <label className="check"><input type="checkbox" checked={scopes.read} onChange={(e) => setScopes({ ...scopes, read: e.target.checked })} /> Read</label>
          <label className="check"><input type="checkbox" checked={scopes.write} onChange={(e) => setScopes({ ...scopes, write: e.target.checked })} /> Write</label>
          <button className="btn" onClick={create} disabled={!name.trim() || (!scopes.read && !scopes.write)}>Create key</button>
        </div>
      </div>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card section-gap"><table>
          <thead><tr><th>Name</th><th>Key</th><th>Scopes</th><th>Created</th><th>Last used</th><th>Status</th><th></th></tr></thead>
          <tbody>{q.data.map((k) => (
            <tr key={k.id}><td>{k.name}</td><td><code>{k.key_prefix}…</code></td><td>{k.scopes.join(", ")}</td>
              <td>{fmtDate(k.created_date)}</td><td>{fmt(k.last_used)}</td>
              <td><Badge status={k.active ? "active" : "revoked"} /></td>
              <td>{k.active && <button className="btn danger" onClick={() => revoke(k.id)}>Revoke</button>}</td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No API keys yet. Create one to let your hospital software send and read records. See Developer docs." />)}
      {created && (
        <Modal title="Copy your new key now" onClose={() => setCreated(null)}>
          <p>This is the only time the key is shown. Store it in your system's secret settings, never in code.</p>
          <div className="key-box"><code>{created.key}</code></div>
          <button className="btn section-gap" style={{ width: "100%" }}
            onClick={() => navigator.clipboard?.writeText(created.key)}>Copy to clipboard</button>
        </Modal>
      )}
    </>
  );
}

// ---------------------------------------------------- hospital: access list -- //
export function HospitalGrants() {
  const q = useData("/care-access/hospital");
  return (
    <>
      <PageTitle title="Patient access" />
      <p className="muted">Patients who have let this hospital see records from other hospitals, and requests still waiting.</p>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Patient</th><th>CareMyBit ID</th><th>How</th><th>Via</th><th>Asked</th><th>Until</th><th>Status</th></tr></thead>
          <tbody>{q.data.map((g) => (
            <tr key={g.id}><td><Link to={`/h/patients/${g.citizen_id}`}>{g.patient_name}</Link></td><td>{g.healthpass_id}</td>
              <td>{METHOD_LABEL[g.method]}</td><td>{g.requested_via === "api" ? "API" : "Portal"}</td>
              <td>{fmt(g.requested_at)}</td><td>{fmt(g.expires_at)}</td><td><Badge status={g.status} /></td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No access requests yet. Open a patient and choose Request access." />)}
    </>
  );
}
