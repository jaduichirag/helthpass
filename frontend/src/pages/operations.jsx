// Hospital operations: the day's queue and appointments, staff (doctors, visiting
// doctors, nurses, reception), in-patients, referrals, the hospital's own
// visit-note formats, and the printable visit note.
import { Letterhead, BrandFooterLine } from "./branding";
import { MobileInput, isMobile } from "../mobile";
import { usePref } from "../prefs";
import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { Badge, PageTitle, Empty, Modal, PageLoader } from "../components";
import { NewBillModal, BillModal, inr } from "./billing";
import { useSetup } from "../setup";
import { BedPicker, MoveModal } from "./beds";
import { t, lang, langInfo } from "../i18n";
import { QrScanner, ScanButton } from "../qr/QrScanner";
import { parseScan, findPatientByScan } from "../qr/parse";

export const CLINICAL = ["hospital_admin", "doctor", "nurse"];
const utc = (v) => (v ? new Date(String(v).match(/Z|[+-]\d\d:\d\d$/) ? v : `${v}Z`) : null);
export const fmtTime = (v) => (v ? utc(v).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : "—");
export const fmtDay = (v) => (v ? utc(v).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");
const fmtDateOnly = (v) => (v ? new Date(`${v}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");
const localDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const toInput = (v) => { const d = utc(v) || new Date(); const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`; };
const minsSince = (v) => (v ? Math.max(0, Math.round((Date.now() - utc(v)) / 60000)) : null);
const STATUS_LABEL = { scheduled: "Booked", waiting: "Waiting", in_consultation: "With doctor", completed: "Done",
  cancelled: "Cancelled", no_show: "No-show" };

function Loading({ q }) { return q.loading && !q.data ? <PageLoader /> : q.error ? <div className="error">{q.error}</div> : null; }

export function useDoctors() {
  const q = useData("/hospitals/doctors");
  return (q.data || []).filter((d) => d.status === "approved" && (d.kind === "own" || d.affiliation_status === "active"));
}

// ------------------------------------------------------------------ patient picker
export function PatientPicker({ value, onChange }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [scanning, setScanning] = useState(false);
  if (value) {
    return (
      <div className="picked">
        <div><b>{value.name}</b><small>{[value.healthpass_id, value.age != null && `${value.age} yrs`, value.gender].filter(Boolean).join(" · ")}</small></div>
        <button type="button" className="linkbtn" onClick={() => onChange(null)}>Change</button>
      </div>
    );
  }
  const search = async (e) => {
    e?.preventDefault(); setErr("");
    const s = parseScan(q);
    try {
      const rows = await api.get(`/hospitals/patients/search?q=${encodeURIComponent(s.kind === "patient" ? s.id : q.trim())}`);
      if (s.kind === "patient" && rows.length === 1) onChange(rows[0]); else setRows(rows);
    } catch (x) { setErr(x.message); }
  };
  const scanned = async (text) => {
    setScanning(false); setErr("");
    try { const r = await findPatientByScan(api, text, t); if (r.patient) onChange(r.patient); else setErr(r.error); }
    catch (x) { setErr(x.message); }
  };
  return (
    <div>
      <div className="row" style={{ flexWrap: "nowrap" }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("CareMyBit ID, mobile or name")}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); search(e); } }} />
        <button type="button" className="btn ghost" onClick={search} disabled={q.trim().length < 3}>{t("Find")}</button>
        <ScanButton onClick={() => setScanning(true)} label={t("Scan")} />
      </div>
      {scanning && <QrScanner title={t("Scan the patient's health card")} onResult={scanned} onClose={() => setScanning(false)} />}
      {err && <div className="error">{err}</div>}
      {rows && (rows.length ? (
        <ul className="pick-list">{rows.map((p) => (
          <li key={p.citizen_id}><button type="button" onClick={() => onChange(p)}>
            <b>{p.name}</b><small>{[p.healthpass_id, p.age != null && `${p.age} yrs`, p.gender].filter(Boolean).join(" · ")}</small>
            {p.looked_after_by && <small>{t("Looked after by {who}", { who: p.looked_after_by })}</small>}
          </button></li>
        ))}</ul>
      ) : <p className="muted small">{t("No patient found.")} <Link to="/h/register-patient">{t("Register a new patient")}</Link></p>)}
    </div>
  );
}

