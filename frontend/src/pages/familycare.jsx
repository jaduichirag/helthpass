// Family care: today's medicines for everyone I look after, children's vaccinations
// (India's schedule), and one printable health summary for the whole family.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useData } from "../hooks";
import { Modal, PageLoader, Icon, toast } from "../components";
import { t } from "../i18n";
import { Avatar } from "./family";

const fmt = (iso) => new Date(iso + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
export const hhmm = (s) => {
  const [h, m] = s.split(":").map(Number);
  return new Date(2000, 0, 1, h, m).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
};
const relLabel = (p) => (p.relation === "You" ? t("You") : t(p.relation));

// ------------------------------------------------------------------ medicines
const DOSE = {
  taken: ["green", "Taken"], skipped: ["gray", "Skipped"], due: ["amber", "Due now"],
  missed: ["red", "Missed"], upcoming: ["", "Later today"],
};
const PRESETS = [["08:00", "Morning"], ["14:00", "Afternoon"], ["20:00", "Evening"], ["21:00", "Night"]];

function ReminderForm({ person, start, onClose, onDone }) {
  const [f, setF] = useState(start || { medicine_name: "", dose: "", times: ["08:00"], instructions: "", end_date: "" });
  const [custom, setCustom] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const toggle = (tm) => setF({ ...f, times: f.times.includes(tm) ? f.times.filter((x) => x !== tm) : [...f.times, tm].sort() });
  const save = async (e) => {
    e.preventDefault();
    if (busy) return;
    setErr(""); setBusy(true);
    const body = { citizen_id: person.citizen_id, medicine_name: f.medicine_name, dose: f.dose || null, times: f.times,
      instructions: f.instructions || null, end_date: f.end_date || null, prescription_item_id: f.prescription_item_id || null };
    try {
      if (f.id) await api.put(`/family/care/medicines/${f.id}`, body); else await api.post("/family/care/medicines", body);
      onDone();
    } catch (x) { setErr(x.message); setBusy(false); }
  };
  return (
    <Modal title={f.id ? t("Edit {name}", { name: f.medicine_name }) : t("Medicine reminder for {name}", { name: person.first_name })} onClose={onClose}>
      <form onSubmit={save}>
        {err && <div className="error">{err}</div>}
        <div className="row">
          <div style={{ flex: 2 }}><label>{t("Medicine")}</label><input value={f.medicine_name} onChange={(e) => setF({ ...f, medicine_name: e.target.value })} placeholder={t("e.g. Metformin")} required autoFocus={!f.medicine_name} /></div>
          <div style={{ flex: 1 }}><label>{t("Dose")}</label><input value={f.dose || ""} onChange={(e) => setF({ ...f, dose: e.target.value })} placeholder={t("e.g. 500 mg")} /></div>
        </div>
        <label>{t("When")}</label>
        <div className="time-chips">
          {PRESETS.map(([tm, l]) => (
            <button type="button" key={tm} className={`time-chip ${f.times.includes(tm) ? "on" : ""}`} onClick={() => toggle(tm)}>
              <b>{t(l)}</b><small>{hhmm(tm)}</small></button>
          ))}
          {f.times.filter((tm) => !PRESETS.some(([p]) => p === tm)).map((tm) => (
            <button type="button" key={tm} className="time-chip on" onClick={() => toggle(tm)}><b>{hhmm(tm)}</b><small>{t("Remove")}</small></button>
          ))}
          <span className="time-add">
            <input type="time" value={custom} onChange={(e) => setCustom(e.target.value)} aria-label={t("Another time")} />
            <button type="button" className="btn sm ghost" disabled={!custom} onClick={() => { if (!f.times.includes(custom)) setF({ ...f, times: [...f.times, custom].sort() }); setCustom(""); }}>{t("Add time")}</button>
          </span>
        </div>
        <div className="row">
          <div style={{ flex: 2 }}><label>{t("Instructions (optional)")}</label><input value={f.instructions || ""} onChange={(e) => setF({ ...f, instructions: e.target.value })} placeholder={t("e.g. After food")} /></div>
          <div style={{ flex: 1 }}><label>{t("Last day (optional)")}</label><input type="date" value={f.end_date || ""} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></div>
        </div>
        <button className="btn btn-block section-gap" disabled={busy || !f.medicine_name.trim() || !f.times.length}>{busy ? t("Saving…") : t("Save reminder")}</button>
      </form>
    </Modal>
  );
}

function PersonMedicines({ p, reload }) {
  const [form, setForm] = useState(null);
  const [today, setToday] = useState(p.today);
  const [err, setErr] = useState("");
  useEffect(() => setToday(p.today), [p.today]);
  const mark = async (d, status) => {
    setErr("");
    try { setToday((await api.post(`/family/care/medicines/${d.reminder_id}/dose`, { slot: d.slot, status })).today); }
    catch (x) { setErr(x.message); }
  };
  const stop = async (r) => {
    try {
      await api.del(`/family/care/medicines/${r.id}`); reload();
      toast(t("Stopped reminders for {name}", { name: r.medicine }), { undo: async () => { await api.post(`/family/care/medicines/${r.id}/resume`, {}).catch((x) => setErr(x.message)); reload(); } });
    } catch (x) { setErr(x.message); }
  };
  const empty = !p.reminders.length && !p.suggestions.length;
  return (
    <div className="card section-gap care-person">
      <div className="care-head">
        <Avatar name={p.name} />
        <div><b>{p.name}</b><small className="muted">{[relLabel(p), p.age != null && t("{n} yrs", { n: p.age })].filter(Boolean).join(" · ")}</small></div>
        <button className="btn sm ghost" onClick={() => setForm({})}>+ {t("Add medicine")}</button>
      </div>
      {err && <div className="error">{err}</div>}
      {today.length > 0 && (<>
        <div className="care-sub">{t("Today")}</div>
        <ul className="dose-list">{today.map((d) => (
          <li key={d.reminder_id + d.slot} className={`dose ${d.status}`}>
            <span className="dose-time">{hhmm(d.slot)}</span>
            <span className="dose-main"><span><b>{d.medicine}</b>{d.dose && <span className="muted"> · {d.dose}</span>}</span>{d.instructions && <small className="muted">{d.instructions}</small>}</span>
            <span className={`badge ${DOSE[d.status][0]}`}>{t(DOSE[d.status][1])}</span>
            <span className="dose-acts">
              {d.status === "taken" || d.status === "skipped"
                ? <button className="btn sm ghost" onClick={() => mark(d, "undo")}>{t("Undo")}</button>
                : (<><button className="btn sm" onClick={() => mark(d, "taken")}>✓ {t("Taken")}</button>
                  <button className="btn sm ghost" onClick={() => mark(d, "skipped")}>{t("Skip")}</button></>)}
            </span>
          </li>
        ))}</ul>
      </>)}
      {p.suggestions.length > 0 && (
        <div className="care-suggest">
          <div className="care-sub">{t("From prescriptions: no reminder yet")}</div>
          {p.suggestions.map((s) => (
            <div key={s.prescription_item_id} className="suggest-row">
              <span><b>{s.medicine}</b>{s.dose && ` · ${s.dose}`} <small className="muted">{s.frequency} · {t("prescribed {date}", { date: fmt(s.prescribed_on) })}</small></span>
              <button className="btn sm" onClick={() => setForm({ medicine_name: s.medicine, dose: s.dose || "", times: s.times, instructions: s.instructions || "",
                end_date: s.end_date || "", prescription_item_id: s.prescription_item_id })}>{t("Set reminder")}</button>
            </div>
          ))}
        </div>
      )}
      {p.reminders.length > 0 && (
        <details className="care-all">
          <summary>{t("All reminders ({n})", { n: p.reminders.length })}</summary>
          <ul className="grant-list">{p.reminders.map((r) => (
            <li key={r.id}><div className="grant-main"><b>{r.medicine}</b>{r.dose && ` · ${r.dose}`}
              <div className="muted small">{r.times.map(hhmm).join(", ")}{r.instructions && ` · ${r.instructions}`}{r.end_date && ` · ${t("until {date}", { date: fmt(r.end_date) })}`}</div></div>
              <div className="row grant-acts">
                <button className="btn sm ghost" onClick={() => setForm({ id: r.id, medicine_name: r.medicine, dose: r.dose || "", times: r.times, instructions: r.instructions || "", end_date: r.end_date || "" })}>{t("Edit")}</button>
                <button className="btn sm ghost danger-text" onClick={() => stop(r)}>{t("Stop")}</button></div></li>
          ))}</ul>
        </details>
      )}
      {empty && <p className="muted small">{t("No medicines. Add one, or they appear here when a doctor writes a prescription.")}</p>}
      {form && <ReminderForm person={p} start={form.medicine_name !== undefined || form.id ? { times: ["08:00"], ...form } : null}
        onClose={() => setForm(null)} onDone={() => { setForm(null); reload(); }} />}
    </div>
  );
}

export function MedicinesPanel() {
  const q = useData("/family/care/medicines");
  useEffect(() => { const id = setInterval(() => q.reload(), 60000); return () => clearInterval(id); }, [q.reload]);
  if (!q.data) return q.error ? <div className="error">{q.error}</div> : <PageLoader />;
  return (<>
    <p className="muted small">{t("Mark each dose when it's taken. If a dose isn't marked within an hour, you get a notification, for yourself and for everyone you look after.")}</p>
    {q.data.people.map((p) => <PersonMedicines key={p.citizen_id} p={p} reload={q.reload} />)}
  </>);
}

// ------------------------------------------------------------------ vaccines
const VAX = {
  overdue: ["red", "Overdue"], due: ["amber", "Due now"], soon: ["blue", "Coming up"], done: ["green", "Given"],
  later: ["", "Later"], missed: ["gray", "Not given: ask your doctor"], optional: ["gray", "Some districts only"],
};

export function GivenForm({ child, v, onClose, onDone }) {
  const [day, setDay] = useState(new Date().toISOString().slice(0, 10));
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try { await api.post("/family/care/vaccines", { citizen_id: child.citizen_id, code: v.code, given_on: day }); onDone(); }
    catch (x) { setErr(x.message); setBusy(false); }
  };
  return (
    <Modal title={t("{vaccine} given to {name}", { vaccine: v.vaccine, name: child.first_name })} onClose={onClose}>
      <form onSubmit={save}>
        {err && <div className="error">{err}</div>}
        <label>{t("Date given")}</label>
        <input type="date" value={day} max={new Date().toISOString().slice(0, 10)} min={child.dob} onChange={(e) => setDay(e.target.value)} required />
        <p className="muted small">{t("Copy it from the vaccination card. A hospital that gives the vaccine through CareMyBit records it for you.")}</p>
        <button className="btn btn-block section-gap" disabled={busy}>{busy ? t("Saving…") : t("Mark as given")}</button>
      </form>
    </Modal>
  );
}

