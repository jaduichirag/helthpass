// Lab reports: the hospital types in the results; the patient sees what each one means.
import { useMemo, useState } from "react";
import { api } from "../api";
import { useData } from "../hooks";
import { t } from "../i18n";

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
      <RangeBar r={r} />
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
export function LabResults({ results, total, off: offCount }) {
  const off = offCount ?? results.filter(offRange).length;
  total = total ?? results.length;
  return (
    <div className="lab">
      <p className={"lab-sum " + (off ? "warn" : "ok")}>
        {off ? (off === 1 && total === 1 ? t("1 result is outside the usual range") : t("{n} of {total} results are outside the usual range", { n: off, total }))
          : t("All {n} results are in the usual range", { n: total })}
      </p>
      <ul className="lab-list">{results.map((r, i) => <ResultRow key={i} r={r} />)}</ul>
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