// ------------------------------------------------------------------ book / walk-in
export function BookModal({ walkIn, patient, onClose }) {
  const doctors = useDoctors();
  const depts = useData("/hospitals/departments");
  const [p, setP] = useState(patient || null);
  const [f, setF] = useState({ doctor_id: "", department: "", when: toInput(new Date(Date.now() + 3600e3)), reason: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    setErr(""); setBusy(true);
    try {
      const doc = doctors.find((d) => d.id === f.doctor_id);
      // What the queue shows for this walk-in if it has to wait offline for the server.
      const preview = { patient: { citizen_id: p.citizen_id, name: p.name, healthpass_id: p.healthpass_id, age: p.age, gender: p.gender },
        doctor: doc ? { id: doc.id, name: `Dr. ${doc.first_name} ${doc.last_name || ""}`.trim(), specialization: doc.specialization } : null,
        department: f.department || null, reason: f.reason || null };
      const r = await api.post("/hospitals/appointments", {
        citizen_id: p.citizen_id, doctor_id: f.doctor_id || null, department: f.department || null,
        reason: f.reason || null, walk_in: !!walkIn, scheduled_at: walkIn ? null : new Date(f.when).toISOString(),
      }, true, { preview, label: `${walkIn ? "Walk-in" : "Appointment"}: ${p.name}` });
      onClose(r);
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={walkIn ? "Walk-in: check in now" : "Book an appointment"} onClose={() => onClose(null)}>
      {err && <div className="error">{err}</div>}
      <label>Patient</label>
      <PatientPicker value={p} onChange={setP} />
      <div className="row">
        <div style={{ flex: 1 }}><label>Doctor</label>
          <select value={f.doctor_id} onChange={set("doctor_id")}>
            <option value="">Assign later</option>
            {doctors.map((d) => <option key={d.id} value={d.id}>Dr. {d.first_name} {d.last_name || ""}{d.specialization ? ` · ${d.specialization}` : ""}{d.kind === "visiting" ? " (visiting)" : ""}</option>)}
          </select></div>
        <div style={{ flex: 1 }}><label>Department</label>
          <select value={f.department} onChange={set("department")}>
            <option value="">—</option>
            {(depts.data || []).map((d) => <option key={d.id}>{d.department_name}</option>)}
          </select></div>
      </div>
      {!walkIn && (<><label>Date and time</label><input type="datetime-local" value={f.when} onChange={set("when")} /></>)}
      <label>Reason</label><input value={f.reason} onChange={set("reason")} placeholder="e.g. Fever for 3 days, follow-up" />
      {walkIn && <p className="muted small">The patient gets the next token number and joins the waiting list.</p>}
      <button className="btn section-gap" style={{ width: "100%" }} disabled={!p || busy} onClick={save}>
        {walkIn ? "Check in and give token" : "Book appointment"}
      </button>
    </Modal>
  );
}

function ChangeModal({ appt, onClose }) {
  const doctors = useDoctors();
  const depts = useData("/hospitals/departments");
  const [f, setF] = useState({ doctor_id: appt.doctor?.id || "", department: appt.department || "",
    when: toInput(appt.scheduled_at), reason: appt.reason || "", notes: appt.notes || "" });
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    setErr("");
    const body = { doctor_id: f.doctor_id || null, department: f.department || null, reason: f.reason || null, notes: f.notes || null };
    if (toInput(appt.scheduled_at) !== f.when) body.scheduled_at = new Date(f.when).toISOString();
    try { await api.patch(`/hospitals/appointments/${appt.id}`, body); onClose(true); } catch (x) { setErr(x.message); }
  };
  return (
    <Modal title={`Change appointment · ${appt.patient?.name || ""}`} onClose={() => onClose(false)}>
      {err && <div className="error">{err}</div>}
      <label>Doctor</label>
      <select value={f.doctor_id} onChange={set("doctor_id")}>
        <option value="">Not assigned</option>
        {doctors.map((d) => <option key={d.id} value={d.id}>Dr. {d.first_name} {d.last_name || ""}{d.kind === "visiting" ? " (visiting)" : ""}</option>)}
      </select>
      <div className="row">
        <div style={{ flex: 1 }}><label>Department</label>
          <select value={f.department} onChange={set("department")}><option value="">—</option>
            {(depts.data || []).map((d) => <option key={d.id}>{d.department_name}</option>)}</select></div>
        <div style={{ flex: 1 }}><label>Date and time</label><input type="datetime-local" value={f.when} onChange={set("when")} /></div>
      </div>
      <label>Reason</label><input value={f.reason} onChange={set("reason")} />
      <label>Desk notes (not shown to the patient)</label><textarea value={f.notes} onChange={set("notes")} />
      <p className="muted small">The patient is told if the doctor or time changes. Moving a checked-in patient to another time puts them back to booked.</p>
      <button className="btn section-gap" style={{ width: "100%" }} onClick={save}>Save changes</button>
    </Modal>
  );
}

// ------------------------------------------------------------------ the queue
const STATUS_ACTION = { check_in: "Check in", start: "Start consultation", complete: "Done", cancel: "Cancel", no_show: "No-show", reopen: "Reopen" };

export function Queue() {
  const { session } = useAuth();
  const role = session?.role;
  const nav = useNavigate();
  const isDoctor = role === "doctor";
  const [day, setDay] = useState(localDay());
  const [doctor, setDoctor] = useState(isDoctor ? "mine" : "");
  const [modal, setModal] = useState(null);
  const [err, setErr] = useState("");
  const doctors = useDoctors();
  const path = `/hospitals/appointments?day=${day}${doctor === "mine" ? "&mine=true" : doctor ? `&doctor_id=${doctor}` : ""}`;
  const q = useData(path);
  useEffect(() => { const t = setInterval(q.reload, 30000); return () => clearInterval(t); }, [q.reload]);
  const rows = q.data || [];
  const by = (s) => rows.filter((a) => s.includes(a.status));
  const groups = [
    ["With doctor", by(["in_consultation"])],
    ["Waiting", by(["waiting"])],
    ["Booked", by(["scheduled"]).sort((a, b) => utc(a.scheduled_at) - utc(b.scheduled_at))],
    ["Done and closed", by(["completed", "cancelled", "no_show"])],
  ];
  const act = async (a, action) => {
    setErr("");
    if (action === "cancel" && !window.confirm(`Cancel ${a.patient?.name}'s appointment? The patient is told.`)) return;
    try {
      await api.post(`/hospitals/appointments/${a.id}/status`, { action }, true, { label: `${STATUS_ACTION[action] || "Queue update"}: ${a.patient?.name || "patient"}` });
      if (action === "start") return nav(`/h/patients/${a.patient.citizen_id}?appt=${a.id}`);
      q.reload();
    } catch (x) { setErr(x.message); }
  };
  const clinical = CLINICAL.includes(role);
  const { has, can } = useSetup();
  const manage = can("queue.manage");
  const desk = has("billing") && can("billing.make");
  useData(desk ? "/hospitals/billing/fees" : null); // kept on this device, so bills can be made offline
  // The calling panel: open by default at the desk of a hospital without a TV screen.
  const [boardPref, setBoardPref] = usePref("calling_panel", null);
  const board = boardPref != null ? !!boardPref : (!has("tv") && manage && !isDoctor);
  const toggleBoard = () => setBoardPref(!board);
  const today = day === localDay();
  return (
    <>
      <PageTitle title={isDoctor ? "My queue" : "Queue & appointments"}>
        {role === "hospital_admin" && has("tv") && <Link className="btn ghost" to="/h/tv-screens">TV screens</Link>}
        {today && <button className={`btn ghost ${board ? "on" : ""}`} onClick={toggleBoard} aria-pressed={board}>📢 {t("Calling panel")}</button>}
        {manage && <button className="btn ghost" onClick={() => setModal({ kind: "book" })}>+ Book</button>}
        {manage && today && <button className="btn" onClick={() => setModal({ kind: "walkin" })}>+ Walk-in</button>}
      </PageTitle>
      <div className="queue-bar">
        <input type="date" value={day} onChange={(e) => setDay(e.target.value || localDay())} />
        <select value={doctor} onChange={(e) => setDoctor(e.target.value)}>
          {isDoctor && <option value="mine">My patients</option>}
          <option value="">All doctors</option>
          {doctors.map((d) => <option key={d.id} value={d.id}>Dr. {d.first_name} {d.last_name || ""}</option>)}
        </select>
        <div className="queue-counts">
          {[["waiting", "Waiting"], ["in_consultation", "With doctor"], ["scheduled", "Booked"], ["completed", "Done"]].map(([k, l]) => (
            <span key={k} className={`qc qc-${k}`}><b>{rows.filter((a) => a.status === k).length}</b> {l}</span>
          ))}
        </div>
      </div>
      {err && <div className="error">{err}</div>}
      <Loading q={q} />
      <div className={board && today ? "queue-layout" : ""}><div className="queue-main">
      {q.data && !rows.length && <Empty text={today ? (manage ? "No one in the queue yet. Add a walk-in or book an appointment." : "No one in the queue yet.") : "No appointments on this day."} />}
      {groups.map(([title, list]) => list.length > 0 && (
        <div key={title} className="card section-gap-sm queue-group">
          <h3>{title} <span className="count">{list.length}</span></h3>
          <ul className="queue-list">
            {list.map((a) => {
              const wait = a.status === "waiting" ? minsSince(a.checked_in_at) : a.status === "in_consultation" ? minsSince(a.started_at) : null;
              const closed = ["completed", "cancelled", "no_show"].includes(a.status);
              return (
                <li key={a.id} className={`q-${a.status}`}>
                  <div className="q-token">{a._pending && !a.token_number && a.kind === "walk_in" ? <><small>Token</small><b className="q-time">when online</b></> : a.token_number ? <><small>Token</small><b>{a.token_number}</b></> : <><small>{a.kind === "walk_in" ? "Walk-in" : "At"}</small><b className="q-time">{fmtTime(a.scheduled_at)}</b></>}</div>
                  <div className="q-main">
                    <div className="q-name">
                      {a.patient ? <Link to={`/h/patients/${a.patient.citizen_id}`}>{a.patient.name}</Link> : "Patient"}
                      <span className={`badge ${{ waiting: "amber", in_consultation: "blue", completed: "green", scheduled: "gray" }[a.status] || "red"}`}>{STATUS_LABEL[a.status]}</span>
                      {a._pending && <span className="badge gray" title="Saved on this device. It is sent when the internet is back.">waiting to sync</span>}
                    </div>
                    <small>{[a.patient?.healthpass_id, a.patient?.age != null && `${a.patient.age} yrs`, a.patient?.gender].filter(Boolean).join(" · ")}</small>
                    <div className="q-meta">
                      <span>{a.doctor ? a.doctor.name : <i className="muted">No doctor yet</i>}</span>
                      {a.department && <span>{a.department}</span>}
                      {a.reason && <span>{a.reason}</span>}
                      {wait != null && <span className="q-wait">{a.status === "waiting" ? `Waiting ${wait} min` : `In for ${wait} min`}</span>}
                    </div>
                  </div>
                  {String(a.id).startsWith("pending-") ? <div className="q-actions muted small">Saved offline</div> : <div className="q-actions">
                    {a.status === "scheduled" && today && manage && <button className="btn sm" onClick={() => act(a, "check_in")}>Check in</button>}
                    {["scheduled", "waiting"].includes(a.status) && clinical && today && <button className={`btn sm ${a.status === "waiting" ? "" : "ghost"}`} onClick={() => act(a, "start")}>Start</button>}
                    {a.status === "in_consultation" && clinical && <>
                      <Link className="btn sm" to={`/h/patients/${a.patient?.citizen_id}?appt=${a.id}`}>Open</Link>
                      <button className="btn sm ghost" onClick={() => act(a, "complete")}>Done</button></>}
                    {desk && (a.bill
                      ? <button className={`btn sm ${a.bill.balance > 0 ? "warn" : "ghost"}`} onClick={() => setModal({ kind: "bill", id: a.bill.id })}>{a.bill.balance > 0 ? `${inr(a.bill.balance)} due` : "Paid ✓"}</button>
                      : !["cancelled", "no_show"].includes(a.status) && <button className="btn sm ghost" onClick={() => setModal({ kind: "newbill", appt: a })}>Bill</button>)}
                    {manage && <>
                    {!closed && <button className="btn sm ghost" onClick={() => setModal({ kind: "change", appt: a })}>Change</button>}
                    {["scheduled", "waiting"].includes(a.status) && <button className="btn sm ghost" onClick={() => act(a, "no_show")} title="Patient didn't come">No-show</button>}
                    {!closed && <button className="btn sm ghost danger-text" onClick={() => act(a, "cancel")}>Cancel</button>}
                    {closed && <button className="btn sm ghost" onClick={() => act(a, "reopen")}>Reopen</button>}
                    </>}
                  </div>}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      {modal?.kind === "book" && <BookModal onClose={(r) => { setModal(null); if (r) q.reload(); }} />}
      {modal?.kind === "walkin" && <BookModal walkIn onClose={(r) => { setModal(null); if (r) q.reload(); }} />}
      </div>
      {board && today && <CallingBoard rows={rows} doctors={doctors} />}
      </div>
      {modal?.kind === "newbill" && <NewBillModal patient={modal.appt.patient} appointment={modal.appt} onClose={(r) => { setModal(r ? { kind: "bill", id: r.id } : null); q.reload(); }} />}
      {modal?.kind === "bill" && <BillModal id={modal.id} onClose={(changed) => { setModal(null); if (changed) q.reload(); }} />}
      {modal?.kind === "change" && <ChangeModal appt={modal.appt} onClose={(ok) => { setModal(null); if (ok) q.reload(); }} />}
    </>
  );
}

// ------------------------------------------------------------------ calling panel (no TV needed)
// Speaks through the computer's speakers. Only the token number and the doctor are
// said aloud, never the patient's name.
// In the screen's language when this computer has a voice for it, else in English.
// make(tr) builds the sentence with the translate function it is given.
export function announce(make) {
  if (!("speechSynthesis" in window)) return false;
  const voices = window.speechSynthesis.getVoices();
  const norm = (x) => (x.lang || "").replace("_", "-");
  const find = (code) => voices.find((x) => norm(x) === code) || voices.find((x) => norm(x).startsWith(`${code.slice(0, 2)}-`));
  const plain = (str, vars) => str.replace(/\{(\w+)\}/g, (m, k) => vars?.[k] ?? m);
  const want = langInfo().speech;
  let v = lang() === "en" ? null : find(want), text, code;
  if (v) { text = make(t); code = want; }
  else { v = find("en-IN") || find("en-GB") || find("en-US"); text = make(plain); code = "en-IN"; }
  const u = new SpeechSynthesisUtterance(text);
  u.lang = code; u.rate = 0.9;
  if (v) u.voice = v;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(u);
  return true;
}

export function CallingBoard({ rows, doctors }) {
  // Tokens already called today, per doctor (kept if the page is reloaded).
  const store = `cmb_called_${new Date().toDateString()}`;
  const [called, setCalled] = useState(() => { try { return JSON.parse(sessionStorage.getItem(store) || "{}"); } catch { return {}; } });
  useEffect(() => { sessionStorage.setItem(store, JSON.stringify(called)); }, [called, store]);
  const [muted, setMuted] = useState(false);
  const cards = useMemo(() => {
    const m = new Map();
    for (const d of doctors) m.set(d.id, { id: d.id, name: `Dr. ${d.first_name} ${d.last_name || ""}`.trim(), now: null, waiting: [] });
    for (const a of rows) {
      if (!["waiting", "in_consultation"].includes(a.status)) continue;
      const k = a.doctor?.id || "none";
      if (!m.has(k)) m.set(k, { id: k, name: a.doctor?.name || t("Any doctor"), now: null, waiting: [] });
      const g = m.get(k);
      if (a.status === "in_consultation") g.now = g.now || a; else g.waiting.push(a);
    }
    for (const g of m.values()) g.waiting.sort((x, y) => (x.token_number || 1e9) - (y.token_number || 1e9));
    return [...m.values()].sort((x, y) => (y.waiting.length + (y.now ? 1 : 0)) - (x.waiting.length + (x.now ? 1 : 0)));
  }, [rows, doctors]);
  const say = (g, a) => {
    if (!a?.token_number) return;
    const doc = g.id === "none" ? null : g.name.replace(/^Dr\. /, "");
    if (!muted) announce((tr) => tr("Token number {n}. Token number {n}, please go to {room}.", {
      n: a.token_number, room: doc ? tr("Doctor {name}", { name: doc }) : tr("the doctor") }));
    const prev = called[g.id]?.tokens || [];
    setCalled({ ...called, [g.id]: { token: a.token_number, at: new Date().toISOString(),
      tokens: prev.includes(a.token_number) ? prev : [...prev, a.token_number] } });
  };
  const waiting = cards.reduce((s, g) => s + g.waiting.length, 0);
  return (
    <aside className="calling-board" aria-label="Calling panel">
      <div className="cb-head">
        <h3>{t("Calling panel")}</h3>
        <button className="linkbtn small" onClick={() => setMuted(!muted)}>{muted ? `🔇 ${t("Sound off")}` : `🔊 ${t("Sound on")}`}</button>
      </div>
      <p className="muted small">{t("{n} waiting. Call a token and it is said aloud on this computer, like a TV screen would show it.", { n: waiting })}</p>
      {cards.map((g) => {
        const last = called[g.id];
        const done = last?.tokens || [];
        const next = g.waiting.find((a) => a.token_number && !done.includes(a.token_number));
        const calledWaiting = g.waiting.filter((a) => done.includes(a.token_number));
        return (
          <div key={g.id} className={`cb-card ${g.now ? "busy" : "free"}`}>
            <div className="cb-doc"><b>{g.name}</b><span className={`badge ${g.now ? "blue" : "green"}`}>{g.now ? t("With patient") : t("Free")}</span></div>
            <div className="cb-row"><small>{t("Now")}</small>{g.now ? <span><b className="cb-token">{g.now.token_number || "—"}</b> {g.now.patient?.name}</span> : <span className="muted">—</span>}</div>
            <div className="cb-row"><small>{t("Next")}</small>{next ? <span><b className="cb-token">{next.token_number || "—"}</b> {next.patient?.name}</span> : <span className="muted">{t("No one waiting")}</span>}</div>
            {calledWaiting.length > 0 && <div className="cb-row"><small>{t("Called")}</small><span className="cb-called">{calledWaiting.map((a) => a.token_number).join(", ")} <span className="muted small">({t("on the way in")})</span></span></div>}
            {(() => { const rest = g.waiting.filter((a) => a !== next && !done.includes(a.token_number)); return rest.length > 0 &&
              <div className="cb-more">{t("+{n} more waiting", { n: rest.length })}{rest.some((a) => a.token_number) ? `: ${rest.slice(0, 6).map((a) => a.token_number).filter(Boolean).join(", ")}` : ""}</div>; })()}
            <div className="cb-actions">
              <button className="btn sm" disabled={!next?.token_number} onClick={() => say(g, next)}>📢 {next?.token_number ? t("Call token {n}", { n: next.token_number }) : t("Call next")}</button>
              {last && <button className="btn sm ghost" onClick={() => say(g, { token_number: last.token })}>{t("Repeat {n}", { n: last.token })}</button>}
            </div>
            {last && <small className="muted">{t("Called token {n} at {time}", { n: last.token, time: new Date(last.at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) })}</small>}
          </div>
        );
      })}
      {!cards.length && <p className="muted">{t("No doctors yet.")}</p>}
    </aside>
  );
}

// ------------------------------------------------------------------ staff
function CreatedModal({ created, onClose }) {
  return (
    <Modal title={created.reset ? "New one-time password" : "Login created"} onClose={onClose}>
      <p>Give this one-time password to <b>{created.title}</b> privately. It is shown only now. They should change it under <b>Security</b> after logging in.</p>
      <div className="secret-box">
        <div><small>Login</small><code>{created.email}</code></div>
        <div><small>One-time password</small><code>{created.temporary_password}</code></div>
      </div>
      <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
        <button className="btn ghost" onClick={() => navigator.clipboard?.writeText(created.temporary_password)}>Copy password</button>
        <button className="btn" onClick={onClose}>Done</button>
      </div>
    </Modal>
  );
}

const sm = { padding: "5px 10px", fontSize: 12.5 };

function OwnDoctors({ setCreated, setErr }) {
  const q = useData("/hospitals/doctors");
  const blank = { first_name: "", last_name: "", specialization: "", registration_number: "", email: "" };
  const [form, setForm] = useState(blank);
  const add = async () => {
    setErr("");
    try {
      const d = await api.post("/hospitals/doctors", form);
      if (d.temporary_password) setCreated({ ...d, title: `Dr. ${d.first_name} ${d.last_name || ""}` });
      setForm(blank); q.reload();
    } catch (e) { setErr(e.message); }
  };
  const reset = async (d) => {
    if (!window.confirm(`Give Dr. ${d.first_name} a new one-time password? They will be signed out everywhere.`)) return;
    try { const r = await api.post(`/hospitals/doctors/${d.id}/reset-password`, {}); setCreated({ ...r, reset: true, title: `Dr. ${r.first_name} ${r.last_name || ""}` }); }
    catch (e) { setErr(e.message); }
  };
  const own = (q.data || []).filter((d) => d.kind === "own");
  return (<>
    <div className="card">
      <h3>Add a doctor</h3>
      <div className="row">
        {[["first_name", "First name"], ["last_name", "Last name"], ["specialization", "Specialization"], ["registration_number", "Medical reg. number"], ["email", "Email (login)"]].map(([k, l]) => (
          <input key={k} placeholder={l} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
        ))}
        <button className="btn" onClick={add} disabled={!form.first_name}>Add</button>
      </div>
      <p className="muted small">New doctors stay <b>pending</b> until the platform verifies their medical registration. Each gets their own one-time password.</p>
    </div>
    <Loading q={q} />
    {q.data && (own.length ? (
      <div className="card section-gap"><table>
        <thead><tr><th>Name</th><th>Code</th><th>Specialization</th><th>Reg.</th><th>Status</th><th></th></tr></thead>
        <tbody>{own.map((d) => <tr key={d.id}><td>Dr. {d.first_name} {d.last_name}</td><td>{d.doctor_code}</td><td>{d.specialization || "—"}</td><td>{d.registration_number || "—"}</td><td><Badge status={d.status} /></td>
          <td>{d.email && <button className="btn ghost" style={sm} onClick={() => reset(d)}>Reset password</button>}</td></tr>)}</tbody>
      </table></div>
    ) : <Empty text="No doctors yet. Add your first doctor above." />)}
  </>);
}

function VisitingDoctors({ setErr }) {
  const q = useData("/hospitals/doctors");
  const [form, setForm] = useState({ doctor_code: "", registration_number: "", schedule: "" });
  const invite = async () => {
    setErr("");
    try { await api.post("/hospitals/doctors/visiting", form); setForm({ doctor_code: "", registration_number: "", schedule: "" }); q.reload(); }
    catch (e) { setErr(e.message); }
  };
  const end = async (d) => {
    if (!window.confirm(`End Dr. ${d.first_name}'s visiting arrangement? They can no longer work at your hospital.`)) return;
    try { await api.put(`/hospitals/doctors/visiting/${d.affiliation_id}/end`, {}); q.reload(); } catch (e) { setErr(e.message); }
  };
  const list = (q.data || []).filter((d) => d.kind === "visiting");
  return (<>
    <div className="card">
      <h3>Invite a visiting doctor</h3>
      <p className="muted small" style={{ marginTop: 0 }}>For consultants who already work at another hospital on CareMyBit. Ask them for their doctor code (on their doctor ID card) and medical registration number. They accept the invitation from their dashboard.</p>
      <div className="row">
        <input placeholder="Doctor code (DOC-…)" value={form.doctor_code} onChange={(e) => setForm({ ...form, doctor_code: e.target.value })} />
        <input placeholder="Medical reg. number" value={form.registration_number} onChange={(e) => setForm({ ...form, registration_number: e.target.value })} />
        <input placeholder="Days and times (optional), e.g. Mon & Thu 10–1" value={form.schedule} onChange={(e) => setForm({ ...form, schedule: e.target.value })} />
        <button className="btn" onClick={invite} disabled={!form.doctor_code || !form.registration_number}>Invite</button>
      </div>
    </div>
    <Loading q={q} />
    {q.data && (list.length ? (
      <div className="card section-gap"><table>
        <thead><tr><th>Name</th><th>Specialization</th><th>Main hospital</th><th>Schedule</th><th>Status</th><th></th></tr></thead>
        <tbody>{list.map((d) => <tr key={d.affiliation_id}><td>Dr. {d.first_name} {d.last_name}<div className="muted small">{d.doctor_code}</div></td><td>{d.specialization || "—"}</td>
          <td>{d.home_hospital || "—"}</td><td>{d.schedule || "—"}</td>
          <td><span className={`badge ${d.affiliation_status === "active" ? "green" : "amber"}`}>{d.affiliation_status === "active" ? "Visiting" : "Invited"}</span></td>
          <td><button className="btn ghost" style={sm} onClick={() => end(d)}>{d.affiliation_status === "active" ? "End" : "Withdraw"}</button></td></tr>)}</tbody>
      </table></div>
    ) : <Empty text="No visiting doctors. Records they write here are tagged with your hospital and their name." />)}
  </>);
}

function StaffList({ role, setCreated, setErr }) {
  const q = useData("/hospitals/staff");
  const blank = { first_name: "", last_name: "", email: "", mobile: "", department: "", shift: "" };
  const [form, setForm] = useState(blank);
  const label = role === "nurse" ? "nurse" : "receptionist";
  const add = async () => {
    setErr("");
    try {
      const m = await api.post("/hospitals/staff", { ...form, role, mobile: form.mobile || null });
      setCreated({ ...m, title: `${m.first_name} ${m.last_name || ""}` }); setForm(blank); q.reload();
    } catch (e) { setErr(e.message); }
  };
  const reset = async (m) => {
    if (!window.confirm(`Give ${m.first_name} a new one-time password? They will be signed out everywhere.`)) return;
    try { const r = await api.post(`/hospitals/staff/${m.id}/reset-password`, {}); setCreated({ ...r, reset: true, title: `${r.first_name} ${r.last_name || ""}` }); }
    catch (e) { setErr(e.message); }
  };
  const toggle = async (m) => {
    try { await api.put(`/hospitals/staff/${m.id}/${m.status === "active" ? "deactivate" : "activate"}`, {}); q.reload(); }
    catch (e) { setErr(e.message); }
  };
  const list = (q.data || []).filter((m) => m.role === role);
  return (<>
    <div className="card">
      <h3>Add a {label}</h3>
      <div className="row">
        {[["first_name", "First name"], ["last_name", "Last name"], ["email", "Email (login)"], ["mobile", "Mobile"],
          ["department", role === "nurse" ? "Ward / department" : "Desk / department"], ["shift", "Shift, e.g. Morning"]].map(([k, l]) => (
          k === "mobile"
            ? <div key={k} style={{ flex: 1, minWidth: 180 }}><MobileInput value={form.mobile} onChange={(v) => setForm({ ...form, mobile: v })} placeholder={t("Mobile (optional)")} /></div>
            : <input key={k} placeholder={l} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
        ))}
        <button className="btn" onClick={add} disabled={!form.first_name || !form.email || (form.mobile && !isMobile(form.mobile))}>Add</button>
      </div>
      <p className="muted small">{role === "nurse"
        ? "Nurses see the queue and patient records (with the patient's consent), record vitals and visit notes. They can't prescribe or issue certificates."
        : "Reception finds and registers patients, books appointments, checks patients in and asks for the patient's consent. They never see medical records."}</p>
    </div>
    <Loading q={q} />
    {q.data && (list.length ? (
      <div className="card section-gap"><table>
        <thead><tr><th>Name</th><th>Login</th><th>{role === "nurse" ? "Ward" : "Desk"}</th><th>Shift</th><th>Status</th><th></th></tr></thead>
        <tbody>{list.map((m) => <tr key={m.id}><td>{m.first_name} {m.last_name}</td><td>{m.email}</td><td>{m.department || "—"}</td><td>{m.shift || "—"}</td>
          <td><Badge status={m.status} /></td>
          <td className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
            <button className="btn ghost" style={sm} onClick={() => reset(m)}>Reset password</button>
            <button className="btn ghost" style={sm} onClick={() => toggle(m)}>{m.status === "active" ? "Deactivate" : "Activate"}</button></td></tr>)}</tbody>
      </table></div>
    ) : <Empty text={`No ${label}s yet. Each gets their own login and one-time password.`} />)}
  </>);
}

export function Staff() {
  const [tab, setTab] = useState(() => new URLSearchParams(window.location.search).get("tab") || "doctors");
  const [created, setCreated] = useState(null);
  const [err, setErr] = useState("");
  const tabs = [["doctors", "Doctors"], ["visiting", "Visiting doctors"], ["nurse", "Nurses"], ["receptionist", "Reception"]];
  return (
    <>
      <PageTitle title="Staff" />
      <div className="ptabs" style={{ marginTop: 0 }}>
        {tabs.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); setErr(""); }}>{l}</button>)}
      </div>
      {err && <div className="error">{err}</div>}
      {tab === "doctors" && <OwnDoctors setCreated={setCreated} setErr={setErr} />}
      {tab === "visiting" && <VisitingDoctors setErr={setErr} />}
      {(tab === "nurse" || tab === "receptionist") && <StaffList key={tab} role={tab} setCreated={setCreated} setErr={setErr} />}
      {created && <CreatedModal created={created} onClose={() => setCreated(null)} />}
    </>
  );
}

// ------------------------------------------------------------------ visiting: doctor side
export function HospitalSwitcher() {
  const [d, setD] = useState(null);
  useEffect(() => { api.get("/hospitals/my-hospitals").then(setD).catch(() => {}); }, []);
  if (!d || d.hospitals.length < 2) return null;
  const change = async (e) => {
    try { await api.post("/hospitals/my-hospitals/switch", { hospital_id: e.target.value }); window.location.assign("/h/dashboard"); }
    catch (x) { alert(x.message); }
  };
  return (
    <label className="hosp-switch" title="The hospital you are working at now. Records you write are tagged with it.">
      <span>Working at</span>
      <select value={d.current_hospital_id} onChange={change}>
        {d.hospitals.map((h) => <option key={h.hospital_id} value={h.hospital_id}>{h.name}{h.kind === "visiting" ? " (visiting)" : ""}</option>)}
      </select>
    </label>
  );
}

export function VisitInvites({ onChange }) {
  const q = useData("/hospitals/my-hospitals");
  const answer = async (inv, a) => {
    try { await api.post(`/hospitals/my-hospitals/${inv.affiliation_id}/${a}`, {}); q.reload(); onChange?.(); if (a === "accept") window.location.reload(); }
    catch (x) { alert(x.message); }
  };
  const inv = q.data?.invites || [];
  if (!inv.length) return null;
  return (
    <div className="card section-gap-sm invite-card">
      <h3>Invitations to visit</h3>
      {inv.map((i) => (
        <div key={i.affiliation_id} className="invite-row">
          <div><b>{i.name}</b>{i.city ? `, ${i.city}` : ""}<div className="muted small">{i.schedule ? `Schedule: ${i.schedule}` : "Wants you as a visiting doctor"}</div></div>
          <div className="row" style={{ gap: 6 }}>
            <button className="btn sm" onClick={() => answer(i, "accept")}>Accept</button>
            <button className="btn sm ghost" onClick={() => answer(i, "decline")}>Decline</button>
          </div>
        </div>
      ))}
      <p className="muted small" style={{ marginBottom: 0 }}>After accepting, choose the hospital you're working at from the top bar. Records you write are tagged with that hospital.</p>
    </div>
  );
}

// ------------------------------------------------------------------ in-patients
function DischargeModal({ adm, onClose }) {
  const [f, setF] = useState({ discharge_condition: "Stable", discharge_summary: "", discharge_advice: "", follow_up_date: "" });
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    try { await api.put(`/hospitals/admissions/${adm.id}/discharge`, { ...f, follow_up_date: f.follow_up_date || null }); onClose(true); }
    catch (x) { setErr(x.message); }
  };
  return (
    <Modal title={`Discharge · ${adm.patient?.name}`} onClose={() => onClose(false)}>
      {err && <div className="error">{err}</div>}
      <label>Condition at discharge</label>
      <select value={f.discharge_condition} onChange={set("discharge_condition")}>
        {["Stable", "Improved", "Recovered", "Referred", "Left against medical advice", "Deceased"].map((c) => <option key={c}>{c}</option>)}
      </select>
      <label>Discharge summary</label><textarea rows={5} value={f.discharge_summary} onChange={set("discharge_summary")} placeholder="Diagnosis, treatment given, course in hospital" />
      <label>Advice and medicines</label><textarea value={f.discharge_advice} onChange={set("discharge_advice")} />
      <label>Follow-up date</label><input type="date" value={f.follow_up_date} onChange={set("follow_up_date")} />
      <button className="btn section-gap" style={{ width: "100%" }} disabled={!f.discharge_summary.trim()} onClick={save}>Discharge patient</button>
    </Modal>
  );
}

export function Inpatients() {
  const { session } = useAuth();
  const [state, setState] = useState("admitted");
  const q = useData(`/hospitals/admissions?state=${state}`);
  const [dis, setDis] = useState(null);
  const [mv, setMv] = useState(null);
  const { can } = useSetup();
  const board = useData(state === "admitted" ? "/hospitals/beds/board" : null);
  const hasBeds = !!board.data?.wards?.length;
  const canDischarge = ["doctor", "hospital_admin"].includes(session?.role);
  const days = (v) => Math.max(1, Math.ceil((Date.now() - utc(v)) / 864e5));
  return (
    <>
      <PageTitle title="In-patients" />
      <div className="ptabs" style={{ marginTop: 0 }}>
        {[["admitted", "Admitted now"], ["discharged", "Discharged"]].map(([k, l]) => <button key={k} className={state === k ? "on" : ""} onClick={() => setState(k)}>{l}</button>)}
      </div>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Patient</th><th>Ward / bed</th><th>Reason</th><th>Doctor</th><th>{state === "admitted" ? "Admitted" : "Discharged"}</th><th></th></tr></thead>
          <tbody>{q.data.map((a) => (
            <tr key={a.id}>
              <td><Link to={`/h/patients/${a.patient?.citizen_id}`}><b>{a.patient?.name}</b></Link><div className="muted small">{a.patient?.healthpass_id}</div></td>
              <td>{[a.ward, a.bed && `Bed ${a.bed}`].filter(Boolean).join(" · ") || (state === "admitted" && hasBeds ? <span className="badge amber">{t("Waiting for a bed")}</span> : "—")}
                {a.bed_moves?.length > 1 && <div className="muted small">{a.bed_moves.length === 2 ? t("Moved once") : t("Moved {n} times", { n: a.bed_moves.length - 1 })}</div>}</td>
              <td>{a.reason}</td><td>{a.doctor_name || "—"}</td>
              <td>{state === "admitted" ? <>{fmtDay(a.admitted_at)}<div className="muted small">Day {days(a.admitted_at)}</div></> : <>{fmtDay(a.discharged_at)}<div className="muted small">{a.discharge_condition}</div></>}</td>
              <td><div className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                {state === "admitted" && hasBeds && can("beds.manage") && <button className="btn sm ghost" onClick={() => setMv({ ...a, name: a.patient?.name, place: [a.ward, a.bed && `Bed ${a.bed}`].filter(Boolean).join(" · ") })}>{a.bed_id ? t("Move bed") : t("Give a bed")}</button>}
                {state === "admitted" && canDischarge && <button className="btn sm ghost" onClick={() => setDis(a)}>Discharge</button>}</div></td>
            </tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text={state === "admitted" ? "No patients admitted. Admit a patient from their profile: Add record → Admission." : "No discharges yet."} />)}
      {dis && <DischargeModal adm={dis} onClose={(ok) => { setDis(null); if (ok) { q.reload(); board.reload(); } }} />}
      {mv && <MoveModal adm={mv} board={board.data} onClose={(ok) => { setMv(null); if (ok) { q.reload(); board.reload(); } }} />}
    </>
  );
}

// ------------------------------------------------------------------ referrals
export function Referrals() {
  const [dir, setDir] = useState("in");
  const q = useData(`/hospitals/referrals?direction=${dir}`);
  const mark = async (r, s) => { try { await api.put(`/hospitals/referrals/${r.id}/${s}`, {}); q.reload(); } catch (x) { alert(x.message); } };
  return (
    <>
      <PageTitle title="Referrals" />
      <div className="ptabs" style={{ marginTop: 0 }}>
        {[["in", "Received"], ["out", "Sent"]].map(([k, l]) => <button key={k} className={dir === k ? "on" : ""} onClick={() => setDir(k)}>{l}</button>)}
      </div>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Date</th><th>Patient</th><th>{dir === "in" ? "From" : "To"}</th><th>Reason</th><th>Urgency</th><th>Status</th><th></th></tr></thead>
          <tbody>{q.data.map((r) => (
            <tr key={r.id}>
              <td>{fmtDay(r.created_date)}</td>
              <td><Link to={`/h/patients/${r.patient?.citizen_id}`}><b>{r.patient?.name}</b></Link><div className="muted small">{r.patient?.healthpass_id}</div></td>
              <td>{dir === "in" ? <>{r.from_hospital}<div className="muted small">{r.doctor_name}</div></> : <>{r.to_name}<div className="muted small">{[r.to_department, r.to_doctor].filter(Boolean).join(" · ")}</div></>}</td>
              <td style={{ maxWidth: 280 }}>{r.reason}</td>
              <td><span className={`badge ${{ routine: "gray", urgent: "amber", emergency: "red" }[r.urgency]}`}>{r.urgency}</span></td>
              <td><span className={`badge ${{ sent: "blue", seen: "green", closed: "gray" }[r.status]}`}>{r.status}</span></td>
              <td className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                {dir === "in" && r.status === "sent" && <button className="btn sm" onClick={() => mark(r, "seen")}>Mark seen</button>}
                {r.status !== "closed" && <button className="btn sm ghost" onClick={() => mark(r, "closed")}>Close</button>}
              </td>
            </tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text={dir === "in" ? "No referrals sent to your hospital yet." : "No referrals sent. Refer a patient from their profile: Add record → Referral."} />)}
      {dir === "in" && <p className="muted small">A referral shows the patient's identity and the reason. To see their full history, ask the patient for access as usual.</p>}
    </>
  );
}

// ------------------------------------------------------------------ visit-note formats
const FIELD_TYPES = [["text", "Short text"], ["textarea", "Paragraph"], ["number", "Number"], ["select", "Choice"], ["checkbox", "Yes / no"], ["date", "Date"]];

export function NoteField({ field, value, onChange }) {
  const v = value ?? "";
  const lab = <label>{field.label}{field.required ? " *" : ""}{field.unit ? <span className="muted"> ({field.unit})</span> : null}</label>;
  if (field.type === "checkbox") {
    return <label className="check"><input type="checkbox" checked={v === "Yes"} onChange={(e) => onChange(e.target.checked ? "Yes" : "No")} /> {field.label}</label>;
  }
  return (<div>{lab}
    {field.type === "textarea" ? <textarea value={v} onChange={(e) => onChange(e.target.value)} placeholder={field.hint || ""} />
      : field.type === "select" ? <select value={v} onChange={(e) => onChange(e.target.value)}><option value="">—</option>{(field.options || []).map((o) => <option key={o}>{o}</option>)}</select>
        : <input type={field.type === "number" ? "number" : field.type === "date" ? "date" : "text"} value={v} onChange={(e) => onChange(e.target.value)} placeholder={field.hint || ""} />}
  </div>);
}

function FormatEditor({ tpl, onClose }) {
  const [f, setF] = useState(() => ({ name: tpl?.name || "", department: tpl?.department || "", is_default: !!tpl?.is_default,
    fields: (tpl?.fields || [{ label: "Chief complaint", type: "text", required: true }]).map((x) => ({ ...x, optionsText: (x.options || []).join(", ") })) }));
  const [err, setErr] = useState("");
  const [preview, setPreview] = useState({});
  const upd = (i, k, v) => setF({ ...f, fields: f.fields.map((x, j) => (j === i ? { ...x, [k]: v } : x)) });
  const move = (i, d) => { const a = [...f.fields]; const j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]]; setF({ ...f, fields: a }); };
  const save = async () => {
    setErr("");
    const body = { name: f.name, department: f.department || null, is_default: f.is_default,
      fields: f.fields.filter((x) => x.label.trim()).map(({ optionsText, ...x }) => ({ ...x, unit: x.type === "number" ? x.unit || null : null,
        options: x.type === "select" ? optionsText.split(",").map((s) => s.trim()).filter(Boolean) : null })) };
    try { await (tpl ? api.put(`/hospitals/note-templates/${tpl.id}`, body) : api.post("/hospitals/note-templates", body)); onClose(true); }
    catch (x) { setErr(x.message); }
  };
  return (
    <Modal title={tpl ? `Edit format · ${tpl.name}` : "New visit-note format"} onClose={() => onClose(false)}>
      <div className="format-editor">
        {err && <div className="error">{err}</div>}
        <div className="row">
          <div style={{ flex: 2 }}><label>Name</label><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. Cardiology OPD" /></div>
          <div style={{ flex: 1 }}><label>Department (optional)</label><input value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })} /></div>
        </div>
        <label className="check"><input type="checkbox" checked={f.is_default} onChange={(e) => setF({ ...f, is_default: e.target.checked })} /> Use this format by default for new visits</label>
        <h4 style={{ margin: "14px 0 6px" }}>Fields, in order</h4>
        <ul className="field-list">
          {f.fields.map((x, i) => (
            <li key={i}>
              <input value={x.label} onChange={(e) => upd(i, "label", e.target.value)} placeholder="Field name" />
              <select value={x.type} onChange={(e) => upd(i, "type", e.target.value)}>{FIELD_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
              {x.type === "select" && <input value={x.optionsText} onChange={(e) => upd(i, "optionsText", e.target.value)} placeholder="Choices, comma separated" />}
              {x.type === "number" && <input value={x.unit || ""} onChange={(e) => upd(i, "unit", e.target.value)} placeholder="Unit" style={{ maxWidth: 90 }} />}
              <label className="check small"><input type="checkbox" checked={!!x.required} onChange={(e) => upd(i, "required", e.target.checked)} /> Required</label>
              <span className="field-btns">
                <button type="button" onClick={() => move(i, -1)} title="Move up">↑</button>
                <button type="button" onClick={() => move(i, 1)} title="Move down">↓</button>
                <button type="button" onClick={() => setF({ ...f, fields: f.fields.filter((_, j) => j !== i) })} title="Remove">✕</button>
              </span>
            </li>
          ))}
        </ul>
        <button className="btn ghost sm" onClick={() => setF({ ...f, fields: [...f.fields, { label: "", type: "textarea", optionsText: "" }] })}>+ Add field</button>
        <details className="section-gap-sm"><summary>Preview</summary>
          <div className="card" style={{ marginTop: 8 }}>
            {f.fields.filter((x) => x.label.trim()).map((x, i) => (
              <NoteField key={i} field={{ ...x, options: x.optionsText?.split(",").map((s) => s.trim()).filter(Boolean) }}
                value={preview[i]} onChange={(v) => setPreview({ ...preview, [i]: v })} />
            ))}
          </div>
        </details>
        <button className="btn section-gap" style={{ width: "100%" }} disabled={!f.name.trim() || !f.fields.some((x) => x.label.trim())} onClick={save}>Save format</button>
        {tpl && <p className="muted small">Notes already written keep their content when you change a format.</p>}
      </div>
    </Modal>
  );
}

export function NoteFormats() {
  const q = useData("/hospitals/note-templates");
  const [edit, setEdit] = useState(null);
  const [err, setErr] = useState("");
  const starters = async () => { try { await api.post("/hospitals/note-templates/starters", {}); q.reload(); } catch (x) { setErr(x.message); } };
  const remove = async (t) => {
    if (!window.confirm(`Remove "${t.name}"? Notes already written with it are kept.`)) return;
    try { await api.del(`/hospitals/note-templates/${t.id}`); q.reload(); } catch (x) { setErr(x.message); }
  };
  return (
    <>
      <PageTitle title="Visit-note formats">
        <button className="btn ghost" onClick={starters}>Add ready-made formats</button>
        <button className="btn" onClick={() => setEdit({})}>+ New format</button>
      </PageTitle>
      <p className="muted" style={{ marginTop: -6 }}>Design the visit note the way your hospital writes it. Doctors and nurses pick a format when they record a visit; the note prints on your letterhead.</p>
      {err && <div className="error">{err}</div>}
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="format-grid">
          {q.data.map((t) => (
            <div key={t.id} className="card format-card">
              <div className="card-head"><h3>{t.name}</h3>{t.is_default && <span className="badge blue">Default</span>}</div>
              <p className="muted small">{t.department || "All departments"} · {t.fields.length} fields</p>
              <ol className="format-fields">{t.fields.slice(0, 6).map((x, i) => <li key={i}>{x.label}{x.required ? " *" : ""}</li>)}{t.fields.length > 6 && <li className="muted">+{t.fields.length - 6} more</li>}</ol>
              <div className="row" style={{ gap: 6 }}>
                <button className="btn sm ghost" onClick={() => setEdit(t)}>Edit</button>
                <button className="btn sm ghost danger-text" onClick={() => remove(t)}>Remove</button>
              </div>
            </div>
          ))}
        </div>
      ) : <Empty text="No formats yet. Start from the ready-made ones (general OPD, follow-up, antenatal) or design your own." />)}
      {edit && <FormatEditor tpl={edit.id ? edit : null} onClose={(ok) => { setEdit(null); if (ok) q.reload(); }} />}
    </>
  );
}

