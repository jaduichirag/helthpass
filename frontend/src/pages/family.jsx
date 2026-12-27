// Family: people you look after (children and elders without a phone), the
// grow-up handover, and who looks after you.
import { useState } from "react";
import { MobileInput, isMobile } from "../mobile";
import { api, getSession, isActing, openFamilyAccount } from "../api";
import { useData } from "../hooks";
import { t } from "../i18n";
import { Modal, PageLoader } from "../components";

const WARD_RELS = ["Son", "Daughter", "Father", "Mother", "Grandfather", "Grandmother",
  "Husband", "Wife", "Brother", "Sister", "Other"];
const COLORS = ["#f08a24", "#8b5cf6", "#169a6b", "#2f6fd6", "#d9467a", "#0e9fb3"];
const initials = (n) => (n || "?").split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase();
const color = (s) => COLORS[[...(s || "")].reduce((a, c) => a + c.charCodeAt(0), 0) % COLORS.length];

export function Avatar({ name, size = 42 }) {
  return <span className="fam-av" style={{ width: size, height: size, background: color(name), fontSize: size * 0.36 }}>{initials(name)}</span>;
}

const STAGE = {
  looked_after: null,
  own_phone: ["blue", "Has own login"],
  grown_up: ["green", "Turned 18: the account is theirs"],
};

export function PeopleILookAfter() {
  const q = useData("/family/dependents");
  const [adding, setAdding] = useState(false);
  const [phoneFor, setPhoneFor] = useState(null);
  const [err, setErr] = useState("");
  const me = getSession();
  if (isActing()) return null;
  const open = async (d) => {
    setErr("");
    try { await openFamilyAccount(d.id, me?.name); window.location.assign("/dashboard"); }
    catch (e) { setErr(e.message); }
  };
  const share = async (d, v) => { await api.put(`/family/dependents/${d.id}/share-history`, { share_history: v }); q.reload(); };
  return (
    <div className="card">
      <h3>{t("People I look after")}</h3>
      <p className="muted small" style={{ marginTop: 2 }}>{t("Children and elders without their own phone. They get their own CareMyBit ID and card; their OTPs come to your phone.")}</p>
      {err && <div className="error">{err}</div>}
      {!q.data && !q.error && <PageLoader />}
      {q.data?.map((d) => (
        <div key={d.id} className="fam-row">
          <Avatar name={d.name} />
          <div className="fam-main">
            <b>{d.name}</b>
            <small>{[t(d.relationship), d.age != null && t("{n} yrs", { n: d.age }), d.healthpass_id].filter(Boolean).join(" · ")}</small>
            {STAGE[d.stage] && <span className={`badge ${STAGE[d.stage][0]}`} style={{ marginTop: 4 }}>{t(STAGE[d.stage][1])}</span>}
            {d.other_guardians?.length > 0 && <small>{t("Also looked after by {names}", { names: d.other_guardians.join(", ") })}</small>}
            <label className="fam-check">
              <input type="checkbox" checked={d.share_history} onChange={(e) => share(d, e.target.checked)} />
              {t("Let {name}'s doctors see the names of my long-term conditions (family history)", { name: d.name.split(" ")[0] })}
            </label>
          </div>
          <div className="fam-actions">
            {d.can_open && <button className="btn" onClick={() => open(d)}>{t("Open")}</button>}
            {d.can_add_phone && <button className="btn ghost" onClick={() => setPhoneFor(d)}>{t("Give own login")}</button>}
          </div>
        </div>
      ))}
      {q.data && !q.data.length && <p className="muted small">{t("No one yet. Add a child, or a parent or grandparent who doesn't use a phone.")}</p>}
      <button className="btn btn-block section-gap" onClick={() => setAdding(true)}>+ {t("Add a child or elder (no phone needed)")}</button>
      {adding && <AddDependent onClose={() => setAdding(false)} onDone={() => { setAdding(false); q.reload(); }} />}
      {phoneFor && <OwnPhone d={phoneFor} onClose={() => setPhoneFor(null)} onDone={() => { setPhoneFor(null); q.reload(); }} />}
    </div>
  );
}

