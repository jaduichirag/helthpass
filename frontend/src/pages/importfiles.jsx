// Old reports and files: the hospital admin picks many PDFs or photos of old reports at once.
// Each file's name says who it is for ("MRN_date_title.pdf"); the admin can change any row before
// the check. Files go up five at a time into one upload, which can be undone as a whole.
// Also here: telling patients, once, that their old records are in CareMyBit.
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Icon, Modal } from "../components";
import { t } from "../i18n";

const CATS = [["Lab report", /blood|lab|cbc|test|sugar|lipid|thyroid|urine|hba1c|report/i],
  ["Discharge summary", /discharge/i], ["Prescription", /prescri|\brx\b|medicine/i],
  ["Scan report", /x-?ray|mri|\bct\b|scan|usg|ultra|sono|ecg|echo|mammo/i]];
const CAT_LABEL = { "Lab report": "Lab report", "Discharge summary": "Discharge summary", Prescription: "Prescription",
  "Scan report": "Scan report", "Medical Record": "Other record" };
const DATE = /^(\d{1,2})[-.](\d{1,2})[-.](\d{4})$|^(\d{4})[-.](\d{1,2})[-.](\d{1,2})$|^\d{8}$/;
const BATCH = 5;

// "F-77_12-03-2021_Blood test.pdf" -> who F-77, date 12-03-2021, title "Blood test"
export function readName(name) {
  const base = name.replace(/\.[a-z0-9]{2,5}$/i, "");
  const parts = base.split(/\s*_\s*|\s+-\s+/).filter(Boolean);
  const who = parts.length > 1 ? parts.shift() : "";
  const di = parts.findIndex((p) => DATE.test(p));
  let date = "";
  if (di >= 0) {
    date = parts.splice(di, 1)[0];
    if (/^\d{8}$/.test(date)) date = /^(19|20)\d{2}/.test(date) ? `${date.slice(0, 4)}-${date.slice(4, 6)}-${date.slice(6)}` : `${date.slice(0, 2)}-${date.slice(2, 4)}-${date.slice(4)}`;
  }
  const title = parts.join(" ").replace(/[_]+/g, " ").trim();
  const category = (CATS.find(([, re]) => re.test(base)) || ["Medical Record"])[0];
  return { who, date, title: title || (who ? "" : base), category };
}