// ------------------------------------------------------------------ printable visit note
export function PrintVisit() {
  const { id } = useParams();
  const { session } = useAuth();
  const q = useData(`/visits/${id}/print`);
  if (!session) return <Navigate to="/login" replace />;
  if (q.loading) return <div className="print-page"><PageLoader /></div>;
  if (q.error) return <div className="print-page"><div className="error">{q.error}</div></div>;
  const { hospital: h, doctor: d, patient: p, visit: v, vitals: vt, prescriptions: rx } = q.data;
  const vitals = vt && [
    vt.bp_systolic && vt.bp_diastolic && ["BP", `${vt.bp_systolic}/${vt.bp_diastolic} mmHg`], vt.pulse && ["Pulse", `${vt.pulse} /min`],
    vt.temperature_f && ["Temp", `${vt.temperature_f} °F`], vt.spo2 && ["SpO₂", `${vt.spo2}%`], vt.resp_rate && ["Resp", `${vt.resp_rate} /min`],
    vt.weight_kg && ["Weight", `${vt.weight_kg} kg`], vt.height_cm && ["Height", `${vt.height_cm} cm`],
    vt.blood_sugar && ["Sugar", `${vt.blood_sugar} mg/dL${vt.sugar_type ? ` (${vt.sugar_type})` : ""}`],
  ].filter(Boolean);
  return (
    <div className="print-page">
      <div className="print-tools no-print">
        <button className="btn ghost" onClick={() => window.history.back()}>← Back</button>
        <button className="btn" onClick={() => window.print()}>Print</button>
      </div>
      <article className="sheet">
        <Letterhead h={h} right={d && <div className="sheet-doc"><b>{d.name}</b><span>{[d.qualification, d.specialization].filter(Boolean).join(", ")}</span>{d.registration && <span>Reg. no. {d.registration}</span>}</div>} />
        <section className="sheet-patient">
          <div><small>Patient</small><b>{p?.name}</b></div>
          <div><small>CareMyBit ID</small><b>{p?.healthpass_id}</b></div>
          <div><small>Age / sex</small><b>{[p?.age != null && `${p.age} yrs`, p?.gender].filter(Boolean).join(" / ") || "—"}</b></div>
          <div><small>Blood group</small><b>{p?.blood_group || "—"}</b></div>
          <div><small>Date</small><b>{fmtDay(v.date)}, {fmtTime(v.date)}</b></div>
          <div><small>Visit</small><b>{v.type}</b></div>
        </section>
        {vitals?.length > 0 && <section className="sheet-vitals">{vitals.map(([k, val]) => <span key={k}><small>{k}</small>{val}</span>)}</section>}
        <section className="sheet-body">
          {v.format && <div className="sheet-format">{v.format}</div>}
          {v.note.length ? v.note.map((r, i) => (
            <div key={i} className="sheet-row"><h4>{r.label}</h4><p>{r.value}</p></div>
          )) : (<>
            <div className="sheet-row"><h4>Reason for visit</h4><p>{v.reason}</p></div>
            {v.description && <div className="sheet-row"><h4>Notes</h4><p>{v.description}</p></div>}
          </>)}
          {v.note.length > 0 && v.description && <div className="sheet-row"><h4>Notes</h4><p>{v.description}</p></div>}
        </section>
        {rx.length > 0 && (
          <section className="sheet-rx">
            <h4>℞ Prescription</h4>
            {rx.map((r) => (
              <table key={r.number}><thead><tr><th>Medicine</th><th>Dose</th><th>How often</th><th>For</th></tr></thead>
                <tbody>{r.items.map((i, k) => <tr key={k}><td><b>{i.medicine_name}</b>{i.instructions ? <div className="small">{i.instructions}</div> : null}</td><td>{i.dosage || "—"}</td><td>{i.frequency || "—"}</td><td>{i.duration || "—"}</td></tr>)}</tbody></table>
            ))}
          </section>
        )}
        {v.follow_up_date && <p className="sheet-follow"><b>Follow-up:</b> {fmtDateOnly(v.follow_up_date)}</p>}
        <BrandFooterLine h={h} />
        <footer className="sheet-foot">
          <span>Recorded on CareMyBit · {p?.healthpass_id} · Visit {String(v.id).slice(0, 8)}</span>
          {d && <span className="sign">{d.name}</span>}
        </footer>
      </article>
    </div>
  );
}