function ChildVaccines({ c, reload }) {
  const [given, setGiven] = useState(null);
  const total = c.plan.filter((v) => v.status !== "optional").length;
  const done = c.counts.done;
  const now = c.plan.filter((v) => ["overdue", "due", "soon"].includes(v.status));
  const later = c.plan.filter((v) => v.status === "later");
  const past = c.plan.filter((v) => ["done", "missed", "optional"].includes(v.status));
  const row = (v) => (
    <li key={v.code} className={`vax ${v.status}`}>
      <span className="vax-main"><b>{t(v.vaccine)}</b>
        <small className="muted">{v.status === "done" && v.given_on ? t("Given {date}", { date: fmt(v.given_on) })
          : v.status === "soon" ? t("Due {date} · in {n} days", { date: fmt(v.due_date), n: v.days })
            : t("Due {date}", { date: fmt(v.due_date) })}{v.note && ` · ${t(v.note)}`}</small></span>
      <span className={`badge ${VAX[v.status][0]}`}>{t(VAX[v.status][1])}</span>
      {v.status !== "done" && <button className="btn sm ghost" onClick={() => setGiven(v)}>{t("Mark given")}</button>}
    </li>
  );
  return (
    <div className="card section-gap care-person">
      <div className="care-head">
        <Avatar name={c.name} />
        <div><b>{c.name}</b><small className="muted">{[relLabel(c), t("{n} yrs", { n: c.age }), t("born {date}", { date: fmt(c.dob) })].join(" · ")}</small></div>
        <div className="vax-progress" title={t("{done} of {total} given", { done, total })}>
          <div className="bar"><span style={{ width: `${total ? (done / total) * 100 : 0}%` }} /></div>
          <small>{t("{done} of {total} given", { done, total })}</small>
        </div>
      </div>
      {now.length ? <ul className="vax-list">{now.map(row)}</ul>
        : <p className="all-good">✓ {t("Nothing due right now.")}{later[0] && ` ${t("Next: {vaccine} on {date}.", { vaccine: t(later[0].vaccine), date: fmt(later[0].due_date) })}`}</p>}
      {later.length > 0 && <details className="care-all"><summary>{t("Later ({n})", { n: later.length })}</summary><ul className="vax-list">{later.map(row)}</ul></details>}
      {past.length > 0 && <details className="care-all"><summary>{t("Given and past ({n})", { n: past.length })}</summary><ul className="vax-list">{past.map(row)}</ul></details>}
      {given && <GivenForm child={c} v={given} onClose={() => setGiven(null)} onDone={() => { setGiven(null); reload(); }} />}
    </div>
  );
}

