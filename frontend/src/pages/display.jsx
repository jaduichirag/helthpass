import { useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { API_BASE, api } from "../api";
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

export function TokenScreen() {
  const { key } = useParams();
  const [params] = useSearchParams();
  const lang = params.get("lang") === "hi" ? "hi" : "en";
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading"); // loading | ok | off | offline
  const [sound, setSound] = useState(false);
  const [flash, setFlash] = useState(null);
  const seen = useRef(null);
  const audio = useRef(null);
  const now = useClock();

  useEffect(() => {
    let stop = false;
    const load = async () => {
      try {
        const r = await fetch(`${API_BASE}/display/${encodeURIComponent(key)}`, { cache: "no-store", credentials: "omit" });
        if (r.status === 404) { if (!stop) setState("off"); return; }
        if (!r.ok) throw new Error(String(r.status));
        const d = await r.json();
        if (stop) return;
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
  }, [key]);

  const announce = (c) => {
    if (!audio.current) return;
    try { chime(audio.current); } catch { /* sound unavailable */ }
    setTimeout(() => speak(SAY[lang](c.token, c.doctor), lang), 1300);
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

  if (state === "off") {
    return <div className="tv tv-msg"><BrandMark size={44} /><h1>This screen link is turned off</h1><p>Ask the hospital admin for the new waiting-room link.</p></div>;
  }
  if (!data) {
    return <div className="tv tv-msg"><BrandMark size={44} /><h1>{state === "offline" ? "Connecting…" : "Loading…"}</h1></div>;
  }
  const showFlash = flash && flash.until > now.getTime();
  const docs = data.doctors;
  return (
    <div className={`tv ${sound ? "" : "tv-cursor"}`} onClick={sound ? undefined : start}>
      <header className="tv-head">
        <div className="tv-brand"><BrandMark size={34} /><div><b>{data.hospital}</b><span>{data.city || "Waiting room"}</span></div></div>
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