function AddDependent({ onClose, onDone }) {
  const [f, setF] = useState({ first_name: "", last_name: "", dob: "", gender: "", blood_group: "", relationship: "Son", aadhaar_number: "", share_history: false });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const save = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      const body = { ...f, aadhaar_number: f.aadhaar_number.replace(/\s/g, "") || null, gender: f.gender || null, blood_group: f.blood_group || null };
      await api.post("/family/dependents", body); onDone();
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={t("Add someone you look after")} onClose={onClose}>
      <form onSubmit={save}>
        {err && <div className="error">{err}</div>}
        <div className="row">
          <div><label htmlFor="ad-f">{t("First name")}</label><input id="ad-f" value={f.first_name} onChange={set("first_name")} required /></div>
          <div><label htmlFor="ad-l">{t("Last name")}</label><input id="ad-l" value={f.last_name} onChange={set("last_name")} /></div>
        </div>
        <div className="row">
          <div><label htmlFor="ad-d">{t("Date of birth")}</label><input id="ad-d" type="date" value={f.dob} onChange={set("dob")} max={new Date().toISOString().slice(0, 10)} required /></div>
          <div><label htmlFor="ad-g">{t("Gender")}</label>
            <select id="ad-g" value={f.gender} onChange={set("gender")}><option value="">—</option>{["Male", "Female", "Other"].map((g) => <option key={g} value={g}>{t(g)}</option>)}</select></div>
        </div>
        <div className="row">
          <div><label htmlFor="ad-r">{t("Who are they to you?")}</label>
            <select id="ad-r" value={f.relationship} onChange={set("relationship")}>{WARD_RELS.map((r) => <option key={r} value={r}>{t(r)}</option>)}</select></div>
          <div><label htmlFor="ad-b">{t("Blood group")}</label>
            <select id="ad-b" value={f.blood_group} onChange={set("blood_group")}><option value="">—</option>{["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"].map((b) => <option key={b}>{b}</option>)}</select></div>
        </div>
        <label htmlFor="ad-a">{t("Aadhaar number")} <span className="muted" style={{ fontWeight: 400 }}>{t("(optional: babies often don't have one yet)")}</span></label>
        <input id="ad-a" value={f.aadhaar_number} onChange={set("aadhaar_number")} inputMode="numeric" maxLength={14} placeholder="1234 5678 9012" />
        <label className="fam-check"><input type="checkbox" checked={f.share_history} onChange={set("share_history")} />
          {t("Let their doctors see the names of my long-term conditions (family history)")}</label>
        <div className="note-box">{t("They get their own CareMyBit ID and health card with a QR. At the hospital, reception scans the card or searches your mobile number, and the OTP comes to your phone. From 14 you can give them their own login; at 18 the account becomes fully theirs.")}</div>
        <button className="btn btn-block section-gap" disabled={busy}>{t("Create their CareMyBit ID")}</button>
      </form>
    </Modal>
  );
}

