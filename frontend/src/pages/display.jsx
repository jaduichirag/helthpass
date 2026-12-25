import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { API_BASE, api } from "../api";
import { useData } from "../hooks";
import { PageTitle, Empty, PageLoader } from "../components";
import { useDoctors } from "./operations";
import { BrandMark } from "../components";
import { LANGS, langInfo, loadFont } from "../i18n";

// Waiting-room TV. Opened from a private link, without signing in. It shows only
// token numbers and doctors, and announces each new call with a chime and a voice.
const POLL_MS = 5000;
const SECONDS = [5, 10, 15, 20, 30];
const CODES = LANGS.map((l) => l.code);
// Words on the TV, in every language. Token numbers and doctor names stay as they are.
// say(token, doctor) is the spoken announcement; dr is how "Dr." is read out.
const TV = {
  en: { any: "Next available doctor", calling: "Now calling", last: "Last called", wait: "Please wait for your token to be called", empty: "No one is waiting right now",
    now: "Now", next: "Next", waiting: "waiting", foot: "Keep your token slip ready. Your visit notes and reports will be in your CareMyBit app.",
    dr: "Doctor", say: (t, d) => `Token number ${t}, please go to ${d}.` },
  hi: { any: "अगले उपलब्ध डॉक्टर", calling: "अभी बुलाया गया", last: "पिछला टोकन", wait: "कृपया अपने टोकन की प्रतीक्षा करें", empty: "अभी कोई प्रतीक्षा में नहीं है",
    now: "अभी", next: "अगले", waiting: "प्रतीक्षा में", foot: "अपना टोकन नंबर तैयार रखें। आपकी पर्ची और रिपोर्ट CareMyBit ऐप में भी हैं।",
    dr: "डॉक्टर", say: (t, d) => `टोकन नंबर ${t}, कृपया ${d} के पास जाएँ।` },
  gu: { any: "આગળના ઉપલબ્ધ ડૉક્ટર", calling: "હમણાં બોલાવ્યા", last: "છેલ્લો ટોકન", wait: "કૃપા કરી તમારા ટોકનની રાહ જુઓ", empty: "હમણાં કોઈ રાહ જોતું નથી",
    now: "હમણાં", next: "આગળ", waiting: "રાહમાં", foot: "તમારી ટોકન સ્લિપ તૈયાર રાખો. તમારી નોંધ અને રિપોર્ટ CareMyBit ઍપમાં પણ છે.",
    dr: "ડૉક્ટર", say: (t, d) => `ટોકન નંબર ${t}, કૃપા કરી ${d} પાસે જાઓ.` },
  mr: { any: "पुढील उपलब्ध डॉक्टर", calling: "आता बोलावले", last: "मागील टोकन", wait: "कृपया तुमच्या टोकनची वाट पाहा", empty: "आता कोणीही प्रतीक्षेत नाही",
    now: "आता", next: "पुढील", waiting: "प्रतीक्षेत", foot: "तुमची टोकन चिठ्ठी तयार ठेवा. तुमच्या नोंदी आणि अहवाल CareMyBit ॲपमध्येही आहेत.",
    dr: "डॉक्टर", say: (t, d) => `टोकन नंबर ${t}, कृपया ${d} यांच्याकडे जा.` },
  ta: { any: "அடுத்து கிடைக்கும் மருத்துவர்", calling: "இப்போது அழைக்கப்படுகிறது", last: "கடைசியாக அழைத்தது", wait: "உங்கள் டோக்கன் அழைக்கப்படும் வரை காத்திருக்கவும்", empty: "இப்போது யாரும் காத்திருக்கவில்லை",
    now: "இப்போது", next: "அடுத்து", waiting: "காத்திருப்பு", foot: "உங்கள் டோக்கன் சீட்டைத் தயாராக வைத்திருங்கள். குறிப்புகளும் அறிக்கைகளும் CareMyBit செயலியிலும் இருக்கும்.",
    dr: "டாக்டர்", say: (t, d) => `டோக்கன் எண் ${t}, தயவுசெய்து ${d} அவர்களிடம் செல்லவும்.` },
  te: { any: "తదుపరి అందుబాటులో ఉన్న డాక్టర్", calling: "ఇప్పుడు పిలుస్తున్నాం", last: "చివరిగా పిలిచింది", wait: "దయచేసి మీ టోకెన్ కోసం వేచి ఉండండి", empty: "ఇప్పుడు ఎవరూ వేచి లేరు",
    now: "ఇప్పుడు", next: "తర్వాత", waiting: "వేచి ఉన్నారు", foot: "మీ టోకెన్ స్లిప్ సిద్ధంగా ఉంచండి. మీ నోట్స్, రిపోర్టులు CareMyBit యాప్‌లో కూడా ఉంటాయి.",
    dr: "డాక్టర్", say: (t, d) => `టోకెన్ నంబర్ ${t}, దయచేసి ${d} వద్దకు వెళ్లండి.` },
  bn: { any: "পরবর্তী উপলব্ধ ডাক্তার", calling: "এখন ডাকা হচ্ছে", last: "শেষ ডাকা টোকেন", wait: "অনুগ্রহ করে আপনার টোকেনের জন্য অপেক্ষা করুন", empty: "এখন কেউ অপেক্ষায় নেই",
    now: "এখন", next: "পরবর্তী", waiting: "অপেক্ষায়", foot: "আপনার টোকেন স্লিপ তৈরি রাখুন। আপনার নোট ও রিপোর্ট CareMyBit অ্যাপেও থাকবে।",
    dr: "ডাক্তার", say: (t, d) => `টোকেন নম্বর ${t}, অনুগ্রহ করে ${d}-এর কাছে যান।` },
  kn: { any: "ಮುಂದಿನ ಲಭ್ಯ ವೈದ್ಯರು", calling: "ಈಗ ಕರೆಯಲಾಗುತ್ತಿದೆ", last: "ಕೊನೆಯ ಟೋಕನ್", wait: "ದಯವಿಟ್ಟು ನಿಮ್ಮ ಟೋಕನ್‌ಗಾಗಿ ಕಾಯಿರಿ", empty: "ಈಗ ಯಾರೂ ಕಾಯುತ್ತಿಲ್ಲ",
    now: "ಈಗ", next: "ಮುಂದಿನ", waiting: "ಕಾಯುತ್ತಿದ್ದಾರೆ", foot: "ನಿಮ್ಮ ಟೋಕನ್ ಚೀಟಿ ಸಿದ್ಧವಾಗಿಡಿ. ನಿಮ್ಮ ಟಿಪ್ಪಣಿಗಳು ಮತ್ತು ವರದಿಗಳು CareMyBit ಆ್ಯಪ್‌ನಲ್ಲೂ ಇರುತ್ತವೆ.",
    dr: "ಡಾಕ್ಟರ್", say: (t, d) => `ಟೋಕನ್ ಸಂಖ್ಯೆ ${t}, ದಯವಿಟ್ಟು ${d} ಅವರ ಬಳಿ ಹೋಗಿ.` },
  ml: { any: "അടുത്ത ലഭ്യമായ ഡോക്ടർ", calling: "ഇപ്പോൾ വിളിക്കുന്നു", last: "അവസാനം വിളിച്ചത്", wait: "നിങ്ങളുടെ ടോക്കൺ വിളിക്കുന്നത് വരെ കാത്തിരിക്കുക", empty: "ഇപ്പോൾ ആരും കാത്തിരിക്കുന്നില്ല",
    now: "ഇപ്പോൾ", next: "അടുത്തത്", waiting: "കാത്തിരിക്കുന്നു", foot: "നിങ്ങളുടെ ടോക്കൺ സ്ലിപ്പ് തയ്യാറാക്കി വയ്ക്കുക. കുറിപ്പുകളും റിപ്പോർട്ടുകളും CareMyBit ആപ്പിലും ഉണ്ടാകും.",
    dr: "ഡോക്ടർ", say: (t, d) => `ടോക്കൺ നമ്പർ ${t}, ദയവായി ${d}-ന്റെ അടുത്തേക്ക് പോകുക.` },
  pa: { any: "ਅਗਲੇ ਉਪਲਬਧ ਡਾਕਟਰ", calling: "ਹੁਣ ਬੁਲਾਇਆ ਜਾ ਰਿਹਾ ਹੈ", last: "ਪਿਛਲਾ ਟੋਕਨ", wait: "ਕਿਰਪਾ ਕਰਕੇ ਆਪਣੇ ਟੋਕਨ ਦੀ ਉਡੀਕ ਕਰੋ", empty: "ਹੁਣ ਕੋਈ ਉਡੀਕ ਵਿੱਚ ਨਹੀਂ",
    now: "ਹੁਣ", next: "ਅਗਲੇ", waiting: "ਉਡੀਕ ਵਿੱਚ", foot: "ਆਪਣੀ ਟੋਕਨ ਪਰਚੀ ਤਿਆਰ ਰੱਖੋ। ਤੁਹਾਡੇ ਨੋਟਸ ਅਤੇ ਰਿਪੋਰਟਾਂ CareMyBit ਐਪ ਵਿੱਚ ਵੀ ਹਨ।",
    dr: "ਡਾਕਟਰ", say: (t, d) => `ਟੋਕਨ ਨੰਬਰ ${t}, ਕਿਰਪਾ ਕਰਕੇ ${d} ਕੋਲ ਜਾਓ।` },
  or: { any: "ପରବର୍ତ୍ତୀ ଉପଲବ୍ଧ ଡାକ୍ତର", calling: "ଏବେ ଡକାଯାଉଛି", last: "ଶେଷ ଟୋକେନ୍", wait: "ଦୟାକରି ଆପଣଙ୍କ ଟୋକେନ୍ ପାଇଁ ଅପେକ୍ଷା କରନ୍ତୁ", empty: "ଏବେ କେହି ଅପେକ୍ଷାରେ ନାହାଁନ୍ତି",
    now: "ଏବେ", next: "ପରବର୍ତ୍ତୀ", waiting: "ଅପେକ୍ଷାରେ", foot: "ଆପଣଙ୍କ ଟୋକେନ୍ ସ୍ଲିପ୍ ପ୍ରସ୍ତୁତ ରଖନ୍ତୁ। ଆପଣଙ୍କ ନୋଟ୍ ଓ ରିପୋର୍ଟ CareMyBit ଆପ୍‌ରେ ମଧ୍ୟ ଅଛି।",
    dr: "ଡାକ୍ତର", say: (t, d) => `ଟୋକେନ୍ ନମ୍ବର ${t}, ଦୟାକରି ${d}ଙ୍କ ପାଖକୁ ଯାଆନ୍ତୁ।` },
};
const cleanLangs = (xs) => { const v = [...new Set((xs || []).filter((x) => TV[x]))]; return v.length ? v : ["en"]; };
// From a link: ?lang=en,hi,gu&every=10
const linkLangs = (p) => (p.get("lang") ? cleanLangs(p.get("lang").split(",")) : null);
const linkSeconds = (p) => (SECONDS.includes(Number(p.get("every"))) ? Number(p.get("every")) : null);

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

