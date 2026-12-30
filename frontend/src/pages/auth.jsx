import { useEffect, useState } from "react";
import { MobileInput, toMobile } from "../mobile";
import { useNavigate, Link, useSearchParams } from "react-router-dom";
import { api, getSession } from "../api";
import { useAuth } from "../auth";
import { Badge, Logo, LangPicker, Icon } from "../components";
import { t, tx } from "../i18n";
import { usePublicConfig } from "../hooks";
import { DASHBOARD_PATH } from "./landing";
import { QrScanner, ScanButton } from "../qr/QrScanner";
import { parseScan } from "../qr/parse";

// The panel beside every sign-in screen: what CareMyBit is, in three lines.
function BrandPanel() {
  return (
    <aside className="l2-panel" aria-label="CareMyBit">
      <Logo light />
      <div className="l2-pitch">
        <h1>{t("Every bit of your health, in one place.")}</h1>
        <ul>
          <li><span><Icon name="records" size={20} /></span><div><b>{t("All your records together")}</b><small>{t("Prescriptions, reports, scans and certificates from every hospital you visit.")}</small></div></li>
          <li><span><Icon name="shield" size={20} /></span><div><b>{t("You decide who sees them")}</b><small>{t("A hospital opens your history only after you approve, and every look is logged.")}</small></div></li>
          <li><span><Icon name="family" size={20} /></span><div><b>{t("Look after your family")}</b><small>{t("Medicine reminders for elders and vaccine reminders for children.")}</small></div></li>
        </ul>
      </div>
      <div className="l2-foot">{t("Available in 11 Indian languages")}</div>
    </aside>
  );
}

function AuthShell({ children }) {
  return (
    <div className="l2">
      <BrandPanel />
      <main className="l2-main">
        <div className="l2-top"><Link to="/" className="auth-back">← {t("Back to home")}</Link><LangPicker /></div>
        <div className="l2-card auth-card">{children}</div>
      </main>
    </div>
  );
}

const SIDE_KEY = "cmb_login_side";

