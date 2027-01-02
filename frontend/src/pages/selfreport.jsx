// Reports patients add themselves. With no hospital (or one not on CareMyBit) they are
// "Self-reported"; naming a hospital on CareMyBit sends them there to confirm.
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Icon, Modal, toast } from "../components";
import { t } from "../i18n";

const TYPES = [["Lab report", "Lab report"], ["Discharge summary", "Discharge summary"], ["Prescription", "Prescription"],
  ["Scan report", "Scan report"], ["Medical Record", "Other record"]];

// The label every screen shows for a report a patient added.
export function ReportStatus({ status, reason, hospital }) {
  if (!status) return null;
  const [cls, text, tip] = {
    self: ["rs-self", t("Self-reported"), t("Added by the patient. No hospital has confirmed it.")],
    pending: ["rs-wait", t("Waiting for {hospital}", { hospital: hospital || t("the hospital") }), t("Sent to the hospital to confirm.")],
    approved: ["rs-ok", t("Confirmed by {hospital}", { hospital: hospital || t("the hospital") }), t("The hospital confirmed this report.")],
    rejected: ["rs-no", t("Not confirmed"), reason ? t("The hospital said: {reason}", { reason }) : ""],
  }[status] || [];
  return cls ? <span className={"rstat " + cls} title={tip}>{text}</span> : null;
}

export function AddReport({ onClose, onAdded }) {
  const [file, setFile] = useState(null);
  const [title, setTitle] = useState("");
  const [day, setDay] = useState("");
  const [type, setType] = useState("Lab report");
  const [where, setWhere] = useState("hospital");  // hospital | other | none
  const [q, setQ] = useState("");
  const [hits, setHits] = useState([]);
  const [hosp, setHosp] = useState(null);
  const [other, setOther] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const timer = useRef(null);

  useEffect(() => {
    clearTimeout(timer.current);
    if (hosp || q.trim().length < 2) { setHits([]); return; }
    timer.current = setTimeout(() => api.get(`/my-reports/hospitals?q=${encodeURIComponent(q.trim())}`).then(setHits).catch(() => setHits([])), 250);
  }, [q, hosp]);

  const today = new Date().toISOString().slice(0, 10);
  const ready = file && title.trim() && day && (where !== "hospital" || hosp);
  const save = async () => {
    setBusy(true); setErr("");
    const fd = new FormData();
    fd.append("file", file); fd.append("title", title.trim()); fd.append("report_date", day); fd.append("category", type);
    if (where === "hospital" && hosp) fd.append("hospital_id", hosp.id);
    if (where === "other" && other.trim()) fd.append("hospital_name", other.trim());
    try {
      const r = await api.upload("/my-reports", fd);
      toast(r.status === "pending" ? t("Sent to {hospital} to confirm", { hospital: r.hospital_name }) : t("Report added"));
      onAdded(r);
    } catch (e) { setErr(e.message); setBusy(false); }
  };

  return (
    <Modal title={t("Add an old report")} onClose={onClose}>
      {err && <div className="error">{err}</div>}
      <div className="form-grid ar-form">
        <label className="ar-file">{t("The report (PDF or photo)")}
          <input type="file" accept=".pdf,.jpg,.jpeg,.png,.webp,.heic,application/pdf,image/*" onChange={(e) => {
            const f = e.target.files[0]; setFile(f || null);
            if (f && !title) setTitle(f.name.replace(/\.[a-z0-9]{2,5}$/i, "").replace(/[_-]+/g, " ").slice(0, 80));
          }} />
        </label>
        <label>{t("Title")}<input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t("e.g. Blood test, Knee X-ray")} /></label>
        <div className="ar-two">
          <label>{t("Date of the report")}<input type="date" max={today} value={day} onChange={(e) => setDay(e.target.value)} /></label>
          <label>{t("Type")}<select value={type} onChange={(e) => setType(e.target.value)}>{TYPES.map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}</select></label>
        </div>
        <fieldset className="ar-where">
          <legend>{t("Where is it from?")}</legend>
          <label className="ar-opt"><input type="radio" checked={where === "hospital"} onChange={() => setWhere("hospital")} />
            <span><b>{t("A hospital on CareMyBit")}</b><small>{t("They are asked to confirm it. Until then it shows as waiting.")}</small></span></label>
          {where === "hospital" && (hosp
            ? <div className="ar-picked"><Icon name="building" size={16} /><b>{hosp.name}</b>{hosp.city && <span className="muted"> · {hosp.city}</span>}
              <button className="linkbtn" onClick={() => { setHosp(null); setQ(""); }}>{t("Change")}</button></div>
            : <div className="ar-search"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Type the hospital's name or city")} autoFocus />
              {hits.length > 0 && <ul className="ar-hits">{hits.map((h) => <li key={h.id}><button onClick={() => setHosp(h)}>
                <b>{h.name}</b>{h.city && <small> · {h.city}</small>}</button></li>)}</ul>}
              {q.trim().length >= 2 && !hits.length && <small className="muted">{t("Not found? Choose \"Somewhere else\".")}</small>}</div>)}
          <label className="ar-opt"><input type="radio" checked={where === "other"} onChange={() => setWhere("other")} />
            <span><b>{t("Somewhere else")}</b><small>{t("A clinic or lab not on CareMyBit. Shown as self-reported.")}</small></span></label>
          {where === "other" && <input value={other} onChange={(e) => setOther(e.target.value)} placeholder={t("Name of the clinic or lab (optional)")} />}
          <label className="ar-opt"><input type="radio" checked={where === "none"} onChange={() => setWhere("none")} />
            <span><b>{t("I don't know / no hospital")}</b><small>{t("Shown as self-reported.")}</small></span></label>
        </fieldset>
      </div>
      <p className="small muted">{t("Doctors see who added each report and whether a hospital confirmed it.")}</p>
      <div className="row tight">
        <button className="btn" disabled={!ready || busy} onClick={save}>{busy ? t("Saving…")
          : where === "hospital" ? t("Send to the hospital") : t("Add the report")}</button>
        <button className="btn ghost" onClick={onClose}>{t("Cancel")}</button>
      </div>
    </Modal>
  );
}
