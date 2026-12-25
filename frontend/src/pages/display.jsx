import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { API_BASE, api } from "../api";
import { useData } from "../hooks";
import { PageTitle, Empty, PageLoader } from "../components";
import { useDoctors } from "./operations";
import { BrandMark } from "../components";

// Waiting-room TV. Opened from a private link, without signing in. It shows only
// token numbers and doctors, and announces each new call with a chime and a voice.
const POLL_MS = 5000;
const SAY = {
  en: (t, d) => `Token number ${t}, please go to ${d.replace(/^Dr\. /, "Doctor ")}.`,
  hi: (t, d) => `टोकन नंबर ${t}, कृपया ${d.replace(/^Dr\. /, "डॉक्टर ")} के पास जाएँ।`,
};

function chime(ctx) {
  const now = ctx.currentTime;
  [[880, 0], [660, 0.32]].forEach(([f, t]) => {
    const o = ctx.createOscillator(); const g = ctx.createGain();
    o.type = "sine"; o.frequency.value = f;
    g.gain.setValueAtTime(0, now + t); g.gain.linearRampToValueAtTime(0.35, now + t + 0.03);
    g.gain.exponentialRampToValueAtTime(0.001, now + t + 1.1);
    o.connect(g).connect(ctx.destination); o.start(now + t); o.stop(now + t + 1.2);
  });
}

function speak(text, lang) {
  if (!window.speechSynthesis) return;
  const u = new SpeechSynthesisUtterance(text);
  u.lang = lang === "hi" ? "hi-IN" : "en-IN"; u.rate = 0.9;
  const v = window.speechSynthesis.getVoices().find((x) => x.lang === u.lang) ||
    window.speechSynthesis.getVoices().find((x) => x.lang.startsWith(lang === "hi" ? "hi" : "en"));
  if (v) u.voice = v;
  window.speechSynthesis.speak(u);
}

function useClock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 1000); return () => clearInterval(t); }, []);
  return now;
}

// The link-based screen (one secret link per hospital).
export function TokenScreen() {
  const { key } = useParams();
  const [params] = useSearchParams();
  const fetcher = useCallback((logo) => fetch(`${API_BASE}/display/${encodeURIComponent(key)}${logo ? `?logo=${logo}` : ""}`, { cache: "no-store", credentials: "omit" }), [key]);
  return <Board fetcher={fetcher} langOverride={params.get("lang") === "hi" ? "hi" : null}
    goneView={<div className="tv tv-msg"><BrandMark size={44} /><h1>This screen link is turned off</h1><p>Ask the hospital admin for the new waiting-room link.</p></div>} />;
}

