// Settings that follow the person to every device, saved on the server
// (/account/preferences): the app language and small screen choices.
// A copy is kept in this browser so the app still opens with them offline.
import { useEffect, useState } from "react";
import { api } from "./api";
import { lang, setLang } from "./i18n";

let ui = {};
let owner = null;
const subs = new Set();
const local = (uid) => `cmb_prefs_${uid}`;

function publish() { subs.forEach((f) => f(ui)); }

// After every login (and when the app opens signed in): the saved language wins;
// a first login keeps the language picked on the sign-in screen and saves it.
export async function syncPrefs(uid) {
  owner = uid;
  try { ui = JSON.parse(localStorage.getItem(local(uid)) || "{}"); } catch { ui = {}; }
  publish();
  try {
    const p = await api.get("/account/preferences");
    if (owner !== uid) return;
    // A language picked on the sign-in screen just now wins and is saved;
    // otherwise the language saved on the account is used.
    let picked = false;
    try { picked = sessionStorage.getItem("cmb_lang_picked") === "1"; sessionStorage.removeItem("cmb_lang_picked"); } catch { /* ignore */ }
    if (p.language && !picked) { if (p.language !== lang()) await setLang(p.language); }
    else if (p.language !== lang()) api.put("/account/preferences", { language: lang() }).catch(() => {});
    ui = p.ui || {};
    try { localStorage.setItem(local(uid), JSON.stringify(ui)); } catch { /* private mode */ }
    publish();
  } catch { /* offline: the copy in this browser is used */ }
}

export function clearPrefs() { owner = null; ui = {}; publish(); }

export async function saveLanguage(code) {
  await setLang(code);
  if (owner) await api.put("/account/preferences", { language: code });
}

export function savePref(key, value) {
  ui = { ...ui, [key]: value };
  if (owner) try { localStorage.setItem(local(owner), JSON.stringify(ui)); } catch { /* ignore */ }
  publish();
  if (owner) api.put("/account/preferences", { ui: { [key]: value } }).catch(() => {});
}

// const [steps, setSteps] = usePref("steps", {});
export function usePref(key, fallback) {
  const [v, setV] = useState(() => (key in ui ? ui[key] : fallback));
  useEffect(() => { const f = (u) => setV(key in u ? u[key] : fallback); subs.add(f); f(ui); return () => subs.delete(f); }, [key]); // eslint-disable-line
  return [v, (next) => savePref(key, next)];
}
