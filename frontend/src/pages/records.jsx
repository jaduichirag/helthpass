// Records: every record, grouped into the visit it came from.
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useData } from "../hooks";
import { t, locale } from "../i18n";
import { Empty, Icon, Modal, PageLoader } from "../components";
import { LabResults } from "./lab";
import { AddReport, ReportStatus } from "./selfreport";

// Which filter each kind of record belongs to.
const GROUP = {
  visit: "Visits", vitals: "Visits", admission: "Visits", discharge: "Visits", referral: "Visits", surgery: "Visits",
  prescription: "Prescriptions", report: "Reports", document: "Reports", scan: "Scans",
  certificate: "Certificates", vaccination: "Vaccinations", diagnosis: "Conditions", bill: "Bills",
};
const FILTERS = ["Visits", "Prescriptions", "Reports", "Scans", "Certificates", "Vaccinations", "Conditions", "Bills"];
const KIND = {
  visit: ["Visit note", "#0b7a75"], vitals: ["Vitals", "#0b7a75"], admission: ["Admission", "#2557c7"],
  discharge: ["Discharge", "#2557c7"], referral: ["Referral", "#6d4bd8"], surgery: ["Surgery", "#b83268"],
  prescription: ["Prescription", "#12a39b"], report: ["Report", "#b26a00"], document: ["Document", "#b26a00"],
  scan: ["Scan", "#2557c7"], certificate: ["Certificate", "#6d4bd8"], vaccination: ["Vaccination", "#127a46"],
  diagnosis: ["Condition", "#c2362f"], bill: ["Bill", "#5b6b78"],
};
// Common frequencies as the morning-noon-night code doctors write.
const CODE = { "once daily": "1-0-0", "once a day": "1-0-0", "twice daily": "1-0-1", "twice a day": "1-0-1",
  "thrice daily": "1-1-1", "three times daily": "1-1-1", "three times a day": "1-1-1", "at night": "0-0-1", "at bedtime": "0-0-1" };
const doseCode = (f) => (f ? CODE[f.trim().toLowerCase()] || (/^[0-9½]-[0-9½]-[0-9½]$/.test(f.trim()) ? f.trim() : null) : null);

const ORDER = ["visit", "vitals", "prescription", "diagnosis", "surgery", "admission", "discharge", "referral", "report", "scan",
  "document", "certificate", "vaccination", "bill"];
const STATUS = { issued: "Issued", final: "Final", pending: "Pending", active: "Active", resolved: "Resolved", chronic: "Chronic",
  revoked: "Revoked", expired: "Expired", preliminary: "Preliminary", cured: "Cured", controlled: "Controlled" };
const nice = (s) => (s && STATUS[s.toLowerCase()] ? t(STATUS[s.toLowerCase()]) : s);
const dayKey = (d) => d.slice(0, 10);
const inr = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");

function groupTitle(items) {
  const visit = items.find((e) => e.kind === "visit");
  if (visit) return visit.title.replace(/^.*? visit — /, "");
  const pick = items.find((e) => e.kind === "surgery") || items.find((e) => e.kind === "admission")
    || items.find((e) => e.kind === "prescription") || items[0];
  if (pick.kind === "prescription") return pick.description?.split(" — ")[0] || t("Prescription");
  if (pick.kind === "diagnosis") return pick.title.replace(/^Diagnosis: /, t("Diagnosed:") + " ");
  return pick.title;
}

// Records from the same day at the same hospital belong to one visit. Newest first if rows are.
export function groupVisits(rows) {
  const map = new Map();
  for (const e of rows) {
    const k = `${dayKey(e.date)}|${e.hospital || ""}`;
    if (!map.has(k)) map.set(k, { key: k, date: e.date, hospital: e.hospital, items: [] });
    map.get(k).items.push(e);
  }
  return [...map.values()].map((g) => {
    const items = [...g.items].sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind));
    return { ...g, title: groupTitle(g.items), doctor: g.items.map((e) => e.doctor).find(Boolean),
      items, kinds: [...new Set(items.map((e) => e.kind))] };
  });
}
export const kindLabel = (k) => t(KIND[k]?.[0] || k);

