// Health insurance: the patient's policies, where they are cashless and their claims;
// the hospital's insurance desk and insurer list; the insurance company's claims screen;
// and the page an insurer without CareMyBit opens from the claim email.
import { useEffect, useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { Empty, Icon, Modal, PageLoader, PageTitle, refreshCounts, toast } from "../components";
import { PatientPicker, fmtDay, fmtTime } from "./operations";
import { inr } from "./billing";
import { t } from "../i18n";

const H = "/hospitals/insurance";
const STATUS = {
  consent: ["Waiting for the patient", "amber"], preauth: ["Approval asked", "blue"], query: ["Document asked", "amber"],
  approved: ["Approved", "green"], final: ["Final bill sent", "blue"], settled: ["Settled", "green"],
  rejected: ["Rejected", "red"], cancelled: ["Cancelled", "gray"],
};
export function ClaimBadge({ c }) {
  const [label, color] = STATUS[c.status] || [c.status, "blue"];
  const text = c.status === "consent" && c.consent_at ? "Ready to send" : label;
  return <span className={`badge ${c.status === "consent" && c.consent_at ? "blue" : color}`}>{t(text)}</span>;
}
const utc = (v) => (v ? new Date(String(v).match(/Z|[+-]\d\d:\d\d$/) ? v : `${v}Z`) : null);

// "38 min left" / "1 h 20 min left" / "Late by 12 min"
export function TimeLeft({ at }) {
  const [, tick] = useState(0);
  useEffect(() => { const i = setInterval(() => tick((x) => x + 1), 30000); return () => clearInterval(i); }, []);
  if (!at) return null;
  const mins = Math.round((utc(at) - Date.now()) / 60000);
  const span = (m) => (Math.abs(m) >= 60 ? `${Math.floor(Math.abs(m) / 60)} h ${Math.abs(m) % 60} min` : `${Math.abs(m)} min`);
  return mins >= 0
    ? <span className={`ins-time ${mins < 15 ? "late" : ""}`}>{t("{time} left", { time: span(mins) })}</span>
    : <span className="ins-time late">{t("Late by {time}", { time: span(mins) })}</span>;
}

function Steps({ c }) {
  const cashless = c.kind === "cashless";
  const order = ["consent", "preauth", "query", "approved", "final", "settled"];
  const at = order.indexOf(c.status);
  const done = (s) => at > order.indexOf(s) || c.status === s && s === "settled";
  const steps = cashless ? [
    ["Allowed by the patient", c.consent_at ? `${c.consent_by || ""}` : "Waiting for the patient", !!c.consent_at],
    ["Approval asked", c.estimate != null ? t("Estimate {amount}", { amount: inr(c.estimate) }) : "", at >= 1],
    [c.approved != null ? t("Approved {amount}", { amount: inr(c.approved) }) : "Approved", "", at >= 3],
    ["Final bill sent", c.final != null ? inr(c.final) : t("At discharge"), at >= 4],
    ["Settled", c.patient_pays != null && c.status === "settled" ? t("Patient pays {amount}", { amount: inr(c.patient_pays) }) : t("You pay only what's not covered"), done("settled")],
  ] : [
    ["Allowed by the patient", c.consent_by || "", !!c.consent_at],
    ["Claim sent", c.final != null ? inr(c.final) : "", at >= 4],
    ["Paid back", c.settled != null ? inr(c.settled) : "", done("settled")],
  ];
  const stopped = c.status === "rejected" || c.status === "cancelled";
  return (
    <ol className="ins-steps">
      {steps.map(([title, sub, ok], i) => {
        const current = !ok && (i === 0 || steps[i - 1][2]) && !stopped;
        return (
          <li key={i} className={ok ? "done" : current ? "now" : ""}>
            <span className="dot" aria-hidden="true" />
            <span><b>{t(title)}</b>{sub && <small>{typeof sub === "string" ? t(sub) : sub}</small>}</span>
          </li>
        );
      })}
      {stopped && <li className="stop"><span className="dot" aria-hidden="true" /><span><b>{t(STATUS[c.status][0])}</b>{c.last_note && <small>{c.last_note}</small>}</span></li>}
    </ol>
  );
}

function History({ rows }) {
  if (!rows?.length) return null;
  return (
    <div className="ins-history">
      <b>{t("History")}</b>
      <ul>{rows.map((e, i) => (
        <li key={i}><span className="muted small">{fmtDay(e.at)}, {fmtTime(e.at)}</span> {e.text}{e.actor_name && <span className="muted small"> · {e.actor_name}</span>}</li>
      ))}</ul>
    </div>
  );
}

function Records({ rows, fileUrl }) {
  if (!rows?.length) return <p className="muted small">{t("No records attached.")}</p>;
  return (
    <ul className="ins-records">
      {rows.map((r) => (
        <li key={r.ref_id}>
          <div><b>{r.title}</b><small>{[fmtDay(r.date), r.hospital, r.doctor].filter(Boolean).join(" · ")}</small></div>
          {r.description && <p className="small">{r.description}</p>}
          {r.details?.length > 0 && <dl className="ins-details">{r.details.map((d, i) => <div key={i}><dt>{d.label}</dt><dd>{d.value}</dd></div>)}</dl>}
          {r.items?.length > 0 && <p className="small">{r.items.map((m) => [m.medicine, m.dosage, m.frequency].filter(Boolean).join(" ")).join(" · ")}</p>}
          {r.kind === "document" && fileUrl && <a className="linkbtn" href="#" onClick={(e) => { e.preventDefault(); fileUrl(r.ref_id); }}>{t("Open file")}</a>}
        </li>
      ))}
    </ul>
  );
}

function Amounts({ c }) {
  const cells = [["Estimate", c.estimate], ["Approved", c.approved], ["Final bill", c.final], ["Insurer paid", c.settled]]
    .filter(([, v]) => v != null);
  return (
    <div className="ins-amounts">
      {cells.map(([l, v]) => <div key={l} className={l === "Approved" || l === "Insurer paid" ? "ok" : ""}><small>{t(l)}</small><b>{inr(v)}</b></div>)}
      {c.patient_pays != null && c.final != null && <div className="pay"><small>{t("Patient pays")}</small><b>{inr(c.patient_pays)}</b></div>}
    </div>
  );
}

// The same sums the server does: deductible, then co-pay, then the cover left.
export function payFrom(m, cutTotal = 0) {
  const covered = Math.max(0, m.before_cuts - cutTotal);
  const deductible = Math.min(m.deductible || 0, covered);
  let after = covered - deductible;
  const copay = Math.floor(after * (m.copay_percent || 0)) / 100;
  after -= copay;
  const over = Math.max(0, after - m.cover_left);
  return { covered, deductible, copay, over, pays: Math.round((after - over) * 100) / 100 };
}

// Every step from the bill to what the insurer and the patient pay. "draft" is the insurer's
// unsaved cuts, so they see the result before they press Pay.
export function ClaimMath({ c, me = false, draft = null }) {
  const b = c.breakdown;
  const [open, setOpen] = useState(false);
  if (!b) return null;
  let steps = b.steps, pays = b.insurer_pays, covered = b.covered, label = b.label;
  if (draft) {
    const cutTotal = draft.reduce((n, x) => n + (Number(x.amount) || 0), 0);
    const m = payFrom(b.math, cutTotal);
    steps = [...b.steps.filter((x) => x.key === "not_covered" || x.key === "room"),
      ...draft.filter((x) => Number(x.amount) > 0).map((x) => ({ key: "cut", label: x.label || t("Cut by the insurer"), amount: Number(x.amount), detail: x.reason })),
      m.deductible && { key: "deductible", amount: m.deductible },
      m.copay && { key: "copay", amount: m.copay },
      m.over && { key: "over_cover", amount: m.over },
    ].filter(Boolean);
    pays = m.pays; covered = m.covered; label = "Insurer would pay";
  }
  const before = steps.filter((x) => ["not_covered", "room", "cut"].includes(x.key));
  const after = steps.filter((x) => !["not_covered", "room", "cut"].includes(x.key));
  const pct = b.math.copay_percent, coverLeft = inr(b.math.cover_left), limit = inr(b.terms.room_rent_limit);
  const LABEL = { not_covered: t("Not covered by insurance"), room: t("Room-rent limit"), deductible: t("Deductible"),
    copay: t("Co-pay {pct}%", { pct }), over_cover: t("More than the cover left"), adjust: t("Other change by the insurer"), extra: t("Extra allowed by the insurer") };
  const DETAIL = { not_covered: t("Items insurers don't pay for"), room: t("Policy pays up to {amount} a day for the room", { amount: limit }),
    deductible: t("The first part of each claim is yours to pay"), copay: t("You pay {pct}% of what's covered", { pct }),
    over_cover: t("Only {amount} cover was left on the policy", { amount: coverLeft }) };
  const row = (x, i) => (
    <tr key={x.key + i} className={x.key === "extra" ? "plus" : "minus"}>
      <td>{x.key === "cut" ? x.label : LABEL[x.key] || x.label}{(DETAIL[x.key] || x.detail) && <small>{DETAIL[x.key] || x.detail}</small>}</td>
      <td>{x.key === "extra" ? "+ " : "− "}{inr(x.amount)}</td>
    </tr>);
  const terms = b.terms;
  const rules = [terms.room_rent_limit && t("Room up to {amount} a day", { amount: inr(terms.room_rent_limit) }),
    terms.copay_percent && t("Co-pay {pct}%", { pct: terms.copay_percent }),
    terms.deductible && t("Deductible {amount}", { amount: inr(terms.deductible) }),
    t("Cover left {amount}", { amount: inr(b.math.cover_left) })].filter(Boolean);
  const cutItems = b.items.filter((i) => i.cut > 0).length;
  return (
    <section className="ins-math" aria-label={t("How the amount is worked out")}>
      <h3>{t("How the amount is worked out")}</h3>
      <table><tbody>
        <tr className="total"><td>{t(b.basis_label.startsWith("Final bill") ? "Final bill" : b.basis_label)}
          {b.basis === "bill" && <button type="button" className="linkbtn" onClick={() => setOpen(!open)}>
            {open ? t("Hide items") : t("See {n} items", { n: b.items.length })}{cutItems ? ` · ${t("{n} not paid in full", { n: cutItems })}` : ""}</button>}</td>
          <td>{inr(b.total)}</td></tr>
        {open && <tr><td colSpan={2} className="wrap"><table className="ins-items"><tbody>
          {b.items.map((i, k) => <tr key={k} className={i.cut > 0 ? "cut" : ""}>
            <td>{["discount", "estimate"].includes(i.category) ? t(i.label) : i.label}{i.quantity > 1 && <span className="muted"> · {i.quantity} × {inr(i.unit)}</span>}
              {i.reason && <small>{i.kind === "room" ? t("Room costs {a} a day; the policy pays up to {b} a day", { a: inr(i.unit), b: limit }) : t(i.reason)}{i.cut > 0 && i.cut < i.amount ? ` · ${t("{amount} not paid", { amount: inr(i.cut) })}` : ""}</small>}</td>
            <td>{inr(i.amount)}</td></tr>)}
        </tbody></table></td></tr>}
        {before.map(row)}
        {before.length > 0 && <tr className="sub"><td>{t("Covered by the policy")}</td><td>{inr(covered)}</td></tr>}
        {after.map(row)}
        <tr className="pays"><td>{t(label)}</td><td>{inr(pays)}</td></tr>
        <tr className="you"><td>{me ? t("You pay") : t("Patient pays")}<small>{t("Bill total minus what the insurer pays")}</small></td><td>{inr(Math.max(0, Math.round((b.total - pays) * 100) / 100))}</td></tr>
      </tbody></table>
      <p className="muted small">{t("Policy rules")}: {rules.join(" · ")}{b.basis === "estimate" ? ` · ${t("Worked out from the estimate; the final bill decides.")}` : ""}</p>
    </section>
  );
}

// ================================================================== patient
function PolicyCard({ p, onEdit }) {
  const pct = p.sum_insured ? Math.round((p.cover_left / p.sum_insured) * 100) : 0;
  return (
    <article className="ins-card">
      <div className="ins-card-top"><b>{p.insurer_name}</b>
        <span className={`badge ${p.expired ? "red" : "green"}`}>{t(p.expired ? "Ended" : "Active")}</span></div>
      <small>{[p.policy_type === "family" ? t("Family floater") : t("Individual"), p.plan_name, t("Policy {n}", { n: p.policy_number })].filter(Boolean).join(" · ")}</small>
      <div className="ins-cover">
        <span className="small">{t("Cover left this year")}</span>
        {p.valid_to && <span className="small">{t("valid till {date}", { date: fmtDay(p.valid_to) })}</span>}
      </div>
      <div className="ins-left">{inr(p.cover_left)} <small>{t("of {amount}", { amount: inr(p.sum_insured) })}</small></div>
      <div className="ins-bar" role="img" aria-label={t("{pct}% of cover left", { pct })}><span style={{ width: `${pct}%` }} /></div>
      {(p.room_rent_limit || p.copay_percent || p.deductible) && <small className="ins-card-rules">{[p.room_rent_limit && t("Room up to {amount} a day", { amount: inr(p.room_rent_limit) }),
        p.copay_percent && t("Co-pay {pct}%", { pct: p.copay_percent }), p.deductible && t("Deductible {amount}", { amount: inr(p.deductible) })].filter(Boolean).join(" · ")}</small>}
      <div className="ins-people">{p.members.map((m) => <span key={m.citizen_id}>{m.first_name}</span>)}</div>
      {onEdit && <button className="linkbtn light" onClick={() => onEdit(p)}>{t("Edit")}</button>}
    </article>
  );
}

function PolicyForm({ people, policy, onClose, save, desk = false }) {
  const insurers = useData("/insurance/insurers");
  const [f, setF] = useState(() => policy ? {
    insurer_org_id: policy.insurer_org_id || "", insurer_name: policy.insurer_org_id ? "" : policy.insurer_name,
    policy_number: policy.policy_number, plan_name: policy.plan_name || "", policy_type: policy.policy_type,
    sum_insured: String(policy.sum_insured || ""), valid_to: policy.valid_to || "", tpa_name: policy.tpa_name || "",
    members: policy.members.map((m) => m.citizen_id), room_rent_limit: String(policy.room_rent_limit || ""),
    copay_percent: String(policy.copay_percent || ""), deductible: String(policy.deductible || ""),
  } : { insurer_org_id: "", insurer_name: "", policy_number: "", plan_name: "", policy_type: "individual", sum_insured: "", valid_to: "", tpa_name: "", members: [],
    room_rent_limit: "", copay_percent: "", deductible: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const other = f.insurer_org_id === "_other";
  const submit = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      await save({ ...f, insurer_org_id: other || !f.insurer_org_id ? null : f.insurer_org_id, insurer_name: other ? f.insurer_name : null,
        sum_insured: Number(f.sum_insured || 0), valid_to: f.valid_to || null,
        room_rent_limit: f.room_rent_limit ? Number(f.room_rent_limit) : null, copay_percent: f.copay_percent ? Number(f.copay_percent) : null,
        deductible: f.deductible ? Number(f.deductible) : null, plan_name: f.plan_name || null, tpa_name: f.tpa_name || null });
      onClose(true);
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={t(policy ? "Edit policy" : "Add a policy")} onClose={() => onClose(false)}>
      <form className="form" onSubmit={submit}>
        <label>{t("Insurance company")}
          <select value={f.insurer_org_id} onChange={set("insurer_org_id")} required>
            <option value="">{t("Choose…")}</option>
            {(insurers.data || []).map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
            <option value="_other">{t("Another company (type the name)")}</option>
          </select></label>
        {other && <label>{t("Company name")}<input value={f.insurer_name} onChange={set("insurer_name")} required maxLength={200} /></label>}
        <div className="grid2">
          <label>{t("Policy number")}<input value={f.policy_number} onChange={set("policy_number")} required minLength={3} maxLength={80} /></label>
          <label>{t("Plan name (optional)")}<input value={f.plan_name} onChange={set("plan_name")} maxLength={200} /></label>
          <label>{t("Sum insured (₹)")}<input type="number" min="0" step="1" inputMode="numeric" value={f.sum_insured} onChange={set("sum_insured")} required /></label>
          <label>{t("Valid till")}<input type="date" value={f.valid_to} onChange={set("valid_to")} /></label>
        </div>
        <details className="ins-rules" open={!!(f.room_rent_limit || f.copay_percent || f.deductible)}>
          <summary>{t("Policy rules (optional)")}</summary>
          <p className="muted small">{t("From the policy papers. They are used to work out what the insurer pays and what you pay.")}</p>
          <div className="grid3">
            <label>{t("Room rent limit (₹ a day)")}<input type="number" min="0" step="1" inputMode="numeric" value={f.room_rent_limit} onChange={set("room_rent_limit")} /></label>
            <label>{t("Co-pay (%)")}<input type="number" min="0" max="100" step="1" inputMode="numeric" value={f.copay_percent} onChange={set("copay_percent")} /></label>
            <label>{t("Deductible (₹)")}<input type="number" min="0" step="1" inputMode="numeric" value={f.deductible} onChange={set("deductible")} /></label>
          </div>
        </details>
        <label>{t("TPA (optional)")}<input value={f.tpa_name} onChange={set("tpa_name")} maxLength={200} placeholder={t("The company that handles claims for the insurer, if any")} /></label>
        {!desk && people?.length > 1 && <>
          <fieldset className="ins-who"><legend>{t("Who is covered")}</legend>
            <label className="check"><input type="radio" name="ptype" checked={f.policy_type === "individual"} onChange={() => setF({ ...f, policy_type: "individual" })} />{t("Only the policy holder")}</label>
            <label className="check"><input type="radio" name="ptype" checked={f.policy_type === "family"} onChange={() => setF({ ...f, policy_type: "family" })} />{t("Family floater: one cover shared by the family")}</label>
            {f.policy_type === "family" && people.slice(1).map((p) => (
              <label key={p.citizen_id} className="check indent"><input type="checkbox" checked={f.members.includes(p.citizen_id)}
                onChange={(e) => setF({ ...f, members: e.target.checked ? [...f.members, p.citizen_id] : f.members.filter((m) => m !== p.citizen_id) })} />{p.name} <span className="muted small">{t(p.relation)}</span></label>
            ))}
          </fieldset>
        </>}
        {err && <div className="error">{err}</div>}
        <button className="btn" disabled={busy}>{t(policy ? "Save" : "Add policy")}</button>
      </form>
    </Modal>
  );
}

function ConsentCard({ c, onDone }) {
  const [busy, setBusy] = useState(false);
  const answer = async (allow) => {
    setBusy(true);
    try { await api.post(`/insurance/claims/${c.id}/consent`, { allow }); toast(t(allow ? "Allowed. The hospital can send it now." : "Stopped. Nothing was sent.")); refreshCounts(); onDone?.(); }
    catch (x) { toast(x.message, { tone: "bad" }); } finally { setBusy(false); }
  };
  return (
    <div className="ins-consent">
      <b>{t("{hospital} wants to send {name}'s papers to {insurer}", { hospital: c.hospital_name, name: c.patient.name, insurer: c.insurer_name })}</b>
      <span className="muted small">{c.diagnosis}{c.estimate ? ` · ${t("estimate {amount}", { amount: inr(c.estimate) })}` : ""} · {t("{n} records", { n: c.attachments_count })}</span>
      <div className="row">
        <button className="btn" disabled={busy} onClick={() => answer(true)}>{t("Allow")}</button>
        <Link className="btn ghost" to={`/insurance/claims/${c.id}`}>{t("See what's sent")}</Link>
        <button className="linkbtn" disabled={busy} onClick={() => answer(false)}>{t("Say no")}</button>
      </div>
    </div>
  );
}

export function Insurance() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || "policies";
  const pols = useData("/insurance/policies");
  const claims = useData("/insurance/claims");
  const [editing, setEditing] = useState(null);
  const ask = (claims.data || []).filter((c) => c.status === "consent" && !c.consent_at);
  const reload = () => { pols.reload(); claims.reload(); };
  const save = (body) => editing?.id ? api.put(`/insurance/policies/${editing.id}`, body) : api.post("/insurance/policies", body);
  return (
    <>
      <PageTitle title="Insurance"><button className="btn" onClick={() => setEditing({})}>{t("+ Add a policy")}</button></PageTitle>
      {ask.map((c) => <ConsentCard key={c.id} c={c} onDone={reload} />)}
      <div className="tabs">
        {[["policies", "My policies"], ["hospitals", "Where am I cashless?"], ["claims", "Claims"]].map(([k, l]) => (
          <button key={k} className={`tab ${tab === k ? "active" : ""}`} onClick={() => setSp(k === "policies" ? {} : { tab: k })}>{t(l)}</button>
        ))}
      </div>
      {tab === "policies" && <>
        {pols.loading && !pols.data && <PageLoader />}
        {pols.error && <div className="error">{pols.error}</div>}
        {pols.data && !pols.data.policies.length && <Empty text="No policies yet. Add the policy number from your insurance card, so hospitals can see you're covered." />}
        <div className="ins-cards">
          {(pols.data?.policies || []).map((p) => <PolicyCard key={p.id} p={p} onEdit={p.mine || p.holder_id ? (x) => setEditing(x) : null} />)}
        </div>
        <p className="muted small">{t("The hospital desk can also add your policy from your card.")}</p>
      </>}
      {tab === "hospitals" && <CashlessHospitals />}
      {tab === "claims" && <>
        {claims.data && !claims.data.length && <Empty text="No claims yet. When a hospital starts one for you or your family, it shows here." />}
        <div className="ins-list">
          {(claims.data || []).map((c) => (
            <Link key={c.id} to={`/insurance/claims/${c.id}`} className="ins-row">
              <div><b>{c.diagnosis}</b><small>{[c.patient.name, c.hospital_name, c.insurer_name, fmtDay(c.created_at)].join(" · ")}</small></div>
              <ClaimBadge c={c} />
            </Link>
          ))}
        </div>
      </>}
      {editing && <PolicyForm people={pols.data?.people} policy={editing.id ? editing : null} save={save}
        onClose={(ok) => { setEditing(null); if (ok) { toast(t("Saved")); pols.reload(); } }} />}
    </>
  );
}

function CashlessHospitals() {
  const q = useData("/insurance/hospitals");
  const [s, setS] = useState("");
  const [only, setOnly] = useState("cashless");
  const rows = (q.data || []).filter((h) => (only === "cashless" ? h.cashless : !h.cashless)
    && (!s.trim() || `${h.name} ${h.city || ""} ${h.address || ""}`.toLowerCase().includes(s.trim().toLowerCase())));
  return (
    <>
      <div className="queue-bar">
        <input value={s} onChange={(e) => setS(e.target.value)} placeholder={t("Search hospital or area")} aria-label={t("Search hospital or area")} />
        <div className="chips">
          {[["cashless", "Cashless"], ["back", "Pay and claim back"]].map(([k, l]) => <button key={k} className={`chip ${only === k ? "on" : ""}`} onClick={() => setOnly(k)}>{t(l)}</button>)}
        </div>
      </div>
      {q.loading && !q.data && <PageLoader />}
      {q.data && !rows.length && <Empty text={only === "cashless" ? "No cashless hospital found. Add a policy first, or try Pay and claim back." : "Nothing here."} />}
      <div className="ins-list">
        {rows.map((h) => (
          <div key={h.hospital_id} className="ins-row static">
            <div><b>{h.name}</b><small>{[h.city, h.phone, h.visits ? t("You've been here {n} times", { n: h.visits }) : null].filter(Boolean).join(" · ")}</small>
              <div className="ins-tags">{h.cover.map((c) => (
                <span key={c.policy_id} className={c.cashless ? "ok" : "back"}>
                  {c.insurer_name}: {c.cashless ? t(c.channel === "app" ? "cashless · approved in-app" : "cashless · by email") : t("pay and claim back")}
                </span>))}</div>
            </div>
          </div>
        ))}
      </div>
      <p className="muted small">{t("\"By email\" still works cashless: the hospital sends your papers to the insurer for you. Elsewhere, pay the bill and the hospital can make the claim for you to send back.")}</p>
    </>
  );
}

export function MyClaim() {
  const { id } = useParams();
  const q = useData(`/insurance/claims/${id}`);
  const c = q.data;
  return (
    <>
      <PageTitle title={c ? c.diagnosis : "Claim"}><Link className="btn ghost" to="/insurance?tab=claims">{t("All claims")}</Link></PageTitle>
      {q.loading && !c && <PageLoader />}
      {q.error && <div className="error">{q.error}</div>}
      {c && <div className="ins-detail">
        <div className="card">
          <p className="muted small">{[c.patient.name, c.hospital_name, c.insurer_name, t("Policy {n}", { n: c.policy?.policy_number }), c.claim_number].join(" · ")}</p>
          {c.can_allow && <ConsentCard c={c} onDone={q.reload} />}
          {c.status === "query" && <div className="note warn">{t("{insurer} asked the hospital for: {note}", { insurer: c.insurer_name, note: c.last_note })}</div>}
          <Steps c={c} />
          <Amounts c={c} />
          <ClaimMath c={c} me />
        </div>
        <div className="card">
          <h3>{t("What goes to {insurer}", { insurer: c.insurer_name })}</h3>
          <p className="muted small">{t("Only these records, for this claim only.")}</p>
          <Records rows={c.records} />
          <History rows={c.history} />
        </div>
      </div>}
    </>
  );
}

// For the patient's home screen: claims waiting for them to allow.
export function useClaimsToAllow() {
  const q = useData("/insurance/claims");
  return { rows: (q.data || []).filter((c) => c.status === "consent" && !c.consent_at), reload: q.reload };
}
export function ClaimsToAllow() {
  const { rows, reload } = useClaimsToAllow();
  return rows.map((c) => <ConsentCard key={c.id} c={c} onDone={reload} />);
}

// ================================================================== hospital
export function PatientCover({ citizenId }) {
  const q = useData(`${H}/patients/${citizenId}`);
  if (!q.data) return null;
  const p = q.data.policies;
  return (
    <div className="card ins-cover-card">
      <div className="page-title"><h3>{t("Insurance")}</h3><Link className="btn ghost sm" to={`/h/insurance?new=${citizenId}`}>{t("Start a claim")}</Link></div>
      {!p.length && <p className="muted small">{t("No policy on file. Add it from the patient's insurance card when you start a claim.")}</p>}
      {p.map((x) => (
        <div key={x.id} className="ins-cover-row">
          <div><b>{x.insurer_name}</b><small>{[t("Policy {n}", { n: x.policy_number }), t("{amount} left", { amount: inr(x.cover_left) }), x.expired && t("Ended")].filter(Boolean).join(" · ")}</small></div>
          <span className={`badge ${x.cashless_here ? "green" : "amber"}`}>{t(x.cashless_here ? "Cashless here" : "Pay and claim back")}</span>
        </div>
      ))}
      {q.data.claims.filter((c) => !["settled", "rejected", "cancelled"].includes(c.status)).map((c) => (
        <Link key={c.id} className="ins-cover-row" to={`/h/insurance?open=${c.id}`}><div><b>{c.diagnosis}</b><small>{c.insurer_name}</small></div><ClaimBadge c={c} /></Link>
      ))}
    </div>
  );
}

function RecordPicker({ citizenId, value, onChange, skip = [] }) {
  const q = useData(`${H}/patients/${citizenId}/records`);
  const rows = (q.data || []).filter((r) => !skip.includes(r.ref_id));
  if (q.loading && !q.data) return <p className="muted small">{t("Loading…")}</p>;
  if (!rows.length) return <p className="muted small">{t("No records from your hospital to attach yet.")}</p>;
  return (
    <div className="ins-pick">
      {rows.map((r) => (
        <label key={r.ref_id} className="check"><input type="checkbox" checked={value.includes(r.ref_id)}
          onChange={(e) => onChange(e.target.checked ? [...value, r.ref_id] : value.filter((x) => x !== r.ref_id))} />
          <span>{r.title}<small className="muted"> · {fmtDay(r.date)}{r.doctor ? ` · ${r.doctor}` : ""}</small></span></label>
      ))}
    </div>
  );
}

function NewClaim({ patientId, onClose }) {
  const [patient, setPatient] = useState(null);
  const [cover, setCover] = useState(null);
  const [adding, setAdding] = useState(false);
  const [f, setF] = useState({ policy_id: "", kind: "cashless", admission_id: "", bill_id: "", diagnosis: "", treatment: "", estimate: "", signed_at_desk: false });
  const [attach, setAttach] = useState([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const cid = patient?.citizen_id || patientId;
  const load = () => cid && api.get(`${H}/patients/${cid}`).then((d) => {
    setCover(d);
    if (!patient) setPatient(d.patient);
    const first = d.policies.find((p) => !p.expired);
    setF((x) => ({ ...x, policy_id: x.policy_id || first?.id || "", kind: first && !first.cashless_here ? "reimbursement" : x.kind,
      admission_id: x.admission_id || d.admissions.find((a) => a.status === "admitted")?.id || "",
      diagnosis: x.diagnosis || d.admissions.find((a) => a.status === "admitted")?.reason || "" }));
  }).catch((x) => setErr(x.message));
  useEffect(() => { load(); }, [cid]);
  const pol = cover?.policies.find((p) => p.id === f.policy_id);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      const r = await api.post(`${H}/claims`, { citizen_id: cid, policy_id: f.policy_id, kind: f.kind,
        admission_id: f.admission_id || null, bill_id: f.kind === "reimbursement" ? f.bill_id || null : null,
        diagnosis: f.diagnosis, treatment: f.treatment || null, estimate: Number(f.estimate || 0), attachments: attach,
        signed_at_desk: f.signed_at_desk });
      onClose(r);
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={t("New claim")} onClose={() => onClose(null)}>
      {!cid && <div className="ins-find"><p className="muted small">{t("Find the patient by CareMyBit ID, mobile or name, or scan their card.")}</p><PatientPicker value={patient} onChange={setPatient} /></div>}
      {cid && !cover && !err && <PageLoader />}
      {cover && <form className="form" onSubmit={submit}>
        <div className="picked"><div><b>{cover.patient.name}</b><small>{cover.patient.healthpass_id}</small></div>
          {!patientId && <button type="button" className="linkbtn" onClick={() => { setPatient(null); setCover(null); }}>{t("Change")}</button>}</div>
        <fieldset className="ins-who"><legend>{t("Policy")}</legend>
          {cover.policies.map((p) => (
            <label key={p.id} className="check"><input type="radio" name="pol" checked={f.policy_id === p.id} disabled={p.expired}
              onChange={() => setF({ ...f, policy_id: p.id, kind: p.cashless_here ? "cashless" : "reimbursement" })} />
              <span><b>{p.insurer_name}</b> · {p.policy_number} · {t("{amount} left", { amount: inr(p.cover_left) })}
                <span className={`badge ${p.cashless_here ? "green" : "amber"}`} style={{ marginLeft: 6 }}>{t(p.cashless_here ? (p.channel === "app" ? "Cashless · in app" : "Cashless · by email") : "Pay and claim back")}</span>
                {p.expired && <span className="badge red" style={{ marginLeft: 6 }}>{t("Ended")}</span>}</span></label>
          ))}
          <button type="button" className="linkbtn" onClick={() => setAdding(true)}>{t("+ Add a policy from the patient's card")}</button>
        </fieldset>
        {pol && <>
          <div className="seg" role="radiogroup" aria-label={t("Claim type")}>
            <button type="button" role="radio" aria-checked={f.kind === "cashless"} className={f.kind === "cashless" ? "on" : ""} disabled={!pol.cashless_here}
              onClick={() => setF({ ...f, kind: "cashless" })}>{t("Cashless")}</button>
            <button type="button" role="radio" aria-checked={f.kind === "reimbursement"} className={f.kind === "reimbursement" ? "on" : ""}
              onClick={() => setF({ ...f, kind: "reimbursement" })}>{t("Pay and claim back")}</button>
          </div>
          {cover.admissions.length > 0 && <label>{t("Admission (optional)")}
            <select value={f.admission_id} onChange={set("admission_id")}><option value="">{t("None")}</option>
              {cover.admissions.map((a) => <option key={a.id} value={a.id}>{a.reason} · {fmtDay(a.admitted_at)}{a.bed ? ` · ${a.bed}` : ""}</option>)}</select></label>}
          <label>{t("Diagnosis")}<input value={f.diagnosis} onChange={set("diagnosis")} required minLength={2} maxLength={255} /></label>
          <label>{t("Treatment planned (optional)")}<textarea rows={2} value={f.treatment} onChange={set("treatment")} maxLength={2000} /></label>
          {f.kind === "cashless"
            ? <label>{t("Cost estimate (₹)")}<input type="number" min="1" step="1" inputMode="numeric" value={f.estimate} onChange={set("estimate")} required /></label>
            : <label>{t("Bill to claim back")}<select value={f.bill_id} onChange={set("bill_id")} required><option value="">{t("Choose…")}</option>
              {cover.bills.map((b) => <option key={b.id} value={b.id}>{b.bill_number} · {inr(b.total)} · {fmtDay(b.created_at)}</option>)}</select></label>}
          <div><b className="small">{t("Records to send")}</b><RecordPicker citizenId={cid} value={attach} onChange={setAttach} /></div>
          <label className="check"><input type="checkbox" checked={f.signed_at_desk} onChange={(e) => setF({ ...f, signed_at_desk: e.target.checked })} />
            {t("The patient signed the consent form here at the desk")}</label>
          {!f.signed_at_desk && <p className="muted small">{t("The patient (or their family) gets a message to tap Allow in the app before anything is sent.")}</p>}
        </>}
        {err && <div className="error">{err}</div>}
        <button className="btn" disabled={busy || !pol}>{t("Start claim")}</button>
      </form>}
      {err && !cover && <div className="error">{err}</div>}
      {adding && <PolicyForm desk save={(body) => api.post(`${H}/patients/${cid}/policies`, body)}
        onClose={(ok) => { setAdding(false); if (ok) load(); }} />}
    </Modal>
  );
}

function DecisionForm({ c, onDecide, who = "insurer" }) {
  const b = c.breakdown;
  const [action, setAction] = useState("approve");
  const [cuts, setCuts] = useState([]);
  const [typed, setTyped] = useState(false);
  const calc = b ? payFrom(b.math, cuts.reduce((n, x) => n + (Number(x.amount) || 0), 0)).pays : null;
  const [amount, setAmount] = useState(String(calc ?? (c.stage === "final" ? c.final : c.estimate) ?? ""));
  useEffect(() => { if (!typed && calc != null) setAmount(String(calc)); }, [calc, typed]);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      await onDecide({ action, amount: action === "approve" ? Number(amount) : null, note: note || null,
        ...(action === "approve" ? { cuts: cuts.filter((x) => Number(x.amount) > 0).map((x) => ({ label: x.label || t("Cut by the insurer"), amount: Number(x.amount), reason: x.reason || null })) } : {}) });
      setNote(""); setCuts([]); setTyped(false);
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  const left = c.policy?.cover_left;
  const setCut = (i, k) => (e) => setCuts(cuts.map((x, j) => j === i ? { ...x, [k]: e.target.value } : x));
  const cuttable = (b?.items || []).filter((i) => b.basis === "bill" && i.amount > 0 && i.cut < i.amount && !cuts.some((x) => x.label === i.label));
  return (
    <form className="form ins-decide" onSubmit={go}>
      {who === "desk" && <p className="muted small">{t("{insurer} isn't on CareMyBit. If they answered by phone or their own email, type their answer here.", { insurer: c.insurer_name })}</p>}
      <div className="seg" role="radiogroup" aria-label={t("Decision")}>
        {[["approve", c.stage === "final" ? "Pay" : "Approve"], ["query", "Ask for a document"], ["reject", "Reject"]].map(([k, l]) => (
          <button key={k} type="button" role="radio" aria-checked={action === k} className={`${action === k ? "on" : ""} ${k === "reject" ? "bad" : ""}`} onClick={() => setAction(k)}>{t(l)}</button>
        ))}
      </div>
      {action === "approve" && b && <>
        <ClaimMath c={c} draft={cuts} />
        <fieldset className="ins-cuts"><legend>{t("Not paying for something?")}</legend>
          {cuts.map((x, i) => <div className="ins-cut" key={i}>
            <input aria-label={t("What")} placeholder={t("What")} value={x.label} onChange={setCut(i, "label")} maxLength={120} />
            <input aria-label={t("Amount (₹)")} type="number" min="0" step="1" inputMode="numeric" value={x.amount} onChange={setCut(i, "amount")} />
            <input aria-label={t("Reason")} placeholder={t("Reason (the patient sees it)")} value={x.reason} onChange={setCut(i, "reason")} maxLength={200} />
            <button type="button" className="linkbtn" onClick={() => setCuts(cuts.filter((_, j) => j !== i))} aria-label={t("Remove")}>✕</button>
          </div>)}
          <div className="chips">
            {cuttable.slice(0, 8).map((i) => <button type="button" key={i.label} className="chip" onClick={() => setCuts([...cuts, { label: i.label, amount: String(Math.round((i.amount - i.cut) * 100) / 100), reason: "" }])}>
              {t("Cut")} {i.label} · {inr(i.amount - i.cut)}</button>)}
            <button type="button" className="chip" onClick={() => setCuts([...cuts, { label: "", amount: "", reason: "" }])}>+ {t("Another cut")}</button>
          </div>
        </fieldset>
      </>}
      {action === "approve" && <label>{t(c.stage === "final" ? "Amount to pay (₹)" : "Amount to approve (₹)")}
        <input type="number" min="1" step="0.01" inputMode="decimal" value={amount} onChange={(e) => { setTyped(true); setAmount(e.target.value); }} required />
        {calc != null && Number(amount) !== calc ? <small className="muted">{t("Worked out: {amount}. A different amount shows as a change by the insurer; add a note why.", { amount: inr(calc) })} <button type="button" className="linkbtn" onClick={() => { setTyped(false); setAmount(String(calc)); }}>{t("Use {amount}", { amount: inr(calc) })}</button></small>
          : left != null && <small className="muted">{t("Cover left on the policy: {amount}", { amount: inr(left) })}</small>}</label>}
      <label>{t(action === "query" ? "What document do you need?" : action === "reject" ? "Reason" : "Note to the hospital (optional)")}
        <input value={note} onChange={(e) => setNote(e.target.value)} required={action !== "approve"} maxLength={1000} /></label>
      {action === "query" && <div className="chips">{DOC_ASKS.map((d) => (
        <button type="button" key={d} className={`chip ${note === t(d) ? "on" : ""}`} onClick={() => setNote(t(d))}>{t(d)}</button>))}</div>}
      {err && <div className="error">{err}</div>}
      <button className={`btn ${action === "reject" ? "danger" : ""}`} disabled={busy}>
        {action === "approve" ? t(c.stage === "final" ? "Pay {amount}" : "Approve {amount}", { amount: inr(amount || 0) }) : action === "query" ? t("Ask for it") : t("Reject claim")}</button>
    </form>
  );
}

function EmailNote({ mail }) {
  if (!mail) return null;
  return (
    <div className="note">
      {mail.sent ? t("Emailed to {to}.", { to: mail.to })
        : mail.email_ready ? t("The email to {to} could not be sent. Check the address under Insurers, or send the claim papers another way.", { to: mail.to })
          : t("Emails aren't sent yet on this server, so the insurer won't get it until an email service is set up.")}
      {mail.demo_link && <> <a href={mail.demo_link} target="_blank" rel="noreferrer">{t("Open the insurer's link (demo)")}</a></>}
    </div>
  );
}

function ClaimPanel({ id, onChanged }) {
  const q = useData(`${H}/claims/${id}`);
  const [bill, setBill] = useState("");
  const [add, setAdd] = useState([]);
  const [note, setNote] = useState("");
  const [mail, setMail] = useState(null);
  const [busy, setBusy] = useState(false);
  const c = q.data;
  useEffect(() => { setMail(null); setAdd([]); setNote(""); }, [id]);
  useEffect(() => { if (c?.bills?.length && !bill) setBill(c.bill_id || c.bills[0].id); }, [c?.id]);
  const run = async (path, body, done) => {
    setBusy(true);
    try { const r = await api.post(`${H}/claims/${id}/${path}`, body); q.setData({ ...c, ...r }); q.reload(); setMail(r.email || null); onChanged(); if (done) toast(done); }
    catch (x) { toast(x.message, { tone: "bad" }); } finally { setBusy(false); }
  };
  if (!c) return <div className="card ins-panel">{q.error ? <div className="error">{q.error}</div> : <PageLoader />}</div>;
  const to = c.insurer_name;
  return (
    <div className="card ins-panel">
      <div className="ins-panel-head">
        <div><h2>{c.patient.name} · {c.diagnosis}</h2>
          <span className="muted small">{[to, c.policy && t("Policy {n}", { n: c.policy.policy_number }), c.policy && t("{amount} left", { amount: inr(c.policy.cover_left) }), c.claim_number].filter(Boolean).join(" · ")}</span></div>
        <span className={`badge ${c.kind === "cashless" ? "green" : "amber"}`}>{t(c.kind === "cashless" ? (c.channel === "app" ? "Cashless · in app" : "Cashless · by email") : "Claim back")}</span>
      </div>
      <Amounts c={c} />
      <ClaimMath c={c} />
      {c.deadline_at && c.waiting_on === "insurer" && <p className="small">{t("Waiting on {insurer}", { insurer: to })} · <TimeLeft at={c.deadline_at} /></p>}
      <EmailNote mail={mail} />

      {c.status === "consent" && !c.consent_at && <div className="note warn">
        {t("Waiting for {name} to tap Allow in the app.", { name: c.patient.name })}
        <div className="row"><button className="btn ghost sm" disabled={busy} onClick={() => run("desk-consent", {}, t("Noted: consent signed at the desk"))}>{t("They signed the form at the desk")}</button></div>
      </div>}
      {c.status === "consent" && c.consent_at && <div className="ins-action">
        {c.kind === "reimbursement" && <label>{t("Bill")}<select value={bill} onChange={(e) => setBill(e.target.value)}>{c.bills.map((b) => <option key={b.id} value={b.id}>{b.bill_number} · {inr(b.total)}</option>)}</select></label>}
        <button className="btn" disabled={busy} onClick={() => run("send", { bill_id: c.kind === "reimbursement" ? bill : null }, t("Sent"))}>
          {c.kind === "cashless" ? t("Send approval request to {insurer}", { insurer: to }) : t("Send claim to {insurer}", { insurer: to })}</button>
        {c.channel === "email" && <small className="muted">{t("By email to {to}, with a secure link to the papers.", { to: c.claims_email || "—" })}</small>}
      </div>}
      {c.status === "query" && <div className="ins-action">
        <div className="note warn"><b>{t("{insurer} asked for:", { insurer: to })}</b> {c.last_note}</div>
        <RecordPicker citizenId={c.patient.citizen_id} value={add} onChange={setAdd} skip={c.attachments} />
        <label>{t("Note (optional)")}<input value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} /></label>
        <button className="btn" disabled={busy || (!add.length && !note.trim())} onClick={() => run("answer", { note, attachments: add }, t("Sent"))}>{t("Send to {insurer}", { insurer: to })}</button>
        <p className="muted small">{t("To attach a new report, upload it to the patient's records first.")}</p>
      </div>}
      {c.status === "approved" && <div className="ins-action">
        <b>{t("At discharge: send the final bill")}</b>
        {c.bills.length ? <>
          <label>{t("Final bill")}<select value={bill} onChange={(e) => setBill(e.target.value)}>{c.bills.map((b) => <option key={b.id} value={b.id}>{b.bill_number} · {inr(b.total)} · {t(b.status)}</option>)}</select></label>
          <button className="btn" disabled={busy || !bill} onClick={() => run("send", { bill_id: bill }, t("Final bill sent"))}>{t("Send final bill to {insurer}", { insurer: to })}</button>
        </> : <p className="muted small">{t("Make the patient's bill in Billing first.")} <Link to="/h/billing">{t("Billing desk")}</Link></p>}
      </div>}
      {c.waiting_on === "insurer" && c.channel === "email" && <details className="ins-record"><summary>{t("Record the insurer's answer")}</summary>
        <DecisionForm c={c} who="desk" onDecide={async (b) => { const r = await api.post(`${H}/claims/${id}/record-decision`, b); q.setData({ ...c, ...r }); onChanged(); toast(t("Saved")); }} />
      </details>}

      <div className="ins-cols">
        <div><b>{t("Going to the insurer")}</b><Records rows={c.records} /></div>
        <History rows={c.history} />
      </div>
      <div className="row">
        <a className="btn ghost sm" href={`/print/claim/${c.id}`} target="_blank" rel="noreferrer"><Icon name="print" size={16} /> {t("Print claim papers")}</a>
        {!["settled", "rejected", "cancelled"].includes(c.status) && <button className="linkbtn" disabled={busy} onClick={() => run("cancel", {}, t("Claim cancelled"))}>{t("Cancel claim")}</button>}
      </div>
    </div>
  );
}

// Papers insurers ask for most often, one tap each.
const DOC_ASKS = ["CT scan report", "X-ray", "MRI report", "Blood test reports", "Doctor's notes", "Itemised bill", "Discharge summary", "Photo ID"];

// Below this width a claim opens on its own, with a back button, instead of beside the list.
const WIDE = "(min-width: 1400px)";

function ClaimTable({ rows, open, onOpen }) {
  return (
    <div className="card ins-table">
      <table>
        <thead><tr><th>{t("Patient")}</th><th>{t("Insurer")}</th><th>{t("Stage")}</th><th>{t("Next")}</th></tr></thead>
        <tbody>{rows.map((c) => (
          <tr key={c.id} className={open === c.id ? "on" : ""} onClick={() => onOpen(c.id)} tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") onOpen(c.id); }}>
            <td><b>{c.patient.name}</b><small>{c.diagnosis}</small></td>
            <td>{c.insurer_name}<small className={c.channel === "app" ? "ok" : ""}>{t(c.channel === "app" ? "Tie-up · in app" : "By email")}</small></td>
            <td><ClaimBadge c={c} /></td>
            <td className="small">{c.waiting_on === "insurer" ? <><span>{t("Insurer")}</span> · <TimeLeft at={c.deadline_at} /></>
              : c.waiting_on === "hospital" ? <b className="warn-text">{t(c.status === "query" ? "Send what they asked" : "Send final bill")}</b>
              : c.waiting_on === "patient" ? (c.consent_at ? <b className="warn-text">{t("Send it")}</b> : t("Patient to allow")) : "—"}</td>
          </tr>))}</tbody>
      </table>
    </div>
  );
}

export function InsuranceDesk() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || "claims";
  const q = useData(`${H}/claims`);
  const [open, setOpen] = useState(sp.get("open"));
  const [making, setMaking] = useState(sp.get("new") || null);
  const [filter, setFilter] = useState(sp.get("open") ? "all" : "open");
  const rows = (q.data?.claims || []).filter((c) => filter === "all" ? true : filter === "open"
    ? !["settled", "rejected", "cancelled"].includes(c.status) : c.waiting_on === filter);
  const n = q.data?.counts || {};
  useEffect(() => { const i = setInterval(q.reload, 60000); return () => clearInterval(i); }, [q.reload]);
  return (
    <>
      <PageTitle title="Insurance desk">
        <button className="btn" onClick={() => setMaking("pick")}>{t("+ New claim")}</button>
      </PageTitle>
      <div className="tabs">
        {[["claims", "Claims"], ["insurers", "Insurers"]].map(([k, l]) => <button key={k} className={`tab ${tab === k ? "active" : ""}`} onClick={() => setSp(k === "claims" ? {} : { tab: k })}>{t(l)}</button>)}
      </div>
      {tab === "insurers" ? <TieUps /> : <>
        <div className="chips">
          {[["open", "Open claims"], ["hospital", `Waiting on us · ${(n.hospital || 0) + (q.data?.claims || []).filter((c) => c.status === "consent" && c.consent_at).length}`],
            ["insurer", `Waiting on insurer · ${n.insurer || 0}`], ["patient", `Waiting on patient · ${n.patient || 0}`], ["all", "All"]].map(([k, l]) => (
            <button key={k} className={`chip ${filter === k ? "on" : ""}`} onClick={() => setFilter(k)}>{t(l.split(" · ")[0])}{l.includes(" · ") ? ` · ${l.split(" · ")[1]}` : ""}</button>))}
          <span className="muted small">{t("Settled this month: {n}", { n: n.settled_month || 0 })}</span>
        </div>
        {q.loading && !q.data && <PageLoader />}
        {q.error && <div className="error">{q.error}</div>}
        {q.data && !rows.length && <Empty text="No claims here. Click + New claim, or Start a claim on a patient's page." />}
        {rows.length > 0 && <div className={`ins-desk ${open ? "ins-open" : ""}`}>
          <div className="ins-master"><ClaimTable rows={rows} open={open} onOpen={(id) => { setOpen(id); window.scrollTo(0, 0); }} /></div>
          <div className="ins-side">
            {open && <button className="btn ghost sm ins-back" onClick={() => setOpen(null)}>← {t("All claims")}</button>}
            {open ? <ClaimPanel id={open} onChanged={q.reload} /> : <div className="card ins-panel muted">{t("Pick a claim to see it here.")}</div>}
          </div>
        </div>}
      </>}
      {making && <NewClaim patientId={making === "pick" ? null : making}
        onClose={(r) => { setMaking(null); setSp({}); if (r) { q.reload(); setOpen(r.id); toast(t("Claim started")); } }} />}
    </>
  );
}

function TieUps() {
  const { session } = useAuth();
  const admin = session?.role === "hospital_admin";
  const q = useData(`${H}/tieups`);
  const [f, setF] = useState({ insurer_org_id: "", insurer_name: "", claims_email: "", cashless: true });
  const [err, setErr] = useState("");
  const other = f.insurer_org_id === "_other";
  const add = async (e) => {
    e.preventDefault(); setErr("");
    try {
      await api.post(`${H}/tieups`, { insurer_org_id: other ? null : f.insurer_org_id, insurer_name: other ? f.insurer_name : null,
        claims_email: f.claims_email || null, cashless: f.cashless });
      setF({ insurer_org_id: "", insurer_name: "", claims_email: "", cashless: true }); q.reload(); toast(t("Saved"));
    } catch (x) { setErr(x.message); }
  };
  const end = async (tu) => {
    await api.del(`${H}/tieups/${tu.id}`); q.reload();
    toast(t("{insurer} removed", { insurer: tu.insurer_name }), { undo: async () => {
      await api.post(`${H}/tieups`, { insurer_org_id: tu.insurer_org_id, insurer_name: tu.insurer_name, claims_email: tu.claims_email, cashless: tu.cashless }); q.reload(); } });
  };
  return (
    <>
      <p className="muted">{t("Insurers you have a tie-up with. Patients see you as cashless for these. Insurers on CareMyBit get claims in their own screen; the others get them by email.")}</p>
      {q.data && !q.data.tieups.length && <Empty text="No insurers yet." />}
      <div className="ins-list">
        {(q.data?.tieups || []).map((tu) => (
          <div key={tu.id} className="ins-row static">
            <div><b>{tu.insurer_name}</b><small>{[t(tu.cashless ? "Cashless" : "Claim back only"), t(tu.channel === "app" ? "Claims in CareMyBit" : "Claims by email"), tu.claims_email].filter(Boolean).join(" · ")}</small></div>
            {admin && <button className="linkbtn" onClick={() => end(tu)}>{t("Remove")}</button>}
          </div>
        ))}
      </div>
      {admin ? <form className="card form" onSubmit={add}>
        <h3>{t("Add an insurer")}</h3>
        <label>{t("Insurance company")}<select value={f.insurer_org_id} onChange={(e) => setF({ ...f, insurer_org_id: e.target.value })} required>
          <option value="">{t("Choose…")}</option>
          {(q.data?.insurers || []).map((i) => <option key={i.id} value={i.id}>{i.name} · {t("on CareMyBit")}</option>)}
          <option value="_other">{t("Another company (type the name)")}</option></select></label>
        {other && <label>{t("Company name")}<input value={f.insurer_name} onChange={(e) => setF({ ...f, insurer_name: e.target.value })} required maxLength={200} /></label>}
        {other && <label>{t("Claims email")}<input type="email" value={f.claims_email} onChange={(e) => setF({ ...f, claims_email: e.target.value })} required maxLength={255} placeholder="claims@…" /></label>}
        <label className="check"><input type="checkbox" checked={f.cashless} onChange={(e) => setF({ ...f, cashless: e.target.checked })} />{t("Cashless tie-up")}</label>
        {err && <div className="error">{err}</div>}
        <button className="btn">{t("Add insurer")}</button>
      </form> : <p className="muted small">{t("Only the hospital admin can change this list.")}</p>}
    </>
  );
}

// Printable claim papers: the claim form with the records, for the file or to hand to the patient.
export function PrintClaim() {
  const { id } = useParams();
  const q = useData(`${H}/claims/${id}`);
  useEffect(() => { if (q.data) setTimeout(() => window.print(), 400); }, [q.data]);
  if (!q.data) return <PageLoader />;
  return <ClaimPapers c={q.data} />;
}

function ClaimPapers({ c, file }) {
  return (
    <div className="print-page ins-papers">
      <h1>{t("Health insurance claim")}</h1>
      <p className="muted">{c.claim_number} · {t(c.kind === "cashless" ? "Cashless" : "Pay and claim back")} · {fmtDay(c.created_at)}</p>
      <table className="ins-kv"><tbody>
        <tr><th>{t("Hospital")}</th><td>{c.hospital_name}</td></tr>
        <tr><th>{t("Patient")}</th><td>{c.patient.name}{c.patient.healthpass_id ? ` · ${c.patient.healthpass_id}` : ""}{c.patient.dob ? ` · ${t("born {date}", { date: fmtDay(c.patient.dob) })}` : ""}{c.patient.gender ? ` · ${c.patient.gender}` : ""}</td></tr>
        <tr><th>{t("Insurer")}</th><td>{c.insurer_name}{c.policy?.tpa_name ? ` · TPA ${c.policy.tpa_name}` : ""}</td></tr>
        <tr><th>{t("Policy")}</th><td>{c.policy?.policy_number} {c.policy?.plan_name ? `· ${c.policy.plan_name}` : ""} · {t("Sum insured {amount}", { amount: inr(c.policy?.sum_insured) })}</td></tr>
        <tr><th>{t("Diagnosis")}</th><td>{c.diagnosis}</td></tr>
        {c.treatment && <tr><th>{t("Treatment")}</th><td>{c.treatment}</td></tr>}
        {c.admission && <tr><th>{t("Admission")}</th><td>{fmtDay(c.admission.admitted_at)}{c.admission.discharged_at ? ` – ${fmtDay(c.admission.discharged_at)}` : ""}{c.admission.bed ? ` · ${c.admission.ward || ""} ${c.admission.bed}` : ""}</td></tr>}
        <tr><th>{t("Amounts")}</th><td>{[c.estimate != null && `${t("Estimate")} ${inr(c.estimate)}`, c.approved != null && `${t("Approved")} ${inr(c.approved)}`, c.final != null && `${t("Final bill")} ${inr(c.final)}`, c.settled != null && `${t("Paid")} ${inr(c.settled)}`].filter(Boolean).join(" · ")}</td></tr>
        <tr><th>{t("Consent")}</th><td>{c.consent_at ? `${c.consent_by}, ${fmtDay(c.consent_at)} ${fmtTime(c.consent_at)}` : t("Not yet given")}</td></tr>
      </tbody></table>
      <ClaimMath c={c} />
      <h2>{t("Records")}</h2>
      <Records rows={c.records} fileUrl={file} />
      <History rows={c.history} />
    </div>
  );
}

// ================================================================== insurance company
let insurerFlag = null;
export function useInsurer(role) {
  const [v, setV] = useState(insurerFlag);
  useEffect(() => {
    if (role !== "verifier") return;
    if (insurerFlag) { setV(insurerFlag); return; }
    api.get("/insurer/me").then((d) => { insurerFlag = d; setV(d); }).catch(() => {});
  }, [role]);
  return role === "verifier" ? v : null;
}

export function VerifierHome() {
  const me = useInsurer("verifier");
  if (!me) return <PageLoader />;
  return <Navigate to={me.insurer && me.approved ? "/v/claims" : "/v/verify"} replace />;
}

export function InsurerClaims() {
  const q = useData("/insurer/claims");
  const [tab, setTab] = useState("waiting");
  const [open, setOpen] = useState(null);
  const rows = tab === "waiting" ? q.data?.waiting || [] : q.data?.others || [];
  useEffect(() => { if (!open && q.data?.waiting?.length && window.matchMedia(WIDE).matches) setOpen(q.data.waiting[0].id); }, [q.data]);
  useEffect(() => { const i = setInterval(q.reload, 60000); return () => clearInterval(i); }, [q.reload]);
  return (
    <>
      <PageTitle title="Claims to decide">
        <Link className="btn ghost" to="/v/hospitals">{t("Cashless hospitals")}</Link>
      </PageTitle>
      {q.data && <p className="muted">{q.data.insurer} · {t("{n} waiting · oldest first", { n: q.data.waiting.length })}</p>}
      <div className="chips">
        {[["waiting", `Waiting (${q.data?.waiting.length ?? 0})`], ["others", "Decided and in progress"]].map(([k, l]) => <button key={k} className={`chip ${tab === k ? "on" : ""}`} onClick={() => setTab(k)}>{k === "waiting" ? `${t("Waiting")} (${q.data?.waiting.length ?? 0})` : t(l)}</button>)}
      </div>
      {q.loading && !q.data && <PageLoader />}
      {q.error && <div className="error">{q.error}</div>}
      {q.data && !rows.length && <Empty text={tab === "waiting" ? "Nothing waiting. New claims from hospitals show here." : "Nothing here yet."} />}
      {rows.length > 0 && <div className={`ins-desk insurer ${open ? "ins-open" : ""}`}>
        <div className="ins-queue ins-master">
          {rows.map((c) => (
            <button key={c.id} className={`ins-qitem ${open === c.id ? "on" : ""}`} onClick={() => { setOpen(c.id); window.scrollTo(0, 0); }}>
              <span className="row-between"><b>{c.patient.name}</b>{c.waiting_on === "insurer" ? <TimeLeft at={c.deadline_at} /> : <ClaimBadge c={c} />}</span>
              <small>{t(c.stage === "final" ? (c.kind === "cashless" ? "Final bill" : "Claim back") : "Approval")} · {c.diagnosis} · {c.hospital_name}</small>
              <b className="small">{c.stage === "final" ? `${t("Bill")} ${inr(c.final)}${c.approved != null ? ` · ${t("approved")} ${inr(c.approved)}` : ""}` : `${t("Asks")} ${inr(c.estimate)}`}</b>
            </button>
          ))}
        </div>
        <div className="ins-side">
          {open && <button className="btn ghost sm ins-back" onClick={() => setOpen(null)}>← {t("All claims")}</button>}
          {open ? <InsurerClaim id={open} onChanged={q.reload} /> : <div className="card ins-panel muted">{t("Pick a claim.")}</div>}
        </div>
      </div>}
    </>
  );
}

function InsurerClaim({ id, onChanged }) {
  const q = useData(`/insurer/claims/${id}`);
  const c = q.data;
  const file = async (docId) => {
    try { await api.download(`/insurer/claims/${id}/files/${docId}`, "file"); }
    catch (x) { toast(x.message, { tone: "bad" }); }
  };
  if (!c) return <div className="card ins-panel">{q.error ? <div className="error">{q.error}</div> : <PageLoader />}</div>;
  return (
    <div className="card ins-panel">
      <div className="ins-panel-head"><div><h2>{c.patient.name} · {c.diagnosis}</h2>
        <span className="muted small">{[c.hospital_name, t("Policy {n}", { n: c.policy?.policy_number }), c.policy && t("{amount} left", { amount: inr(c.policy.cover_left) }), c.claim_number].filter(Boolean).join(" · ")}</span></div>
        <ClaimBadge c={c} /></div>
      <Amounts c={c} />
      {c.treatment && <p>{c.treatment}</p>}
      {c.waiting_on !== "insurer" && <ClaimMath c={c} />}
      <div><b>{t("Attached by the hospital")}</b><Records rows={c.records} fileUrl={file} />
        <p className="muted small">{t("Shared by the patient for this claim only.")}</p></div>
      {c.waiting_on === "insurer" && <DecisionForm c={c} onDecide={async (b) => {
        const r = await api.post(`/insurer/claims/${id}/decide`, b); q.setData(r); onChanged();
        toast(t(b.action === "approve" ? "Done. The hospital and the patient can see it now." : b.action === "query" ? "Asked. The hospital can see it now." : "Rejected."));
      }} />}
      <p className="muted small">{t("The hospital desk and the patient's phone update as soon as you decide.")}</p>
      <History rows={c.history} />
    </div>
  );
}

export function InsurerHospitals() {
  const q = useData("/insurer/hospitals");
  const [pick, setPick] = useState("");
  const add = async () => { await api.post("/insurer/hospitals", { hospital_id: pick }); setPick(""); q.reload(); toast(t("Added")); };
  const end = async (tu) => {
    await api.del(`/insurer/hospitals/${tu.id}`); q.reload();
    toast(t("{hospital} removed", { hospital: tu.hospital_name }), { undo: async () => { await api.post("/insurer/hospitals", { hospital_id: tu.hospital_id }); q.reload(); } });
  };
  return (
    <>
      <PageTitle title="Cashless hospitals"><Link className="btn ghost" to="/v/claims">{t("Claims")}</Link></PageTitle>
      <p className="muted">{t("Hospitals where your customers are cashless. Their claims come straight to your Claims screen.")}</p>
      <div className="ins-list">
        {(q.data?.tieups || []).map((tu) => (
          <div key={tu.id} className="ins-row static"><div><b>{tu.hospital_name}</b><small>{[tu.hospital_city, t(tu.cashless ? "Cashless" : "Claim back only")].filter(Boolean).join(" · ")}</small></div>
            <button className="linkbtn" onClick={() => end(tu)}>{t("Remove")}</button></div>
        ))}
      </div>
      {q.data?.hospitals?.length > 0 && <div className="card row">
        <select value={pick} onChange={(e) => setPick(e.target.value)} aria-label={t("Hospital")}><option value="">{t("Add a hospital…")}</option>
          {q.data.hospitals.map((h) => <option key={h.id} value={h.id}>{h.name}{h.city ? ` · ${h.city}` : ""}</option>)}</select>
        <button className="btn" disabled={!pick} onClick={add}>{t("Add")}</button>
      </div>}
    </>
  );
}

// ================================================================== insurer without CareMyBit (email link)
export function ClaimReply() {
  const { token } = useParams();
  const [c, setC] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.get(`/claim-reply/${token}`).then(setC).catch((x) => setErr(x.message)); }, [token]);
  const file = async (docId) => {
    try { await api.download(`/claim-reply/${token}/files/${docId}`, "file"); }
    catch (x) { setErr(x.message); }
  };
  return (
    <div className="ins-reply">
      <header className="no-print"><b>CareMyBit</b><span className="muted small">{t("Claim from a hospital")}</span></header>
      {!c && !err && <PageLoader />}
      {err && <div className="card error">{err}</div>}
      {c && <>
        <div className="card no-print">
          <div className="ins-panel-head"><div><h2>{c.patient.name} · {c.diagnosis}</h2>
            <span className="muted small">{[c.hospital_name, c.insurer_name, c.claim_number].join(" · ")}</span></div><ClaimBadge c={c} /></div>
          <Amounts c={c} />
          {c.waiting_on === "insurer" ? <DecisionForm c={c} onDecide={async (b) => { setC(await api.post(`/claim-reply/${token}`, b, false)); }} />
            : <div className="note">{t("Thank you. Your answer is with the hospital and the patient.")}</div>}
          <button className="btn ghost" onClick={() => window.print()}><Icon name="print" size={16} /> {t("Print or save as PDF")}</button>
        </div>
        <div className="card"><ClaimPapers c={c} file={file} /></div>
      </>}
    </div>
  );
}
