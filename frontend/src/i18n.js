// Languages. Text is written in English in the code and wrapped in t("…");
// each language file maps that English text to its translation. Anything not yet
// translated shows in English, so a missing line never breaks a page.
export const LANGS = [
  { code: "en", native: "English", name: "English", speech: "en-IN", font: null },
  { code: "hi", native: "हिन्दी", name: "Hindi", speech: "hi-IN", font: "Noto+Sans+Devanagari" },
  { code: "gu", native: "ગુજરાતી", name: "Gujarati", speech: "gu-IN", font: "Noto+Sans+Gujarati" },
  { code: "mr", native: "मराठी", name: "Marathi", speech: "mr-IN", font: "Noto+Sans+Devanagari" },
  { code: "ta", native: "தமிழ்", name: "Tamil", speech: "ta-IN", font: "Noto+Sans+Tamil" },
  { code: "te", native: "తెలుగు", name: "Telugu", speech: "te-IN", font: "Noto+Sans+Telugu" },
  { code: "bn", native: "বাংলা", name: "Bengali", speech: "bn-IN", font: "Noto+Sans+Bengali" },
  { code: "kn", native: "ಕನ್ನಡ", name: "Kannada", speech: "kn-IN", font: "Noto+Sans+Kannada" },
  { code: "ml", native: "മലയാളം", name: "Malayalam", speech: "ml-IN", font: "Noto+Sans+Malayalam" },
  { code: "pa", native: "ਪੰਜਾਬੀ", name: "Punjabi", speech: "pa-IN", font: "Noto+Sans+Gurmukhi" },
  { code: "or", native: "ଓଡ଼ିଆ", name: "Odia", speech: "or-IN", font: "Noto+Sans+Oriya" },
];
const BY_CODE = Object.fromEntries(LANGS.map((l) => [l.code, l]));
const KEY = "cmb_lang";
const files = import.meta.glob("./locales/*.json");

let current = "en";
let dict = {};
const subs = new Set();

export const lang = () => current;
export const langInfo = (c = current) => BY_CODE[c] || BY_CODE.en;
// For dates and times: Hindi month names in Hindi, and so on. Digits stay 0-9.
export const locale = () => `${current === "en" ? "en" : current}-IN-u-nu-latn`;

// t("Hello {name}", { name }) → the translation, with {name} filled in.
export function t(text, vars) {
  let s = (current !== "en" && dict[text]) || text;
  if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] ?? m));
  return s;
}

export function loadFont(info) {
  if (!info.font || document.getElementById(`font-${info.code}`)) return;
  const l = document.createElement("link");
  l.id = `font-${info.code}`; l.rel = "stylesheet";
  l.href = `https://fonts.googleapis.com/css2?family=${info.font}:wght@400;500;600;700&display=swap`;
  document.head.appendChild(l);
}

export async function setLang(code, { save = true } = {}) {
  const info = BY_CODE[code] ? langInfo(code) : BY_CODE.en;
  let next = {};
  if (info.code !== "en") {
    const load = files[`./locales/${info.code}.json`];
    try { next = load ? (await load()).default : {}; } catch { next = {}; } // offline and never loaded: English
  }
  current = info.code; dict = next;
  if (save) try { localStorage.setItem(KEY, info.code); } catch { /* private mode */ }
  document.documentElement.lang = info.code;
  loadFont(info);
  subs.forEach((f) => f(info.code));
}

// Before the first screen: the saved language, else the phone's language if we have it.
export function initLang() {
  let saved = null;
  try { saved = localStorage.getItem(KEY); } catch { /* ignore */ }
  const phone = (navigator.languages || [navigator.language || "en"]).map((x) => x.slice(0, 2)).find((c) => BY_CODE[c]);
  return setLang(saved || phone || "en", { save: !!saved });
}

export function onLang(f) { subs.add(f); return () => subs.delete(f); }

// A sentence with links or other pieces inside: tx("Agree to the {terms}.", { terms: <Link…/> }).
// Each language puts {terms} wherever its word order needs it.
export function tx(text, parts) {
  const s = t(text);
  const out = [];
  let last = 0;
  s.replace(/\{(\w+)\}/g, (m, k, at) => {
    out.push(s.slice(last, at), parts[k] ?? m);
    last = at + m.length;
    return m;
  });
  out.push(s.slice(last));
  return out;
}
