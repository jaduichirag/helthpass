// Approvals: reports patients say came from this hospital. Look at the file, then confirm it
// (it becomes the hospital's record, marked "Confirmed") or say why not. Several can be
// confirmed at once.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, authedFetch } from "../api";
import { useData } from "../hooks";
import { Empty, Icon, Modal, PageLoader, PageTitle, refreshWaiting, toast } from "../components";
import { t } from "../i18n";
import { ReportStatus } from "./selfreport";
import { useSetup } from "../setup";

const REASONS = ["Not our patient", "Not our report", "The details don't match our records"];
const fmt = (s) => (s ? new Date(s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");

function Preview({ item, onClose }) {
  const [url, setUrl] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let u = null;
    authedFetch(`/hospitals/approvals/${item.id}/file`)
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error(t("Could not open the file")))))
      .then((b) => { u = URL.createObjectURL(b); setUrl(u); }).catch((e) => setErr(e.message));
    return () => u && URL.revokeObjectURL(u);
  }, [item.id]);
  const img = (item.content_type || "").startsWith("image/");
  return (
    <Modal title={item.title} onClose={onClose}>
      <p className="muted small">{item.patient} · {t("Report date")} {fmt(item.date)}</p>
      {err ? <div className="error">{err}</div> : !url ? <PageLoader /> : img
        ? <img className="ap-preview" src={url} alt={item.title} />
        : <iframe className="ap-preview" src={url} title={item.title} />}
    </Modal>
  );
}

export default function Approvals() {
  const { can } = useSetup();
  if (!can("records.approve")) return (<>
    <PageTitle title={t("Approvals")} />
    <Empty text={<><b>{t("You can't answer these")}</b><br />{t("Your hospital admin chooses who confirms reports patients add, in Hospital setup.")}</>} />
  </>);
  return <ApprovalsList />;
}