export function VaccinesPanel() {
  const q = useData("/family/care/vaccines");
  if (!q.data) return q.error ? <div className="error">{q.error}</div> : <PageLoader />;
  return (<>
    <p className="muted small">{t("Based on India's Universal Immunisation Programme. You get a notification a week before each vaccine is due. Your doctor may advise a different plan.")}</p>
    {q.data.children.length ? q.data.children.map((c) => <ChildVaccines key={c.citizen_id} c={c} reload={q.reload} />)
      : <div className="card section-gap"><p className="muted">{t("No children under 17 in your family on CareMyBit. Add a child under People to track their vaccines.")}</p></div>}
  </>);
}

// ------------------------------------------------------------------ family health summary
export function SummaryPanel() {
  const q = useData("/family/care/summary");
  if (!q.data) return q.error ? <div className="error">{q.error}</div> : <PageLoader />;
  return (<>
    <div className="row summary-bar no-print">
      <p className="muted small" style={{ flex: 1, margin: 0 }}>{t("Everyone's key health details on one page. Print it and keep a copy at home, or show it to a doctor in an emergency.")}</p>
      <button className="btn" onClick={() => window.print()}>{t("Print")}</button>
    </div>
    <div className="print-only print-title"><h2>{t("Family health summary")}</h2><small>{t("Made on {date} with CareMyBit", { date: fmt(q.data.made_on) })}</small></div>
    <div className="summary-grid">{q.data.people.map((p) => (
      <div key={p.citizen_id} className="summary-card">
        <div className="care-head">
          <Avatar name={p.name} size={36} />
          <div><b>{p.name}</b><small className="muted">{[relLabel(p), p.age != null && t("{n} yrs", { n: p.age }), p.gender && t(p.gender)].filter(Boolean).join(" · ")}</small></div>
          {p.blood_group && <span className="blood-pill">{p.blood_group}</span>}
        </div>
        <dl className="sum-dl">
          <dt>{t("Allergies")}</dt>
          <dd className={p.allergies.length ? "warn" : ""}>{p.allergies.length ? p.allergies.map((a) => a.allergen + (a.severity ? ` (${t(a.severity)})` : "")).join(", ") : t("None recorded")}</dd>
          <dt>{t("Conditions")}</dt><dd>{p.conditions.length ? p.conditions.join(", ") : t("None recorded")}</dd>
          {p.medicines && (<><dt>{t("Medicines")}</dt>
            <dd>{p.medicines.length ? p.medicines.map((m) => `${m.medicine}${m.dose ? ` ${m.dose}` : ""} (${m.times.map(hhmm).join(", ")})`).join("; ") : t("None")}</dd></>)}
          {p.vaccines_due?.length > 0 && (<><dt>{t("Vaccines due")}</dt><dd className="warn">{p.vaccines_due.map((v) => t(v)).join(", ")}</dd></>)}
          <dt>{t("Organ donor")}</dt><dd>{p.organ_donor ? t("Yes") : t("No")}</dd>
          <dt>{t("Emergency contact")}</dt>
          <dd>{p.emergency_contacts.length ? p.emergency_contacts.slice(0, 2).map((e) => `${e.name}${e.relationship ? ` (${t(e.relationship)})` : ""} ${e.mobile ? e.mobile.replace(/(\d{5})(\d{5})/, "$1 $2") : ""}`).join(" · ") : t("None added")}</dd>
        </dl>
        <small className="muted mono">{p.healthpass_id}{p.scope === "emergency" && ` · ${t("Shared with you: emergency details only")}`}{p.scope === "summary" && ` · ${t("Shared with you: summary")}`}</small>
      </div>
    ))}</div>
  </>);
}

