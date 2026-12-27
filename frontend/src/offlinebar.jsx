// The strip under the top bar that says when the app is offline or has changes to send.
import { useAuth } from "./auth";
import { useEffect, useState } from "react";
import * as offline from "./offline";
import { Modal } from "./components";

export function useOfflineState() {
  const [s, setS] = useState(offline.getState());
  useEffect(() => offline.subscribe(setS), []);
  return s;
}

const hhmm = (t) => {
  const d = new Date(t), today = new Date().toDateString() === d.toDateString();
  return today ? d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })
    : d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
};

export function OfflineBar() {
  const s = useOfflineState();
  const [review, setReview] = useState(false);
  const patient = useAuth().session?.role === "citizen";
  const n = s.pending;
  let cls = "", text = null;
  if (!s.online && s.waking) {
    cls = "wake";
    text = <><b>Connecting to CareMyBit…</b> Your internet is fine: our server sleeps when nobody has used it for a while and takes up to a minute to start.
      {s.cachedAt ? ` Meanwhile you're seeing what this device saved at ${hhmm(s.cachedAt)}.` : ""} The page refreshes by itself when it's ready.</>;
  } else if (!s.online) {
    cls = "off";
    text = patient
      ? <><b>You're offline.</b> {s.cachedAt ? `Showing your records as saved on this phone at ${hhmm(s.cachedAt)}. ` : ""}
        Your health card, history, prescriptions and reports still open. Changes and file downloads need the internet.</>
      : <><b>You're offline.</b> {s.cachedAt ? `Showing what this device saved at ${hhmm(s.cachedAt)}. ` : ""}
        You can keep checking patients in, recording vitals and writing visit notes: {n ? <b>{n} change{n > 1 ? "s" : ""} waiting to be sent.</b> : "they'll be sent when the internet is back."}</>;
  } else if (n) {
    cls = "sync";
    text = <>{s.syncing ? "Sending" : "Waiting to send"} <b>{n} change{n > 1 ? "s" : ""}</b> made offline…</>;
  }
  return (
    <>
      {text && <div className={`offline-bar ${cls}`} role="status"><span className="ob-dot" />{text}
        {s.online && n > 0 && !s.syncing && <button className="btn sm ghost" onClick={() => offline.sync()}>Send now</button>}</div>}
      {s.failed > 0 && (
        <div className="offline-bar bad" role="alert"><span className="ob-dot" />
          <b>{s.failed} change{s.failed > 1 ? "s" : ""} made offline couldn't be saved.</b>
          <button className="btn sm" onClick={() => setReview(true)}>Review</button></div>
      )}
      {review && <FailedChanges onClose={() => setReview(false)} />}
    </>
  );
}

function FailedChanges({ onClose }) {
  const [rows, setRows] = useState([]);
  const load = () => offline.outbox().then((all) => { const f = all.filter((i) => i.status === "failed"); setRows(f); if (!f.length) onClose(); });
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Modal title="Changes not saved" onClose={onClose}>
      <p className="muted small">These were made while offline. The server refused them, usually because someone else changed the same thing first.
        Try again, or discard and do it again by hand.</p>
      <ul className="failed-list">
        {rows.map((r) => (
          <li key={r.id}>
            <div><b>{r.label}</b> <span className="muted small">{new Date(r.at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}</span>
              <div className="error-text small">{r.error}</div></div>
            <div className="row">
              <button className="btn sm ghost" onClick={async () => { await offline.retry(r.id); setTimeout(load, 800); }}>Try again</button>
              <button className="btn sm ghost danger-text" onClick={async () => { await offline.discard(r.id); load(); }}>Discard</button>
            </div>
          </li>
        ))}
      </ul>
    </Modal>
  );
}