// ------------------------------------------------------------------ record forms used on the patient profile
export function VitalsForm({ citizenId, appointmentId, onDone }) {
  const [f, setF] = useState({ sugar_type: "Random" });
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const bmi = useMemo(() => { const w = +f.weight_kg, h = +f.height_cm / 100; return w && h ? (w / (h * h)).toFixed(1) : null; }, [f.weight_kg, f.height_cm]);
  const save = async () => {
    setErr("");
    const body = { citizen_id: citizenId, appointment_id: appointmentId || null, notes: f.notes || null };
    for (const k of ["bp_systolic", "bp_diastolic", "pulse", "spo2", "resp_rate", "blood_sugar"]) if (f[k]) body[k] = parseInt(f[k], 10);
    for (const k of ["temperature_f", "weight_kg", "height_cm"]) if (f[k]) body[k] = parseFloat(f[k]);
    if (f.blood_sugar) body.sugar_type = f.sugar_type;
    try { await api.post("/hospitals/vitals", body); onDone(); } catch (x) { setErr(x.message); }
  };
  const num = (k, l, ph) => <div><label>{l}</label><input type="number" inputMode="decimal" value={f[k] || ""} onChange={set(k)} placeholder={ph} /></div>;
  return (<>
    {err && <div className="error">{err}</div>}
    <div className="vitals-grid">
      <div><label>Blood pressure (mmHg)</label><div className="bp"><input type="number" value={f.bp_systolic || ""} onChange={set("bp_systolic")} placeholder="120" /><span>/</span><input type="number" value={f.bp_diastolic || ""} onChange={set("bp_diastolic")} placeholder="80" /></div></div>
      {num("pulse", "Pulse (/min)", "72")}
      {num("temperature_f", "Temperature (°F)", "98.6")}
      {num("spo2", "SpO₂ (%)", "98")}
      {num("resp_rate", "Breathing (/min)", "16")}
      {num("weight_kg", "Weight (kg)", "")}
      {num("height_cm", "Height (cm)", "")}
      <div><label>Blood sugar (mg/dL)</label><div className="bp"><input type="number" value={f.blood_sugar || ""} onChange={set("blood_sugar")} />
        <select value={f.sugar_type} onChange={set("sugar_type")}>{["Fasting", "Random", "After meal"].map((s) => <option key={s}>{s}</option>)}</select></div></div>
    </div>
    {bmi && <p className="muted small">BMI {bmi}</p>}
    <label>Notes</label><input value={f.notes || ""} onChange={set("notes")} />
    <button className="btn section-gap" style={{ width: "100%" }} onClick={save}>Save vitals</button>
  </>);
}