function PatientLogin({ onDone, setNote }) {
  const [identifier, setId] = useState("");
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [byEmail, setByEmail] = useState(false);
  const [askDob, setAskDob] = useState(false);
  const [dob, setDob] = useState("");
  const [lost, setLost] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const { demo_otp } = usePublicConfig();
  const sendOtp = async (email = byEmail) => {
    setErr(""); setNote("");
    try {
      await api.post("/auth/request-otp", { identifier: identifier.trim(), channel: email ? "email" : undefined }, false);
      setOtpSent(true);
      setNote(email ? (demo_otp ? t("If this account has an email, a code has been sent to it. Demo mode: use 123456.") : t("If this account has an email, a code has been sent to it."))
        : demo_otp ? t("If this number is registered, an OTP has been sent. Demo mode: use 123456.")
        : t("If this number is registered, an OTP has been sent to it."));
    } catch (e) { setErr(e.message); }
  };
  const submit = async (e) => {
    e.preventDefault(); if (busy) return; setErr(""); setBusy(true);
    try {
      if (!otpSent) await sendOtp();
      else onDone(await api.post("/auth/login", { identifier: identifier.trim(), otp: otp.trim(),
        channel: byEmail ? "email" : undefined, dob: askDob && dob ? dob : undefined }, false));
    } catch (e) {
      if (e.status === 428) { setAskDob(true); setErr(""); setNote(e.message); }
      else setErr(e.message);
    } finally { setBusy(false); }
  };
  const useEmail = () => { setByEmail(true); setLost(false); setOtpSent(false); setOtp(""); if (identifier.trim()) sendOtp(true); };
  return (
    <section className="login-half" aria-labelledby="lh-patient">
      <div className="login-kick">{t("Patients")}</div>
      <h2 id="lh-patient">{byEmail ? t("Log in with a code by email") : t("Log in with your mobile")}</h2>
      <p className="login-desc">{byEmail ? t("Enter your CareMyBit ID. We email a 6-digit code to the email on your account.") : t("We send a 6-digit OTP to your phone.")}</p>
      {err && <div className="error">{err}</div>}
      <form onSubmit={submit}>
        <label htmlFor="pl-id">{byEmail ? t("CareMyBit ID or email") : t("Mobile number or CareMyBit ID")}</label>
        <input id="pl-id" value={identifier} onChange={(e) => {
            // A number (no letters) is a mobile: digits only, at most 10. An ID or email is left as typed.
            const v = e.target.value; setId(/[a-z@]/i.test(v) ? v : toMobile(v)); setOtpSent(false); setAskDob(false); }}
          placeholder={byEmail ? "CMB-IND-GJ-2026-00000001" : "99900 00001"} inputMode="text" autoComplete="username" required />
        {otpSent && (<>
          <label htmlFor="pl-otp">{byEmail ? t("Code from your email") : t("OTP")}</label>
          <input id="pl-otp" value={otp} onChange={(e) => setOtp(e.target.value)} placeholder={t("6-digit code")}
            inputMode="numeric" autoComplete="one-time-code" maxLength={6} autoFocus required />
        </>)}
        {askDob && (<>
          <label htmlFor="pl-dob">{t("Your date of birth")}</label>
          <input id="pl-dob" type="date" value={dob} onChange={(e) => setDob(e.target.value)} max={new Date().toISOString().slice(0, 10)} required autoFocus />
        </>)}
        <button className="btn btn-block login-btn" disabled={busy}>{otpSent ? t("Log in") : byEmail ? t("Send code") : t("Send OTP")}</button>
        {otpSent && <button type="button" className="linkbtn" onClick={() => sendOtp()}>{byEmail ? t("Resend code") : t("Resend OTP")}</button>}
      </form>
      <div className="login-foot">
        {byEmail ? <button type="button" className="linkbtn" onClick={() => { setByEmail(false); setOtpSent(false); }}>{t("Use my mobile instead")}</button>
          : <button type="button" className="linkbtn" onClick={() => setLost(!lost)} aria-expanded={lost}>{t("Lost your number or changed SIM?")}</button>}
      </div>
      {lost && (
        <div className="lost-box">
          <b>{t("Your ID and records are safe. Three ways back in:")}</b>
          <ol>
            <li>{tx("If you added an email, {link} and then add your new number in Security.", {
              link: <button key="e" type="button" className="linkbtn" onClick={useEmail}>{t("get a code by email")}</button> })}</li>
            <li>{t("Visit any CareMyBit hospital reception with your CareMyBit card and a photo ID. They update your number in a minute.")}</li>
            <li>{t("Or contact CareMyBit support with your CareMyBit ID.")}</li>
          </ol>
        </div>
      )}
      <div className="login-foot">{t("New here?")} <Link to="/register">{t("Create your CareMyBit ID")}</Link></div>
    </section>
  );
}

function StaffLogin({ onDone }) {
  const [identifier, setId] = useState("");
  const [password, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault(); if (busy) return; setErr(""); setBusy(true);
    try { onDone(await api.post("/auth/login", { identifier: identifier.trim(), password }, false)); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <section className="login-half staff" aria-labelledby="lh-staff">
      <div className="login-kick">{t("Hospital staff")}</div>
      <h2 id="lh-staff">{t("Log in with your email")}</h2>
      <p className="login-desc">{t("Doctors, nurses, reception and admins.")}</p>
      {err && <div className="error">{err}</div>}
      <form onSubmit={submit}>
        <label htmlFor="sl-email">{t("Email")}</label>
        <input id="sl-email" type="email" value={identifier} onChange={(e) => setId(e.target.value)}
          placeholder={t("you@gmail.com or you@hospital.in")} autoComplete="username" required />
        <label htmlFor="sl-pw">{t("Password")}</label>
        <input id="sl-pw" type="password" value={password} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" required />
        <button className="btn btn-block login-btn green" disabled={busy}>{t("Log in")}</button>
      </form>
      <div className="login-foot">{t("New hospital?")} <Link to="/register-hospital">{t("Register your hospital")}</Link></div>
    </section>
  );
}

export function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [side, setSideState] = useState(() =>
    params.get("as") === "staff" ? "staff" : params.get("as") === "patient" ? "patient" : (localStorage.getItem(SIDE_KEY) || "patient"));
  const setSide = (v) => { setSideState(v); localStorage.setItem(SIDE_KEY, v); };
  const [note, setNote] = useState(
    params.get("idle") ? t("You were signed out after a period of inactivity, to keep your records safe.")
      : params.get("expired") ? t("Your session ended. Please log in again.")
      : params.get("deleted") ? (params.get("deleted") === "never"
        ? t("Your account is closed. A hospital that treated you keeps records permanently, so they won't be erased. Log in any time to reopen it.")
        : t("Your account is closed and will be deleted on {date}. Changed your mind? Log in before then and choose Keep my account.", { date: params.get("deleted") }))
      : "");
  const done = (data) => {
    localStorage.setItem(SIDE_KEY, data.role === "citizen" ? "patient" : "staff");
    login(data); nav(DASHBOARD_PATH[data.role] || "/");
  };
  return (
    <div className="l2">
      <BrandPanel />
      <main className="l2-main">
        <div className="l2-top"><Link to="/" className="auth-back">← {t("Back to home")}</Link><LangPicker /></div>
        <div className="l2-card">
          <h2 className="l2-hello">{t("Welcome back")}</h2>
          <p className="muted">{t("Log in to CareMyBit.")}</p>
          {note && <div className="success login-note" role="status">{note}</div>}
          <div className="l2-switch" role="tablist" aria-label={t("Who is logging in")}>
            <button type="button" role="tab" aria-selected={side === "patient"} className={side === "patient" ? "on" : ""} onClick={() => setSide("patient")}>
              <Icon name="heart" size={17} />{t("Patient")}</button>
            <button type="button" role="tab" aria-selected={side === "staff"} className={side === "staff" ? "on" : ""} onClick={() => setSide("staff")}>
              <Icon name="building" size={17} />{t("Hospital staff")}</button>
          </div>
          <div className={`l2-forms show-${side}`}>
            {side === "patient" ? <PatientLogin onDone={done} setNote={setNote} /> : <StaffLogin onDone={done} />}
          </div>
        </div>
        <div className="login-below">
          {t("Checking a certificate?")} <Link to="/verify">{t("Verify a certificate")}</Link>
        </div>
      </main>
    </div>
  );
}