export function OldFiles({ onDone, setErr }) {
  const [rows, setRows] = useState([]);
  const [by, setBy] = useState("patient_number");
  const [order, setOrder] = useState("dmy");
  const [check, setCheck] = useState(null);
  const [busy, setBusy] = useState("");
  const [sent, setSent] = useState(0);
  const input = useRef(null);

  const pick = (list) => {
    setErr(""); setCheck(null);
    const next = [...list].slice(0, 200).map((f) => ({ file: f, ...readName(f.name) }));
    if (list.length > 200) setErr(t("Bring in at most {n} files at a time", { n: 200 }));
    setRows(next);
  };
  const edit = (i, k, v) => { setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r))); setCheck(null); };
  const item = (r) => ({ name: r.file.name, size: r.file.size, who: r.who.trim(), date: r.date.trim(), title: r.title.trim(), category: r.category });
  const form = (list) => {
    const fd = new FormData();
    fd.append("items", JSON.stringify(list.map(item))); fd.append("by", by); fd.append("date_order", order);
    return fd;
  };
  const runCheck = async () => {
    setErr(""); setBusy("check");
    try { setCheck(await api.upload("/hospitals/imports/documents/check", form(rows))); }
    catch (e) { setErr(e.message); }
    setBusy("");
  };
  const bringIn = async () => {
    const ok = rows.filter((_, i) => check.results[i]?.ok);
    setErr(""); setBusy("import"); setSent(0);
    let id = null, last = null, added = 0, skipped = 0;
    try {
      for (let i = 0; i < ok.length; i += BATCH) {
        const part = ok.slice(i, i + BATCH);
        const fd = form(part);
        part.forEach((r) => fd.append("files", r.file, r.file.name));
        if (id) fd.append("batch_id", id);
        last = await api.upload("/hospitals/imports/documents", fd);
        id = last.id; added += last.added; skipped += last.skipped;
        setSent(Math.min(i + BATCH, ok.length));
      }
      onDone({ ...last.batch, id, added, skipped, kind: "documents" });
      setRows([]); setCheck(null); if (input.current) input.current.value = "";
    } catch (e) {
      setErr(e.message + (id ? " · " + t("{n} files were brought in before this. They are in Files brought in below.", { n: added }) : ""));
      if (id) onDone(null);
    }
    setBusy("");
  };

  const res = (i) => check?.results[i];
  const whoLabel = { patient_number: t("Old patient number"), mobile: t("Mobile number"), cmb_id: t("CareMyBit ID") }[by];
  const ready = check?.ready || 0;

  return (
    <>
      <section className="card section-gap">
        <h2 className="imp-step"><span>2</span>{t("Choose the files")}</h2>
        <p className="small muted">{t("Name each file with the patient first, then the date and what it is, like")} <code>F-77_12-03-2021_Blood test.pdf</code>.
          {" "}{t("You can change any of it below before bringing them in.")}</p>
        <div className="row tight imp-order section-gap-sm">
          <label>{t("The first part of each file name is the patient's")}
            <select value={by} onChange={(e) => { setBy(e.target.value); setCheck(null); }}>
              <option value="patient_number">{t("Old patient number (MRN / UHID)")}</option>
              <option value="mobile">{t("Mobile number")}</option>
              <option value="cmb_id">{t("CareMyBit ID")}</option>
            </select>
          </label>
          <label>{t("Dates are written as")}
            <select value={order} onChange={(e) => { setOrder(e.target.value); setCheck(null); }}>
              <option value="dmy">{t("Day/Month/Year (31/12/2024)")}</option>
              <option value="mdy">{t("Month/Day/Year (12/31/2024)")}</option>
            </select>
          </label>
        </div>
        <label className="imp-drop section-gap-sm">
          <input ref={input} type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.webp,.heic,application/pdf,image/*" onChange={(e) => pick(e.target.files)} />
          <Icon name="download" size={22} />
          <span>{rows.length ? <><b>{t("{n} files chosen", { n: rows.length })}</b> · {t("choose again to change")}</>
            : t("Choose PDFs or photos of reports, up to 10 MB each and 200 at a time")}</span>
        </label>
      </section>

      {rows.length > 0 && (
        <section className="card section-gap">
          <h2 className="imp-step"><span>3</span>{t("Check who each file is for")}</h2>
          <div className="imp-scroll"><table className="imp-files">
            <thead><tr><th>{t("File")}</th><th>{whoLabel}</th><th>{t("Date")}</th><th>{t("Title")}</th><th>{t("Type")}</th><th></th></tr></thead>
            <tbody>{rows.map((r, i) => (
              <tr key={i} className={res(i) ? (res(i).ok ? "ok" : "bad") : ""}>
                <td className="imp-file" title={r.file.name}><Icon name="records" size={15} /> {r.file.name}</td>
                <td data-l={whoLabel}><input value={r.who} onChange={(e) => edit(i, "who", e.target.value)} placeholder={t("needed")} /></td>
                <td data-l={t("Date")}><input value={r.date} onChange={(e) => edit(i, "date", e.target.value)} placeholder={t("needed")} /></td>
                <td data-l={t("Title")}><input value={r.title} onChange={(e) => edit(i, "title", e.target.value)} /></td>
                <td data-l={t("Type")}><select value={r.category} onChange={(e) => edit(i, "category", e.target.value)}>
                  {Object.entries(CAT_LABEL).map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}</select></td>
                <td className="imp-res">{res(i) && (res(i).ok
                  ? <span className="ok-text"><Icon name="check" size={15} /> {res(i).patient}</span>
                  : <span className="warn-text">{res(i).reason}</span>)}</td>
              </tr>
            ))}</tbody>
          </table></div>
          {check && (
            <div className="imp-stats section-gap-sm">
              <div className="ok"><b>{check.ready}</b><small>{t("files to bring in")}</small></div>
              <div><b>{check.patients}</b><small>{t("patients")}</small></div>
              <div className={check.skipped ? "bad" : ""}><b>{check.skipped}</b><small>{t("can't be placed, skipped")}</small></div>
            </div>
          )}
          {busy === "import" && <div className="imp-progress section-gap-sm"><span style={{ width: `${(100 * sent) / Math.max(ready, 1)}%` }} />
            <small>{t("Sending {n} of {m}…", { n: sent, m: ready })}</small></div>}
          <div className="row tight section-gap-sm">
            {!check ? <button className="btn" disabled={!!busy} onClick={runCheck}>{busy === "check" ? t("Checking…") : t("Check the files")}</button>
              : <button className="btn" disabled={!!busy || !ready} onClick={bringIn}>
                {busy === "import" ? t("Bringing in…") : ready ? t("Bring in {n} files", { n: ready }) : t("Nothing to bring in")}</button>}
            {check && !busy && <button className="btn ghost" onClick={() => setCheck(null)}>{t("Change the details")}</button>}
          </div>
          {check && <p className="small muted">{t("This was a check. Nothing has been saved yet.")}</p>}
        </section>
      )}
    </>
  );
}

// Tell the patients of one file, once. Shows who will be told and what they will read.
export function TellPatients({ batch, onClose, onSent }) {
  const [pre, setPre] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { api.get(`/hospitals/imports/${batch.id}/notify`).then(setPre).catch((e) => setErr(e.message)); }, [batch.id]);
  const send = async () => {
    setBusy(true); setErr("");
    try { onSent(await api.post(`/hospitals/imports/${batch.id}/notify`, {})); }
    catch (e) { setErr(e.message); setBusy(false); }
  };
  return (
    <Modal title={t("Tell patients their old records are here?")} onClose={onClose}>
      {err && <div className="error">{err}</div>}
      {!pre ? <p className="muted">{t("Loading…")}</p> : pre.patients === 0 ? <p>{t("No patients to tell for this file.")}</p> : (
        <>
          <p>{pre.patients === 1 ? t("1 patient gets one message in the app") : t("{n} patients get one message each in the app", { n: pre.patients })}
            {pre.with_email ? " " + t("and by email ({n} with an email address)", { n: pre.with_email }) : ""}.
            {" "}{t("Parents and caregivers who look after them are told too.")}</p>
          <div className="imp-msg"><Icon name="bell" size={16} /><span>{pre.sample}</span></div>
          <p className="small muted">{t("You can do this once for each file.")}</p>
        </>
      )}
      <div className="row tight section-gap-sm">
        <button className="btn" disabled={busy || !pre || !pre.patients} onClick={send}>{busy ? t("Sending…") : t("Tell them")}</button>
        <button className="btn ghost" onClick={onClose}>{t("Not now")}</button>
      </div>
    </Modal>
  );
}
