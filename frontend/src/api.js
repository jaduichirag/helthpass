// Lightweight fetch wrapper with JWT handling. No external HTTP deps.
import * as offline from "./offline";
const TOKEN_KEY = "hp_access";
const REFRESH_KEY = "hp_refresh";
const SESSION_KEY = "hp_session";

// Backend origin. Empty in dev (Vite proxies /api to :8000); set VITE_API_URL
// at build time when the API lives on another domain, e.g. on Render.
export const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "") + "/api/v1";

export function saveSession(data) {
  offline.keepOnlyUser(data.user_id);
  localStorage.setItem(TOKEN_KEY, data.access_token);
  localStorage.setItem(REFRESH_KEY, data.refresh_token);
  localStorage.setItem(
    SESSION_KEY,
    JSON.stringify({
      role: data.role,
      user_id: data.user_id,
      profile_id: data.profile_id,
      healthpass_id: data.healthpass_id,
      name: data.name,
      acting_by: data.acting_by || undefined,   // a family member opened this account
    })
  );
}

// ---- Family: open the account of a child or elder you look after, then come back.
const GUARDIAN_KEY = "hp_guardian";

export function isActing() {
  return !!getSession()?.acting_by && !!localStorage.getItem(GUARDIAN_KEY);
}

export async function openFamilyAccount(gid, myName) {
  if (await offline.hasPending()) {
    throw new Error("Your offline changes are still being sent. Try again in a moment.");
  }
  const data = await api.post(`/family/dependents/${gid}/open`);
  localStorage.setItem(GUARDIAN_KEY, JSON.stringify({
    access: localStorage.getItem(TOKEN_KEY), refresh: localStorage.getItem(REFRESH_KEY), session: getSession(),
  }));
  saveSession({ ...data, acting_by: myName || "you" });
}

function restoreGuardian() {
  const g = JSON.parse(localStorage.getItem(GUARDIAN_KEY) || "null");
  localStorage.removeItem(GUARDIAN_KEY);
  if (!g?.access || !g?.session) return false;
  localStorage.setItem(TOKEN_KEY, g.access);
  localStorage.setItem(REFRESH_KEY, g.refresh);
  localStorage.setItem(SESSION_KEY, JSON.stringify(g.session));
  offline.keepOnlyUser(g.session.user_id);
  return true;
}

export async function backToMyAccount(note = "") {
  // End the session that was opened for the family member, then return.
  try { await api.post("/auth/logout", { refresh_token: localStorage.getItem(REFRESH_KEY) }); } catch { /* offline */ }
  if (restoreGuardian()) window.location.assign("/family" + note);
  else { clearSession(); window.location.assign("/login"); }
}

export function getSession() {
  try {
    return JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
  } catch {
    return null;
  }
}

export function clearSession() {
  localStorage.removeItem(GUARDIAN_KEY);
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(REFRESH_KEY);
  localStorage.removeItem(SESSION_KEY);
}

export function getRefreshToken() {
  return localStorage.getItem(REFRESH_KEY);
}

// One refresh at a time: parallel requests that hit 401 wait for the same one.
// Refresh tokens work once (the server rotates them), so racing would log out.
let refreshing = null;
async function refreshSession() {
  const rt = localStorage.getItem(REFRESH_KEY);
  if (!rt) return false;
  if (!refreshing) {
    refreshing = fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: rt }),
    })
      .then(async (res) => {
        if (!res.ok) return false;
        const data = await res.json();
        localStorage.setItem(TOKEN_KEY, data.access_token);
        localStorage.setItem(REFRESH_KEY, data.refresh_token);
        return true;
      })
      .catch(() => null)   // no connection: not a reason to log out
      .finally(() => setTimeout(() => { refreshing = null; }, 0));
  }
  return refreshing;
}

function sessionEnded() {
  // A family member's account that is no longer theirs to open: go back to your own.
  if (isActing() && restoreGuardian()) { window.location.assign("/family?ended=1"); return; }
  clearSession();
  if (!/^\/(login|register)?$/.test(window.location.pathname)) {
    window.location.assign("/login?expired=1");
  }
}

// fetch with the access token; on 401 refresh once and retry, else end the session.
export async function authedFetch(path, init = {}, auth = true) {
  const go = () => {
    const headers = { ...(init.headers || {}) };
    const t = auth && localStorage.getItem(TOKEN_KEY);
    if (t) headers["Authorization"] = `Bearer ${t}`;
    return fetch(`${API_BASE}${path}`, { ...init, headers });
  };
  let res = await go();
  if (res.status === 401 && auth && localStorage.getItem(TOKEN_KEY) && !path.startsWith("/auth/")) {
    const ok = await refreshSession();
    if (ok) res = await go();
    else if (ok === null) throw new TypeError("Offline");
    else sessionEnded();
  }
  return res;
}

