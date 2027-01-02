// Bring in old records: the hospital admin brings patients and their medical history in from the
// old system, one Excel or CSV file at a time. Check first (nothing is saved), then bring it in;
// every file can be undone. The rules are in backend/app/imports.py.
import { useMemo, useRef, useState } from "react";
import { api } from "../api";
import { useData } from "../hooks";
import { Icon, Modal, PageLoader, PageTitle, toast } from "../components";
import { t } from "../i18n";
import { OldFiles, TellPatients } from "./importfiles";

const KIND_ICON = { patients: "patients", visits: "visit", diagnoses: "care", medicines: "pill", labs: "flask",
  allergies: "alert", vaccines: "syringe", surgeries: "cert", documents: "records" };
const KIND_HINT = {
  patients: "Start here: names, mobile numbers, old patient numbers",
  visits: "Dates, reasons, doctor and notes", diagnoses: "Conditions and since when",
  medicines: "Old prescriptions, line by line", labs: "Test results with their ranges",
  allergies: "Shown as “check with patient”", vaccines: "Vaccines given and when", surgeries: "Operations and outcomes",
  documents: "PDFs and photos of old reports, many at once",
};
const newPts = (n) => (n === 1 ? t("1 new patient") : t("{n} new patients", { n }));
const fmt = (s) => (s ? new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");

function saveCsv(name, rows) {
  const cell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const blob = new Blob(["\ufeff" + rows.map((r) => r.map(cell).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
}

function problemRows(problems) {
  const cols = [];
  problems.forEach((p) => Object.keys(p.values || {}).forEach((k) => { if (!cols.includes(k)) cols.push(k); }));
  return [[t("Row"), t("Why it was skipped"), ...cols], ...problems.map((p) => [p.row, p.reason, ...cols.map((c) => p.values?.[c] ?? "")])];
}

export default function ImportRecords() {
  const kinds = useData("/hospitals/imports/kinds");
  const hist = useData("/hospitals/imports");
  const [kind, setKind] = useState("");
  const [file, setFile] = useState(null);
  const [info, setInfo] = useState(null);       // columns, sample, rows
  const [map, setMap] = useState({});
  const [order, setOrder] = useState("dmy");
  const [check, setCheck] = useState(null);
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [undoing, setUndoing] = useState(null);
  const [moreWho, setMoreWho] = useState(false);
  const [telling, setTelling] = useState(null);
  const input = useRef(null);

  const spec = useMemo(() => (kinds.data || []).find((k) => k.kind === kind), [kinds.data, kind]);
  const reset = (keepKind) => {
    setFile(null); setInfo(null); setMap({}); setCheck(null); setDone(null); setErr("");
    if (!keepKind) setKind("");
    if (input.current) input.current.value = "";
  };
  const form = (f = file) => {
    const fd = new FormData();
    fd.append("kind", kind); fd.append("file", f);
    fd.append("mapping", JSON.stringify(map)); fd.append("date_order", order);
    return fd;
  };
  const pick = async (f) => {
    if (!f) return;
    setErr(""); setCheck(null); setDone(null); setBusy("inspect");
    try {
      const fd = new FormData(); fd.append("kind", kind); fd.append("file", f);
      const r = await api.upload("/hospitals/imports/inspect", fd);
      setFile(f); setInfo(r); setMap(r.mapping);
    } catch (e) { setErr(e.message); setFile(null); setInfo(null); if (input.current) input.current.value = ""; }
    setBusy("");
  };
  const runCheck = async () => {
    setErr(""); setBusy("check");
    try { setCheck(await api.upload("/hospitals/imports/check", form())); }
    catch (e) { setErr(e.message); }
    setBusy("");
  };
  const bringIn = async () => {
    setErr(""); setBusy("import");
    try {
      const r = await api.upload("/hospitals/imports", form());
      setDone(r); setCheck(null); hist.reload();
      { const n = r.added + (r.matched || 0); toast(n === 1 ? t("1 record brought in") : t("{n} records brought in", { n })); }
    } catch (e) { setErr(e.message); }
    setBusy("");
  };
  const undo = async (b) => {
    setBusy("undo");
    try {
      const r = await api.post(`/hospitals/imports/${b.id}/undo`, {});
      toast(t("Undone: {n} records removed", { n: r.removed }) + (r.patients_removed ? " · " + newPts(r.patients_removed) + " " + t("removed") : ""));
      if (r.patients_kept) toast(t("{n} patients stay: they signed in or have other records", { n: r.patients_kept }));
      setUndoing(null); hist.reload();
    } catch (e) { setErr(e.message); }
    setBusy("");
  };

  const sample = (col) => {
    if (!info || !col) return "";
    const i = info.columns.indexOf(col);
    return (info.sample || []).map((r) => r[i]).find((v) => v) || "";
  };
  const fields = spec?.fields || [];
  const MAIN_WHO = ["patient_number", "name", "mobile"];
  const allWho = fields.filter((f) => f.patient);
  const who = moreWho ? allWho : allWho.filter((f) => MAIN_WHO.includes(f.key) || map[f.key]);
  const hiddenWho = allWho.length - who.length;
  const what = fields.filter((f) => !f.patient);
  const missing = what.filter((f) => f.required && !map[f.key]);
  const noWho = !who.some((f) => map[f.key]);
  const ready = check ? check.added + (check.matched || 0) : 0;

  const FieldRow = ({ f }) => (
    <tr>
      <td><b>{t(f.label)}</b>{f.required && <span className="req"> *</span>}{f.hint && <small className="muted block">{t(f.hint)}</small>}</td>
      <td>
        <select value={map[f.key] || ""} onChange={(e) => { setMap({ ...map, [f.key]: e.target.value || null }); setCheck(null); }}>
          <option value="">{t("— not in this file —")}</option>
          {info.columns.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </td>
      <td className="muted small imp-sample">{String(sample(map[f.key]))}</td>
    </tr>
  );

  return (
    <>
      <PageTitle title={t("Bring in old records")} />
      <p className="muted imp-lead">{t("Move patients and their history from your old system, one file at a time.")}</p>
      <div className="card imp-rules">
        <div><Icon name="bell" /><span>{t("Patients get no alerts for old records.")}</span></div>
        <div><Icon name="records" /><span>{t("Each record keeps its old date and is marked “From old records”.")}</span></div>
        <div><Icon name="pill" /><span>{t("Old medicines are never shown as current and start no refill reminders.")}</span></div>
        <div><Icon name="undo" /><span>{t("Check first, nothing is saved. Every file can be undone.")}</span></div>
      </div>
      {err && <div className="error">{err}</div>}

      {/* 1. What is in the file */}
      <section className="card section-gap">
        <h2 className="imp-step"><span>1</span>{t("What is in the file?")}</h2>
        {kinds.loading ? <PageLoader /> : (
          <div className="imp-kinds">
            {[...(kinds.data || []), { kind: "documents", label: "Old reports and files" }].map((k) => (
              <button key={k.kind} className={"imp-kind" + (kind === k.kind ? " on" : "")}
                onClick={() => { reset(true); setMoreWho(false); setKind(k.kind); }}>
                <Icon name={KIND_ICON[k.kind]} size={22} />
                <b>{t(k.label)}</b>
                <small>{t(KIND_HINT[k.kind])}</small>
              </button>
            ))}
          </div>
        )}
        {kind && kind !== "documents" && <p className="small muted section-gap-sm">
          {t("Export it from your old software as Excel or CSV, or fill in our template.")}{" "}
          <button className="linkbtn" onClick={() => api.download(`/hospitals/imports/template/${kind}`, `caremybit-${kind}-template.csv`).catch((e) => setErr(e.message))}>
            <Icon name="download" size={15} /> {t("Download the {kind} template", { kind: t(spec?.label || "") })}</button>
          {kind !== "patients" && <><br />{t("Bring in the patients file first, so these rows can find their patient by old patient number.")}</>}
        </p>}
      </section>

      {/* 2. The file */}
      {kind === "documents" && !done && <OldFiles setErr={setErr} onDone={(b) => { hist.reload(); if (b) { setDone(b); toast(t("{n} files brought in", { n: b.added })); } }} />}
      {kind && kind !== "documents" && (
        <section className="card section-gap">
          <h2 className="imp-step"><span>2</span>{t("Choose the file")}</h2>
          <label className="imp-drop">
            <input ref={input} type="file" accept=".xlsx,.xlsm,.csv,.tsv,.txt" onChange={(e) => pick(e.target.files[0])} />
            <Icon name="download" size={22} />
            <span>{busy === "inspect" ? t("Reading the file…") : file ? <><b>{file.name}</b> · {t("{n} rows", { n: info?.rows ?? 0 })} · {t("{n} columns", { n: info?.columns.length ?? 0 })}</>
              : t("Choose an Excel (.xlsx) or CSV file, up to 5 MB and 5,000 rows")}</span>
          </label>
        </section>
      )}

      {/* 3. Match the columns */}
      {info && !done && (
        <section className="card section-gap">
          <h2 className="imp-step"><span>3</span>{t("Match the columns")}</h2>
          <p className="small muted">{t("We matched what we could by name. Check each one: the last column shows a value from your file.")}</p>
          <table className="imp-map">
            <thead><tr><th>{t("CareMyBit needs")}</th><th>{t("Column in your file")}</th><th>{t("Example from your file")}</th></tr></thead>
            <tbody>
              <tr className="imp-group"><td colSpan="3">{t("Who is the patient? Match at least one.")}</td></tr>
              {who.map((f) => <FieldRow key={f.key} f={f} />)}
              {hiddenWho > 0 && <tr><td colSpan="3"><button className="linkbtn" onClick={() => setMoreWho(true)}>
                {t("More ways to find the patient (CareMyBit ID, Aadhaar, first and last name)")}</button></td></tr>}
              <tr className="imp-group"><td colSpan="3">{t(spec.label)}</td></tr>
              {what.map((f) => <FieldRow key={f.key} f={f} />)}
            </tbody>
          </table>
          <div className="row tight section-gap-sm imp-order">
            <label>{t("Dates in this file are written as")}
              <select value={order} onChange={(e) => { setOrder(e.target.value); setCheck(null); }}>
                <option value="dmy">{t("Day/Month/Year (31/12/2024)")}</option>
                <option value="mdy">{t("Month/Day/Year (12/31/2024)")}</option>
              </select>
            </label>
          </div>
          {(missing.length > 0 || noWho) && <p className="small warn-text">
            {noWho ? t("Match a column that says who the patient is.") : t("Match these first: {fields}", { fields: missing.map((f) => t(f.label)).join(", ") })}</p>}
          <div className="row tight section-gap-sm">
            <button className="btn" disabled={busy || missing.length > 0 || noWho} onClick={runCheck}>
              {busy === "check" ? t("Checking…") : t("Check the file")}</button>
            <button className="btn ghost" onClick={() => reset(true)}>{t("Choose another file")}</button>
          </div>
        </section>
      )}

      {/* 4. Check result */}
      {check && (
        <section className="card section-gap imp-result">
          <h2 className="imp-step"><span>4</span>{t("What will happen")}</h2>
          <p className="small muted">{t("This was a check. Nothing has been saved yet.")}</p>
          <div className="imp-stats">
            <div className="ok"><b>{check.added}</b><small>{kind === "patients" ? t("new patients") : t("records to bring in")}</small></div>
            {kind === "patients" && <div><b>{check.matched}</b><small>{t("already on CareMyBit, will be linked")}</small></div>}
            {kind !== "patients" && <div><b>{check.patients}</b><small>{t("patients")}</small></div>}
            <div><b>{check.duplicates}</b><small>{t("already here, skipped")}</small></div>
            <div className={check.skipped ? "bad" : ""}><b>{check.skipped}</b><small>{t("can't be placed, skipped")}</small></div>
          </div>
          {check.problems.length > 0 && (
            <>
              <h3 className="imp-sub">{t("Rows that will be skipped")}</h3>
              <table className="imp-problems">
                <thead><tr><th>{t("Row")}</th><th>{t("Why")}</th></tr></thead>
                <tbody>{check.problems.slice(0, 8).map((p) => <tr key={p.row}><td>{p.row}</td><td>{p.reason}</td></tr>)}</tbody>
              </table>
              {check.problems.length > 8 && <p className="small muted">{t("…and {n} more.", { n: check.problems.length - 8 })}</p>}
              <button className="linkbtn" onClick={() => saveCsv(`skipped-rows-${kind}.csv`, problemRows(check.problems))}>
                <Icon name="download" size={15} /> {t("Download the skipped rows to fix them")}</button>
            </>
          )}
          <div className="row tight section-gap">
            <button className="btn" disabled={busy || ready === 0} onClick={bringIn}>
              {busy === "import" ? t("Bringing in…") : ready ? t("Bring in {n} rows", { n: ready }) : t("Nothing to bring in")}</button>
            <button className="btn ghost" onClick={() => setCheck(null)}>{t("Change the matching")}</button>
          </div>
        </section>
      )}

      {done && (
        <section className="card section-gap imp-done">
          <h2><Icon name="check" size={22} /> {t("Done")}</h2>
          <p>{kind === "patients"
            ? t("{n} new patients added, {m} linked to their CareMyBit account.", { n: done.new_patients, m: done.matched })
            : kind === "documents" ? t("{n} files added.", { n: done.added })
            : t("{n} records added for {m} patients.", { n: done.added, m: done.patients })}
            {done.skipped > 0 && " " + t("{n} rows were skipped.", { n: done.skipped })}</p>
          <p className="small muted">{done.notified_date ? t("Patients were told.")
            : t("Patients got no alert. When you have brought in everything, tell them once that their old records are here.")}</p>
          <div className="row tight">
            {!done.notified_date && (done.added > 0 || done.new_patients > 0 || done.matched > 0) &&
              <button className="btn" onClick={() => setTelling(done)}><Icon name="bell" size={16} /> {t("Tell patients")}</button>}
            <button className={done.notified_date ? "btn" : "btn ghost"} onClick={() => reset(false)}>{t("Bring in another file")}</button>
            {done.skipped > 0 && <button className="btn ghost" onClick={() => api.download(`/hospitals/imports/${done.id}/problems.csv`, "skipped-rows.csv").catch((e) => setErr(e.message))}>
              <Icon name="download" size={15} /> {t("Skipped rows")}</button>}
          </div>
        </section>
      )}

      {/* Past files */}
      <section className="card section-gap">
        <h2>{t("Files brought in")}</h2>
        {hist.loading ? <PageLoader /> : !(hist.data || []).length ? <p className="muted small">{t("Nothing brought in yet.")}</p> : (
          <div className="imp-scroll"><table className="imp-hist">
            <thead><tr><th>{t("Date")}</th><th>{t("What")}</th><th>{t("File")}</th><th>{t("Added")}</th><th>{t("Skipped")}</th><th>{t("By")}</th><th></th></tr></thead>
            <tbody>{hist.data.map((b) => (
              <tr key={b.id} className={b.status === "undone" ? "imp-undone" : ""}>
                <td data-l={t("Date")}>{fmt(b.created_date)}</td>
                <td data-l={t("What")}>{t(b.kind_label)}</td>
                <td className="imp-file">{b.filename}</td>
                <td data-l={t("Added")}>{b.added}{b.new_patients ? <small className="muted block">{newPts(b.new_patients)}</small> : null}</td>
                <td data-l={t("Skipped")}>{b.skipped ? <button className="linkbtn" onClick={() => api.download(`/hospitals/imports/${b.id}/problems.csv`, "skipped-rows.csv").catch((e) => setErr(e.message))}>{b.skipped}</button> : 0}</td>
                <td data-l={t("By")} className="small">{b.created_by}</td>
                <td className="imp-acts">{b.status === "undone" ? <span className="muted small">{t("Undone {date}", { date: fmt(b.undone_date) })}</span>
                  : <>
                    {b.notified_date ? <span className="muted small">{t("Told {n} patients", { n: b.notified_count || 0 })}</span>
                      : (b.added > 0 || b.new_patients > 0) && <button className="btn ghost sm" onClick={() => setTelling(b)}><Icon name="bell" size={15} /> {t("Tell patients")}</button>}
                    <button className="btn ghost sm" onClick={() => setUndoing(b)}><Icon name="undo" size={15} /> {t("Undo")}</button>
                  </>}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </section>

      {telling && <TellPatients batch={telling} onClose={() => setTelling(null)} onSent={(r) => {
        toast(r.patients === 1 ? t("1 patient told") : t("{n} patients told", { n: r.patients }));
        if (done && done.id === telling.id) setDone({ ...done, notified_date: r.batch.notified_date });
        setTelling(null); hist.reload();
      }} />}
      {undoing && (
        <Modal title={t("Undo this file?")} onClose={() => setUndoing(null)}>
          <p>{t("This removes the {n} records that {file} added.", { n: undoing.added, file: undoing.filename })}</p>
          {undoing.new_patients > 0 && <p className="small muted">{t("New patients it created go too, unless they have signed in or have records from another file.")}</p>}
          <div className="row tight section-gap-sm">
            <button className="btn danger" disabled={busy === "undo"} onClick={() => undo(undoing)}>{busy === "undo" ? t("Undoing…") : t("Undo the file")}</button>
            <button className="btn ghost" onClick={() => setUndoing(null)}>{t("Keep it")}</button>
          </div>
        </Modal>
      )}
    </>
  );
}