// ------------------------------------------------------------------ dashboard card
export function FamilyToday() {
  const m = useData("/family/care/medicines");
  const v = useData("/family/care/vaccines");
  if (!m.data && !v.data) return null;
  const doses = (m.data?.people || []).flatMap((p) => p.today.map((d) => ({ ...d, who: p })));
  const missed = doses.filter((d) => d.status === "missed");
  const due = doses.filter((d) => d.status === "due");
  const next = doses.find((d) => d.status === "upcoming");
  const vax = (v.data?.children || []).flatMap((c) => c.plan.filter((x) => ["overdue", "due", "soon"].includes(x.status)).map((x) => ({ ...x, who: c })));
  if (!doses.length && !vax.length) return null;
  const name = (p) => (p.relation === "You" ? t("You") : p.first_name);
  return (
    <div className="card section-gap family-today">
      <div className="ft-head"><h3>{t("Family health today")}</h3><Link to="/family?tab=medicines" className="small">{t("Open")} →</Link></div>
      <ul>
        {missed.map((d) => <li key={"m" + d.reminder_id + d.slot} className="bad"><b>{name(d.who)}</b>: {t("{medicine} at {time} not marked as taken", { medicine: d.medicine, time: hhmm(d.slot) })}</li>)}
        {due.map((d) => <li key={"d" + d.reminder_id + d.slot} className="warn"><b>{name(d.who)}</b>: {t("{medicine} due now", { medicine: d.medicine })}</li>)}
        {!missed.length && !due.length && doses.length > 0 && <li className="ok">✓ {next ? t("All doses so far are done. Next: {medicine} at {time} ({name}).", { medicine: next.medicine, time: hhmm(next.slot), name: name(next.who) }) : t("All of today's doses are done.")}</li>}
        {vax.map((x) => <li key={"v" + x.who.citizen_id + x.code} className={x.status === "soon" ? "" : "warn"}><b>{x.who.first_name}</b>: {x.status === "soon"
          ? t("{vaccine} vaccine in {n} days", { vaccine: t(x.vaccine), n: x.days }) : t("{vaccine} vaccine due", { vaccine: t(x.vaccine) })} · <Link to="/family?tab=vaccines">{t("View")}</Link></li>)}
      </ul>
    </div>
  );
}