export function Records() {
  const q = useData("/citizens/timeline");
  const bills = useData("/billing/mine");
  const [params, setParams] = useSearchParams();
  const find = params.get("q") || "";
  const type = params.get("type") || "";
  const [open, setOpen] = useState(null);
  const [adding, setAdding] = useState(false);
  const set = (k, v) => { const p = Object.fromEntries(params); if (v) p[k] = v; else delete p[k]; setParams(p, { replace: true }); };

  const all = useMemo(() => {
    const rows = [...(q.data || [])];
    for (const b of bills.data || []) {
      rows.push({ kind: "bill", title: b.bill_number, date: b.created_at, hospital: b.hospital, ref_id: b.id,
        description: b.items.map((i) => i.description).join(", "), bill: b });
    }
    return rows.sort((a, b) => (a.date < b.date ? 1 : -1));
  }, [q.data, bills.data]);

  const counts = useMemo(() => {
    const c = {};
    const seen = new Set();
    for (const e of all) {
      const g = GROUP[e.kind] || "Visits";
      const k = g + dayKey(e.date) + e.hospital;
      if (!seen.has(k)) { seen.add(k); c[g] = (c[g] || 0) + 1; }
    }
    return c;
  }, [all]);

  const words = find.toLowerCase().split(/\s+/).filter(Boolean);
  const groups = useMemo(() => {
    return groupVisits(all).filter((g) => {
      if (type && !g.items.some((e) => (GROUP[e.kind] || "Visits") === type)) return false;
      if (!words.length) return true;
      const text = g.items.flatMap((e) => [e.title, e.description, e.hospital, e.doctor, t(KIND[e.kind]?.[0] || e.kind),
        ...(e.items || []).map((m) => m.medicine), ...(e.details || []).map((r) => `${r.label} ${r.value}`)])
        .filter(Boolean).join(" ").toLowerCase();
      return words.every((w) => text.includes(w));
    });
  }, [all, type, find]);

  const ref = params.get("ref");
  const refKey = ref && groups.find((g) => g.items.some((e) => e.ref_id === ref))?.key;
  const selKey = open && groups.some((g) => g.key === open) ? open : refKey || groups[0]?.key;
  const sel = groups.find((g) => g.key === selKey);
  const nRecords = all.length;
  const nVisits = new Set(all.map((e) => `${dayKey(e.date)}|${e.hospital || ""}`)).size;
  const nHosp = new Set(all.map((e) => e.hospital).filter(Boolean)).size;
  let lastYear = null;

  return (
    <div className="rec-page">
      <div className="rec-head">
        <div><h1>{t("Records")}</h1>
          {q.data && <p className="muted">{nHosp === 1 ? t("{n} records from {v} visits at 1 hospital", { n: nRecords, v: nVisits }) : t("{n} records from {v} visits at {h} hospitals", { n: nRecords, v: nVisits, h: nHosp })}</p>}</div>
        <div className="row tight">
          <button className="btn ghost" onClick={() => setAdding(true)}><Icon name="plus" size={17} />{t("Add an old report")}</button>
          <Link className="btn" to="/sharing?share=1"><Icon name="share" size={17} />{t("Share with a doctor")}</Link>
        </div>
      </div>
      {adding && <AddReport onClose={() => setAdding(false)} onAdded={() => { setAdding(false); q.reload(); }} />}
      <div className="rec-tools">
        <label className="rec-search"><Icon name="search" size={18} />
          <span className="sr-only">{t("Search my records")}</span>
          <input type="search" value={find} placeholder={t("Search: metformin, knee, Dr. Sharma…")} onChange={(e) => set("q", e.target.value)} />
        </label>
        <div className="rec-filters" role="group" aria-label={t("Show")}>
          <button className={!type ? "on" : ""} aria-pressed={!type} onClick={() => set("type", "")}>{t("All")}</button>
          {FILTERS.filter((f) => counts[f] || f === type).map((f) => (
            <button key={f} className={type === f ? "on" : ""} aria-pressed={type === f} onClick={() => set("type", type === f ? "" : f)}>
              {t(f)} <span>{counts[f] || 0}</span></button>
          ))}
        </div>
      </div>
      {!q.data && !q.error && <PageLoader />}
      {q.error && <div className="error">{q.error}</div>}
      {q.data && !all.length && (
        <Empty text={t("No records yet. Show your CareMyBit ID at your next hospital visit and your records will start building here.")} />
      )}
      {q.data && all.length > 0 && !groups.length && (
        <div className="card rec-none"><p>{find ? t("Nothing matches “{q}”.", { q: find }) : t("Nothing here yet.")}</p>
          <button className="btn ghost" onClick={() => setParams({}, { replace: true })}>{t("Show all records")}</button></div>
      )}
      {groups.length > 0 && (
        <div className="rec-grid">
          <div className="rec-list">
            {groups.map((g) => {
              const y = new Date(g.date).getFullYear();
              const head = y !== lastYear ? y : null;
              lastYear = y;
              const on = g.key === selKey;
              const d = new Date(g.date);
              return (
                <div key={g.key}>
                  {head && <div className="rec-year">{head}</div>}
                  <button className={`rec-visit ${on ? "on" : ""}`} aria-expanded={on} onClick={() => setOpen(g.key)}>
                    <span className="rec-day"><b>{d.getDate()}</b><small>{d.toLocaleDateString(locale(), { month: "short" })}</small></span>
                    <span className="rec-main"><b>{g.title}</b>
                      <small>{[g.hospital, g.doctor].filter(Boolean).join(" · ")}</small>
                      <span className="rec-kinds">{g.kinds.map((k) => <span key={k}>{t(KIND[k]?.[0] || k)}</span>)}
                        {g.items.some((e) => e.imported) && <span className="old-rec">{t("From old records")}</span>}
                        {g.items.filter((e) => e.patient_status).slice(0, 1).map((e) => <ReportStatus key="s" status={e.patient_status} hospital={e.hospital} />)}</span></span>
                    <Icon name="chevron" size={18} />
                  </button>
                  {on && <div className="rec-inline"><VisitDetail g={g} onChanged={q.reload} /></div>}
                </div>
              );
            })}
          </div>
          {sel && <div className="rec-side"><VisitDetail g={sel} onChanged={q.reload} /></div>}
        </div>
      )}
    </div>
  );
}