export function Register() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [step, setStep] = useState(1);
  const [form, setForm] = useState({ aadhaar_number: "", mobile_number: "", first_name: "", last_name: "", gender: "", blood_group: "", dob: "" });
  const [token, setToken] = useState("");
  const [otp, setOtp] = useState("");
  const [err, setErr] = useState("");
  const [takeOver, setTakeOver] = useState(null);   // null: not asked; false: asked; true: confirmed
  const { demo_otp } = usePublicConfig();
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); if (k === "mobile_number") setTakeOver(null); };

  const start = async (e) => {
    e.preventDefault(); setErr("");
    try {
      const payload = { ...form, take_over: !!takeOver };
      if (!payload.dob) delete payload.dob;
      const res = await api.post("/auth/register", payload, false);
      const t = (res.detail || "").replace("registration_token=", "");
      setToken(t); setStep(2);
    } catch (e) {
      if (e.code === "take_over") setTakeOver(false);
      setErr(e.message);
    }
  };
  const verify = async (e) => {
    e.preventDefault(); setErr("");
    try {
      const data = await api.post("/auth/verify-otp", { mobile_number: form.mobile_number, otp, registration_token: token }, false);
      login(data); nav("/dashboard");
    } catch (e) { setErr(e.message); }
  };

  return (
    <AuthShell>
      <h2 style={{ textAlign: "center", fontSize: 18 }}>{t("Create your CareMyBit ID")}</h2>
      {err && <div className="error">{err}</div>}
      {step === 1 ? (
        <form onSubmit={start}>
          <div className="row">
            <div><label>{t("First name")}</label><input value={form.first_name} onChange={set("first_name")} required /></div>
            <div><label>{t("Last name")}</label><input value={form.last_name} onChange={set("last_name")} /></div>
          </div>
          <label>{t("Aadhaar number (12 digits)")}</label>
          <input value={form.aadhaar_number} onChange={(e) => setForm({ ...form, aadhaar_number: e.target.value.replace(/\D/g, "").slice(0, 12) })} inputMode="numeric" maxLength={12} placeholder="111122223333" required />
          <label>{t("Mobile number")}</label>
          <MobileInput value={form.mobile_number} onChange={(v) => setForm({ ...form, mobile_number: v })} placeholder="99900 00009" required />
          {takeOver !== null && (
            <label className="fam-check take-over">
              <input type="checkbox" checked={!!takeOver} onChange={(e) => setTakeOver(e.target.checked)} required />
              {t("Yes, this is my new number (new SIM). Move it to my new CareMyBit ID.")}
            </label>
          )}
          <div className="row">
            <div><label>{t("Date of birth")}</label><input type="date" value={form.dob} onChange={set("dob")} /></div>
            <div><label>{t("Gender")}</label>
              <select value={form.gender} onChange={set("gender")}><option value="">—</option>{["Male", "Female", "Other"].map((g) => <option key={g} value={g}>{t(g)}</option>)}</select></div>
            <div><label>{t("Blood group")}</label>
              <select value={form.blood_group} onChange={set("blood_group")}><option value="">—</option>{["O+","O-","A+","A-","B+","B-","AB+","AB-"].map(b=> <option key={b}>{b}</option>)}</select></div>
          </div>
          <p className="muted small" style={{ marginTop: 12 }}>{tx("By continuing you agree to the {terms} and the {privacy}.", {
            terms: <Link key="t" to="/terms" target="_blank">{t("Terms of use")}</Link>,
            privacy: <Link key="p" to="/privacy" target="_blank">{t("Privacy policy")}</Link> })}</p>
          <button className="btn" style={{ marginTop: 8, width: "100%" }}>{t("Continue")}</button>
        </form>
      ) : (
        <form onSubmit={verify}>
          <div className="success">{t("OTP sent to {mobile}.", { mobile: form.mobile_number })}{demo_otp && ` ${t("Demo mode: use 123456.")}`}</div>
          <label>{t("Enter OTP")}</label>
          <input value={otp} onChange={(e) => setOtp(e.target.value)} placeholder={t("6-digit code")} inputMode="numeric" autoComplete="one-time-code" required />
          <button className="btn" style={{ marginTop: 16, width: "100%" }}>{t("Verify & create CareMyBit ID")}</button>
        </form>
      )}
      <p className="muted" style={{ fontSize: 13, marginTop: 16, textAlign: "center" }}><Link to="/login">{t("Back to login")}</Link></p>
    </AuthShell>
  );
}