// ------------------------------------------------------------------ one person (new Family page)
const PART = [["morning", "Morning", "sun"], ["afternoon", "Afternoon", "noon"], ["night", "Night", "moon"]];
const partOf = (slot) => { const h = Number(slot.slice(0, 2)); return h < 12 ? "morning" : h < 17 ? "afternoon" : "night"; };

function Ring({ done, total }) {
  const c = 2 * Math.PI * 15;
  const f = total ? done / total : 0;
  return (
    <svg width="52" height="52" viewBox="0 0 36 36" role="img" aria-label={t("{done} of {total} doses done", { done, total })}>
      <circle cx="18" cy="18" r="15" fill="none" stroke="#eef2f4" strokeWidth="4" />
      {f > 0 && <circle cx="18" cy="18" r="15" fill="none" stroke="#12a39b" strokeWidth="4" strokeDasharray={`${f * c} ${c}`} strokeLinecap="round" transform="rotate(-90 18 18)" />}
    </svg>
  );
}

function PillBox({ p, reload }) {
  const [form, setForm] = useState(null);
  const [today, setToday] = useState(p.today);
  const [err, setErr] = useState("");
  useEffect(() => setToday(p.today), [p.today]);
  const mark = async (d, status) => {
    setErr("");
    try { setToday((await api.post(`/family/care/medicines/${d.reminder_id}/dose`, { slot: d.slot, status })).today); window.dispatchEvent(new Event("cmb:counts")); }
    catch (x) { setErr(x.message); }
  };
  const stop = async (r) => {
    try {
      await api.del(`/family/care/medicines/${r.id}`); reload();
      toast(t("Stopped reminders for {name}", { name: r.medicine }), { undo: async () => { await api.post(`/family/care/medicines/${r.id}/resume`, {}).catch((x) => setErr(x.message)); reload(); } });
    } catch (x) { setErr(x.message); }
  };
  const done = today.filter((d) => d.status === "taken" || d.status === "skipped").length;
  const me = p.relation === "You";
  return (
    <section className="card fp-meds span2" aria-labelledby={`fm-${p.citizen_id}`}>
      <div className="fp-head">
        <div className="fp-title"><h2 id={`fm-${p.citizen_id}`}>{me ? t("My medicines today") : t("{name}'s medicines today", { name: p.first_name })}</h2>
          <small className="muted">{[relLabel(p), p.age != null && t("{n} yrs", { n: p.age })].filter(Boolean).join(" · ")}</small></div>
        {today.length > 0 && <div className="fp-ring"><Ring done={done} total={today.length} /><div><b>{t("{done} of {total}", { done, total: today.length })}</b><small>{t("doses done")}</small></div></div>}
        <button className="btn ghost" onClick={() => setForm({})}>+ {t("Medicine")}</button>
      </div>
      {err && <div className="error">{err}</div>}
      {today.length > 0 ? (
        <div className="pillbox">{PART.map(([k, label, icon]) => {
          const list = today.filter((d) => partOf(d.slot) === k);
          const times = [...new Set(list.map((d) => d.slot))].map(hhmm).join(", ");
          return (
            <div key={k} className={`pb-col ${k}`}>
              <div className="pb-head"><Icon name={icon} size={18} />{t(label)}{times && <span> · {times}</span>}</div>
              {list.length ? list.map((d) => (
                <div key={d.reminder_id + d.slot} className={`pb-dose ${d.status}`}>
                  <div className="pb-top"><b>{d.medicine}{d.dose && <span> {d.dose}</span>}</b>
                    {d.status !== "upcoming" && <span className={`badge ${DOSE[d.status][0]}`}>{d.status === "taken" ? "✓ " : ""}{t(DOSE[d.status][1])}</span>}</div>
                  {(d.instructions || list.length > 1 && times.includes(",")) && <small>{[d.instructions, times.includes(",") && hhmm(d.slot)].filter(Boolean).join(" · ")}</small>}
                  <div className="pb-acts">
                    {d.status === "taken" || d.status === "skipped"
                      ? <button className="btn sm ghost" onClick={() => mark(d, "undo")}>{t("Undo")}</button>
                      : (<><button className="btn sm" onClick={() => mark(d, "taken")}>{t("Taken")}</button>
                        <button className="btn sm ghost" onClick={() => mark(d, "skipped")}>{t("Skip")}</button></>)}
                  </div>
                </div>
              )) : <div className="pb-empty">{t("Nothing at this time")}</div>}
            </div>
          );
        })}</div>
      ) : <p className="muted">{t("No medicines. Add one, or they appear here when a doctor writes a prescription.")}</p>}
      {p.suggestions.length > 0 && (
        <div className="care-suggest">
          <div className="care-sub">{t("From prescriptions: no reminder yet")}</div>
          {p.suggestions.map((s) => (
            <div key={s.prescription_item_id} className="suggest-row">
              <span><b>{s.medicine}</b>{s.dose && ` · ${s.dose}`} <small className="muted">{s.frequency} · {t("prescribed {date}", { date: fmt(s.prescribed_on) })}</small></span>
              <button className="btn sm" onClick={() => setForm({ medicine_name: s.medicine, dose: s.dose || "", times: s.times, instructions: s.instructions || "",
                end_date: s.end_date || "", prescription_item_id: s.prescription_item_id })}>{t("Set reminder")}</button>
            </div>
          ))}
        </div>
      )}
      {p.reminders.length > 0 && (
        <details className="care-all">
          <summary>{t("All reminders ({n})", { n: p.reminders.length })}</summary>
          <ul className="grant-list">{p.reminders.map((r) => (
            <li key={r.id}><div className="grant-main"><b>{r.medicine}</b>{r.dose && ` · ${r.dose}`}
              <div className="muted small">{r.times.map(hhmm).join(", ")}{r.instructions && ` · ${r.instructions}`}{r.end_date && ` · ${t("until {date}", { date: fmt(r.end_date) })}`}</div></div>
              <div className="row grant-acts">
                <button className="btn sm ghost" onClick={() => setForm({ id: r.id, medicine_name: r.medicine, dose: r.dose || "", times: r.times, instructions: r.instructions || "", end_date: r.end_date || "" })}>{t("Edit")}</button>
                <button className="btn sm ghost danger-text" onClick={() => stop(r)}>{t("Stop")}</button></div></li>
          ))}</ul>
        </details>
      )}
      <div className="fp-note"><Icon name="bell" size={18} /><span>{me ? t("If a dose isn't marked within an hour, you get a notification.")
        : t("You get a notification if a dose isn't marked within an hour. Everyone who looks after {name} is told too.", { name: p.first_name })}</span></div>
      {form && <ReminderForm person={p} start={form.medicine_name !== undefined || form.id ? { times: ["08:00"], ...form } : null}
        onClose={() => setForm(null)} onDone={() => { setForm(null); reload(); }} />}
    </section>
  );
}