export function AdmitForm({ citizenId, onDone }) {
  const [f, setF] = useState({ reason: "", ward: "", bed: "" });
  const [bedId, setBedId] = useState(null);
  const [bedName, setBedName] = useState("");
  const [err, setErr] = useState("");
  const board = useData("/hospitals/beds/board");
  const hasWards = !!board.data?.wards?.length;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    try { await api.post("/hospitals/admissions", { citizen_id: citizenId, reason: f.reason, ...(hasWards ? { bed_id: bedId } : { ward: f.ward, bed: f.bed }) }); onDone(); }
    catch (x) { setErr(x.message); }
  };
  return (<>
    {err && <div className="error">{err}</div>}
    <label>Reason for admission</label><input value={f.reason} onChange={set("reason")} placeholder="e.g. Dengue with low platelets" />
    {hasWards ? (<>
      <label>{t("Bed")} {bedName && <span className="muted small">· {bedName}</span>}</label>
      <BedPicker board={board.data} value={bedId} onChange={(id, name) => { setBedId(id === bedId ? null : id); setBedName(id === bedId ? "" : name); }} />
      <p className="muted small">{bedId ? "" : t("No bed chosen: the patient goes on the “waiting for a bed” list.")}</p>
    </>) : board.data && (
      <div className="row"><div style={{ flex: 1 }}><label>Ward</label><input value={f.ward} onChange={set("ward")} placeholder="e.g. General ward 3" /></div>
        <div style={{ flex: 1 }}><label>Bed</label><input value={f.bed} onChange={set("bed")} /></div></div>
    )}
    <p className="muted small">The patient is told. Discharge them from In-patients with a summary and follow-up date.</p>
    <button className="btn section-gap" style={{ width: "100%" }} disabled={!f.reason.trim()} onClick={save}>Admit</button>
  </>);
}

