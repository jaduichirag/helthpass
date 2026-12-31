// Lab reports: the hospital types in the results; the patient sees what each one means.
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useData } from "../hooks";
import { t, locale } from "../i18n";
import { PageTitle, PageLoader, Empty } from "../components";

const num = (v) => { const m = String(v ?? "").replace(/,/g, "").match(/-?\d+(?:\.\d+)?/); return m ? parseFloat(m[0]) : null; };
const fmt = (n) => (n == null ? "" : Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));

export function statusOf(value, low, high) {
  const v = num(value);
  if (v == null || (low == null && high == null)) return "unknown";
  if (high != null && v > high) return v <= high * 1.1 ? "slightly_high" : "high";
  if (low != null && v < low) return v >= low * 0.9 ? "slightly_low" : "low";
  return "normal";
}
const LABEL = { normal: "Normal", slightly_high: "Slightly high", high: "High", slightly_low: "Slightly low", low: "Low", unknown: "No range" };
const TONE = { normal: "ok", slightly_high: "warn", slightly_low: "warn", high: "bad", low: "bad", unknown: "plain" };
export const offRange = (r) => r.status !== "normal" && r.status !== "unknown";

export function rangeText(r) {
  const u = r.unit ? ` ${r.unit}` : "";
  if (r.low != null && r.high != null) return `${fmt(r.low)}–${fmt(r.high)}${u}`;
  if (r.high != null) return t("below {n}", { n: fmt(r.high) + u });
  if (r.low != null) return t("above {n}", { n: fmt(r.low) + u });
  return "";
}

// Where the value sits: a band for the usual range, with a dot for the result.
function RangeBar({ r }) {
  const v = num(r.value);
  if (v == null || (r.low == null && r.high == null)) return null;
  const lo = r.low ?? 0, hi = r.high ?? (lo * 2 || 1);
  const span = hi - lo || hi || 1;
  const min = Math.min(r.low == null ? 0 : Math.max(0, lo - span * 0.5), v), max = Math.max(hi + span * 0.5, v);
  const pos = (x) => `${Math.max(2, Math.min(98, ((x - min) / (max - min)) * 100))}%`;
  return (
    <div className="lab-bar" aria-hidden="true">
      <span className="lab-band" style={{ left: pos(lo), width: `calc(${pos(hi)} - ${pos(lo)})` }} />
      <span className={"lab-dot " + TONE[r.status]} style={{ left: pos(v) }} />
    </div>
  );
}

const monthYear = (iso) => new Date(iso + "T00:00:00").toLocaleDateString(locale(), { month: "short", year: "numeric" });
const DIRECTION = { back: ["Back in the usual range", "ok"], toward: ["Moving toward the usual range", "ok"],
  away: ["Moving away from the usual range", "bad"], steady: ["In the usual range each time", "ok"],
  same: ["About the same", "plain"], up: ["Going up", "plain"], down: ["Going down", "plain"] };

// "Moving toward the usual range · 6.6 in Apr 2026, now 5.9"
export function TrendLine({ tr }) {
  if (!tr) return null;
  const [label, tone] = DIRECTION[tr.direction] || DIRECTION.same;
  return (
    <p className={"lab-trend " + tone}>
      <b>{tr.change === "up" ? "↗" : tr.change === "down" ? "↘" : "→"} {t(label)}</b>
      <span>{t("{from} in {date}, now {to}", { from: tr.from, date: monthYear(tr.from_date), to: tr.to })}</span>
    </p>
  );
}

