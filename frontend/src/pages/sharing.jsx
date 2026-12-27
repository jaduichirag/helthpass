// Sharing: who can see my records now, requests waiting for me, and "Share with a doctor".
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useData } from "../hooks";
import { t, locale } from "../i18n";
import { Icon, PageLoader, toast } from "../components";
import { Consent, VerificationRequests } from "./citizen";
import { groupVisits, kindLabel } from "./records";

const SCOPES = [
  ["full", "Everything", "All visits, medicines, reports, scans and allergies"],
  ["emergency", "Emergency details only", "Blood group, allergies, conditions and contacts"],
  ["some", "Only some records", "Pick the visits to share"],
];
const scopeText = (g) => (g.scope === "emergency" ? t("Emergency details only")
  : g.scope === "some" ? t("{n} records you picked", { n: g.items_count || 0 }) : t("Everything"));
const LENGTHS = [[24, "This visit", "24 hours"], [24 * 7, "7 days", null], [24 * 30, "30 days", null]];
const METHOD = { otp: "OTP at the desk", app: "Approved in the app", break_glass: "Emergency access", code: "Share code" };

function left(iso) {
  const ms = new Date(iso) - Date.now();
  if (ms <= 0) return t("Ended");
  const h = Math.floor(ms / 3600000);
  if (h >= 48) return t("{n} days left", { n: Math.floor(h / 24) });
  if (h >= 1) return t("{n} hours left", { n: h });
  return t("{n} minutes left", { n: Math.max(1, Math.floor(ms / 60000)) });
}
const ago = (iso) => {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return t("just now");
  if (m < 60) return t("{n} min ago", { n: m });
  if (m < 60 * 24) return t("{n} hours ago", { n: Math.round(m / 60) });
  return new Date(iso).toLocaleDateString(locale(), { day: "numeric", month: "short" });
};
const initials = (s) => (s || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();

export function Sharing() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab");
  const q = useData("/care-access/mine");
  const reqs = useData("/consents/verification-requests");
  const [err, setErr] = useState("");
  const sharing = params.get("share") === "1";
  const setShare = (on) => { const p = Object.fromEntries(params); if (on) p.share = "1"; else delete p.share; setParams(p, { replace: !on }); };

  const act = async (g, action) => {
    setErr("");
    try {
      await api.post(`/care-access/${g.id}/${action}`, {});
      q.reload();
      toast(action === "approve" ? t("{name} can now see your records", { name: g.hospital_name })
        : action === "reject" ? t("Declined") : t("{name} can no longer see your records", { name: g.hospital_name }));
    } catch (e) { setErr(e.message); }
  };
  const all = q.data || [];
  const pending = all.filter((g) => g.status === "pending");
  const active = all.filter((g) => g.status === "active");
  const nReq = (reqs.data || []).filter((r) => r.status === "pending").length;

  if (sharing) return <ShareFlow onDone={() => { setShare(false); q.reload(); }} />;

  return (
    <div className="sh-page">
      <div className="rec-head">
        <div><h1>{t("Sharing")}</h1><p className="muted">{t("You decide who sees your records, and for how long.")}</p></div>
        <button className="btn" onClick={() => setShare(true)}><Icon name="share" size={17} />{t("Share with a doctor")}</button>
      </div>
      <div className="acct-tabs">
        <Link to="/sharing" className={!tab ? "on" : ""}>{t("Hospitals and doctors")}</Link>
        <Link to="/sharing?tab=organizations" className={tab === "organizations" ? "on" : ""}>{t("Insurers and employers")}</Link>
        <Link to="/sharing?tab=requests" className={tab === "requests" ? "on" : ""}>{t("Certificate checks")}{nReq ? <span className="count-pill sm">{nReq}</span> : null}</Link>
        <Link to="/access-logs">{t("Access log")}</Link>
      </div>
      {tab === "organizations" && <Consent embedded />}
      {tab === "requests" && <VerificationRequests embedded />}
      {!tab && (
        <>
          {err && <div className="error">{err}</div>}
          {!q.data && !q.error && <PageLoader />}
          {pending.map((g) => (
            <div key={g.id} className="sh-req">
              <small>{t("Waiting for you")}</small>
              <b>{t("{hospital} wants to see your full history", { hospital: g.hospital_name })}</b>
              <p className="muted">{[t("For {n} days", { n: g.duration_days }), g.reason, t("asked {when}", { when: ago(g.requested_at) })].filter(Boolean).join(" · ")}</p>
              {g.method === "app" ? (
                <div className="sh-req-acts">
                  <button className="btn" onClick={() => act(g, "approve")}>{t("Approve")}</button>
                  <button className="btn ghost" onClick={() => act(g, "reject")}>{t("Decline")}</button>
                </div>
              ) : (
                <div className="sh-req-acts"><span className="muted small">{t("They are waiting for the OTP sent to your phone.")}</span>
                  <button className="btn ghost sm" onClick={() => act(g, "revoke")}>{t("Cancel request")}</button></div>
              )}
            </div>
          ))}
          {q.data && (
            <section className="sh-now">
              <h2 className="lbl">{t("Can see your records now")}</h2>
              {active.length ? active.map((g) => {
                const start = new Date(g.decided_at || g.requested_at), end = new Date(g.expires_at);
                const pct = Math.max(2, Math.min(100, ((end - Date.now()) / (end - start)) * 100));
                return (
                  <div key={g.id} className="card sh-grant">
                    <span className={`sh-av ${g.method === "break_glass" ? "red" : ""}`}>{initials(g.hospital_name)}</span>
                    <div className="sh-gmain">
                      <b>{g.hospital_name}</b>
                      <small>{[scopeText(g), t(METHOD[g.method] || g.method),
                        g.opened_by && g.opened_by !== g.hospital_name && t("opened by {name}", { name: g.opened_by }), ago(g.decided_at || g.requested_at)].filter(Boolean).join(" · ")}</small>
                      {g.method === "break_glass" && g.reason && <small className="bad">{t("Reason: {reason}", { reason: g.reason })}</small>}
                      <div className="sh-bar"><span style={{ width: `${pct}%` }} /></div>
                    </div>
                    <div className="sh-gend"><small>{left(g.expires_at)}</small>
                      <button className="btn ghost sm danger-t" onClick={() => act(g, "revoke")}>{t("Stop sharing")}</button></div>
                  </div>
                );
              }) : (
                <div className="card sh-empty">
                  <Icon name="shield" size={28} />
                  <p><b>{t("Only the hospitals that wrote your records can see them.")}</b><br />
                    <span className="muted">{t("At a new doctor? Share with them in three taps; it stops by itself.")}</span></p>
                  <button className="btn" onClick={() => setShare(true)}>{t("Share with a doctor")}</button>
                </div>
              )}
              <Link className="small" to="/access-logs">{t("See every look in your access log")} →</Link>
            </section>
          )}
        </>
      )}
    </div>
  );
}

