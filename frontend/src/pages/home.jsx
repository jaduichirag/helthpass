// The patient's home screen: what needs them today (their own and their family's
// medicines, children's vaccines, access requests), their health card, and the
// essentials at a glance.
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useData } from "../hooks";
import { t, locale } from "../i18n";
import { PageTitle, PageLoader, Modal, BrandMark, SetupLine, Icon, refreshCounts } from "../components";
import { MyCarers, Avatar } from "./family";
import { GivenForm, hhmm } from "./familycare";
import { inr } from "./billing";
import { LabResults } from "./lab";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? t("Good morning") : h < 17 ? t("Good afternoon") : t("Good evening");
}
const when = (v) => new Date(String(v).match(/Z|[+-]\d\d:\d\d$/) ? v : `${v}Z`);
const day = (iso) => new Date(iso + "T00:00:00").toLocaleDateString(locale(), { day: "numeric", month: "long" });
const shortDate = (v) => new Date(v).toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" });

const KIND = {
  visit: ["visit", "Visit", "blue"], prescription: ["pill", "Prescription", "teal"], surgery: ["care", "Surgery", "violet"],
  report: ["flask", "Report", "green"], diagnosis: ["alert", "Diagnosis", "red"], certificate: ["cert", "Certificate", "green"],
  vaccination: ["syringe", "Vaccination", "amber"], document: ["records", "Document", "amber"], vitals: ["care", "Vitals", "blue"],
  admission: ["bed", "Admission", "violet"], discharge: ["bed", "Discharge", "violet"], referral: ["share", "Referral", "blue"],
  scan: ["scan", "Scan", "blue"],
};

// One thing that needs the patient, with its own buttons.
function Need({ tone, icon, who, title, sub, children }) {
  return (
    <li className={`need ${tone}`}>
      {who ? <Avatar name={who} size={42} /> : <span className="need-ico"><Icon name={icon} size={20} /></span>}
      <div className="need-main"><b>{title}</b>{sub && <small>{sub}</small>}</div>
      {children && <div className="need-acts">{children}</div>}
    </li>
  );
}

function HealthCardModal({ d, qr, onClose }) {
  return (
    <Modal title={t("My health card")} onClose={onClose}>
      <div className="card-modal">
        {qr ? <img src={qr} alt={t("CareMyBit QR code")} /> : <PageLoader />}
        <b>{d.profile.name}</b>
        <span className="mono">{d.profile.healthpass_id}</span>
        <p className="muted small">{t("Show this at any hospital. Staff scan it to find you; they still need your approval to see your records.")}</p>
        <button className="btn btn-block" onClick={() => api.download("/citizens/health-card", "HealthCard.pdf")}><Icon name="download" size={17} />{t("Download card (PDF)")}</button>
      </div>
    </Modal>
  );
}

// The bill so far for a stay, and what insurance may pay of it.
function StayBill({ b, done = false }) {
  const ins = b.insurer;
  return (
    <div className="stay-bill">
      {(ins || b.paid > 0) && <div><small>{t(done ? "Bill" : "Bill so far")}</small><b>{inr(b.total)}</b>{b.paid > 0 && <small>{t("{amount} paid", { amount: inr(b.paid) })}</small>}</div>}
      {ins && <div><small>{t(ins.settled ? "{insurer} paid" : "{insurer} may pay", { insurer: ins.name })}</small><b>{ins.settled ? "" : "≈ "}{inr(ins.pays)}</b></div>}
      <div className="you"><small>{t(ins ? (ins.settled ? "Your share" : "You may pay") : b.paid > 0 ? "Still to pay" : done ? "Bill to pay" : "Bill so far")}</small><b>{ins && !ins.settled ? "≈ " : ""}{inr(ins ? ins.you_pay : b.due)}</b></div>
      {ins ? <Link to={`/insurance/claims/${ins.claim_id}`} className="stay-link">{t("How this is worked out")}</Link>
        : <Link to="/history?type=Bills" className="stay-link">{t("See bill")}</Link>}
    </div>
  );
}