function ApprovalsList() {
  const [show, setShow] = useState("waiting");
  const q = useData(`/hospitals/approvals?show=${show}`);
  const [picked, setPicked] = useState(new Set());
  const [rejecting, setRejecting] = useState(null);
  const [reason, setReason] = useState("");
  const [viewing, setViewing] = useState(null);
  const [busy, setBusy] = useState("");
  const rows = q.data || [];

  const after = (msg) => { toast(msg); setPicked(new Set()); refreshWaiting(); q.reload(); };
  const approve = async (ids) => {
    setBusy("approve");
    try {
      if (ids.length === 1) await api.post(`/hospitals/approvals/${ids[0]}/approve`, {});
      else await api.post("/hospitals/approvals/approve-many", { ids });
      after(ids.length === 1 ? t("Report confirmed") : t("{n} reports confirmed", { n: ids.length }));
    } catch (e) { alert(e.message); }
    setBusy("");
  };
  const reject = async () => {
    setBusy("reject");
    try {
      await api.post(`/hospitals/approvals/${rejecting.id}/reject`, { reason: reason.trim() });
      setRejecting(null); setReason(""); after(t("Patient told the report was not confirmed"));
    } catch (e) { alert(e.message); }
    setBusy("");
  };
  const toggle = (id) => { const s = new Set(picked); s.has(id) ? s.delete(id) : s.add(id); setPicked(s); };

  return (
    <>
      <PageTitle title={t("Approvals")} />
      <p className="muted">{t("Reports patients say came from your hospital. Confirm the ones that did: they become your record, marked \"Confirmed\".")}</p>
      <div className="tabs section-gap-sm" role="tablist">
        <button role="tab" aria-selected={show === "waiting"} className={"tab" + (show === "waiting" ? " active" : "")} onClick={() => { setShow("waiting"); setPicked(new Set()); }}>{t("Waiting")}</button>
        <button role="tab" aria-selected={show === "done"} className={"tab" + (show === "done" ? " active" : "")} onClick={() => { setShow("done"); setPicked(new Set()); }}>{t("Answered")}</button>
      </div>
      {q.loading ? <PageLoader /> : !rows.length ? (
        <Empty text={<><b>{show === "waiting" ? t("Nothing waiting") : t("Nothing answered yet")}</b>
          {show === "waiting" && <><br />{t("When a patient sends a report for your hospital to confirm, it shows here.")}</>}</>} />
      ) : (
        <>
          {show === "waiting" && rows.length > 1 && (
            <div className="ap-bar">
              <label><input type="checkbox" checked={picked.size === rows.length} onChange={(e) => setPicked(e.target.checked ? new Set(rows.map((r) => r.id)) : new Set())} /> {t("Select all")}</label>
              {picked.size > 0 && <button className="btn sm" disabled={!!busy} onClick={() => approve([...picked])}>
                <Icon name="check" size={15} /> {t("Confirm {n} selected", { n: picked.size })}</button>}
            </div>
          )}
          <div className="ap-list">
            {rows.map((r) => (
              <article key={r.id} className={"card ap-item" + (picked.has(r.id) ? " on" : "")}>
                {show === "waiting" && <input type="checkbox" className="ap-check" aria-label={t("Select")} checked={picked.has(r.id)} onChange={() => toggle(r.id)} />}
                <div className="ap-main">
                  <div className="ap-top"><b>{r.title}</b><span className="muted small">{t(r.category)}</span>
                    {show === "done" && <ReportStatus status={r.status} reason={r.reason} hospital={r.hospital_name} />}</div>
                  <div className="ap-who"><Link to={`/h/patients/${r.patient_id}`}>{r.patient}</Link>
                    <span className="muted small"> · {r.healthpass_id}</span></div>
                  <div className="ap-facts small">
                    <span>{t("Report date")} <b>{fmt(r.date)}</b></span>
                    <span>{t("Sent")} {fmt(r.uploaded_at)}</span>
                    {show === "waiting" && (r.visits_near.length
                      ? <span className="ok-text"><Icon name="check" size={14} /> {t("Visit here on {dates}", { dates: r.visits_near.map(fmt).join(", ") })}</span>
                      : <span className="muted">{t("No visit here within 30 days of that date")}</span>)}
                    {show === "done" && <span>{r.status === "rejected" ? t("Rejected") : t("Confirmed")} {t("by {name}", { name: r.reviewed_by })} · {fmt(r.reviewed_at)}</span>}
                  </div>
                  {show === "done" && r.reason && <p className="small muted">{t("Reason")}: {r.reason}</p>}
                </div>
                <div className="ap-acts">
                  <button className="btn ghost sm" onClick={() => setViewing(r)}><Icon name="records" size={15} /> {t("View")}</button>
                  {show === "waiting" && <>
                    <button className="btn sm" disabled={!!busy} onClick={() => approve([r.id])}><Icon name="check" size={15} /> {t("Confirm")}</button>
                    <button className="btn ghost sm" disabled={!!busy} onClick={() => { setRejecting(r); setReason(""); }}><Icon name="x" size={15} /> {t("Reject")}</button>
                  </>}
                </div>
              </article>
            ))}
          </div>
        </>
      )}
      {viewing && <Preview item={viewing} onClose={() => setViewing(null)} />}
      {rejecting && (
        <Modal title={t("Why can't you confirm it?")} onClose={() => setRejecting(null)}>
          <p className="small muted">{t("{patient} sees this reason. They keep their copy, marked \"Not confirmed\".", { patient: rejecting.patient })}</p>
          <div className="chips">{REASONS.map((x) => <button key={x} className={"chip" + (reason === t(x) ? " on" : "")} onClick={() => setReason(t(x))}>{t(x)}</button>)}</div>
          <label className="section-gap-sm block">{t("Or write it")}
            <textarea rows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
          <div className="row tight section-gap-sm">
            <button className="btn danger" disabled={!reason.trim() || busy === "reject"} onClick={reject}>{busy === "reject" ? t("Sending…") : t("Reject")}</button>
            <button className="btn ghost" onClick={() => setRejecting(null)}>{t("Cancel")}</button>
          </div>
        </Modal>
      )}
    </>
  );
}