export function ReferralForm({ citizenId, onDone }) {
  const [f, setF] = useState({ to_name: "", to_department: "", to_doctor: "", reason: "", urgency: "routine" });
  const [target, setTarget] = useState(null);
  const [hits, setHits] = useState([]);
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  useEffect(() => {
    if (target || f.to_name.trim().length < 2) { setHits([]); return undefined; }
    const t = setTimeout(() => api.get(`/hospitals/referral-targets?q=${encodeURIComponent(f.to_name)}`).then(setHits).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [f.to_name, target]);
  const save = async () => {
    try { await api.post("/hospitals/referrals", { citizen_id: citizenId, ...f, to_hospital_id: target?.id || null }); onDone(); }
    catch (x) { setErr(x.message); }
  };
  return (<>
    {err && <div className="error">{err}</div>}
    <label>Refer to</label>
    {target ? <div className="picked"><div><b>{target.name}</b><small>{target.city} · on CareMyBit: they'll see this referral</small></div>
      <button type="button" className="linkbtn" onClick={() => { setTarget(null); setF({ ...f, to_name: "" }); }}>Change</button></div>
      : <>
        <input value={f.to_name} onChange={set("to_name")} placeholder="Hospital or clinic name" />
        {hits.length > 0 && <ul className="pick-list">{hits.map((h) => <li key={h.id}><button type="button" onClick={() => setTarget(h)}><b>{h.name}</b><small>{h.city} · on CareMyBit</small></button></li>)}</ul>}
      </>}
    <div className="row"><div style={{ flex: 1 }}><label>Department</label><input value={f.to_department} onChange={set("to_department")} placeholder="e.g. Cardiology" /></div>
      <div style={{ flex: 1 }}><label>Doctor (optional)</label><input value={f.to_doctor} onChange={set("to_doctor")} /></div></div>
    <label>Urgency</label>
    <select value={f.urgency} onChange={set("urgency")}><option value="routine">Routine</option><option value="urgent">Urgent</option><option value="emergency">Emergency</option></select>
    <label>Reason and findings</label><textarea value={f.reason} onChange={set("reason")} />
    <button className="btn section-gap" style={{ width: "100%" }} disabled={!f.reason.trim() || !(target || f.to_name.trim())} onClick={save}>Send referral</button>
  </>);
}

export function VisitForm({ citizenId, appointmentId, onDone }) {
  const tq = useData("/hospitals/note-templates");
  const [tplId, setTplId] = useState(null);
  const [vals, setVals] = useState({});
  const [f, setF] = useState({ visit_type: "OPD", reason: "", description: "", follow_up_date: "" });
  const [err, setErr] = useState("");
  const tpls = tq.data || [];
  const chosen = tplId === null ? tpls[0] : tpls.find((t) => t.id === tplId);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    setErr("");
    const missing = chosen?.fields.find((x, i) => x.required && !String(vals[i] ?? "").trim());
    if (missing) { setErr(`Fill in "${missing.label}"`); return; }
    const note = chosen ? chosen.fields.map((x, i) => ({ label: x.label, value: vals[i] != null && vals[i] !== "" ? `${vals[i]}${x.unit && x.type === "number" ? ` ${x.unit}` : ""}` : "" })) : null;
    try {
      await api.post("/visits", { citizen_id: citizenId, visit_type: f.visit_type, reason: f.reason || null, description: f.description || null,
        follow_up_date: f.follow_up_date || null, appointment_id: appointmentId || null, template_id: chosen?.id || null, note });
      onDone(true);
    } catch (x) { setErr(x.message); }
  };
  return (<>
    {err && <div className="error">{err}</div>}
    <div className="row">
      <div style={{ flex: 2 }}><label>Note format</label>
        <select value={chosen?.id || ""} onChange={(e) => { setTplId(e.target.value); setVals({}); }}>
          {tpls.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          <option value="">Simple note</option>
        </select></div>
      <div style={{ flex: 1 }}><label>Visit type</label>
        <select value={f.visit_type} onChange={set("visit_type")}>{["OPD", "Emergency", "Follow-up", "Admission", "Teleconsultation"].map((t) => <option key={t}>{t}</option>)}</select></div>
    </div>
    {!tpls.length && !tq.loading && <p className="muted small">Your hospital admin can design note formats under Visit-note formats.</p>}
    {chosen ? (<>
      {chosen.fields.map((x, i) => <NoteField key={`${chosen.id}-${i}`} field={x} value={vals[i]} onChange={(v) => setVals({ ...vals, [i]: v })} />)}
      <label>Other notes</label><textarea value={f.description} onChange={set("description")} />
    </>) : (<>
      <label>Reason (what they came for)</label><input value={f.reason} onChange={set("reason")} placeholder="e.g. Chest pain" />
      <label>Notes</label><textarea value={f.description} onChange={set("description")} placeholder="What was assessed and done" />
    </>)}
    <label>Follow-up date (optional)</label><input type="date" value={f.follow_up_date} onChange={set("follow_up_date")} />
    {appointmentId && <p className="muted small">Saving completes this patient's appointment in the queue.</p>}
    <button className="btn section-gap" style={{ width: "100%" }} onClick={save}>Save visit</button>
  </>);
}

export function FrontDeskPanel({ citizenId, patient }) {
  const q = useData(`/hospitals/appointments/patient/${citizenId}`);
  const [modal, setModal] = useState(null);
  const { has, can } = useSetup();
  return (
    <div className="card section-gap-sm">
      <div className="card-head"><h3>Appointments here</h3>
        <div className="row" style={{ gap: 6 }}>
          {can("records.vitals") && <button className="btn sm ghost" onClick={() => setModal("vitals")}>Record vitals</button>}
          {has("billing") && can("billing.make") && <button className="btn sm ghost" onClick={() => setModal("bill")}>New bill</button>}
          {can("queue.manage") && <>
            <button className="btn sm ghost" onClick={() => setModal("book")}>Book</button>
            <button className="btn sm" onClick={() => setModal("walkin")}>Walk-in</button></>}
        </div></div>
      {q.data?.length ? (
        <ul className="mini-list">{q.data.slice(0, 8).map((a) => (
          <li key={a.id}><b>{fmtDay(a.scheduled_at)}, {fmtTime(a.scheduled_at)}</b>
            <small>{[a.doctor?.name || "No doctor yet", a.department, STATUS_LABEL[a.status], a.token_number && `Token ${a.token_number}`].filter(Boolean).join(" · ")}</small></li>
        ))}</ul>
      ) : <p className="muted small">No appointments at your hospital yet.</p>}
      <p className="muted small" style={{ marginBottom: 0 }}>Medical records are shown to doctors and nurses only.</p>
      {(modal === "book" || modal === "walkin") && <BookModal walkIn={modal === "walkin"} patient={patient} onClose={(r) => { setModal(null); if (r) q.reload(); }} />}
      {modal === "vitals" && <Modal title="Record vitals" onClose={() => setModal(null)}><VitalsForm citizenId={citizenId} onDone={() => setModal(null)} /></Modal>}
      {modal === "bill" && <NewBillModal patient={patient} onClose={(r) => setModal(r ? { bill: r.id } : null)} />}
      {modal?.bill && <BillModal id={modal.bill} onClose={() => setModal(null)} />}
    </div>
  );
}
