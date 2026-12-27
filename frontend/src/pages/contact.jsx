// Change mobile number / email; hospital desk and support help with a lost or recycled number.
import { useState } from "react";
import { MobileInput, isMobile } from "../mobile";
import { api, isActing } from "../api";
import { useData } from "../hooks";
import { t } from "../i18n";
import { Modal, PageTitle } from "../components";
import { QrScanner, ScanButton } from "../qr/QrScanner";
import { parseScan } from "../qr/parse";

// Number -> OTP, with "this is my new SIM" when the number is on an old account.
// `path` is where to send it; `extra` adds fields (the desk's ID check).
function MobileForm({ path, extra = {}, intro, onDone, deskMode = false }) {
  const [mobile, setMobile] = useState("");
  const [otp, setOtp] = useState("");
  const [sent, setSent] = useState(null);
  const [takeOver, setTakeOver] = useState(null);
  const [idChecked, setIdChecked] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const reset = () => { setSent(null); setOtp(""); setTakeOver(null); };
  const go = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    const body = { ...extra, mobile_number: mobile, take_over: !!takeOver, ...(deskMode ? { id_checked: idChecked } : {}) };
    try {
      if (!sent) { const r = await api.post(path, body); setSent(r.to); }
      else { await api.post(path, { ...body, otp }); onDone(); }
    } catch (x) {
      if (x.code === "take_over") setTakeOver(false);
      setErr(x.message);
    } finally { setBusy(false); }
  };
  return (
    <form onSubmit={go}>
      {intro && <p className="muted small">{intro}</p>}
      {err && <div className="error">{err}</div>}
      {deskMode && (
        <label className="fam-check id-check">
          <input type="checkbox" checked={idChecked} onChange={(e) => setIdChecked(e.target.checked)} required />
          {t("I checked the patient's photo ID (Aadhaar, PAN, voter ID, driving licence) and it matches this record.")}
        </label>
      )}
      <label htmlFor="cm-m">{t("New mobile number")}</label>
      <MobileInput id="cm-m" value={mobile} onChange={(v) => { setMobile(v); reset(); }} required />
      {takeOver !== null && (
        <label className="fam-check take-over">
          <input type="checkbox" checked={!!takeOver} onChange={(e) => setTakeOver(e.target.checked)} required />
          {deskMode ? t("The patient has this number now. Move it from the other account (that person keeps their ID and records).")
            : t("Yes, this is my new number (new SIM). Move it to my account.")}
        </label>
      )}
      {sent && (<>
        <label htmlFor="cm-o">{t("OTP sent to {phone}", { phone: sent })}</label>
        <input id="cm-o" value={otp} onChange={(e) => setOtp(e.target.value)} inputMode="numeric" autoComplete="one-time-code"
          maxLength={6} placeholder={t("6-digit code")} autoFocus required />
      </>)}
      <button className="btn btn-block section-gap" disabled={busy || !isMobile(mobile)}>{sent ? t("Save number") : t("Send OTP")}</button>
    </form>
  );
}

function EmailForm({ staff, current, onDone }) {
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [otp, setOtp] = useState("");
  const [sent, setSent] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      const body = { email, password: staff ? pw : undefined };
      if (!sent) { const r = await api.post("/account/email", body); setSent(r.to); }
      else { await api.post("/account/email", { ...body, otp }); onDone(); }
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  const remove = async () => {
    setErr("");
    try { await api.post("/account/email", { email: "" }); onDone(); } catch (x) { setErr(x.message); }
  };
  return (
    <form onSubmit={go}>
      <p className="muted small">{staff ? t("You log in with this email. We send a code to the new email to confirm it.")
        : t("With an email on your account you can still log in if you lose your phone: we email you a code.")}</p>
      {err && <div className="error">{err}</div>}
      <label htmlFor="ce-e">{t("New email")}</label>
      <input id="ce-e" type="email" value={email} onChange={(e) => { setEmail(e.target.value); setSent(null); }} placeholder="you@gmail.com" required />
      {staff && (<>
        <label htmlFor="ce-p">{t("Current password")}</label>
        <input id="ce-p" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" required />
      </>)}
      {sent && (<>
        <label htmlFor="ce-o">{t("Code sent to {email}", { email: sent })}</label>
        <input id="ce-o" value={otp} onChange={(e) => setOtp(e.target.value)} inputMode="numeric" maxLength={6} placeholder={t("6-digit code")} autoFocus required />
      </>)}
      <button className="btn btn-block section-gap" disabled={busy}>{sent ? t("Save email") : t("Send code")}</button>
      {!staff && current && <button type="button" className="linkbtn" onClick={remove}>{t("Remove my email")}</button>}
    </form>
  );
}

