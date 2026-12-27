// The doctor's consultation: what matters about the patient on the left, the whole
// visit on the right, saved in one go with "Finish visit".
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { t, locale } from "../i18n";
import { Icon, Modal, PageLoader, toast } from "../components";

const DOSES = ["1-0-0", "0-0-1", "1-0-1", "1-1-1", "0-1-0"];
const DAYS = ["3 days", "5 days", "7 days", "15 days", "30 days", "90 days"];
const WHEN = ["After food", "Before food"];
const TESTS = ["CBC", "HbA1c", "Blood sugar (fasting)", "Lipid profile", "Kidney function", "Liver function", "Thyroid (TSH)",
  "Urine routine", "ECG", "X-ray chest", "Ultrasound abdomen"];
const BACK = [["1 week", 7], ["2 weeks", 14], ["1 month", 30], ["3 months", 90]];
const COMMON = ["Paracetamol", "Amlodipine", "Telmisartan", "Metformin", "Glimepiride", "Atorvastatin", "Rosuvastatin", "Aspirin",
  "Pantoprazole", "Omeprazole", "Amoxicillin", "Azithromycin", "Cefixime", "Ciprofloxacin", "Co-trimoxazole", "Ibuprofen",
  "Diclofenac", "Cetirizine", "Levocetirizine", "Montelukast", "Salbutamol inhaler", "Vitamin D3", "Calcium", "Iron + folic acid",
  "Ondansetron", "Domperidone", "ORS", "Losartan", "Metoprolol", "Insulin glargine"];

// Medicine groups that clash with common allergies (the server checks again when saving).
const GROUPS = [
  [["sulfa", "sulpha", "sulfonamide"], ["co-trimoxazole", "cotrimoxazole", "sulfamethoxazole", "septran", "bactrim", "sulfasalazine"], "a sulfa drug"],
  [["penicillin", "amoxicillin", "beta-lactam"], ["penicillin", "amoxicillin", "amoxycillin", "ampicillin", "augmentin", "amoxiclav", "cloxacillin"], "a penicillin"],
  [["cephalosporin"], ["cefixime", "cefuroxime", "ceftriaxone", "cefpodoxime", "cephalexin", "cefalexin", "cefadroxil"], "a cephalosporin"],
  [["nsaid", "aspirin", "ibuprofen", "diclofenac"], ["aspirin", "ibuprofen", "diclofenac", "naproxen", "ketorolac", "mefenamic", "aceclofenac", "etoricoxib"], "an NSAID painkiller"],
  [["macrolide", "erythromycin", "azithromycin"], ["azithromycin", "erythromycin", "clarithromycin"], "a macrolide"],
  [["quinolone"], ["ciprofloxacin", "levofloxacin", "ofloxacin", "norfloxacin"], "a quinolone"],
];
function clash(name, allergies) {
  const med = (name || "").toLowerCase().trim();
  if (!med) return null;
  for (const a of allergies) {
    const al = (a.allergen || "").toLowerCase();
    if (al && (med.includes(al) || al.includes(med.split(" ")[0]) && med.split(" ")[0].length > 3)) return { a, group: null };
    for (const [names, members, group] of GROUPS) {
      if (names.some((n) => al.includes(n)) && members.some((m) => med.includes(m))) return { a, group };
    }
  }
  return null;
}

const WORDS = { "once daily": "1-0-0", "once a day": "1-0-0", "twice daily": "1-0-1", "twice a day": "1-0-1", "thrice daily": "1-1-1",
  "three times daily": "1-1-1", "three times a day": "1-1-1", "at night": "0-0-1", "at bedtime": "0-0-1", od: "1-0-0", bd: "1-0-1", tds: "1-1-1", hs: "0-0-1" };
