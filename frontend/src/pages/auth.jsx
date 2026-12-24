import { useEffect, useState } from "react";
import { useNavigate, Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Badge, Logo, LangPicker } from "../components";
import { t, tx } from "../i18n";
import { usePublicConfig } from "../hooks";
import { DASHBOARD_PATH } from "./landing";

function AuthShell({ children }) {
  return (
    <div className="auth-wrap">
      <div className="auth-card">
        <div className="auth-lang"><LangPicker /></div>
        <div className="auth-brand"><Logo /><small>{t("Every bit of your health, in one place.")}</small></div>
        {children}
      </div>
      <Link to="/" className="auth-back">← {t("Back to home")}</Link>
    </div>
  );
}

export function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [mode, setMode] = useState("citizen");
  const [identifier, setId] = useState("");
  const [otp, setOtp] = useState("");
  const [password, setPw] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [err, setErr] = useState("");
  const [params] = useSearchParams();
  const [msg, setMsg] = useState(
    params.get("idle") ? t("You were signed out after a period of inactivity, to keep your records safe.")
      : params.get("expired") ? t("Your session ended. Please log in again.")
      : params.get("deleted") ? (params.get("deleted") === "never"
        ? t("Your account is closed. A hospital that treated you keeps records permanently, so they won't be erased. Log in any time to reopen it.")
        : t("Your account is closed and will be deleted on {date}. Changed your mind? Log in before then and choose Keep my account.", { date: params.get("deleted") }))
      : "");
  const { demo_otp } = usePublicConfig();

  const sendOtp = async () => {
    setErr(""); setMsg("");
    try {
      await api.post("/auth/request-otp", { identifier }, false);
      setOtpSent(true);
      setMsg(demo_otp ? t("If this number is registered, an OTP has been sent. Demo mode: use 123456.")
        : t("If this number is registered, an OTP has been sent to it."));
    } catch (e) { setErr(e.message); }
  };

  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    if (mode === "citizen" && !otpSent) { await sendOtp(); return; }
    try {
      const body = mode === "citizen" ? { identifier, otp } : { identifier, password };
      const data = await api.post("/auth/login", body, false);
      login(data);
      nav(DASHBOARD_PATH[data.role] || "/");
    } catch (e) { setErr(e.message); }
  };

  return (
    <AuthShell>
      <div className="tabs">
        <div className={`tab ${mode === "citizen" ? "active" : ""}`} onClick={() => setMode("citizen")}>{t("Citizen")}</div>
        <div className={`tab ${mode === "staff" ? "active" : ""}`} onClick={() => setMode("staff")}>{t("Staff & organizations")}</div>
      </div>
      {err && <div className="error">{err}</div>}
      {msg && <div className="success">{msg}</div>}
      <form onSubmit={submit}>
        <label>{mode === "citizen" ? t("Mobile number or CareMyBit ID") : t("Email")}</label>
        <input value={identifier} onChange={(e) => setId(e.target.value)} placeholder={mode === "citizen" ? "9990000001 or HP-IND-GJ-..." : "you@org.in"} required />
        {mode === "citizen" ? (
          <>
            {!otpSent ? null : (
              <>
                <label>{t("OTP")}</label>
                <input value={otp} onChange={(e) => setOtp(e.target.value)} placeholder={t("6-digit code")} inputMode="numeric" autoComplete="one-time-code" required />
              </>
            )}
          </>
        ) : (
          <>
            <label>{t("Password")}</label>
            <input type="password" value={password} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" required />
          </>
        )}
        <button className="btn btn-block" style={{ marginTop: 18 }}>
          {mode === "citizen" && !otpSent ? t("Send OTP") : t("Log in")}
        </button>
        {mode === "citizen" && otpSent && (
          <button type="button" className="linkbtn" onClick={sendOtp}>{t("Resend OTP")}</button>
        )}
      </form>
      <div className="auth-foot">
        {t("New here?")} <Link to="/register">{t("Create your CareMyBit ID")}</Link><span>·</span><Link to="/register-hospital">{t("Register a hospital")}</Link>
      </div>
    </AuthShell>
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
  const { demo_otp } = usePublicConfig();
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const start = async (e) => {
    e.preventDefault(); setErr("");
    try {
      const payload = { ...form };
      if (!payload.dob) delete payload.dob;
      const res = await api.post("/auth/register", payload, false);
      const t = (res.detail || "").replace("registration_token=", "");
      setToken(t); setStep(2);
    } catch (e) { setErr(e.message); }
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
          <input value={form.aadhaar_number} onChange={set("aadhaar_number")} maxLength={12} placeholder="111122223333" required />
          <label>{t("Mobile number")}</label>
          <input value={form.mobile_number} onChange={set("mobile_number")} placeholder="9990000009" required />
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
      <p className="muted" style={{ fontSize: 13, marginTop: 16, textAlign: "center" }}><Link to="/login">Back to login</Link></p>
    </AuthShell>
  );
}

export function PublicVerify() {
  const [params] = useSearchParams();
  const [value, setValue] = useState(params.get("cert") || "");
  const [result, setResult] = useState(null);
  const [err, setErr] = useState("");
  const check = async (v) => {
    setErr(""); setResult(null);
    try {
      const looksJson = v.trim().startsWith("{");
      const body = looksJson ? { qr_payload: v } : { certificate_number: v.trim() };
      const r = await api.post("/verify/certificate", body, false);
      setResult(r);
    } catch (e) { setErr(e.message); }
  };
  const verify = (e) => { e.preventDefault(); check(value); };
  // Arriving from the home page with ?cert=... checks it straight away.
  useEffect(() => { if (params.get("cert")) check(params.get("cert")); }, []); // eslint-disable-line
  return (
    <AuthShell>
      <h2 style={{ textAlign: "center", fontSize: 18 }}>Certificate / QR Verification</h2>
      <p className="muted" style={{ fontSize: 13 }}>Public, consent-free certificate validity check (e.g. airport, employer). No medical data is exposed.</p>
      {err && <div className="error">{err}</div>}
      <form onSubmit={verify}>
        <label>Certificate number or scanned QR payload</label>
        <input value={value} onChange={(e) => setValue(e.target.value)} placeholder="MF-2026-000001" required />
        <button className="btn" style={{ marginTop: 14, width: "100%" }}>Verify</button>
      </form>
      {result && (
        <div className="card section-gap">
          <div style={{ fontSize: 18, marginBottom: 8 }}>
            Result: <Badge status={result.result} />
          </div>
          {result.result !== "invalid" && (
            <table><tbody>
              <tr><th>Type</th><td>{result.certificate_type}</td></tr>
              <tr><th>Number</th><td>{result.certificate_number}</td></tr>
              <tr><th>Holder</th><td>{result.citizen_name}</td></tr>
              <tr><th>Hospital</th><td>{result.issuing_hospital}</td></tr>
              <tr><th>Doctor</th><td>{result.issuing_doctor}</td></tr>
              <tr><th>Issued</th><td>{result.issue_date}</td></tr>
              <tr><th>Expires</th><td>{result.expiry_date || "—"}</td></tr>
            </tbody></table>
          )}
        </div>
      )}
      <p className="muted" style={{ fontSize: 13, marginTop: 16, textAlign: "center" }}><Link to="/login">Back to login</Link></p>
    </AuthShell>
  );
}