export function HospitalRegister() {
  const nav = useNavigate();
  const [form, setForm] = useState({ hospital_name: "", registration_number: "", state: "", city: "", email: "", contact_number: "", admin_password: "" });
  const [done, setDone] = useState(false);
  const [err, setErr] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault(); setErr("");
    try { await api.post("/hospitals/register", form, false); setDone(true); }
    catch (e) { setErr(e.message); }
  };
  return (
    <AuthShell>
      <h2 style={{ textAlign: "center", fontSize: 18 }}>Hospital Registration</h2>
      {err && <div className="error">{err}</div>}
      {done ? (
        <>
          <div className="success">Submitted! Your hospital is <Badge status="pending" /> admin approval. You can log in once approved with the admin email and password you set.</div>
          <button className="btn" style={{ width: "100%", marginTop: 12 }} onClick={() => nav("/login")}>Go to login</button>
        </>
      ) : (
        <form onSubmit={submit}>
          <label>Hospital name</label><input value={form.hospital_name} onChange={set("hospital_name")} required />
          <div className="row">
            <div><label>Registration no.</label><input value={form.registration_number} onChange={set("registration_number")} /></div>
            <div><label>State</label><input value={form.state} onChange={set("state")} /></div>
            <div><label>City</label><input value={form.city} onChange={set("city")} /></div>
          </div>
          <label>Admin email</label><input type="email" value={form.email} onChange={set("email")} required />
          <label>Contact number</label><input value={form.contact_number} onChange={set("contact_number")} />
          <label>Admin password</label><input type="password" value={form.admin_password} onChange={set("admin_password")} minLength={10} autoComplete="new-password" required />
          <small className="muted">At least 10 characters, with letters and numbers.</small>
          <p className="muted small" style={{ marginTop: 12 }}>By submitting you agree to the <Link to="/terms" target="_blank">Terms of use</Link> and the <Link to="/privacy" target="_blank">Privacy policy</Link>, including the duties of hospitals in section 4 of the terms.</p>
          <button className="btn" style={{ marginTop: 8, width: "100%" }}>Submit for approval</button>
        </form>
      )}
      <p className="muted" style={{ fontSize: 13, marginTop: 16, textAlign: "center" }}><Link to="/login">{t("Back to login")}</Link></p>
    </AuthShell>
  );
}