// The token board itself. fetcher() returns the board's Response; 401/404 means this screen is gone.
function Board({ fetcher, langOverride, onGone, goneView }) {
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading"); // loading | ok | off | offline
  const [sound, setSound] = useState(false);
  const [flash, setFlash] = useState(null);
  const seen = useRef(null);
  const audio = useRef(null);
  const logo = useRef({ tag: null, src: null });   // the logo is sent once, then only its tag
  const now = useClock();
  const lang = langOverride || (data?.screen?.lang === "hi" ? "hi" : "en");
  const langRef = useRef(lang);
  langRef.current = lang;

  useEffect(() => {
    let stop = false;
    const load = async () => {
      try {
        const r = await fetcher(logo.current.tag);
        if (r.status === 404 || r.status === 401) { if (!stop) { setState("off"); onGone?.(); } return; }
        if (!r.ok) throw new Error(String(r.status));
        const d = await r.json();
        if (stop) return;
        const br = d.brand || {};
        if (br.logo) logo.current = { tag: br.logo_tag, src: br.logo };
        else if (!br.logo_tag) logo.current = { tag: null, src: null };
        d.brand = { ...br, logo: logo.current.src };
        setData(d); setState("ok");
        // Announce calls we haven't seen. On first load just remember what is already there.
        const ids = d.calls.map((c) => c.id);
        if (seen.current === null) seen.current = new Set(ids);
        else {
          const fresh = d.calls.filter((c) => !seen.current.has(c.id)).reverse();
          fresh.forEach((c) => seen.current.add(c.id));
          if (fresh.length) {
            const c = fresh[fresh.length - 1];
            setFlash({ ...c, until: Date.now() + 20000 });
            fresh.forEach((x, i) => setTimeout(() => announce(x), i * 6000));
          }
        }
      } catch { if (!stop) setState((s) => (s === "loading" ? "offline" : s === "ok" ? "offline" : s)); }
    };
    load();
    const t = setInterval(load, POLL_MS);
    return () => { stop = true; clearInterval(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fetcher]);

  const announce = (c) => {
    if (!audio.current) return;
    try { chime(audio.current); } catch { /* sound unavailable */ }
    const l = langRef.current;
    setTimeout(() => speak(SAY[l](c.token, c.doctor), l), 1300);
  };

  // Keep the TV awake, where the browser allows it.
  useEffect(() => {
    let lock;
    const get = async () => { try { lock = await navigator.wakeLock?.request("screen"); } catch { /* not allowed */ } };
    get();
    const vis = () => { if (document.visibilityState === "visible") get(); };
    document.addEventListener("visibilitychange", vis);
    return () => { document.removeEventListener("visibilitychange", vis); lock?.release?.(); };
  }, []);

  const start = () => {
    if (!audio.current) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) audio.current = new AC();
    }
    audio.current?.resume?.();
    window.speechSynthesis?.getVoices();
    setSound(true);
    document.documentElement.requestFullscreen?.().catch(() => {});
  };

  if (state === "off") return goneView || null;
  if (!data) {
    return <div className="tv tv-msg"><BrandMark size={44} /><h1>{state === "offline" ? "Connecting…" : "Loading…"}</h1></div>;
  }
  const showFlash = flash && flash.until > now.getTime();
  const docs = data.doctors;
  return (
    <div className={`tv ${sound ? "" : "tv-cursor"}`} style={data.brand?.color ? { "--tv-brand": data.brand.color } : undefined} onClick={sound ? undefined : start}>
      <header className="tv-head">
        <div className="tv-brand">{data.brand?.logo ? <img className="tv-logo" src={data.brand.logo} alt="" /> : <BrandMark size={34} />}<div><b>{data.hospital}</b><span>{data.screen?.name || data.brand?.tagline || data.city || "Waiting room"}</span></div></div>
        <div className="tv-clock">
          <b>{now.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}</b>
          <span>{now.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</span>
        </div>
      </header>

      <section className={`tv-call ${showFlash ? "on" : ""}`}>
        {(showFlash ? flash : data.calls[0]) ? (() => {
          const c = showFlash ? flash : data.calls[0];
          return (<>
            <span className="tv-call-label">{showFlash ? (lang === "hi" ? "अभी बुलाया गया" : "Now calling") : (lang === "hi" ? "पिछला टोकन" : "Last called")}</span>
            <b className="tv-call-token">{c.token}</b>
            <div className="tv-call-doc"><b>{c.doctor}</b>{c.specialization && <span>{c.specialization}</span>}</div>
          </>);
        })() : <span className="tv-call-label">{lang === "hi" ? "कृपया अपने टोकन की प्रतीक्षा करें" : "Please wait for your token to be called"}</span>}
      </section>

      <main className="tv-grid" style={{ "--cols": Math.min(Math.max(docs.length, 1), 4) }}>
        {docs.length === 0 && <div className="tv-empty">{lang === "hi" ? "अभी कोई प्रतीक्षा में नहीं है" : "No one is waiting right now"}</div>}
        {docs.map((d) => (
          <div className="tv-doc" key={d.doctor_id || "any"}>
            <div className="tv-doc-name"><b>{d.name}</b>{d.specialization && <span>{d.specialization}</span>}</div>
            <div className="tv-now">
              <small>{lang === "hi" ? "अभी" : "Now"}</small>
              <b>{d.now_serving ?? "—"}</b>
            </div>
            <div className="tv-next">
              <small>{lang === "hi" ? "अगले" : "Next"}</small>
              <div>{d.waiting.slice(0, 6).map((t) => <span key={t}>{t}</span>)}
                {d.waiting.length > 6 && <em>+{d.waiting.length - 6}</em>}
                {!d.waiting.length && <em>—</em>}</div>
            </div>
          </div>
        ))}
      </main>

      <footer className="tv-foot">
        <span>{lang === "hi" ? "अपना टोकन नंबर तैयार रखें। आपकी पर्ची और रिपोर्ट CareMyBit ऐप में भी हैं।" : "Keep your token slip ready. Your visit notes and reports will be in your CareMyBit app."}</span>
        <span className="tv-pill">{data.waiting_total} {lang === "hi" ? "प्रतीक्षा में" : "waiting"}{state === "offline" ? " · reconnecting…" : ""}</span>
      </footer>
      {!sound && <div className="tv-start">Click anywhere to turn on sound and full screen</div>}
    </div>
  );
}

// Admin control on the queue page: create, copy, reset or turn off the screen link.
export function ScreenLinkModal({ onClose }) {
  const [enabled, setEnabled] = useState(null);
  const [link, setLink] = useState(null);
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState(false);
  useEffect(() => { api.get("/hospitals/display-link").then((r) => setEnabled(r.enabled)).catch((e) => setErr(e.message)); }, []);
  const call = async (method) => {
    setErr(""); setCopied(false);
    try {
      if (method === "post") { const r = await api.post("/hospitals/display-link", {}); setLink(`${window.location.origin}${r.path}`); setEnabled(true); }
      else { await api.del("/hospitals/display-link"); setLink(null); setEnabled(false); }
    } catch (e) { setErr(e.message); }
  };
  const copy = async () => { try { await navigator.clipboard.writeText(link); setCopied(true); } catch { /* select manually */ } };
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="page-title"><h2 style={{ fontSize: 18 }}>Waiting-room screen</h2><button className="btn ghost" onClick={onClose}>✕</button></div>
        <p className="muted small">Open this link on the TV in your waiting room. It shows each doctor's current token and the next tokens, and announces every call with a chime and a voice. <b>It never shows patient names.</b></p>
        {err && <div className="error">{err}</div>}
        {link ? (<>
          <label>Screen link (shown only now: copy it to the TV)</label>
          <div className="row" style={{ alignItems: "center" }}>
            <input readOnly value={link} onFocus={(e) => e.target.select()} style={{ flex: 3 }} />
            <button className="btn" style={{ flex: "0 0 auto" }} onClick={copy}>{copied ? "Copied" : "Copy"}</button>
          </div>
          <p className="muted small">Add <code>?lang=hi</code> to the end for Hindi announcements. On the TV, click once to turn on sound.</p>
          <div className="row section-gap-sm" style={{ gap: 8 }}>
            <a className="btn ghost" style={{ flex: "0 0 auto" }} href={link} target="_blank" rel="noreferrer">Open screen</a>
          </div>
        </>) : enabled ? (
          <p className="small">A screen link is active. For security it isn't shown again. Make a new link to see it; the old one stops working.</p>
        ) : enabled === false ? <p className="small">The screen is off.</p> : null}
        <div className="row section-gap" style={{ gap: 8 }}>
          <button className="btn" style={{ flex: "0 0 auto" }} onClick={() => call("post")}>{enabled ? "Make a new link" : "Turn on the screen"}</button>
          {enabled && <button className="btn ghost danger-text" style={{ flex: "0 0 auto" }} onClick={() => call("delete")}>Turn off</button>}
        </div>
      </div>
    </div>
  );
}