// Choose what and how long, then show the code; it turns green when the doctor opens it.
function ShareFlow({ onDone }) {
  const [scope, setScope] = useState("full");
  const [hours, setHours] = useState(24);
  const [made, setMade] = useState(null);
  const [state, setState] = useState(null);
  const [err, setErr] = useState("");
  const [now, setNow] = useState(Date.now());
  const [picked, setPicked] = useState(() => new Set());   // keys of the visits picked
  const timeline = useData(scope === "some" ? "/citizens/timeline" : null);
  const visits = useMemo(() => groupVisits([...(timeline.data || [])].sort((a, b) => (a.date < b.date ? 1 : -1))),
    [timeline.data]);
  const items = visits.filter((g) => picked.has(g.key)).flatMap((g) => g.items.map((e) => e.ref_id)).filter(Boolean);

  const create = async () => {
    setErr("");
    if (scope === "some" && !items.length) { setErr(t("Pick at least one visit to share")); return; }
    try {
      const r = await api.post("/care-access/share-code", { scope, hours, ...(scope === "some" ? { items } : {}) });
      setMade(r); setState(r);
    } catch (e) { setErr(e.message); }
  };
  useEffect(() => {
    if (!made) return undefined;
    const tick = setInterval(() => setNow(Date.now()), 1000);
    const poll = setInterval(async () => {
      try { const s = await api.get(`/care-access/share-code/${made.id}`); setState(s); if (s.status !== "waiting") clearInterval(poll); } catch { /* try again */ }
    }, 3000);
    return () => { clearInterval(tick); clearInterval(poll); };
  }, [made]);
  const cancel = async () => {
    if (made && state?.status === "waiting") await api.del(`/care-access/share-code/${made.id}`).catch(() => {});
    onDone();
  };

  if (made) {
    const secs = Math.max(0, Math.round((new Date(made.expires_at) - now) / 1000));
    const used = state?.status === "used";
    const gone = !used && (state?.status === "expired" || state?.status === "cancelled" || secs === 0);
    const until = new Date(Date.now() + hours * 3600000);
    return (
      <div className="sh-flow dark">
        <div className="sh-fhead"><button className="icon-btn" aria-label={t("Close")} onClick={cancel}><Icon name="x" size={20} /></button>
          <h1>{used ? t("Shared") : t("Ready to share")}</h1></div>
        {used ? (
          <div className="sh-done">
            <span className="sh-tick"><Icon name="check" size={40} /></span>
            <b>{t("{who} opened your records", { who: [...new Set([state.grant?.opened_by, state.grant?.hospital_name].filter(Boolean))].join(", ") })}</b>
            <p>{t("They can see them until {when}. You can stop it any time.", { when: until.toLocaleString(locale(), { weekday: "short", hour: "numeric", minute: "2-digit" }) })}</p>
          </div>
        ) : (
          <>
            <div className={`sh-qr ${gone ? "gone" : ""}`}><img src={made.qr_image} alt={t("Share code QR")} /></div>
            <p className="sh-or">{t("Or read out this code")}</p>
            <div className={`sh-code ${gone ? "gone" : ""}`} aria-label={made.code.split("").join(" ")}>{made.code.slice(0, 3)} {made.code.slice(3)}</div>
            <dl className="sh-sum">
              <div><dt>{t("They will see")}</dt><dd>{scopeText(made)}</dd></div>
              <div><dt>{t("Until")}</dt><dd>{until.toLocaleString(locale(), { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}</dd></div>
              <div><dt>{t("Code works for")}</dt><dd>{gone ? t("Ended") : t("{m}:{s} more, once", { m: Math.floor(secs / 60), s: String(secs % 60).padStart(2, "0") })}</dd></div>
            </dl>
            <p className="sh-hint">{gone ? t("This code has ended. Make a new one.") : t("The doctor scans this at the desk or types the code. This page changes the moment they open your records.")}</p>
          </>
        )}
        <div className="sh-foot">
          {gone ? <button className="btn big" onClick={() => { setMade(null); setState(null); }}>{t("Make a new code")}</button>
            : <button className="btn big" onClick={onDone}>{used ? t("Done") : t("Close")}</button>}
        </div>
      </div>
    );
  }

  return (
    <div className="sh-flow">
      <div className="sh-fhead"><button className="icon-btn" aria-label={t("Back")} onClick={onDone}><Icon name="back" size={20} /></button>
        <h1>{t("Share with a doctor")}</h1></div>
      <fieldset className="sh-opts">
        <legend className="lbl">{t("What they can see")}</legend>
        {SCOPES.map(([k, label, hint]) => (
          <label key={k} className={`sh-opt ${scope === k ? "on" : ""}`}>
            <input type="radio" name="scope" checked={scope === k} onChange={() => setScope(k)} />
            <span><b>{t(label)}</b><small>{t(hint)}</small></span>
          </label>
        ))}
      </fieldset>
      {scope === "some" && (
        <VisitPicker visits={visits} loading={timeline.loading} picked={picked} setPicked={setPicked} />
      )}
      <fieldset className="sh-opts">
        <legend className="lbl">{t("For how long")}</legend>
        <div className="sh-len">
          {LENGTHS.map(([h, label, sub]) => (
            <label key={h} className={`sh-opt ${hours === h ? "on" : ""}`}>
              <input type="radio" name="hours" checked={hours === h} onChange={() => setHours(h)} />
              <span><b>{t(label)}</b>{sub && <small>{t(sub)}</small>}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <p className="muted small">{t("You can stop it any time. Every look is in your access log.")}</p>
      {err && <div className="error">{err}</div>}
      <div className="sh-foot"><button className="btn big" onClick={create} disabled={scope === "some" && !items.length}>
        {scope === "some" && picked.size ? t("Share {n} visits", { n: picked.size }) : t("Create share code")}</button></div>
    </div>
  );
}

function VisitPicker({ visits, loading, picked, setPicked }) {
  const [find, setFind] = useState("");
  const words = find.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = visits.filter((g) => {
    if (!words.length) return true;
    const text = [g.title, g.hospital, g.doctor, ...g.items.map((e) => e.title)].filter(Boolean).join(" ").toLowerCase();
    return words.every((w) => text.includes(w));
  });
  const flip = (k) => setPicked((p) => { const n = new Set(p); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  if (loading) return <PageLoader />;
  if (!visits.length) return <p className="muted small">{t("No records yet. Show your CareMyBit ID at your next hospital visit and your records will start building here.")}</p>;
  return (
    <fieldset className="sh-opts sh-pick">
      <legend className="lbl">{t("Pick the visits to share")}
        <span className="muted small">{t("{n} picked", { n: picked.size })}{picked.size > 0 &&
          <> · <button type="button" className="linkish" onClick={() => setPicked(new Set())}>{t("Clear")}</button></>}</span></legend>
      {visits.length > 6 && (
        <label className="rec-search"><Icon name="search" size={18} />
          <input value={find} onChange={(e) => setFind(e.target.value)} placeholder={t("Search: metformin, knee, Dr. Sharma…")} /></label>
      )}
      <div className="sh-plist">
        {shown.map((g) => {
          const d = new Date(g.date);
          return (
            <label key={g.key} className={`sh-pv ${picked.has(g.key) ? "on" : ""}`}>
              <input type="checkbox" checked={picked.has(g.key)} onChange={() => flip(g.key)} />
              <span className="rec-day"><b>{d.getDate()}</b><small>{d.toLocaleDateString(locale(), { month: "short", year: "2-digit" })}</small></span>
              <span className="sh-pvm"><b>{g.title}</b>
                <small>{[g.hospital, g.doctor].filter(Boolean).join(" · ")}</small>
                <small className="sh-pvk">{g.kinds.map(kindLabel).join(" · ")}</small></span>
            </label>
          );
        })}
      </div>
      <p className="muted small"><Icon name="warn" size={14} /> {t("Your allergies are always shared too, so no one prescribes something you react to.")}</p>
    </fieldset>
  );
}
