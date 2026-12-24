import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, getRefreshToken } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { PageTitle, PageLoader, Modal } from "../components";
import * as offline from "../offline";

const day = (iso) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });

// Patient: download everything, or delete the account (with a waiting period first).
export function MyData() {
  const q = useData("/citizens/me/deletion");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [ask, setAsk] = useState(false);
  const s = q.data;

  const download = async () => {
    setErr(""); setOk(""); setBusy("download");
    try { await api.download("/citizens/me/export", "CareMyBit-my-data.zip"); setOk("Your data is downloaded. Keep the file safe: it contains your medical information."); }
    catch (e) { setErr(e.message); } finally { setBusy(""); }
  };
  const keep = async () => {
    setErr(""); setBusy("keep");
    try { q.setData(await api.del("/citizens/me/deletion")); setOk("Your account will be kept. Nothing was deleted."); }
    catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  return (<>
    <PageTitle title="My data" />
    <p className="muted" style={{ marginTop: -6 }}>Your records belong to you. Get a copy of everything, or close your account. Read how we use your data in the <Link to="/privacy" target="_blank">Privacy policy</Link>.</p>
    {err && <div className="error">{err}</div>}
    {ok && <div className="success">{ok}</div>}

    <div className="card md-card">
      <div className="md-icon" aria-hidden="true">⬇</div>
      <div>
        <h3>Download my data</h3>
        <p className="muted">One ZIP file with <b>everything</b> CareMyBit holds about you: profile, visits and doctors' notes, prescriptions, reports, vaccinations, certificates, vital signs, hospital stays, family, sharing and who opened your records. It includes the documents your hospitals uploaded.</p>
        <ul className="md-list small">
          <li><b>summary.html</b>: open it in any browser to read it.</li>
          <li><b>my-data.json</b>: the same in a standard format, to move to another app.</li>
          <li>Scan images (CT, MRI) stay viewable in the app; they are too large for the download.</li>
        </ul>
        <button className="btn" onClick={download} disabled={busy === "download"}>
          {busy === "download" ? <><span className="spinner sm" /> Preparing your file…</> : "Download my data"}</button>
      </div>
    </div>

    <div className={`card md-card ${s?.scheduled ? "md-warn" : ""}`}>
      <div className="md-icon danger" aria-hidden="true">✕</div>
      <div>
        <h3>Delete my account</h3>
        {!s ? (q.error ? <div className="error">{q.error}</div> : <PageLoader />) : s.scheduled ? (<>
          <p><b>{s.keep_forever ? "Your account is closed. Your records are kept permanently" : `Your account will be deleted on ${day(s.delete_on)}`}.</b>
            {" "}{s.keep_forever ? `${s.period_set_by.join(", ")} keeps records permanently, so they won't be erased.` : "Until then all your records are kept safely, and you can still download them."}</p>
          <p className="muted small">Hospitals can't find you in search, and other hospitals' access has been stopped. Choose below to reopen your account as it was.</p>
          <button className="btn" onClick={keep} disabled={busy === "keep"}>{busy === "keep" ? "Saving…" : "Keep my account"}</button>
        </>) : (<>
          <p className="muted">Closes your account. Your records are <b>not erased straight away</b>: they are kept safely for a waiting period, and you can change your mind until it ends.</p>
          <div className="md-period">
            <div><small>Waiting period before erasing</small><b>{s.keep_forever ? "Kept permanently" : s.period}</b></div>
            <p className="small muted">{s.period_set_by.length
              ? <>Set by {s.period_set_by.join(", ")}, which treated you and must keep records this long.</>
              : <>At least 30 days. If a hospital that treats you must keep records longer, its period applies.</>}</p>
          </div>
          <ul className="md-list small">
            <li>Straight away: hospitals can't find you in search, other hospitals lose access, and you are logged out everywhere.</li>
            <li>During the waiting period: your records are kept. Log in any time to download them or keep your account.</li>
            <li>After it: your account, records and files are erased for good. Only security logs remain, without your details.</li>
          </ul>
          <p className="small muted">Tip: download your data first.</p>
          <button className="btn danger" onClick={() => setAsk(true)}>Delete my account…</button>
        </>)}
      </div>
    </div>
    {ask && <DeleteModal status={s} onClose={() => setAsk(false)} />}
  </>);
}

function DeleteModal({ status, onClose }) {
  const { session, logout } = useAuth();
  const nav = useNavigate();
  const [step, setStep] = useState("confirm");
  const [otp, setOtp] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [typed, setTyped] = useState("");

  const send = async () => {
    setErr(""); setBusy(true);
    try { const r = await api.post("/citizens/me/deletion/otp", {}); setMsg(r.message + (r.detail ? ` (${r.detail})` : "")); setStep("otp"); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  const confirm = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      const r = await api.post("/citizens/me/deletion", { otp });
      await offline.forgetUser(session?.user_id, { changes: true });
      try { await api.post("/auth/logout", { refresh_token: getRefreshToken() }); } catch { /* session already ended */ }
      logout();
      nav(`/login?deleted=${r.keep_forever ? "never" : encodeURIComponent(day(r.delete_on))}`);
    } catch (x) { setErr(x.message); setBusy(false); }
  };
  return (
    <Modal title="Delete my account" onClose={onClose}>
      {err && <div className="error">{err}</div>}
      {step === "confirm" ? (<>
        <p>Your account closes now. Your records are kept {status.keep_forever ? <b>permanently</b> : <>until <b>{status.period}</b> have passed</>} and then {status.keep_forever ? "are not erased" : "erased for good"}. You can cancel by logging in before then.</p>
        <label>Type <b>DELETE</b> to continue</label>
        <input value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
        <div className="row section-gap-sm md-actions">
          <button className="btn danger" disabled={typed.trim().toUpperCase() !== "DELETE" || busy} onClick={send}>{busy ? "Sending…" : "Send OTP to my phone"}</button>
          <button className="btn ghost" onClick={onClose}>Cancel</button>
        </div>
      </>) : (
        <form onSubmit={confirm}>
          <p className="small muted">{msg}</p>
          <label>OTP</label>
          <input inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))} autoFocus />
          <div className="row section-gap-sm md-actions">
            <button className="btn danger" disabled={otp.length < 4 || busy}>{busy ? "Closing…" : "Delete my account"}</button>
            <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
          </div>
        </form>
      )}
    </Modal>
  );
}