// Numbers people mix up with certificate numbers (MF-, IC-, ...).
const notCert = (v) => {
  const p = (v || "").trim().toUpperCase().split("-")[0];
  if (p === "RX") return "RX- numbers are prescriptions, not certificates. Certificate numbers are printed on the certificate, for example MF-2026-000001.";
  if (p === "RPT") return "RPT- numbers are test reports, not certificates. Certificate numbers are printed on the certificate, for example MF-2026-000001.";
  if (p === "CMB") return "This is a patient's CareMyBit ID, not a certificate. Health cards are checked at the hospital desk.";
  if (p === "CLM") return "CLM- numbers are insurance claims, not certificates.";
  return "";
};

export function PublicVerify() {
  const [params] = useSearchParams();
  const [value, setValue] = useState(params.get("cert") || "");
  const [result, setResult] = useState(null);
  const [err, setErr] = useState("");
  const [scan, setScan] = useState(false);
  const check = async (v) => {
    setErr(""); setResult(null);
    const s = parseScan(v);
    if (s.kind === "patient") { setErr(t("This is a patient's CareMyBit health card, not a certificate. Health cards are checked at the hospital desk.")); return; }
    if (s.kind === "empty") return;
    try {
      const body = s.payload ? { qr_payload: s.payload } : { certificate_number: s.number || v.trim() };
      const r = await api.post("/verify/certificate", body, !!getSession());
      setResult(r);
    } catch (e) { setErr(e.message); }
  };
  const verify = (e) => { e.preventDefault(); check(value); };
  // Arriving from the home page with ?cert=... checks it straight away.
  useEffect(() => { if (params.get("cert")) check(params.get("cert")); }, []); // eslint-disable-line
  return (
    <AuthShell>
      <h2 style={{ textAlign: "center", fontSize: 18 }}>{t("Check a certificate")}</h2>
      <p className="muted" style={{ fontSize: 13 }}>{t("For airports, employers and schools. Scan the QR on the certificate, or type its number to see if it is genuine. No medical details are shown.")}</p>
      <ScanButton className="btn btn-block" onClick={() => setScan(true)} label={t("Scan certificate QR")} />
      <div className="or-line"><span>{t("or type the number")}</span></div>
      {err && <div className="error">{err}</div>}
      <form onSubmit={verify}>
        <label htmlFor="pv-n">{t("Certificate number")}</label>
        <input id="pv-n" value={value} onChange={(e) => setValue(e.target.value)} placeholder="MF-2026-000001" required />
        <button className="btn ghost" style={{ marginTop: 14, width: "100%" }}>{t("Check")}</button>
      </form>
      {scan && <QrScanner title={t("Scan certificate QR")} hint={t("Point the camera at the QR code printed on the certificate.")}
        onResult={(text) => { setScan(false); setValue(parseScan(text).number || text); check(text); }} onClose={() => setScan(false)} />}
      {result && (
        <div className="card section-gap">
          <div style={{ fontSize: 18, marginBottom: 8 }}>
            {t("Result")}: <Badge status={result.result} />
          </div>
          {result.result !== "invalid" && (
            <table><tbody>
              {!result.masked && <tr><th>{t("Type")}</th><td>{result.certificate_type}</td></tr>}
              <tr><th>{t("Number")}</th><td>{result.certificate_number}</td></tr>
              <tr><th>{t("Holder")}</th><td>{result.citizen_name}</td></tr>
              <tr><th>{t("Hospital")}</th><td>{result.issuing_hospital}</td></tr>
              {!result.masked && <tr><th>{t("Doctor")}</th><td>{result.issuing_doctor}</td></tr>}
              <tr><th>{t("Issued")}</th><td>{result.issue_date}</td></tr>
              <tr><th>{t("Expires")}</th><td>{result.expiry_date || "—"}</td></tr>
            </tbody></table>
          )}
          {result.result === "invalid" && (
            <div className="verify-bad">
              <b>{t("No genuine certificate has this number.")}</b>
              <span>{notCert(value) ? t(notCert(value)) : t("Check the number on the certificate and try again, or scan its QR code. If it still fails, the certificate may be fake or changed.")}</span>
            </div>
          )}
          {result.result !== "invalid" && result.masked && (
            <p className="muted verify-masked">{t("For privacy, the name is partly hidden and the certificate type and doctor are not shown. Airports, employers and hospitals see the full certificate after signing in with their CareMyBit account.")} <Link to="/login">{t("Sign in")}</Link></p>
          )}
        </div>
      )}
      <p className="muted" style={{ fontSize: 13, marginTop: 16, textAlign: "center" }}><Link to="/login">{t("Back to login")}</Link></p>
    </AuthShell>
  );
}