// ------------------------------------------------------------------ paired TVs
// A TV opens /tv once. It shows a code; the admin adds it with that code; from then on
// the TV keeps its own key (on the TV only) and opens straight to the token board.
const TV_KEY = "cmb_tv_key";

export function PairedTV() {
  const [key, setKey] = useState(() => localStorage.getItem(TV_KEY));
  const fetcher = useCallback((logo) => fetch(`${API_BASE}/tv/board${logo ? `?logo=${logo}` : ""}`,
    { cache: "no-store", credentials: "omit", headers: { "X-Screen-Key": key || "" } }), [key]);
  if (!key) return <Pairing onPaired={(k) => { localStorage.setItem(TV_KEY, k); setKey(k); }} />;
  return <Board key={key} fetcher={fetcher} onGone={() => { localStorage.removeItem(TV_KEY); setKey(null); }} />;
}

function Pairing({ onPaired }) {
  const [p, setP] = useState(null);
  const [err, setErr] = useState(false);
  const now = useClock();
  useEffect(() => {
    let stop = false, timer;
    const poll = async (token) => {
      if (stop) return;
      try {
        const r = await fetch(`${API_BASE}/tv/pair/status`, { method: "POST", credentials: "omit",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ poll_token: token }) });
        if (r.status === 410) { fresh(); return; }            // the code expired: show a new one
        if (r.ok) { const d = await r.json(); if (d.status === "paired") { if (!stop) onPaired(d.key); return; } }
      } catch { /* no connection: keep trying */ }
      timer = setTimeout(() => poll(token), 3000);
    };
    const fresh = async () => {
      if (stop) return;
      try {
        const r = await fetch(`${API_BASE}/tv/pair`, { method: "POST", credentials: "omit" });
        if (!r.ok) throw new Error(String(r.status));
        const d = await r.json();
        if (stop) return;
        setP({ code: d.code, until: Date.now() + d.expires_in * 1000 }); setErr(false);
        poll(d.poll_token);
      } catch { if (!stop) { setErr(true); timer = setTimeout(fresh, 10000); } }
    };
    fresh();
    return () => { stop = true; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const left = p ? Math.max(0, Math.round((p.until - now.getTime()) / 1000)) : 0;
  return (
    <div className="tv tv-msg tv-pair">
      <BrandMark size={48} />
      <h1>Set up this TV</h1>
      {p ? (<>
        <p>On a computer, sign in to CareMyBit as the hospital admin, go to <b>Hospital → TV screens</b>, and type this code:</p>
        <div className="tv-code" aria-label={`Code ${p.code.split("").join(" ")}`}>{p.code.slice(0, 3)}<span /> {p.code.slice(3)}</div>
        <p className="tv-sub">This TV will then show the waiting-room tokens by itself. New code in {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}.</p>
      </>) : <p>{err ? "Can't reach CareMyBit. Check the TV's internet; trying again…" : "Getting a code…"}</p>}
    </div>
  );
}

// ------------------------------------------------------------------ admin: TV screens
const ago = (iso) => {
  if (!iso) return null;
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
};

function ShowPicker({ value, onChange, doctors, depts }) {
  const v = value.doctor_id ? `d:${value.doctor_id}` : value.department ? `p:${value.department}` : "";
  return (
    <select value={v} onChange={(e) => {
      const x = e.target.value;
      onChange(x.startsWith("d:") ? { doctor_id: x.slice(2), department: null } : x.startsWith("p:") ? { doctor_id: null, department: x.slice(2) } : { doctor_id: null, department: null });
    }}>
      <option value="">All doctors</option>
      {depts.length > 0 && <optgroup label="One department">{depts.map((d) => <option key={d.id} value={`p:${d.department_name}`}>{d.department_name}</option>)}</optgroup>}
      {doctors.length > 0 && <optgroup label="One doctor">{doctors.map((d) => <option key={d.id} value={`d:${d.id}`}>Dr. {d.first_name} {d.last_name || ""}</option>)}</optgroup>}
    </select>
  );
}

export function TvScreens() {
  const q = useData("/hospitals/screens");
  const doctors = useDoctors();
  const deptQ = useData("/hospitals/departments");
  const depts = deptQ.data || [];
  const [f, setF] = useState({ code: "", name: "", doctor_id: null, department: null, lang: "en" });
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState(null);
  const [link, setLink] = useState(false);
  useEffect(() => { const t = setInterval(q.reload, 15000); return () => clearInterval(t); }, [q.reload]);
  const tvUrl = `${window.location.host}/tv`;

  const add = async (e) => {
    e.preventDefault(); setErr(""); setOk(""); setBusy(true);
    try {
      const r = await api.post("/hospitals/screens/pair", { ...f, code: f.code.replace(/\D/g, "") });
      setOk(`"${r.name}" is added. The TV switches to the token screen within a few seconds.`);
      setF({ code: "", name: "", doctor_id: null, department: null, lang: "en" });
      q.setData((d) => d && { ...d, screens: [...d.screens, r], total: d.total + 1 });
      setTimeout(q.reload, 4000);
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  const save = async () => {
    setErr("");
    try {
      const r = await api.put(`/hospitals/screens/${edit.id}`, { name: edit.name, doctor_id: edit.doctor_id, department: edit.department, lang: edit.lang });
      q.setData((d) => d && { ...d, screens: d.screens.map((x) => (x.id === r.id ? r : x)) });
      setEdit(null);
    }
    catch (x) { setErr(x.message); }
  };
  const remove = async (s) => {
    if (!window.confirm(`Remove "${s.name}"? That TV stops showing tokens and goes back to showing a code.`)) return;
    try {
      await api.del(`/hospitals/screens/${s.id}`);
      q.setData((d) => d && { ...d, screens: d.screens.filter((x) => x.id !== s.id), total: d.total - 1, online: d.online - (s.online ? 1 : 0) });
    } catch (x) { setErr(x.message); }
  };
  const shows = (s) => (s.doctor_name ? s.doctor_name : s.department ? `${s.department} department` : "All doctors");
  const d = q.data;

  return (<>
    <PageTitle title="TV screens">
      {d && <span className="muted">{d.total} TV{d.total === 1 ? "" : "s"} · <b className={d.online ? "ok-text" : ""}>{d.online} online now</b></span>}
    </PageTitle>
    <div className="tv-admin">
      <form className="card tv-add" onSubmit={add}>
        <h3>Add a TV</h3>
        <ol className="tv-steps">
          <li>On the TV's web browser, open <b>{tvUrl}</b>. It shows a 6-digit code.</li>
          <li>Type the code here, name the TV and choose what it shows.</li>
        </ol>
        {err && <div className="error">{err}</div>}
        {ok && <div className="success">{ok}</div>}
        <label>Code on the TV</label>
        <input className="code-input" inputMode="numeric" autoComplete="off" maxLength={7} placeholder="123 456" required
          value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.replace(/[^\d ]/g, "") })} />
        <label>Name</label>
        <input required maxLength={100} placeholder="e.g. OPD waiting hall, Cardiology floor 2" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <div className="row">
          <div><label>Shows</label><ShowPicker value={f} onChange={(v) => setF({ ...f, ...v })} doctors={doctors} depts={depts} /></div>
          <div><label>Announcements</label>
            <select value={f.lang} onChange={(e) => setF({ ...f, lang: e.target.value })}><option value="en">English</option><option value="hi">Hindi</option></select></div>
        </div>
        <button className="btn section-gap-sm" disabled={busy || f.code.replace(/\D/g, "").length !== 6 || !f.name.trim()}>Add TV</button>
      </form>

      <div className="tv-list">
        {!q.data && !q.error && <PageLoader />}
        {q.data && !d.screens.length && <div className="card"><Empty text="No TVs yet. Add your first one with the code it shows." /></div>}
        {(d?.screens || []).map((s) => (
          <div key={s.id} className="card tv-item">
            {edit?.id === s.id ? (<>
              <label>Name</label><input value={edit.name} maxLength={100} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
              <div className="row">
                <div><label>Shows</label><ShowPicker value={edit} onChange={(v) => setEdit({ ...edit, ...v })} doctors={doctors} depts={depts} /></div>
                <div><label>Announcements</label>
                  <select value={edit.lang} onChange={(e) => setEdit({ ...edit, lang: e.target.value })}><option value="en">English</option><option value="hi">Hindi</option></select></div>
              </div>
              <div className="row tv-item-actions"><button className="btn sm" onClick={save}>Save</button><button className="btn sm ghost" onClick={() => setEdit(null)}>Cancel</button></div>
            </>) : (<>
              <div className="tv-item-head">
                <span className={`tv-dot ${s.online ? "on" : ""}`} />
                <div><b>{s.name}</b>
                  <div className="muted small">{s.online ? "Online now" : !s.paired ? "Waiting for the TV to connect…" : `Offline · last seen ${ago(s.last_seen_at)}`}</div></div>
              </div>
              <div className="tv-item-meta small"><span>{shows(s)}</span><span>{s.lang === "hi" ? "Hindi" : "English"}</span></div>
              <div className="row tv-item-actions">
                <button className="btn sm ghost" onClick={() => setEdit({ ...s })}>Edit</button>
                <button className="btn sm ghost danger-text" onClick={() => remove(s)}>Remove</button>
              </div>
            </>)}
          </div>
        ))}
        <p className="muted small">TVs show token numbers and doctors only, never patient names. A TV is "online" if it checked in during the last 90 seconds.
          {" "}<button type="button" className="linkish" onClick={() => setLink(true)}>Use a single link instead</button></p>
      </div>
    </div>
    {link && <ScreenLinkModal onClose={() => setLink(false)} />}
  </>);
}