// Speaks in that language if the TV has a voice for it. A TV with no Tamil voice, say,
// would read Tamil with an English voice and be hard to follow, so it skips that language.
function speak(text, lang) {
  if (!window.speechSynthesis) return false;
  const code = langInfo(lang).speech;
  const voices = window.speechSynthesis.getVoices();
  const norm = (x) => x.replace("_", "-").toLowerCase();
  const v = voices.find((x) => norm(x.lang) === code.toLowerCase()) || voices.find((x) => norm(x.lang).startsWith(lang));
  if (!v && voices.length && lang !== "en") return false;
  const u = new SpeechSynthesisUtterance(text);
  u.lang = code; u.rate = 0.9;
  if (v) u.voice = v;
  window.speechSynthesis.speak(u);
  return true;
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
  return <Board fetcher={fetcher} langOverride={linkLangs(params)} secondsOverride={linkSeconds(params)}
    goneView={<div className="tv tv-msg"><BrandMark size={44} /><h1>This screen link is turned off</h1><p>Ask the hospital admin for the new waiting-room link.</p></div>} />;
}

// The token board itself. fetcher() returns the board's Response; 401/404 means this screen is gone.
function Board({ fetcher, langOverride, secondsOverride, onGone, goneView }) {
  const [data, setData] = useState(null);
  const [state, setState] = useState("loading"); // loading | ok | off | offline
  const [sound, setSound] = useState(false);
  const [flash, setFlash] = useState(null);
  const seen = useRef(null);
  const audio = useRef(null);
  const logo = useRef({ tag: null, src: null });   // the logo is sent once, then only its tag
  const now = useClock();
  const langs = langOverride || cleanLangs(data?.screen?.langs || (data?.screen?.lang ? [data.screen.lang] : null));
  const secs = secondsOverride || data?.screen?.lang_seconds || 10;
  const langsKey = langs.join(",");
  const [turn, setTurn] = useState(0);
  // Show each language in turn, so everyone in the room gets a few seconds in theirs.
  useEffect(() => {
    langs.forEach((c) => loadFont(langInfo(c)));
    setTurn(0);
    if (langs.length < 2) return undefined;
    const t = setInterval(() => setTurn((i) => i + 1), secs * 1000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [langsKey, secs]);
  const lang = langs[turn % langs.length];
  const L = TV[lang];
  const langsRef = useRef(langs);
  langsRef.current = langs;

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
            fresh.forEach((x, i) => setTimeout(() => announce(x), i * 6000 * Math.max(1, langsRef.current.length)));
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
    // One announcement per language, one after another (the browser queues them).
    setTimeout(() => {
      let said = false;
      langsRef.current.forEach((l) => { said = speak(TV[l].say(c.token, c.doctor.replace(/^Dr\.?\s+/, `${TV[l].dr} `)), l) || said; });
      if (!said) speak(TV.en.say(c.token, c.doctor.replace(/^Dr\.?\s+/, "Doctor ")), "en");
    }, 1300);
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
            <span className="tv-call-label tv-fade" key={lang} lang={lang}>{showFlash ? L.calling : L.last}</span>
            <b className="tv-call-token">{c.token}</b>
            <div className="tv-call-doc"><b>{c.doctor}</b>{c.specialization && <span>{c.specialization}</span>}</div>
          </>);
        })() : <span className="tv-call-label" key={lang} lang={lang}>{L.wait}</span>}
      </section>

      <main className="tv-grid" style={{ "--cols": Math.min(Math.max(docs.length, 1), 4) }}>
        {docs.length === 0 && <div className="tv-empty">{L.empty}</div>}
        {docs.map((d) => (
          <div className="tv-doc" key={d.doctor_id || "any"}>
            <div className="tv-doc-name"><b key={d.doctor_id ? undefined : lang} lang={d.doctor_id ? undefined : lang}>{d.doctor_id ? d.name : L.any}</b>{d.specialization && <span>{d.specialization}</span>}</div>
            <div className="tv-now">
              <small key={lang} lang={lang}>{L.now}</small>
              <b>{d.now_serving ?? "—"}</b>
            </div>
            <div className="tv-next">
              <small key={lang} lang={lang}>{L.next}</small>
              <div>{d.waiting.slice(0, 6).map((t) => <span key={t}>{t}</span>)}
                {d.waiting.length > 6 && <em>+{d.waiting.length - 6}</em>}
                {!d.waiting.length && <em>—</em>}</div>
            </div>
          </div>
        ))}
      </main>

      <footer className="tv-foot">
        <span key={lang} lang={lang} className="tv-fade">{L.foot}</span>
        {langs.length > 1 && <span className="tv-langs" aria-hidden="true">{langs.map((c) => <i key={c} className={c === lang ? "on" : ""}>{langInfo(c).native}</i>)}</span>}
        <span className="tv-pill">{data.waiting_total} {L.waiting}{state === "offline" ? " · reconnecting…" : ""}</span>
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
  const [ls, setLs] = useState({ langs: ["en"], lang_seconds: 10 });
  const q = ls.langs.length === 1 && ls.langs[0] === "en" ? "" : `?lang=${ls.langs.join(",")}${ls.langs.length > 1 ? `&every=${ls.lang_seconds}` : ""}`;
  const full = link ? link + q : null;
  useEffect(() => { api.get("/hospitals/display-link").then((r) => setEnabled(r.enabled)).catch((e) => setErr(e.message)); }, []);
  const call = async (method) => {
    setErr(""); setCopied(false);
    try {
      if (method === "post") { const r = await api.post("/hospitals/display-link", {}); setLink(`${window.location.origin}${r.path}`); setEnabled(true); }
      else { await api.del("/hospitals/display-link"); setLink(null); setEnabled(false); }
    } catch (e) { setErr(e.message); }
  };
  const copy = async () => { try { await navigator.clipboard.writeText(full); setCopied(true); } catch { /* select manually */ } };
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="page-title"><h2 style={{ fontSize: 18 }}>Waiting-room screen</h2><button className="btn ghost" onClick={onClose}>✕</button></div>
        <p className="muted small">Open this link on the TV in your waiting room. It shows each doctor's current token and the next tokens, and announces every call with a chime and a voice. <b>It never shows patient names.</b></p>
        {err && <div className="error">{err}</div>}
        {link ? (<>
          <label>Screen link (shown only now: copy it to the TV)</label>
          <div className="row" style={{ alignItems: "center" }}>
            <input readOnly value={full} onFocus={(e) => e.target.select()} style={{ flex: 3 }} />
            <button className="btn" style={{ flex: "0 0 auto" }} onClick={copy}>{copied ? "Copied" : "Copy"}</button>
          </div>
          <LangPicker langs={ls.langs} seconds={ls.lang_seconds} onChange={(v) => { setLs(v); setCopied(false); }} />
          <p className="muted small">The languages are part of the link: change them, then copy it again. On the TV, click once to turn on sound.</p>
          <div className="row section-gap-sm" style={{ gap: 8 }}>
            <a className="btn ghost" style={{ flex: "0 0 auto" }} href={full} target="_blank" rel="noreferrer">Open screen</a>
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

// Pick the TV's languages (tap to add, in the order shown) and how long each stays on screen.
function LangPicker({ langs, seconds, onChange }) {
  const flip = (c) => {
    const has = langs.includes(c);
    if (has && langs.length === 1) return;          // keep at least one
    onChange({ langs: has ? langs.filter((x) => x !== c) : [...langs, c], lang_seconds: seconds });
  };
  return (
    <div className="tv-lang-pick">
      <label>Languages on the TV <span className="muted">(shown in turn, in this order)</span></label>
      <div className="chips">
        {LANGS.map((l) => {
          const i = langs.indexOf(l.code);
          return <button type="button" key={l.code} className={`chip ${i >= 0 ? "on" : ""}`} aria-pressed={i >= 0} onClick={() => flip(l.code)}>
            {i >= 0 && <b className="chip-n">{i + 1}</b>}{l.native}{l.code !== "en" && <span className="muted"> · {l.name}</span>}</button>;
        })}
      </div>
      {langs.length > 1 && (<div className="row" style={{ alignItems: "center", gap: 10 }}>
        <label style={{ margin: 0, flex: "0 0 auto" }}>Switch language every</label>
        <select style={{ flex: "0 0 auto", width: "auto" }} value={seconds} onChange={(e) => onChange({ langs, lang_seconds: Number(e.target.value) })}>
          {SECONDS.map((n) => <option key={n} value={n}>{n} seconds</option>)}
        </select>
      </div>)}
      <p className="muted small">Calls are announced in each language, if the TV has a voice for it. A full cycle takes {langs.length * seconds} seconds.</p>
    </div>
  );
}
const langsText = (s) => {
  const ls = cleanLangs(s.langs || [s.lang]);
  return ls.map((c) => langInfo(c).native).join(" · ") + (ls.length > 1 ? ` · every ${s.lang_seconds || 10} s` : "");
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
  const blank = { code: "", name: "", doctor_id: null, department: null, langs: ["en"], lang_seconds: 10 };
  const [f, setF] = useState(blank);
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
      setF(blank);
      q.setData((d) => d && { ...d, screens: [...d.screens, r], total: d.total + 1 });
      setTimeout(q.reload, 4000);
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  const save = async () => {
    setErr("");
    try {
      const r = await api.put(`/hospitals/screens/${edit.id}`, { name: edit.name, doctor_id: edit.doctor_id, department: edit.department, langs: edit.langs, lang_seconds: edit.lang_seconds });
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
        <label>Shows</label><ShowPicker value={f} onChange={(v) => setF({ ...f, ...v })} doctors={doctors} depts={depts} />
        <LangPicker langs={f.langs} seconds={f.lang_seconds} onChange={(v) => setF({ ...f, ...v })} />
        <button className="btn section-gap-sm" disabled={busy || f.code.replace(/\D/g, "").length !== 6 || !f.name.trim()}>Add TV</button>
      </form>

      <div className="tv-list">
        {!q.data && !q.error && <PageLoader />}
        {q.data && !d.screens.length && <div className="card"><Empty text="No TVs yet. Add your first one with the code it shows." /></div>}
        {(d?.screens || []).map((s) => (
          <div key={s.id} className="card tv-item">
            {edit?.id === s.id ? (<>
              <label>Name</label><input value={edit.name} maxLength={100} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
              <label>Shows</label><ShowPicker value={edit} onChange={(v) => setEdit({ ...edit, ...v })} doctors={doctors} depts={depts} />
              <LangPicker langs={edit.langs} seconds={edit.lang_seconds} onChange={(v) => setEdit({ ...edit, ...v })} />
              <div className="row tv-item-actions"><button className="btn sm" onClick={save}>Save</button><button className="btn sm ghost" onClick={() => setEdit(null)}>Cancel</button></div>
            </>) : (<>
              <div className="tv-item-head">
                <span className={`tv-dot ${s.online ? "on" : ""}`} />
                <div><b>{s.name}</b>
                  <div className="muted small">{s.online ? "Online now" : !s.paired ? "Waiting for the TV to connect…" : `Offline · last seen ${ago(s.last_seen_at)}`}</div></div>
              </div>
              <div className="tv-item-meta small"><span>{shows(s)}</span><span>{langsText(s)}</span></div>
              <div className="row tv-item-actions">
                <button className="btn sm ghost" onClick={() => setEdit({ ...s, langs: cleanLangs(s.langs || [s.lang]), lang_seconds: s.lang_seconds || 10 })}>Edit</button>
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