function Glance({ s }) {
  const me = s.relation === "You";
  return (
    <section className="card fp-glance" aria-labelledby={`fg-${s.citizen_id}`}>
      <h2 id={`fg-${s.citizen_id}`}>{me ? t("Me at a glance") : t("{name} at a glance", { name: s.first_name })}</h2>
      <small className="muted">{t("What a doctor needs first")}</small>
      <div className="fg-boxes">
        <div className="fg-box"><small>{t("Blood group")}</small><b className="big">{s.blood_group || "—"}</b></div>
        <div className="fg-box"><small>{t("Allergies")}</small><b>{s.allergies.length ? s.allergies.map((a) => a.allergen + (a.severity ? ` · ${t(a.severity)}` : "")).join(", ") : t("None recorded")}</b></div>
      </div>
      <div className="lbl">{t("Conditions")}</div>
      {s.conditions.length ? <div className="chips">{s.conditions.map((c) => <span key={c}>{c}</span>)}</div> : <p className="muted small">{t("None recorded")}</p>}
      {!s.medicines && s.scope !== "full" && <p className="muted small">{s.scope === "emergency" ? t("Shared with you: emergency details only") : t("Shared with you: summary")}</p>}
      <div className="lbl">{t("Emergency contacts")}</div>
      {s.emergency_contacts.length ? s.emergency_contacts.slice(0, 3).map((e, i) => (
        <div key={i} className="fg-contact"><span>{e.name}{e.relationship ? ` (${t(e.relationship)})` : ""}</span>
          {e.mobile && <a href={`tel:${e.mobile}`}>{e.mobile.replace(/(\d{5})(\d{5})/, "$1 $2")}</a>}</div>
      )) : <p className="muted small">{t("None added")}</p>}
      <div className="fg-donor muted small">{t("Organ donor")}: {s.organ_donor ? t("Yes") : t("No")}</div>
    </section>
  );
}

