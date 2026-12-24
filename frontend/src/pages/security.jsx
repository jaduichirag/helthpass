import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { PageTitle, Modal, IDLE_MINUTES, PageLoader } from "../components";
import { useData } from "../hooks";
import { LoginDetails } from "./contact";

function Loading({ q }) {
  return q.loading && !q.data ? <PageLoader /> : q.error ? <div className="error">{q.error}</div> : null;
}

function when(v) {
  if (!v) return "—";
  const d = new Date(String(v).endsWith("Z") ? v : `${v}Z`);
  return d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

const PROTECTIONS = {
  citizen: [
    ["Your consent decides", "Other hospitals see only your name and ID until you approve, and you can revoke access at any time."],
    ["Every access is logged", "Each time a hospital or verifier opens your records it appears in your access log."],
    ["Aadhaar is encrypted", "Your Aadhaar number is stored with AES-256 encryption and never shown in full."],
    ["One-time codes", "You sign in with a code sent to your phone. A code works once, for 5 minutes."],
    ["Your number stays yours", "Changing your number needs an OTP on the new number. If a long-unused number is given to someone new, they are asked your date of birth and cannot open your records."],
  ],
  staff: [
    ["Approved hospitals only", "Patient records unlock only after the platform verifies your hospital and doctor accounts."],
    ["Consent before history", "Without the patient's consent you see their identity and your own hospital's records only."],
    ["Everything is audited", "Searches, record views and downloads are logged with time, user and device."],
    ["Short sessions", "You are signed out automatically when the computer is left idle."],
  ],
};

export function Security() {
  const { session, logout } = useAuth();
  const nav = useNavigate();
  const q = useData("/auth/security");
  const [pwOpen, setPwOpen] = useState(false);
  const [confirmAll, setConfirmAll] = useState(false);
  const [err, setErr] = useState("");

  const signOutAll = async () => {
    setErr("");
    try {
      await api.post("/auth/logout-all", {});
      logout();
      nav("/login");
    } catch (e) { setErr(e.message); }
  };

  const d = q.data;
  const isCitizen = session?.role === "citizen";
  const idle = IDLE_MINUTES[session?.role] || 15;

  return (
    <>
      <PageTitle title="Security">
        <button className="btn ghost" onClick={() => setConfirmAll(true)}>Sign out of all devices</button>
      </PageTitle>
      {err && <div className="error">{err}</div>}
      <LoginDetails />
      <Loading q={q} />
      {d && (
        <>
          <div className="sec-stats">
            <div className="sec-stat">
              <small>Sign-in method</small>
              <b>{d.sign_in_method === "otp" ? "One-time code (OTP)" : "Password"}</b>
              <span>{d.sign_in_method === "otp" ? "Sent to your registered mobile" : d.password_changed_at ? `Changed ${when(d.password_changed_at)}` : "Never changed"}</span>
            </div>
            <div className="sec-stat">
              <small>Last sign-in</small>
              <b>{when(d.last_login)}</b>
              <span>{d.events.find((e) => e.action === "auth.login")?.device || "—"}</span>
            </div>
            <div className={`sec-stat ${d.failed_attempts_30d ? "warn" : "ok"}`}>
              <small>Failed attempts · 30 days</small>
              <b>{d.failed_attempts_30d}</b>
              <span>{d.failed_attempts_30d ? "Not you? Change your password." : "No failed sign-ins"}</span>
            </div>
            <div className="sec-stat">
              <small>Auto sign-out</small>
              <b>{idle} min idle</b>
              <span>Sessions renew every {d.session_minutes} min</span>
            </div>
          </div>

          <div className="sec-grid">
            <div className="card">
              <div className="card-head"><h3>Recent activity</h3></div>
              {d.events.length ? (
                <ul className="sec-events">
                  {d.events.map((e, i) => (
                    <li key={i} className={e.action.includes("failed") ? "bad" : ""}>
                      <span className="sec-dot" />
                      <div>
                        <b>{e.label}</b>
                        <small>{e.device}{e.ip ? ` · ${e.ip}` : ""}</small>
                      </div>
                      <time>{when(e.at)}</time>
                    </li>
                  ))}
                </ul>
              ) : <div className="list-empty">No activity yet.</div>}
            </div>

            <div className="side-stack">
              {(!isCitizen || d.has_password) && (
                <div className="card">
                  <h3>Password</h3>
                  <p className="muted" style={{ marginTop: 4 }}>Changing it signs you out everywhere else.</p>
                  <button className="btn" onClick={() => setPwOpen(true)}>Change password</button>
                </div>
              )}
              <div className="card">
                <h3>How your data is protected</h3>
                <ul className="sec-protect">
                  {PROTECTIONS[isCitizen ? "citizen" : "staff"].map(([t, s]) => (
                    <li key={t}><b>{t}</b><span>{s}</span></li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </>
      )}

      {pwOpen && <ChangePassword onClose={() => setPwOpen(false)} onDone={() => { logout(); nav("/login?expired=1"); }} />}
      {confirmAll && (
        <Modal title="Sign out of all devices?" onClose={() => setConfirmAll(false)}>
          <p>Every browser and phone signed in to this account, including this one, will need to log in again.</p>
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
            <button className="btn ghost" onClick={() => setConfirmAll(false)}>Cancel</button>
            <button className="btn danger" onClick={signOutAll}>Sign out everywhere</button>
          </div>
        </Modal>
      )}
    </>
  );
}

function strength(pw) {
  let s = 0;
  if (pw.length >= 10) s++;
  if (pw.length >= 14) s++;
  if (/[A-Za-z]/.test(pw) && /\d/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw)) s++;
  return s;
}

function ChangePassword({ onClose, onDone }) {
  const [f, setF] = useState({ old_password: "", new_password: "", confirm: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const s = strength(f.new_password);
  const ok = f.new_password.length >= 10 && /[A-Za-z]/.test(f.new_password) && /\d/.test(f.new_password);

  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    if (f.new_password !== f.confirm) { setErr("The new passwords do not match"); return; }
    setBusy(true);
    try {
      await api.post("/auth/change-password", { old_password: f.old_password, new_password: f.new_password });
      onDone();
    } catch (e2) { setErr(e2.message); setBusy(false); }
  };

  return (
    <Modal title="Change password" onClose={onClose}>
      {err && <div className="error">{err}</div>}
      <form onSubmit={submit}>
        <label>Current password</label>
        <input type="password" value={f.old_password} onChange={set("old_password")} autoComplete="current-password" required />
        <label>New password</label>
        <input type="password" value={f.new_password} onChange={set("new_password")} autoComplete="new-password" minLength={10} required />
        <div className={`pw-meter s${s}`}><span /><span /><span /><span /></div>
        <small className="muted">At least 10 characters, with letters and numbers. A symbol makes it stronger.</small>
        <label>Confirm new password</label>
        <input type="password" value={f.confirm} onChange={set("confirm")} autoComplete="new-password" required />
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 16 }}>
          <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
          <button className="btn" disabled={!ok || busy}>{busy ? "Saving…" : "Update password"}</button>
        </div>
      </form>
    </Modal>
  );
}