// Just home from hospital: medicines, follow-up, advice and when to come back at once.
const seenKey = (id) => `cmb_dis_${id}`;
// A new lab report: what's outside the usual range, explained, with a link to every result.
function LabCard({ r }) {
  const key = "cmb_lab_" + r.id;
  const [hidden, setHidden] = useState(() => localStorage.getItem(key) === "1");
  if (hidden) return null;
  const me = r.relation === "You";
  const date = new Date(r.date).toLocaleDateString(locale(), { day: "numeric", month: "short" });
  return (
    <section className={"card lab-card " + (r.off ? "warn" : "ok")} aria-label={t("Lab report")}>
      <div className="lab-chead">
        <span className="lab-ico"><Icon name="flask" size={22} /></span>
        <div><h2>{me ? t("Your {test} report is ready", { test: r.type }) : t("{name}'s {test} report is ready", { name: r.name, test: r.type })}</h2>
          <p className="muted small">{[r.hospital, date].filter(Boolean).join(" · ")}</p></div>
        <button className="linkish small" onClick={() => { localStorage.setItem(key, "1"); setHidden(true); }}>{t("Hide")}</button>
      </div>
      {r.off ? <LabResults results={r.flagged.slice(0, 3)} total={r.total} off={r.off}
        trendsTo={me ? "/lab-trends" : `/lab-trends?person=${r.citizen_id}`} /> : (
        <p className="lab-sum ok">{t("All {n} results are in the usual range", { n: r.total })}</p>
      )}
      <Link className="btn ghost sm" to={me ? `/history?ref=${r.id}` : `/family?person=${r.citizen_id}`}>
        {t("See all {n} results", { n: r.total })}</Link>
    </section>
  );
}

function DischargeCard({ d }) {
  const [hidden, setHidden] = useState(() => localStorage.getItem(seenKey(d.id)) === "1");
  if (hidden) return null;
  const who = d.relation === "You" ? t("You were discharged") : t("{name} was discharged", { name: d.name });
  const on = when(d.discharged_at).toLocaleDateString(locale(), { day: "numeric", month: "short" });
  const fu = d.follow_up_date && new Date(d.follow_up_date + "T00:00:00").toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" });
  const signs = (d.warning_signs || "").split("\n").map((x) => x.trim()).filter(Boolean);
  return (
    <section className="dis-card" aria-label={who}>
      <div className="dis-head">
        <span className="dis-ic"><Icon name="check" size={20} /></span>
        <div><b>{who}</b><small>{[d.hospital, on, d.reason, d.condition && t(d.condition)].filter(Boolean).join(" · ")}</small></div>
        <button className="linkbtn" onClick={() => { localStorage.setItem(seenKey(d.id), "1"); setHidden(true); }}>{t("Hide")}</button>
      </div>
      <div className="dis-grid">
        <div className="dis-box">
          <h3><Icon name="pill" size={17} /> {t("Medicines to take")}</h3>
          {d.medicines.length ? <ul className="dis-meds">{d.medicines.map((m, i) => <li key={i}><b>{m.name}</b>
            <small>{[m.dosage, m.frequency, m.duration && t("for {d}", { d: m.duration }), m.instructions].filter(Boolean).join(" · ")}</small></li>)}</ul>
            : <p className="muted small">{d.advice ? t("See the advice below.") : t("No medicines were added to the discharge.")}</p>}
        </div>
        <div className="dis-box">
          <h3><Icon name="calendar" size={17} /> {t("Follow-up")}</h3>
          {fu ? <p className="dis-fu"><b>{fu}</b><small>{d.follow_up_in_days === 0 ? t("Today") : d.follow_up_in_days === 1 ? t("Tomorrow") : t("In {n} days", { n: d.follow_up_in_days })}{d.doctor ? ` · ${d.doctor}` : ""}</small></p>
            : <p className="muted small">{t("No follow-up date was given.")}</p>}
          {d.advice && <><h3 className="dis-sub">{t("Advice")}</h3><p className="dis-advice">{d.advice}</p></>}
        </div>
      </div>
      <div className="dis-warn" role="note">
        <h3><Icon name="alert" size={17} /> {t("Go back to the hospital at once if")}</h3>
        <ul>{(signs.length ? signs : GENERAL_SIGNS.map((x) => t(x))).map((x) => <li key={x}>{x}</li>)}</ul>
        {!signs.length && <small>{t("General signs. The hospital didn't add any of its own.")}</small>}
        <div className="row tight">
          <a className="btn sm danger" href="tel:108">{t("Call 108 ambulance")}</a>
          {d.hospital_phone && <a className="btn sm ghost" href={`tel:${d.hospital_phone}`}>{t("Call {hospital}", { hospital: d.hospital })}</a>}
        </div>
      </div>
      <div className="dis-foot">
        {d.bill && <StayBill b={d.bill} done />}
        <Link className="btn ghost sm" to="/history">{t("Full discharge summary")}</Link>
      </div>
    </section>
  );
}
const GENERAL_SIGNS = ["Fever above 101°F (38.3°C)", "Bleeding, or pus from a wound", "Severe or growing pain", "Trouble breathing or chest pain", "Fainting or confusion"];