const toCode = (f) => WORDS[(f || "").trim().toLowerCase()] || f || "";
const blank = () => ({ medicine_name: "", dosage: "", frequency: "", duration: "", instructions: "" });
const plusDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
const initials = (s) => (s || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();

// Flags a reading outside the usual range.
function flag(k, v, v2) {
  const n = Number(v);
  if (v === "" || v == null || Number.isNaN(n)) return null;
  if (k === "bp") { const d = Number(v2); return n >= 140 || d >= 90 ? "High" : n < 90 ? "Low" : null; }
  if (k === "pulse") return n > 100 ? "High" : n < 50 ? "Low" : null;
  if (k === "sugar") return n >= 126 ? "High" : n < 70 ? "Low" : null;
  if (k === "spo2") return n < 94 ? "Low" : null;
  if (k === "temp") return n >= 100.4 ? "Fever" : null;
  return null;
}

export function Consult() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const appt = params.get("appt");
  const nav = useNavigate();
  const { session } = useAuth();
  const canPrescribe = ["doctor", "hospital_admin"].includes(session?.role);
  const q = useData(`/hospitals/patients/${id}`);
  const queue = useData(`/hospitals/appointments?mine=true`);
  const key = `cmb_consult_${id}_${appt || "x"}`;
  const [f, setF] = useState(() => {
    try { const saved = JSON.parse(localStorage.getItem(key) || "null"); if (saved) return saved; } catch { /* new form */ }
    return { complaint: "", diagnosis: "", bp: "", pulse: "", sugar: "", weight: "", spo2: "", temp: "", meds: [], tests: [], other: "", back: null, advice: "" };
  });
  const [restored] = useState(() => !!localStorage.getItem(key));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [serverClash, setServerClash] = useState(null);
  const started = useRef(new Date());
  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  useEffect(() => { localStorage.setItem(key, JSON.stringify(f)); }, [f, key]);

  const d = q.data;
  const allergies = d?.allergies || [];
  const current = useMemo(() => {
    // Medicines from the last six months, newest prescription first, one line per medicine.
    const cut = Date.now() - 183 * 864e5, seen = new Set(), out = [];
    for (const rx of [...(d?.prescriptions || [])].sort((a, b) => (a.prescription_date < b.prescription_date ? 1 : -1))) {
      if (new Date(rx.prescription_date) < cut) continue;
      for (const it of rx.items || []) {
        const k = it.medicine_name.toLowerCase();
        if (!seen.has(k)) { seen.add(k); out.push(it); }
      }
    }
    return out;
  }, [d]);
  const conditions = (d?.diseases || []).filter((x) => !["resolved", "cured"].includes((x.status || "").toLowerCase()));
  const lastVitals = d?.vitals?.[0];
  const waiting = (queue.data || []).filter((a) => a.status === "waiting" && a.id !== appt);
  const next = waiting[0];

  const setMed = (i, patch) => set({ meds: f.meds.map((m, k) => (k === i ? { ...m, ...patch } : m)) });
  const removeMed = (i) => {
    const gone = f.meds[i];
    set({ meds: f.meds.filter((_, k) => k !== i) });
    toast(t("Removed {name}", { name: gone.medicine_name || t("medicine") }), { undo: () => setF((x) => ({ ...x, meds: [...x.meds.slice(0, i), gone, ...x.meds.slice(i)] })) });
  };
  const repeat = () => {
    const have = new Set(f.meds.map((m) => m.medicine_name.toLowerCase()));
    const add = current.filter((m) => !have.has(m.medicine_name.toLowerCase()))
      .map((m) => ({ medicine_name: m.medicine_name, dosage: m.dosage || "", frequency: toCode(m.frequency), duration: m.duration || "30 days", instructions: m.instructions || "" }));
    set({ meds: [...f.meds, ...add] });
    toast(add.length ? t("Added {n} current medicines", { n: add.length }) : t("They are already on the list"));
  };
  const toggleTest = (x) => set({ tests: f.tests.includes(x) ? f.tests.filter((y) => y !== x) : [...f.tests, x] });
  const addCondition = (name) => set({ diagnosis: f.diagnosis.toLowerCase().includes(name.toLowerCase()) ? f.diagnosis : (f.diagnosis ? `${f.diagnosis}, ${name}` : name) });

  const finish = async (print, override = false) => {
    setErr(""); setBusy(true);
    const [sys, dia] = String(f.bp).split(/[/\s]+/).map((x) => (x ? Number(x) : null));
    const num = (v) => (v === "" || v == null ? null : Number(v));
    const body = {
      citizen_id: id, appointment_id: appt || null, complaint: f.complaint, diagnosis: f.diagnosis,
      vitals: { bp_systolic: sys || null, bp_diastolic: dia || null, pulse: num(f.pulse), blood_sugar: num(f.sugar),
        sugar_type: f.sugar ? "fasting" : null, weight_kg: num(f.weight), spo2: num(f.spo2), temperature_f: num(f.temp) },
      medicines: canPrescribe ? f.meds.filter((m) => m.medicine_name.trim()) : [],
      tests: [...f.tests, ...f.other.split(",").map((x) => x.trim()).filter(Boolean)],
      advice: f.advice, follow_up_date: f.back ? plusDays(f.back) : null, allergy_checked: override,
    };
    try {
      const r = await api.post("/visits/consult", body, true, { label: t("Visit: {name}", { name: d.profile.first_name }) });
      localStorage.removeItem(key);
      if (print && r?.visit_id) window.open(`/print/visit/${r.visit_id}`, "_blank", "noopener");
      toast(t("Visit saved for {name}", { name: d.profile.first_name }));
      if (next) {
        await api.post(`/hospitals/appointments/${next.id}/status`, { action: "start" }).catch(() => {});
        nav(`/h/consult/${next.patient.citizen_id}?appt=${next.id}`, { replace: true });
      } else nav(appt ? "/h/appointments" : `/h/patients/${id}`);
    } catch (e) {
      if (e.status === 409 && e.data?.allergy_clashes) setServerClash(e.data.allergy_clashes);
      else setErr(e.message);
    } finally { setBusy(false); }
  };
  useEffect(() => {
    const k = (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); if (!busy) finish(true); } };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  });

  if (!d) return q.error ? <div className="error">{q.error}</div> : <PageLoader />;
  const p = d.profile;
  const name = `${p.first_name} ${p.last_name || ""}`.trim();
  const live = f.meds.map((m) => clash(m.medicine_name, allergies));
  const fullAccess = d.access?.full_access;

  return (
    <div className="cs">
      <div className="cs-top">
        <span className="cs-live"><span className="dot" />{appt ? t("In consult · started {time}", { time: started.current.toLocaleTimeString(locale(), { hour: "numeric", minute: "2-digit" }) }) : t("Writing up a visit")}</span>
        <span className="cs-next">{next ? <>{t("Next")}: <b>{next.patient?.name}</b> · {t("token {n}", { n: next.token_number })} · {t("{n} waiting", { n: waiting.length })}</> : t("No one else waiting")}</span>
      </div>
      <div className="cs-grid">
        <aside className="cs-side">
          <div className="card cs-who">
            {d.photo ? <img src={d.photo} alt="" className="cs-av" /> : <span className="cs-av">{initials(name)}</span>}
            <div><b>{name}</b>
              <small>{[d.age != null && t("{n} yrs", { n: d.age }), p.gender && t(p.gender), p.blood_group].filter(Boolean).join(" · ")}</small>
              {d.family?.looked_after_by?.length > 0 && <small>{t("Looked after by {who}", { who: d.family.looked_after_by.map((x) => `${x.name} (${t(x.relationship)})`).join(", ") })}</small>}</div>
          </div>
          {allergies.length ? (
            <div className="cs-allergy"><small>{t("Allergy")}</small>
              {allergies.map((a, i) => <b key={i}>{a.allergen}{a.severity ? ` · ${t(a.severity)}` : ""}</b>)}</div>
          ) : (
            <div className="card cs-box"><small className="lbl">{t("Allergies")}</small>
              <p className="muted small">{fullAccess || d.access?.scope === "emergency" ? t("None recorded.") : t("Hidden until the patient shares their records. Ask before you prescribe.")}</p></div>
          )}
          <div className="card cs-box"><small className="lbl">{t("Conditions")}</small>
            {conditions.length ? <div className="chips">{conditions.map((c) => <span key={c.id}>{c.disease_name}</span>)}</div> : <p className="muted small">{t("None recorded.")}</p>}</div>
          <div className="card cs-box"><small className="lbl">{t("Taking now")}</small>
            {current.length ? current.map((m, i) => <div key={i} className="cs-cur"><span><b>{m.medicine_name}</b> {m.dosage}</span><code>{toCode(m.frequency)}</code></div>)
              : <p className="muted small">{t("No medicines in the last six months.")}</p>}</div>
          {lastVitals && <div className="card cs-box"><small className="lbl">{t("Last vitals")}</small>
            <p className="small">{[lastVitals.bp_systolic && `BP ${lastVitals.bp_systolic}/${lastVitals.bp_diastolic}`, lastVitals.pulse && `${t("Pulse")} ${lastVitals.pulse}`, lastVitals.blood_sugar && `${t("Sugar")} ${lastVitals.blood_sugar}`].filter(Boolean).join(" · ")}
              <br /><span className="muted">{new Date(lastVitals.recorded_at).toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" })}</span></p></div>}
          <div className="card cs-box"><small className="lbl">{t("History")}</small>
            <Link to={`/h/patients/${id}`} target="_blank" rel="noopener">{t("All visits, reports and scans")} ↗</Link>
            <p className="muted small">{t("Opens in a new tab, so nothing you typed is lost.")}</p>
            {!fullAccess && d.access?.hidden_records > 0 && <p className="small warn-t">{t("{n} records from other hospitals are hidden until the patient shares them.", { n: d.access.hidden_records })}</p>}</div>
        </aside>

        <div className="card cs-form">
          {restored && <div className="cs-restored"><Icon name="undo" size={16} />{t("We kept what you typed before.")}
            <button className="linkish" onClick={() => { localStorage.removeItem(key); window.location.reload(); }}>{t("Start again")}</button></div>}
          <label className="cs-l" htmlFor="cs-c">{t("What brings them in")}</label>
          <textarea id="cs-c" rows={2} value={f.complaint} onChange={(e) => set({ complaint: e.target.value })} placeholder={t("e.g. Dizzy in the mornings for a week")} autoFocus />

          <div className="cs-l">{t("Vitals")}</div>
          <div className="cs-vitals">
            {[["bp", "BP", "120/80", "text"], ["pulse", "Pulse", "72"], ["sugar", "Sugar (fasting)", "100"], ["weight", "Weight (kg)", "60"], ["spo2", "SpO₂ (%)", "98"], ["temp", "Temp (°F)", "98.6"]].map(([k, label, ph, type]) => {
              const [a, b] = k === "bp" ? String(f.bp).split("/") : [f[k]];
              const fl = flag(k, a, b);
              return (
                <label key={k} className={fl ? "flagged" : ""}><span>{t(label)}</span>
                  <input value={f[k]} inputMode={type === "text" ? "numeric" : "decimal"} placeholder={ph} onChange={(e) => set({ [k]: e.target.value.replace(k === "bp" ? /[^0-9/]/g : /[^0-9.]/g, "") })} />
                  {fl && <em>{t(fl)}</em>}</label>
              );
            })}
          </div>

          <label className="cs-l" htmlFor="cs-d">{t("Diagnosis")}</label>
          <input id="cs-d" value={f.diagnosis} onChange={(e) => set({ diagnosis: e.target.value })} placeholder={t("e.g. Hypertension, poorly controlled")} />
          {conditions.length > 0 && <div className="cs-chips small"><span className="muted">{t("Their conditions")}:</span>
            {conditions.map((c) => <button type="button" key={c.id} className="chip" onClick={() => addCondition(c.disease_name)}>+ {c.disease_name}</button>)}</div>}

          <div className="cs-row">
            <div className="cs-l">{t("Medicines")}</div>
            {canPrescribe && <div className="row">
              {current.length > 0 && <button type="button" className="btn sm soft" onClick={repeat}><Icon name="repeat" size={15} />{t("Repeat current medicines")}</button>}
              <button type="button" className="btn sm ghost" onClick={() => set({ meds: [...f.meds, blank()] })}><Icon name="plus" size={15} />{t("Add medicine")}</button>
            </div>}
          </div>
          {!canPrescribe && <p className="muted small">{t("Only doctors prescribe. The doctor adds medicines.")}</p>}
          {canPrescribe && !f.meds.length && <button type="button" className="cs-empty-med" onClick={() => set({ meds: [blank()] })}>{t("No medicines yet. Add one, or repeat what they take now.")}</button>}
          <datalist id="cs-meds">{COMMON.map((m) => <option key={m} value={m} />)}</datalist>
          {canPrescribe && f.meds.map((m, i) => {
            const c = live[i];
            return (
              <div key={i} className={`cs-med ${c ? "bad" : ""}`}>
                <div className="cs-med-top">
                  <input list="cs-meds" className="cs-mname" value={m.medicine_name} placeholder={t("Medicine")} aria-label={t("Medicine")} onChange={(e) => setMed(i, { medicine_name: e.target.value })} autoFocus={!m.medicine_name} />
                  <input className="cs-mdose" value={m.dosage} placeholder={t("Strength")} aria-label={t("Strength")} onChange={(e) => setMed(i, { dosage: e.target.value })} />
                  <button type="button" className="icon-x" aria-label={t("Remove {name}", { name: m.medicine_name || t("medicine") })} onClick={() => removeMed(i)}><Icon name="x" size={16} /></button>
                </div>
                <div className="cs-chips">
                  {DOSES.map((x) => <button type="button" key={x} className={`chip mono ${m.frequency === x ? "on" : ""}`} aria-pressed={m.frequency === x} onClick={() => setMed(i, { frequency: x })}>{x}</button>)}
                  <span className="sep" />
                  {DAYS.map((x) => <button type="button" key={x} className={`chip ${m.duration === x ? "on" : ""}`} aria-pressed={m.duration === x} onClick={() => setMed(i, { duration: x })}>{x.replace(" days", "d")}</button>)}
                  <span className="sep" />
                  {WHEN.map((x) => <button type="button" key={x} className={`chip ${m.instructions === x ? "on" : ""}`} aria-pressed={m.instructions === x} onClick={() => setMed(i, { instructions: m.instructions === x ? "" : x })}>{t(x)}</button>)}
                </div>
                {c && <div className="cs-warn" role="alert"><Icon name="warn" size={17} />
                  <span>{c.group ? t("{med} is {group}. {name} is allergic to {allergen}.", { med: m.medicine_name, group: t(c.group), name: p.first_name, allergen: c.a.allergen }) : t("{name} is allergic to {allergen}.", { name: p.first_name, allergen: c.a.allergen })}{c.a.severity ? ` (${t(c.a.severity)})` : ""}</span>
                  <button type="button" className="btn sm danger" onClick={() => removeMed(i)}>{t("Remove")}</button></div>}
              </div>
            );
          })}

          <div className="cs-two">
            <div><div className="cs-l">{t("Tests")}</div>
              <div className="cs-chips">{TESTS.map((x) => <button type="button" key={x} className={`chip ${f.tests.includes(x) ? "on" : ""}`} aria-pressed={f.tests.includes(x)} onClick={() => toggleTest(x)}>{t(x)}</button>)}</div>
              <input className="cs-other" value={f.other} onChange={(e) => set({ other: e.target.value })} placeholder={t("Other tests, separated by commas")} /></div>
            <div><div className="cs-l">{t("Come back in")}</div>
              <div className="cs-chips">{BACK.map(([label, n]) => <button type="button" key={n} className={`chip ${f.back === n ? "on" : ""}`} aria-pressed={f.back === n} onClick={() => set({ back: f.back === n ? null : n })}>{t(label)}</button>)}</div>
              {f.back && <p className="muted small">{t("On {date}. They get a reminder.", { date: new Date(plusDays(f.back)).toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" }) })}</p>}</div>
          </div>

          <label className="cs-l" htmlFor="cs-a">{t("Advice")}</label>
          <textarea id="cs-a" rows={2} value={f.advice} onChange={(e) => set({ advice: e.target.value })} placeholder={t("e.g. Less salt. Check BP at home every morning.")} />
          {err && <div className="error">{err}</div>}
        </div>
      </div>

      <div className="cs-bar">
        <span className="muted small">{t("Finish visit saves the note, vitals, prescription, tests and follow-up together.")} <kbd>Ctrl</kbd>+<kbd>Enter</kbd></span>
        <span className="cs-saved small"><Icon name="check" size={14} />{t("Draft kept on this device")}</span>
        <button className="btn ghost" disabled={busy} onClick={() => finish(false)}>{t("Finish without printing")}</button>
        <button className="btn" disabled={busy} onClick={() => finish(true)}>{busy ? t("Saving…") : next ? t("Finish, print and call {name}", { name: next.patient?.name?.split(" ")[0] }) : t("Finish visit and print")}</button>
      </div>

      {serverClash && (
        <Modal title={t("Allergy warning")} onClose={() => setServerClash(null)}>
          {serverClash.map((c, i) => <p key={i}>{t("{med} may clash with {name}'s {allergen} allergy.", { med: c.medicine, name: p.first_name, allergen: c.allergen })}</p>)}
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn ghost" onClick={() => setServerClash(null)}>{t("Go back and change it")}</button>
            <button className="btn danger" onClick={() => { setServerClash(null); finish(true, true); }}>{t("I checked. Prescribe anyway")}</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