// Hospital admin: how long patients' records are kept after they delete their account.
export function RecordKeeping() {
  const q = useData("/hospitals/record-retention");
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const pick = async (period) => {
    setErr(""); setOk("");
    try { const r = await api.put("/hospitals/record-retention", { period }); q.setData(r); setOk(`Saved: ${r.label}.`); }
    catch (e) { setErr(e.message); }
  };
  const HELP = {
    "30d": "The minimum. Records are erased 30 days after the patient asks.",
    "6m": "Kept 6 months after the patient asks.",
    "1y": "Kept 1 year after the patient asks.",
    "5y": "Kept 5 years. Suits most hospital record-keeping rules.",
    never: "Never erased. The patient's account closes, but the records stay.",
  };
  return (<>
    <PageTitle title="Record keeping" />
    <div className="card rk">
      <h3>When a patient deletes their account</h3>
      <p className="muted">Patients can close their CareMyBit account at any time. Choose how long their records must be kept first, for example to meet your state's medical-records rules. If a patient was treated at several hospitals, the <b>longest</b> period among them applies. During that time the records are kept in full and the patient can still download them or reopen the account.</p>
      {err && <div className="error">{err}</div>}
      {ok && <div className="success">{ok}</div>}
      {!q.data ? (q.error ? <div className="error">{q.error}</div> : <PageLoader />) : (
        <div className="rk-options" role="radiogroup" aria-label="Keep records for">
          {q.data.options.map((o) => (
            <label key={o.value} className={`rk-opt ${q.data.period === o.value ? "on" : ""}`}>
              <input type="radio" name="rk" checked={q.data.period === o.value} onChange={() => pick(o.value)} />
              <div><b>{o.label}</b><span className="muted small">{HELP[o.value]}</span></div>
            </label>
          ))}
        </div>
      )}
    </div>
  </>);
}