export function LoginDetails() {
  const q = useData("/account/contact");
  const [open, setOpen] = useState(null);
  const [done, setDone] = useState("");
  if (isActing() || !q.data) return null;
  const d = q.data;
  const staff = d.role !== "citizen";
  const finish = (msg) => { setOpen(null); setDone(msg); q.reload(); };
  return (
    <div className="card section-gap">
      <h3>{t("Login details")}</h3>
      {done && <div className="success">{done}</div>}
      <div className="contact-row">
        <div><small>{t("Mobile number")}</small><b>{d.mobile_number ? d.mobile_number.replace(/(\d{5})(\d{5})/, "$1 $2") : t("Not added")}</b></div>
        <button className="btn ghost sm" onClick={() => setOpen("mobile")}>{d.mobile_number ? t("Change") : t("Add")}</button>
      </div>
      <div className="contact-row">
        <div><small>{t("Email")}</small><b>{d.email || t("Not added")}</b>
          {!staff && !d.email && <small className="hint-warn">{t("Add an email so you can still log in if you lose your phone.")}</small>}</div>
        <button className="btn ghost sm" onClick={() => setOpen("email")}>{d.email ? t("Change") : t("Add")}</button>
      </div>
      {open === "mobile" && (
        <Modal title={t("Change mobile number")} onClose={() => setOpen(null)}>
          <MobileForm path="/account/mobile" onDone={() => finish(t("Your mobile number is updated. Use it to log in from now on."))}
            intro={staff ? t("We send an OTP to the new number to confirm it.")
              : t("We send an OTP to the new number. Your CareMyBit ID, card and records stay the same.")} />
        </Modal>
      )}
      {open === "email" && (
        <Modal title={d.email ? t("Change email") : t("Add email")} onClose={() => setOpen(null)}>
          <EmailForm staff={staff} current={d.email} onDone={() => finish(t("Your email is updated."))} />
        </Modal>
      )}
    </div>
  );
}

// Reception: the patient is at the desk with their card.
export function DeskMobileButton({ citizenId, name, onDone }) {
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState(false);
  return (<>
    <button className="btn ghost sm" onClick={() => setOpen(true)}>{done ? t("Number updated") : t("Update mobile number")}</button>
    {open && (
      <Modal title={t("Update {name}'s mobile number", { name })} onClose={() => setOpen(false)}>
        <MobileForm deskMode path={`/hospitals/patients/${citizenId}/mobile`}
          intro={t("For a patient who changed their number or lost their phone. Check their photo ID, then send an OTP to the new number and ask them to read it out.")}
          onDone={() => { setOpen(false); setDone(true); onDone?.(); }} />
      </Modal>
    )}
  </>);
}

// CareMyBit support (platform admin).
export function SupportPage() {
  const [q, setQ] = useState("");
  const [p, setP] = useState(null);
  const [err, setErr] = useState("");
  const [scan, setScan] = useState(false);
  const [done, setDone] = useState("");
  const find = async (value = q) => {
    setErr(""); setP(null); setDone("");
    const s = parseScan(value);
    const id = s.kind === "patient" ? s.id : value.trim();
    try { setP(await api.get(`/admin/support/patient?q=${encodeURIComponent(id)}`)); } catch (x) { setErr(x.message); }
  };
  return (
    <>
      <PageTitle title="Patient support" />
      <p className="muted" style={{ marginTop: -6 }}>{t("Help a patient who lost their phone or got a new number. Ask for their CareMyBit ID (on their card) and check their identity before changing anything.")}</p>
      <div className="card">
        <form className="find-row" onSubmit={(e) => { e.preventDefault(); find(); }}>
          <input id="sp-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="CMB-IND-GJ-2026-00000001" required />
          <button className="btn">{t("Find")}</button>
          <ScanButton onClick={() => setScan(true)} label={t("Scan card")} />
        </form>
        {err && <div className="error section-gap">{err}</div>}
      </div>
      {scan && <QrScanner onClose={() => setScan(false)} onResult={(v) => { setScan(false); setQ(v); find(v); }} />}
      {p && (
        <div className="card section-gap">
          <h3>{p.name}</h3>
          <table><tbody>
            <tr><th>{t("CareMyBit ID")}</th><td>{p.healthpass_id}</td></tr>
            <tr><th>{t("Date of birth")}</th><td>{p.dob || "—"}</td></tr>
            <tr><th>{t("Aadhaar")}</th><td>{p.aadhaar_last4 ? `•••• •••• ${p.aadhaar_last4}` : "—"}</td></tr>
            <tr><th>{t("Mobile")}</th><td>{p.mobile || t("None (number was moved or never added)")}</td></tr>
            <tr><th>{t("Email")}</th><td>{p.email || "—"}</td></tr>
          </tbody></table>
          <p className="muted small section-gap">{t("Ask the caller to confirm the date of birth and the last 4 digits of their Aadhaar before you change the number.")}</p>
          {done ? <div className="success">{done}</div> : (
            <MobileForm deskMode path={`/admin/support/patient/${p.citizen_id}/mobile`}
              onDone={() => { setDone(t("Number updated. The patient can log in with it now.")); find(p.healthpass_id); }} />
          )}
        </div>
      )}
    </>
  );
}