// Group the schedule by the age it is given at, for the timeline.
function ageLabel(dob, due) {
  const days = Math.round((new Date(due + "T00:00:00") - new Date(dob + "T00:00:00")) / 864e5);
  if (days <= 16) return t("Birth");
  if (days < 120) return t("{n} weeks", { n: Math.round(days / 7) });
  if (days < 730) return t("{n} months", { n: Math.round(days / 30.44) });
  return t("{n} years", { n: Math.round(days / 365.25) });
}

function VaccineTimeline({ c, reload }) {
  const [given, setGiven] = useState(null);
  const groups = [];
  for (const v of c.plan.filter((x) => x.status !== "optional")) {
    const label = ageLabel(c.dob, v.due_date);
    const g = groups.find((x) => x.label === label) || (groups.push({ label, items: [] }), groups[groups.length - 1]);
    g.items.push(v);
  }
  const state = (g) => (g.items.every((v) => v.status === "done") ? "done"
    : g.items.some((v) => v.status === "overdue") ? "overdue"
      : g.items.some((v) => ["due", "soon"].includes(v.status)) ? "now"
        : g.items.every((v) => ["done", "missed"].includes(v.status)) ? "missed" : "later");
  const total = c.plan.filter((v) => v.status !== "optional").length;
  const doneN = c.counts.done;
  const reached = groups.reduce((n, g, i) => (state(g) !== "later" ? i : n), 0);
  const next = c.plan.find((v) => ["overdue", "due", "soon"].includes(v.status));
  return (
    <section className="card fp-vax span3" aria-labelledby={`fv-${c.citizen_id}`}>
      <div className="fp-head">
        <div className="fp-title"><h2 id={`fv-${c.citizen_id}`}>{t("{name}'s vaccines", { name: c.first_name })}</h2>
          <small className="muted">{[relLabel(c), t("{n} yrs", { n: c.age }), t("India's national schedule"), t("{done} of {total} given", { done: doneN, total })].join(" · ")}</small></div>
        {next && <button className="btn" onClick={() => setGiven(next)}>{t("Mark {vaccine} given", { vaccine: t(next.vaccine) })}</button>}
      </div>
      <div className="vt-scroll"><div className="vt" style={{ "--cols": groups.length }}>
        <div className="vt-line" /><div className="vt-fill" style={{ width: `calc((100% - 100% / var(--cols)) * ${groups.length > 1 ? reached / (groups.length - 1) : 0})` }} />
        {groups.map((g) => {
          const st = state(g);
          const soon = g.items.find((v) => ["overdue", "due", "soon"].includes(v.status));
          return (
            <div key={g.label} className={`vt-step ${st}`}>
              <span className="vt-dot">{st === "done" ? "✓" : st === "now" && soon?.days != null && soon.status === "soon" ? t("{n}d", { n: soon.days }) : st === "overdue" ? "!" : ""}</span>
              <b>{g.label}</b>
              <small>{[...new Set(g.items.map((v) => t(v.vaccine).replace(/\s*\(.*\)$/, "").replace(/\s+\d$/, "")))].slice(0, 3).join(", ")}</small>
              {soon && <small className="vt-when">{soon.status === "overdue" ? t("Overdue") : t("Due {date}", { date: fmt(soon.due_date) })}</small>}
            </div>
          );
        })}
      </div></div>
      <details className="care-all"><summary>{t("Every vaccine ({n})", { n: c.plan.length })}</summary>
        <ul className="vax-list">{c.plan.map((v) => (
          <li key={v.code} className={`vax ${v.status}`}>
            <span className="vax-main"><b>{t(v.vaccine)}</b>
              <small className="muted">{v.status === "done" && v.given_on ? t("Given {date}", { date: fmt(v.given_on) })
                : v.status === "soon" ? t("Due {date} · in {n} days", { date: fmt(v.due_date), n: v.days }) : t("Due {date}", { date: fmt(v.due_date) })}{v.note && ` · ${t(v.note)}`}</small></span>
            <span className={`badge ${VAX[v.status][0]}`}>{t(VAX[v.status][1])}</span>
            {v.status !== "done" && <button className="btn sm ghost" onClick={() => setGiven(v)}>{t("Mark given")}</button>}
          </li>
        ))}</ul>
      </details>
      <p className="muted small">{t("Based on India's Universal Immunisation Programme. You get a notification a week before each vaccine is due. Your doctor may advise a different plan.")}</p>
      {given && <GivenForm child={c} v={given} onClose={() => setGiven(null)} onDone={() => { setGiven(null); reload(); window.dispatchEvent(new Event("cmb:counts")); }} />}
    </section>
  );
}