const UNREACHABLE = [502, 503, 504];  // the server is down or still waking up

async function request(method, path, body, auth = true, opts = {}) {
  // Work that can be done offline gets a request ID, so sending it twice is harmless.
  const kind = auth && method !== "GET" ? offline.offlineKind(method, path) : null;
  const key = kind ? offline.newKey() : null;
  const save = () => offline.queueWrite({ method, path, body, key, kind, label: opts.label, preview: opts.preview });
  if (kind && await offline.hasPending()) return save();   // keep the order of earlier offline changes
  const fromCache = async () => {
    const hit = await offline.recall(path);
    if (hit) { offline.servedFromCache(hit.at); return hit.data; }
    throw new Error(navigator.onLine !== false
      ? "The CareMyBit server is starting up. This page opens by itself in a moment."
      : "You're offline, and this page hasn't been opened on this device before.");
  };
  let res;
  try {
    const headers = { "Content-Type": "application/json" };
    if (key) headers["Idempotency-Key"] = key;
    res = await authedFetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined }, auth);
  } catch {
    offline.setOnline(false);
    if (method === "GET" && auth) return fromCache();
    if (kind) return save();
    throw new Error(navigator.onLine !== false
      ? "The CareMyBit server is starting up. Try again in a few seconds."
      : "You're offline. This needs the internet; try again when it's back.");
  }
  if (UNREACHABLE.includes(res.status)) {
    offline.setOnline(false);
    if (method === "GET" && auth) { try { return await fromCache(); } catch { /* fall through to the error */ } }
    if (kind) return save();
  } else offline.setOnline(true);
  let data = null;
  const text = await res.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!res.ok) {
    const msg = (data && (data.detail || data.message)) || `Request failed (${res.status})`;
    const err = new Error(typeof msg === "string" ? msg : (msg.message || (Array.isArray(msg) ? msg.map((m) => m.msg).join("; ") : JSON.stringify(msg))));
    err.status = res.status;
    err.data = typeof msg === "object" ? msg : null;   // extra details, e.g. allergy_clashes
    err.code = data && data.code;   // e.g. "take_over": the number is on an old, unused account
    throw err;
  }
  if (method === "GET" && auth) offline.remember(path, data);
  return data;
}

// Download an authenticated file (PDF / document) and trigger a browser save.
async function downloadFile(path, fallbackName = "download") {
  const res = await authedFetch(path);
  if (!res.ok) {
    const text = await res.text();
    let msg = `Download failed (${res.status})`;
    try { msg = JSON.parse(text).detail || msg; } catch {}
    throw new Error(msg);
  }
  const disp = res.headers.get("content-disposition") || "";
  const utf8 = disp.match(/filename\*=UTF-8''([^;]+)/i);
  const plain = disp.match(/filename="?([^";]+)"?/);
  const name = utf8 ? decodeURIComponent(utf8[1]) : plain ? plain[1] : fallbackName;
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// Upload a file via multipart/form-data (token auto-attached).
async function uploadFile(path, formData) {
  const res = await authedFetch(path, { method: "POST", body: formData });
  const text = await res.text();
  let data = null;
  try { data = JSON.parse(text); } catch { data = { detail: text }; }
  if (!res.ok) throw new Error((data && data.detail) || `Upload failed (${res.status})`);
  return data;
}

// How many requests are on their way, so the app can show it is working.
let busy = 0;
const busyListeners = new Set();
export function onBusy(fn) { busyListeners.add(fn); fn(busy); return () => busyListeners.delete(fn); }
function track(promise) {
  busy += 1; busyListeners.forEach((f) => f(busy));
  const done = () => { busy -= 1; busyListeners.forEach((f) => f(busy)); };
  promise.then(done, done);
  return promise;
}

export const api = {
  get: (p) => track(request("GET", p)),
  post: (p, b, auth = true, opts) => track(request("POST", p, b, auth, opts)),
  put: (p, b, opts) => track(request("PUT", p, b, true, opts)),
  patch: (p, b, opts) => track(request("PATCH", p, b, true, opts)),
  del: (p) => track(request("DELETE", p)),
  download: (...a) => track(downloadFile(...a)),
  upload: (...a) => track(uploadFile(...a)),
};

offline.configure((path, init) => authedFetch(path, init));
// Is the server awake? /config is public and tiny.
offline.configureProbe(async () => {
  const ctl = new AbortController();
  const stop = setTimeout(() => ctl.abort(), 20000);
  try { const r = await fetch(`${API_BASE}/config`, { cache: "no-store", signal: ctl.signal }); return r.ok; }
  finally { clearTimeout(stop); }
});