function OwnPhone({ d, onClose, onDone }) {
  const [mobile, setMobile] = useState("");
  const [otp, setOtp] = useState("");
  const [sent, setSent] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const first = d.name.split(" ")[0];
  const go = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      if (!sent) { await api.post(`/family/dependents/${d.id}/phone`, { mobile_number: mobile }); setSent(true); }
      else { await api.post(`/family/dependents/${d.id}/phone`, { mobile_number: mobile, otp }); onDone(); }
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={t("Give {name} their own login", { name: first })} onClose={onClose}>
      <form onSubmit={go}>
        {err && <div className="error">{err}</div>}
        <p className="muted small">{t("{name} will log in with this number and see their own records, and hospital OTPs will go to it. You still look after the account until they turn 18.", { name: first })}</p>
        <label htmlFor="op-m">{t("{name}'s mobile number", { name: first })}</label>
        <MobileInput id="op-m" value={mobile} onChange={(v) => { setMobile(v); setSent(false); }} required />
        {sent && (<>
          <label htmlFor="op-o">{t("OTP sent to that number")}</label>
          <input id="op-o" value={otp} onChange={(e) => setOtp(e.target.value)} inputMode="numeric" autoComplete="one-time-code" maxLength={6} placeholder={t("6-digit code")} autoFocus required />
        </>)}
        <button className="btn btn-block section-gap" disabled={busy || !isMobile(mobile)}>{sent ? t("Confirm") : t("Send OTP")}</button>
      </form>
    </Modal>
  );
}

// Shown to the person who is (or was) looked after.
export function MyCarers({ compact = false }) {
  const q = useData("/family/guardians");
  const [choice, setChoice] = useState({});
  const [done, setDone] = useState("");
  const [err, setErr] = useState("");
  if (!q.data?.length) return done ? <div className="success">{done}</div> : null;
  const acting = isActing();
  const decide = async (g, stay) => {
    setErr("");
    const c = choice[g.id] || {};
    try {
      const r = await api.post(`/family/guardians/${g.id}/decision`, { stay, shared_scope: c.scope || "emergency", share_history: !!c.history });
      setDone(r.message); q.reload();
    } catch (x) { setErr(x.message); }
  };
  return q.data.map((g) => g.needs_choice && !acting ? (
    <div key={g.id} className="card grown-card">
      <h3>{t("Your account is now yours")}</h3>
      <p className="muted small">{t("You are 18 and log in with your own phone. Your ID, card and records stay the same. Choose whether {name} stays in your family.", { name: g.name })}</p>
      {err && <div className="error">{err}</div>}
      {compact ? null : (<>
        <label htmlFor={`sc-${g.id}`}>{t("If you stay, what can {name} see?", { name: g.name.split(" ")[0] })}</label>
        <select id={`sc-${g.id}`} value={(choice[g.id] || {}).scope || "emergency"} onChange={(e) => setChoice({ ...choice, [g.id]: { ...choice[g.id], scope: e.target.value } })}>
          <option value="none">{t("Nothing")}</option>
          <option value="emergency">{t("Emergency info only (blood group, allergies)")}</option>
          <option value="summary">{t("Medical summary")}</option>
          <option value="full">{t("Everything")}</option>
        </select>
        <label className="fam-check"><input type="checkbox" checked={!!(choice[g.id] || {}).history}
          onChange={(e) => setChoice({ ...choice, [g.id]: { ...choice[g.id], history: e.target.checked } })} />
          {t("Let {name}'s doctors see the names of my long-term conditions", { name: g.name.split(" ")[0] })}</label>
      </>)}
      <div className="row section-gap">
        {compact ? <a className="btn" href="/family">{t("Choose now")}</a> : <>
          <button className="btn" onClick={() => decide(g, true)}>{t("Stay connected")}</button>
          <button className="btn ghost" onClick={() => { if (window.confirm(t("Leave {name}'s family? They will no longer see or manage anything of yours.", { name: g.name }))) decide(g, false); }}>{t("Leave the family")}</button>
        </>}
      </div>
    </div>
  ) : compact ? null : (
    <div key={g.id} className="card soft-card">
      <b>{t("Looked after by {name} ({rel})", { name: g.name, rel: t(g.relationship) })}</b>
      <p className="muted small" style={{ margin: "4px 0 0" }}>
        {g.stage === "own_phone" ? t("You can log in with your own phone. {name} still looks after your account until you turn 18; then you choose to stay connected or leave.", { name: g.name.split(" ")[0] })
          : t("{name} opens your records and receives your OTPs.", { name: g.name.split(" ")[0] })}
      </p>
    </div>
  ));
}