// A line through each value, over the usual range as a band. Small on a result, bigger on the trends page.
export function TrendChart({ pts, low, high, big }) {
  const W = big ? 640 : 220, H = big ? 190 : 54, P = big ? { l: 12, r: 12, t: 30, b: 30 } : { l: 6, r: 6, t: 8, b: 8 };
  const vals = pts.map((p) => p.value);
  // Include the range's edges, so a "below 100" band shows even when every value is above it.
  let min = Math.min(...vals, low ?? Infinity, high ?? Infinity), max = Math.max(...vals, high ?? -Infinity, low ?? -Infinity);
  if (!isFinite(min)) min = Math.min(...vals); if (!isFinite(max)) max = Math.max(...vals);
  const pad = (max - min) * 0.15 || Math.abs(max) * 0.1 || 1; min -= pad; max += pad;
  if (low == null && min < 0 && vals.every((v) => v >= 0)) min = 0;
  const x = (i) => P.l + (pts.length === 1 ? (W - P.l - P.r) / 2 : (i * (W - P.l - P.r)) / (pts.length - 1));
  const y = (v) => P.t + (1 - (v - min) / (max - min)) * (H - P.t - P.b);
  const top = high != null ? y(Math.min(high, max)) : P.t, bot = low != null ? y(Math.max(low, min)) : H - P.b;
  const tone = (p) => TONE[p.status || statusOf(p.value, low, high)];
  return (
    <svg className={"lab-chart" + (big ? " big" : "")} viewBox={`0 0 ${W} ${H}`} role="img"
      aria-label={pts.map((p) => `${monthYear(p.date)}: ${fmt(p.value)}`).join(", ")}>
      {(low != null || high != null) && <rect x={P.l} width={W - P.l - P.r} y={top} height={Math.max(0, bot - top)} className="lab-cband" rx="4" />}
      <polyline points={pts.map((p, i) => `${x(i)},${y(p.value)}`).join(" ")} className="lab-cline" />
      {pts.map((p, i) => (
        <g key={i}>
          <circle cx={x(i)} cy={y(p.value)} r={big ? 6 : 3.5} className={"lab-cdot " + tone(p)} />
          {big && <text x={x(i)} y={y(p.value) - 12} className="lab-cval">{p.shown ?? fmt(p.value)}</text>}
          {big && <text x={x(i)} y={H - 8} className="lab-cdate">{monthYear(p.date)}</text>}
        </g>
      ))}
    </svg>
  );
}

function ResultRow({ r }) {
  const off = offRange(r);
  const [open, setOpen] = useState(off);
  const range = rangeText(r);
  return (
    <li className={"lab-row " + TONE[r.status]}>
      <button type="button" className="lab-main" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="lab-name"><b>{r.test}</b>
          {range && <small>{r.range_from === "usual" ? t("Usual range {range}", { range }) : t("Lab range {range}", { range })}</small>}</span>
        <span className="lab-val"><b>{r.value}</b>{r.unit && <small>{r.unit}</small>}</span>
        <span className={"pill " + TONE[r.status]}>{t(LABEL[r.status])}</span>
      </button>
      {r.history ? (
        <div className="lab-hist"><TrendChart pts={r.history} low={r.low} high={r.high} /><TrendLine tr={r.trend} /></div>
      ) : <RangeBar r={r} />}
      {open && (r.what || r.meaning) && (
        <div className="lab-more">
          {r.what && <p><b>{t("What it measures")}</b> {t(r.what)}</p>}
          {r.meaning && <p><b>{t("What this can mean")}</b> {t(r.meaning)}</p>}
          {!off && r.status === "normal" && <p className="muted">{t("This is in the usual range.")}</p>}
        </div>
      )}
    </li>
  );
}

// The patient's view of one report.
export function LabResults({ results, total, off: offCount, trendsTo = "/lab-trends" }) {
  const off = offCount ?? results.filter(offRange).length;
  total = total ?? results.length;
  return (
    <div className="lab">
      <p className={"lab-sum " + (off ? "warn" : "ok")}>
        {off ? (off === 1 && total === 1 ? t("1 result is outside the usual range") : t("{n} of {total} results are outside the usual range", { n: off, total }))
          : t("All {n} results are in the usual range", { n: total })}
      </p>
      <ul className="lab-list">{results.map((r, i) => <ResultRow key={i} r={r} />)}</ul>
      {trendsTo && results.some((r) => r.trend) && <Link className="small lab-tlink" to={trendsTo}>{t("See how your results changed over time")}</Link>}
      <p className="muted small lab-note">{t("This explains your results in simple words. It isn't a diagnosis: talk to your doctor about what to do.")}</p>
    </div>
  );
}