// In hospital right now: where to find the bed, for the patient and for family visiting.
function AdmittedCard({ a }) {
  const days = Math.max(1, Math.floor((Date.now() - when(a.admitted_at)) / 86400000) + 1);
  const place = [a.ward, a.room && t("Room {room}", { room: a.room }), a.floor && (/floor/i.test(a.floor) ? a.floor : t("Floor {floor}", { floor: a.floor }))].filter(Boolean).join(" · ");
  return (
    <section className="admit-card" aria-label={t("In hospital")}>
      <div className="admit-bed"><Icon name="bed" size={26} /><div>
        <small>{t("Bed")}</small><b>{a.bed || "—"}</b></div></div>
      <div className="admit-main">
        <span className="admit-tag">{a.relation === "You" ? t("You're admitted") : t("{name} is admitted", { name: a.name })}</span>
        <h2>{a.hospital}</h2>
        <p>{a.bed ? place || t("Ward not set") : t("Waiting for a bed. The hospital will give one soon.")}</p>
        <small>{[t("Day {n}", { n: days }), t("since {date}", { date: when(a.admitted_at).toLocaleDateString(locale(), { day: "numeric", month: "short" }) }), a.doctor, a.reason].filter(Boolean).join(" · ")}</small>
        {a.bill && <StayBill b={a.bill} />}
      </div>
      <Link className="btn ghost sm" to="/history">{t("Records")}</Link>
    </section>
  );
}