// Everything about one person on the Family page.
export function FamilyPerson({ s, med, vax }) {
  const m = med.data?.people.find((x) => x.citizen_id === s.citizen_id);
  const v = vax.data?.children.find((x) => x.citizen_id === s.citizen_id);
  const quiet = m && !m.today.length && !m.suggestions.length && !m.reminders.length;
  return (
    <div className="fp-grid">
      {v && quiet && <VaccineTimeline c={v} reload={vax.reload} />}
      {m ? <PillBox p={m} reload={med.reload} /> : s.medicines?.length ? (
        <section className="card span2"><h2 className="fp-h">{t("{name}'s medicines", { name: s.first_name })}</h2>
          <ul className="med-list">{s.medicines.map((x, i) => <li key={i}><span className={`med-dot c${i % 4}`} /><div><b>{x.medicine}{x.dose ? ` ${x.dose}` : ""}</b></div>
            <span className="med-when">{x.times.map(hhmm).join(" · ")}</span></li>)}</ul></section>
      ) : null}
      <Glance s={s} />
      {v && !quiet && <VaccineTimeline c={v} reload={vax.reload} />}
    </div>
  );
}

// Who on the Family page needs attention first.
export function attentionOf(s, med, vax) {
  const m = med.data?.people.find((x) => x.citizen_id === s.citizen_id);
  const missed = (m?.today || []).filter((d) => d.status === "missed" || d.status === "due").length;
  const v = (vax.data?.children.find((x) => x.citizen_id === s.citizen_id)?.plan || []).some((x) => ["overdue", "due", "soon"].includes(x.status));
  return { missed, vax: v };
}