function VisitDetail({ g, onChanged }) {
  const [qr, setQr] = useState(null);
  const day = new Date(g.date).toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  const visit = g.items.find((e) => e.printable && e.ref_id);
  const showQr = async (id) => { try { setQr(await api.get(`/certificates/${id}/qr`)); } catch (e) { alert(e.message); } };
  return (
    <section className="card rec-detail" aria-label={t("Visit details")}>
      <div className="rec-dhead">
        <div><small className="muted">{day}</small><h2>{g.title}</h2>
          <p className="muted">{[g.hospital, g.doctor].filter(Boolean).join(" · ")}</p></div>
        <div className="row">
          {visit && <Link className="btn ghost sm" to={`/print/visit/${visit.ref_id}`}><Icon name="print" size={16} />{t("Print")}</Link>}
          <Link className="btn sm" to="/sharing?share=1"><Icon name="share" size={16} />{t("Share")}</Link>
        </div>
      </div>
      {g.items.map((e, i) => {
        const [label, color] = KIND[e.kind] || [e.kind, "#5b6b78"];
        return (
          <article key={i} className="rec-item">
            <div className="rec-ihead">
              <span className="rec-dot" style={{ background: color }} />
              <span className="rec-kind">{t(label)}</span>
              <b>{e.kind === "visit" ? e.title.split(" — ")[0] : e.title}</b>
              {e.imported && <span className="old-rec" title={t("Brought in from the hospital's old system. No one was alerted.")}>{t("From old records")}</span>}
              <ReportStatus status={e.patient_status} reason={e.review_reason} hospital={e.hospital} />
              <span className="rec-act">
                {e.kind === "prescription" && <button className="linkish" onClick={() => api.download(`/prescriptions/${e.ref_id}/pdf`, `${e.title}.pdf`).catch((x) => alert(x.message))}>{t("Download")}</button>}
                {e.kind === "document" && <button className="linkish" onClick={() => api.download(`/documents/${e.ref_id}/download`, e.title).catch((x) => alert(x.message))}>{t("Open file")}</button>}
                {e.patient_status && e.patient_status !== "approved" && <button className="linkish danger-text" onClick={async () => {
                  if (!window.confirm(t("Remove this report you added?"))) return;
                  try { await api.del(`/my-reports/${e.ref_id}`); onChanged && onChanged(); } catch (x) { alert(x.message); }
                }}>{t("Remove")}</button>}
                {e.kind === "scan" && <Link to={`/scans/${e.ref_id}`}>{t("View images")}</Link>}
                {e.kind === "certificate" && <button className="linkish" onClick={() => showQr(e.ref_id)}>{t("Show QR")}</button>}
                {e.kind === "bill" && <Link to={`/print/my-bill/${e.ref_id}`}>{e.bill.status === "paid" ? t("Receipt") : t("View bill")}</Link>}
              </span>
            </div>
            {e.patient_status === "rejected" && e.review_reason && <p className="small rs-why">{t("{hospital} said: {reason}", { hospital: e.hospital || t("The hospital"), reason: e.review_reason })}</p>}
            {e.kind === "bill" ? (
              <p>{e.description} · <b>{inr(e.bill.total)}</b>{e.bill.balance > 0 && e.bill.status !== "cancelled" && <span className="due"> · {t("{amount} due", { amount: inr(e.bill.balance) })}</span>}</p>
            ) : e.kind === "report" && e.results ? (
              <LabResults results={e.results} />
            ) : e.kind === "prescription" && e.items ? (
              <>
                {e.description && <p className="muted">{e.description.split(" — ")[0]}</p>}
                <div className="rec-meds">{e.items.map((m, k) => {
                  const code = doseCode(m.frequency);
                  return (
                    <div key={k} className="rec-med"><b>{m.medicine}{m.dosage && <span> {m.dosage}</span>}</b>
                      <span>{code && <b className="dose-code">{code}</b>} {(!code || code !== m.frequency) && m.frequency}</span>
                      <span className="muted">{[m.duration, m.instructions].filter(Boolean).join(" · ")}</span></div>
                  );
                })}</div>
                <Link className="small" to="/family?person=me">{t("Set reminders for these medicines")}</Link>
              </>
            ) : (
              <>
                {e.description && e.kind !== "visit" && <p className="muted">{nice(e.description)}</p>}
                {e.kind === "visit" && e.description && <p>{e.description}</p>}
                {e.details?.length > 0 && <dl className="note-dl">{e.details.map((r, k) => <div key={k}><dt>{r.label}</dt><dd>{r.value}</dd></div>)}</dl>}
              </>
            )}
          </article>
        );
      })}
      {qr && (
        <Modal title={qr.certificate_number} onClose={() => setQr(null)}>
          <div style={{ textAlign: "center" }}>
            <img className="qr" src={qr.qr_image} alt={t("Certificate QR code")} />
            <p className="muted small">{[qr.issuing_hospital, qr.issuing_doctor].filter(Boolean).join(" · ")}</p>
            <p className="muted small">{t("Anyone can check this certificate on the public verification page.")}</p>
          </div>
        </Modal>
      )}
    </section>
  );
}