export function CitizenDashboard() {
  const [params, setParams] = useSearchParams();
  const q = useData("/citizens/dashboard");
  const qr = useData("/citizens/qr");
  const photo = useData("/citizens/photo");
  const tl = useData("/citizens/timeline");
  const access = useData("/care-access/mine");
  const ap = useData("/appointments/mine");
  const del = useData("/citizens/me/deletion");
  const med = useData("/family/care/medicines");
  const vax = useData("/family/care/vaccines");
  const sum = useData("/family/care/summary");
  const inbed = useData("/citizens/admitted");
  const home = useData("/citizens/discharged");
  const claims = useData("/insurance/claims");
  const labs = useData("/citizens/lab-reports/recent");
  const refill = useData("/citizens/refills");
  const [given, setGiven] = useState(null);
  const [err, setErr] = useState("");
  if (q.loading || q.error) return <>{q.error ? <><PageTitle title="Home" /><div className="error">{q.error}</div></> : <PageLoader />}</>;
  const d = q.data;
  const first = (d.profile.name || "").split(" ")[0];
  const showCard = params.get("card") === "1";
  const closeCard = () => setParams({}, { replace: true });

  // ---- what needs the patient today
  const people = med.data?.people || [];
  const doses = people.flatMap((p) => p.today.filter((x) => x.status === "missed" || x.status === "due").map((x) => ({ ...x, who: p })));
  const vaxNow = (vax.data?.children || []).flatMap((c) => c.plan.filter((x) => ["overdue", "due", "soon"].includes(x.status)).map((x) => ({ ...x, who: c })));
  const pending = (access.data || []).filter((g) => g.status === "pending" && g.method === "app");
  const toAllow = (claims.data || []).filter((c) => c.status === "consent" && !c.consent_at);
  const allowClaim = async (c, allow) => {
    setErr("");
    try { await api.post(`/insurance/claims/${c.id}/consent`, { allow }); claims.reload(); refreshCounts(); }
    catch (e) { setErr(e.message); }
  };
  const withAccess = (access.data || []).filter((g) => g.status === "active");
  const mark = async (x, status) => {
    setErr("");
    try { await api.post(`/family/care/medicines/${x.reminder_id}/dose`, { slot: x.slot, status }); med.reload(); refreshCounts(); }
    catch (e) { setErr(e.message); }
  };
  const upcoming = (ap.data?.appointments || []).filter((a) => ["scheduled", "waiting", "in_consultation"].includes(a.status)
    && when(a.scheduled_at) > Date.now() - 12 * 3600e3).sort((a, b) => when(a.scheduled_at) - when(b.scheduled_at));
  const followUps = ap.data?.follow_ups || [];
  const cancel = async (a) => {
    if (!window.confirm(t("Cancel this appointment? The hospital is told."))) return;
    try { await api.post(`/appointments/mine/${a.id}/cancel`, {}); ap.reload(); } catch (e) { setErr(e.message); }
  };
  // Medicines from one prescription that run out together are one reminder.
  const refills = Object.values((refill.data || []).reduce((g, x) => {
    const k = `${x.citizen_id}|${x.prescription_id}|${x.runs_out}`;
    (g[k] = g[k] || { ...x, key: k, meds: [] }).meds.push(x);
    return g;
  }, {}));
  const answerRefill = async (g, action) => {
    setErr("");
    try { for (const x of g.meds) await api.post(`/citizens/refills/${x.item_id}`, { action }); refill.reload(); refreshCounts(); }
    catch (e) { setErr(e.message); }
  };
  const refillTitle = (g) => {
    const n = g.days_left, me = g.relation === "You";
    const k = n < 0 ? "ran out" : n === 0 ? "last day today" : n === 1 ? "1 day left" : "{n} days left";
    const what = g.meds.length > 1 ? t("{n} medicines", { n: g.meds.length }) : g.medicine;
    return me ? t("Your {medicine}: " + k, { medicine: what, n }) : t("{name}'s {medicine}: " + k, { name: g.name, medicine: what, n });
  };
  const refillSub = (g) => g.meds.length > 1 ? g.meds.map((m) => [m.medicine, m.dosage].filter(Boolean).join(" ")).join(", ")
    : [[g.dosage, g.frequency].filter(Boolean).join(" · "), t("{n}-day supply from {date}", { n: g.supply_days, date: day(g.prescribed_on) })].filter(Boolean).join(" · ");
  const needCount = refills.length + doses.length + vaxNow.filter((x) => x.status !== "soon" || x.days <= 7).length + pending.length + toAllow.length + (d.emergency_profile_complete ? 0 : 1);
  const whoName = (p) => (p.relation === "You" ? t("You") : p.first_name);
  const doseTitle = (x) => (x.who.relation === "You"
    ? (x.status === "missed" ? t("You missed {medicine}", { medicine: [x.medicine, x.dose].filter(Boolean).join(" ") }) : t("Time for {medicine}", { medicine: [x.medicine, x.dose].filter(Boolean).join(" ") }))
    : (x.status === "missed" ? t("{name} missed {medicine}", { name: x.who.first_name, medicine: [x.medicine, x.dose].filter(Boolean).join(" ") })
      : t("{name}: time for {medicine}", { name: x.who.first_name, medicine: [x.medicine, x.dose].filter(Boolean).join(" ") })));
  const vaxTitle = (x) => (x.status === "soon" ? t("{name}'s {vaccine} vaccine is due in {n} days", { name: x.who.first_name, vaccine: t(x.vaccine), n: x.days })
    : x.status === "due" ? t("{name}'s {vaccine} vaccine is due now", { name: x.who.first_name, vaccine: t(x.vaccine) })
      : t("{name}'s {vaccine} vaccine is overdue", { name: x.who.first_name, vaccine: t(x.vaccine) }));

  // ---- my health
  const me = (sum.data?.people || []).find((p) => p.relation === "You");
  const mine = people.find((p) => p.relation === "You");
  const myMeds = mine?.reminders?.length ? mine.reminders.map((r) => ({ name: [r.medicine, r.dose].filter(Boolean).join(" "), when: r.times.map(hhmm).join(" · "), sub: r.instructions }))
    : (mine?.suggestions || []).map((s) => ({ name: [s.medicine, s.dose].filter(Boolean).join(" "), when: s.frequency, sub: t("No reminder yet") }));
  // ---- family
  const fam = (sum.data?.people || []).filter((p) => p.relation !== "You");
  const famStatus = (p) => {
    const m = people.find((x) => x.citizen_id === p.citizen_id);
    const missed = (m?.today || []).filter((x) => x.status === "missed").length;
    const v = vaxNow.find((x) => x.who.citizen_id === p.citizen_id);
    if (missed) return ["bad", t("{n} doses not marked", { n: missed })];
    if (v) return ["warn", v.status === "soon" ? t("Vaccine in {n} days", { n: v.days }) : t("Vaccine due")];
    if (p.scope === "emergency") return ["", t("Shares emergency details")];
    if (p.scope === "summary") return ["", t("Shares a summary")];
    if (m?.today?.length) return ["ok", t("Today's doses on track")];
    return ["", t("All up to date")];
  };
  const recent = (tl.data || []).slice(0, 5);

  return (
    <div className="home">
      <MyCarers compact />
      {del.data?.scheduled && (
        <div className="alert-strip danger-strip">
          <div><b>{t("Your account is closed")}</b>{del.data.keep_forever ? `. ${t("Your records are kept permanently.")}` : ` ${t("and will be deleted on {date}.", { date: new Date(del.data.delete_on).toLocaleDateString(locale(), { day: "numeric", month: "long", year: "numeric" }) })}`}</div>
          <Link className="btn" to="/my-data">{t("Keep my account")}</Link>
        </div>
      )}

      <div className="home-head">
        <div>
          <div className="muted">{new Date().toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long" })}</div>
          <h1>{greeting()}, {first}</h1>
          <p>{needCount ? (needCount === 1 ? t("1 thing needs you today. Everything else is up to date.") : t("{n} things need you today. Everything else is up to date.", { n: needCount })) : t("Nothing needs you today. Everything is up to date.")}</p>
        </div>
        <div className="home-acts">
          <Link className="btn ghost" to="/history"><Icon name="records" size={17} />{t("My records")}</Link>
          <Link className="btn" to="/sharing?share=1"><Icon name="share" size={17} />{t("Share with a doctor")}</Link>
        </div>
      </div>

      {err && <div className="error">{err}</div>}

      {(inbed.data || []).map((a) => <AdmittedCard key={a.id} a={a} />)}
      {(home.data || []).map((d) => <DischargeCard key={d.id} d={d} />)}
      {(labs.data || []).slice(0, 2).map((r) => <LabCard key={r.id} r={r} />)}

      <div className="home-grid">
        <section className="card needs span2" aria-labelledby="h-needs">
          <div className="card-head"><h2 id="h-needs">{t("Needs you today")}</h2>{needCount > 0 && <span className="count-pill">{needCount}</span>}
            <Link to="/family" className="more">{t("Family")}</Link></div>
          <ul className="need-list">
            {pending.map((g) => (
              <Need key={"a" + g.id} tone="warn" icon="shield" title={t("{hospital} wants to see your full medical history", { hospital: g.hospital_name })} sub={g.reason}>
                <Link className="btn sm" to="/sharing">{t("Review")}</Link>
              </Need>
            ))}
            {toAllow.map((c) => (
              <Need key={"c" + c.id} tone="warn" icon="shield" who={c.patient.name}
                title={t("{hospital} wants to send {name}'s papers to {insurer}", { hospital: c.hospital_name, name: c.patient.name, insurer: c.insurer_name })}
                sub={[c.diagnosis, c.estimate ? t("estimate {amount}", { amount: `₹${Number(c.estimate).toLocaleString("en-IN")}` }) : null].filter(Boolean).join(" · ")}>
                <button className="btn sm" onClick={() => allowClaim(c, true)}>{t("Allow")}</button>
                <Link className="btn sm ghost" to={`/insurance/claims/${c.id}`}>{t("See what's sent")}</Link>
              </Need>
            ))}
            {doses.map((x) => (
              <Need key={"d" + x.reminder_id + x.slot} tone={x.status === "missed" ? "bad" : "warn"} who={x.who.name} title={doseTitle(x)}
                sub={[hhmm(x.slot), x.instructions, x.who.relation !== "You" && t(x.who.relation)].filter(Boolean).join(" · ")}>
                <button className="btn sm" onClick={() => mark(x, "taken")}>{t("Mark taken")}</button>
                <button className="btn sm ghost" onClick={() => mark(x, "skipped")}>{t("Skip")}</button>
              </Need>
            ))}
            {refills.map((x) => (
              <Need key={"r" + x.key} tone={x.days_left < 0 ? "bad" : "warn"} who={x.relation !== "You" ? x.name : null} icon="pill"
                title={refillTitle(x)} sub={refillSub(x)}>
                <button className="btn sm" onClick={() => answerRefill(x, "refilled")}>{t("Bought more")}</button>
                <button className="btn sm ghost" onClick={() => answerRefill(x, "stopped")}>{t("Doctor stopped it")}</button>
              </Need>
            ))}
            {vaxNow.map((x) => (
              <Need key={"v" + x.who.citizen_id + x.code} tone={x.status === "overdue" ? "bad" : "warn"} who={x.who.name} title={vaxTitle(x)}
                sub={[t("Due {date}", { date: day(x.due_date) }), x.note && t(x.note), t(x.who.relation)].filter(Boolean).join(" · ")}>
                <button className="btn sm ghost" onClick={() => setGiven(x)}>{t("Mark given")}</button>
              </Need>
            ))}
            {!d.emergency_profile_complete && (
              <Need tone="info" icon="heart" title={t("Finish your emergency profile")} sub={t("Add an emergency contact so doctors can reach your family.")}>
                <Link className="btn sm ghost" to="/emergency">{t("Complete")}</Link>
              </Need>
            )}
            {!needCount && <li className="need ok"><span className="need-ico"><Icon name="check" size={20} /></span><div className="need-main"><b>{t("All done for today")}</b><small>{t("Medicines, vaccines and requests are all up to date.")}</small></div></li>}
          </ul>
          {(upcoming.length > 0 || followUps.length > 0) && (
            <ul className="need-list appts">
              {upcoming.slice(0, 2).map((a) => (
                <Need key={"p" + a.id} tone="plain" icon="calendar"
                  title={t("Appointment {when}", { when: when(a.scheduled_at).toLocaleString(locale(), { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) })}
                  sub={[a.doctor?.name, a.hospital_name, a.token_number && a.status === "waiting" && t("Token {n}", { n: a.token_number })].filter(Boolean).join(" · ")}>
                  {a.status === "scheduled" && <button className="btn sm ghost" onClick={() => cancel(a)}>{t("Cancel")}</button>}
                </Need>
              ))}
              {followUps.slice(0, 2).map((f, i) => (
                <Need key={"f" + i} tone="plain" icon="calendar" title={t("Follow-up on {date}", { date: day(f.date) })} sub={[f.doctor, f.hospital_name].filter(Boolean).join(" · ")} />
              ))}
            </ul>
          )}
        </section>

        <section className="hc" aria-label={t("Health card")}>
          <div className="hc-top"><span className="hc-brand"><BrandMark size={15} /> CareMyBit</span><span className="hc-chip">{t("Health card")}</span></div>
          <div className="hc-who">
            {photo.data?.photo ? <img className="hc-photo" src={photo.data.photo} alt="" />
              : <Link to="/profile#photo" className="hc-photo add">{t("Add photo")}</Link>}
            <div><div className="hc-name">{d.profile.name}</div><div className="hc-id">{d.profile.healthpass_id}</div></div>
          </div>
          <div className="hc-facts">
            <div><small>{t("Blood")}</small><b>{d.profile.blood_group || "—"}</b></div>
            <div><small>{t("Age")}</small><b>{d.profile.age ?? "—"}</b></div>
            <div><small>{t("Donor")}</small><b>{me ? (me.organ_donor ? t("Yes") : t("No")) : "—"}</b></div>
          </div>
          <div className="hc-acts">
            <button className="hc-btn main" onClick={() => setParams({ card: "1" }, { replace: true })}>{t("Show QR")}</button>
            <button className="hc-btn" onClick={() => api.download("/citizens/health-card", "HealthCard.pdf")}>{t("Download PDF")}</button>
          </div>
          <SetupLine />
        </section>

        <section className="card" aria-labelledby="h-health">
          <div className="card-head"><h2 id="h-health">{t("My health")}</h2><Link to="/history?type=Conditions" className="more">{t("Details")}</Link></div>
          <div className="lbl">{t("Conditions")}</div>
          {d.active_diseases.length ? <div className="chips">{d.active_diseases.map((n) => <span key={n}>{n}</span>)}</div>
            : <p className="muted small">{t("None recorded.")}</p>}
          <div className="lbl">{t("Allergies")}</div>
          {me?.allergies?.length ? <div className="chips">{me.allergies.map((a) => <span key={a.allergen} className="red">{a.allergen}{a.severity ? ` · ${t(a.severity)}` : ""}</span>)}</div>
            : <p className="muted small">{t("None recorded.")}</p>}
        </section>

        <section className="card" aria-labelledby="h-meds">
          <div className="card-head"><h2 id="h-meds">{t("My medicines")}</h2><Link to="/family?tab=medicines" className="more">{t("Reminders")}</Link></div>
          {myMeds.length ? (
            <ul className="med-list">{myMeds.map((m, i) => (
              <li key={i}><span className={`med-dot c${i % 4}`} /><div><b>{m.name}</b>{m.sub && <small>{m.sub}</small>}</div><span className="med-when">{m.when}</span></li>
            ))}</ul>
          ) : <p className="muted small">{t("No medicines right now. They appear here when a doctor writes a prescription.")}</p>}
        </section>

        <section className="card" aria-labelledby="h-fam">
          <div className="card-head"><h2 id="h-fam">{t("My family")}</h2><Link to="/family" className="more">{t("Open")}</Link></div>
          {fam.length ? (
            <ul className="fam-list">{fam.map((p) => {
              const [tone, text] = famStatus(p);
              return (
                <li key={p.citizen_id}>
                  <span className="fam-av-wrap"><Avatar name={p.name} size={40} />{tone && <i className={`st ${tone}`} />}</span>
                  <div><b>{p.first_name} · {t(p.relation)}{p.age != null ? `, ${p.age}` : ""}</b><small className={tone}>{text}</small></div>
                </li>
              );
            })}</ul>
          ) : <p className="muted small">{t("Add children or elders who have no phone, and connect relatives.")} <Link to="/family">{t("Add family member")}</Link></p>}
        </section>

        <section className="card span2" aria-labelledby="h-recent">
          <div className="card-head"><h2 id="h-recent">{t("Recent records")}</h2><Link to="/history" className="more">{t("Full history")}</Link></div>
          {recent.length ? (
            <ul className="rec-list">{recent.map((e, i) => {
              const [icon, label, tone] = KIND[e.kind] || ["records", e.kind, "blue"];
              return (
                <li key={i}>
                  <span className={`rec-ico ${tone}`}><Icon name={icon} size={18} /></span>
                  <div className="rec-main"><b>{e.title}</b><small>{[t(label), e.hospital, shortDate(e.date)].filter(Boolean).join(" · ")}</small></div>
                  {e.kind === "scan" && e.ref_id ? <Link to={`/scans/${e.ref_id}`}>{t("View")}</Link> : <Link to={`/history?q=${encodeURIComponent(e.title)}`}>{t("View")}</Link>}
                </li>
              );
            })}</ul>
          ) : <p className="muted">{t("Nothing recorded yet. When a hospital treats you, it shows up here.")}</p>}
        </section>

        <section className="card" aria-labelledby="h-who">
          <div className="card-head"><h2 id="h-who">{t("Who can see my records")}</h2></div>
          {withAccess.length ? (
            <div className="who amber"><Icon name="shield" size={22} /><div><b>{t("{n} hospitals can see them now", { n: withAccess.length })}</b>
              <small>{withAccess.slice(0, 3).map((g) => g.hospital_name).join(", ")}</small></div></div>
          ) : (
            <div className="who"><Icon name="shield" size={22} /><div><b>{t("Only you right now")}</b><small>{t("No hospital has open access")}</small></div></div>
          )}
          <p className="muted small">{t("A hospital can only open your history after you approve it, and every look is logged.")}</p>
          <div className="row tight"><Link to="/sharing">{t("Manage sharing")}</Link><Link to="/access-logs">{t("Access log")}</Link></div>
        </section>
      </div>

      {showCard && <HealthCardModal d={d} qr={qr.data?.qr_image} onClose={closeCard} />}
      {given && <GivenForm child={given.who} v={given} onClose={() => setGiven(null)} onDone={() => { setGiven(null); vax.reload(); refreshCounts(); }} />}
    </div>
  );
}