// The hospital types the results in. Pick a panel to fill in the usual tests.
const EMPTY = { test: "", value: "", unit: "", low: "", high: "" };
export function LabReportForm({ citizenId, onDone }) {
  const cat = useData("/hospitals/lab-tests");
  const [type, setType] = useState("");
  const [rows, setRows] = useState([{ ...EMPTY }]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const tests = cat.data?.tests || [];
  const byName = useMemo(() => Object.fromEntries(tests.map((x) => [x.name.toLowerCase(), x])), [tests]);
  const byKey = useMemo(() => Object.fromEntries(tests.map((x) => [x.key, x])), [tests]);
  const fromTest = (x) => ({ test: x.name, value: "", unit: x.unit, low: x.low ?? "", high: x.high ?? "" });

  const pickPanel = (p) => {
    setType(p.name);
    const keep = rows.filter((r) => r.test || r.value);
    const have = new Set(keep.map((r) => r.test.toLowerCase()));
    setRows([...keep, ...p.tests.map((k) => byKey[k]).filter((x) => x && !have.has(x.name.toLowerCase())).map(fromTest)]);
  };
  const setRow = (i, k, v) => setRows(rows.map((r, j) => {
    if (j !== i) return r;
    const n = { ...r, [k]: v };
    const known = k === "test" && byName[v.toLowerCase()];
    if (known && !r.unit && r.low === "" && r.high === "") return { ...n, unit: known.unit, low: known.low ?? "", high: known.high ?? "" };
    return n;
  }));
  const filled = rows.filter((r) => r.test.trim() && String(r.value).trim());
  const save = async () => {
    setErr("");
    if (!type.trim()) { setErr("Add the report type, e.g. Lipid profile."); return; }
    setBusy(true);
    try {
      await api.post("/hospitals/reports", { citizen_id: citizenId, report_type: type.trim(), results: filled.map((r) => ({
        test: r.test.trim(), value: String(r.value).trim(), unit: r.unit || null,
        low: r.low === "" ? null : parseFloat(r.low), high: r.high === "" ? null : parseFloat(r.high) })) });
      onDone();
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  return (<>
    {err && <div className="error">{err}</div>}
    <label>Report type</label>
    <input value={type} onChange={(e) => setType(e.target.value)} placeholder="e.g. Lipid profile, CBC, X-ray chest" />
    {cat.data?.panels && <div className="chips lab-panels">{cat.data.panels.map((p) => (
      <button key={p.name} type="button" className={"chip" + (type === p.name ? " on" : "")} onClick={() => pickPanel(p)}>{p.name}</button>
    ))}</div>}
    <label>Results <small className="muted">(optional: the patient sees what each one means)</small></label>
    <datalist id="lab-tests">{tests.map((x) => <option key={x.key} value={x.name} />)}</datalist>
    <div className="lab-form">
      <div className="lab-fhead"><span>Test</span><span>Result</span><span>Unit</span><span>Normal range</span><span /></div>
      {rows.map((r, i) => {
        const st = statusOf(r.value, r.low === "" ? null : +r.low, r.high === "" ? null : +r.high);
        return (
          <div key={i} className="lab-frow">
            <input list="lab-tests" aria-label="Test" value={r.test} onChange={(e) => setRow(i, "test", e.target.value)} placeholder="Haemoglobin" />
            <span className="lab-fval"><input aria-label="Result" inputMode="decimal" value={r.value} onChange={(e) => setRow(i, "value", e.target.value)} />
              {r.value !== "" && st !== "unknown" && <i className={"lab-flag " + TONE[st]} title={LABEL[st]}>{st === "normal" ? "✓" : st.endsWith("high") ? "H" : "L"}</i>}</span>
            <input aria-label="Unit" value={r.unit} onChange={(e) => setRow(i, "unit", e.target.value)} />
            <span className="lab-frange"><input aria-label="Low" inputMode="decimal" value={r.low} onChange={(e) => setRow(i, "low", e.target.value)} />–
              <input aria-label="High" inputMode="decimal" value={r.high} onChange={(e) => setRow(i, "high", e.target.value)} /></span>
            <button type="button" className="icon-x" aria-label="Remove" onClick={() => setRows(rows.length > 1 ? rows.filter((_, j) => j !== i) : [{ ...EMPTY }])}>×</button>
          </div>
        );
      })}
    </div>
    <button type="button" className="btn ghost sm section-gap" onClick={() => setRows([...rows, { ...EMPTY }])}>+ Add test</button>
    <p className="muted small">The usual range fills in for common tests. Change it to your lab's range if it differs.</p>
    <button className="btn section-gap" style={{ width: "100%" }} disabled={busy} onClick={save}>
      {filled.length ? `Save report with ${filled.length} result${filled.length > 1 ? "s" : ""}` : "Save report"}</button>
  </>);
}

// Every test with two or more results, for me or someone I look after.
export function LabTrends() {
  const [params, setParams] = useSearchParams();
  const person = params.get("person") || "";
  const d = useData("/citizens/lab-trends" + (person ? `?person=${person}` : ""));
  if (d.loading && !d.data) return <PageLoader />;
  if (d.error) return <div className="error">{d.error}</div>;
  const { tests = [], people = [], person: who } = d.data || {};
  const better = tests.filter((x) => ["back", "toward"].includes(x.trend?.direction)).length;
  const worse = tests.filter((x) => x.trend?.direction === "away").length;
  return (
    <div className="trends">
      <PageTitle title="Lab trends"><Link className="btn ghost sm" to="/history?type=Reports">{t("All reports")}</Link></PageTitle>
      <p className="muted trend-sub">{who && who.relation !== "You" ? t("How {name}'s results changed over time", { name: who.name })
        : t("How your results changed over time")}</p>
      {people.length > 1 && (
        <div className="chips trend-people">{people.map((p) => (
          <button key={p.id} className={"chip" + (who?.id === p.id ? " on" : "")}
            onClick={() => setParams(p.relation === "You" ? {} : { person: p.id }, { replace: true })}>{p.relation === "You" ? t("You") : p.name}</button>
        ))}</div>
      )}
      {!tests.length ? (
        <Empty text={t("No trends yet. When a test has been done twice or more, you'll see here how it changed.")} />
      ) : (<>
        <p className="lab-sum plain">{[
          t("{n} tests with more than one result", { n: tests.length }),
          better && t("{n} getting better", { n: better }),
          worse && t("{n} need a look", { n: worse }),
        ].filter(Boolean).join(" · ")}</p>
        <div className="trend-grid">{tests.map((x) => (
          <section key={x.key} className={"card trend-card " + TONE[x.status]}>
            <div className="trend-head">
              <div><h2>{x.test}</h2>{rangeText(x) && <small>{t("Usual range {range}", { range: rangeText(x) })}</small>}</div>
              <div className="lab-val"><b>{x.latest}</b>{x.unit && <small>{x.unit}</small>}</div>
              <span className={"pill " + TONE[x.status]}>{t(LABEL[x.status])}</span>
            </div>
            <TrendLine tr={x.trend} />
            <TrendChart pts={x.points} low={x.low} high={x.high} big />
            {x.what && <p className="muted small">{t(x.what)}</p>}
          </section>
        ))}</div>
        <p className="muted small lab-note">{t("This explains your results in simple words. It isn't a diagnosis: talk to your doctor about what to do.")}</p>
      </>)}
    </div>
  );
}
