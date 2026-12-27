// Offline mode.
//
// 1. Every page this device opens is remembered (IndexedDB, per user: 24 hours for
//    hospital staff, 30 days for patients), so if the internet drops the page still
//    shows what it last saw. Patients' own records are also saved ahead of time
//    (keepPatientReady), so the installed app shows them with no internet at all.
// 2. Day-to-day work (queue, walk-ins, vitals, visit notes, admissions, referrals)
//    can be saved while offline. Changes wait here, in order, and are sent as soon
//    as the server answers again. Each one carries a request ID (Idempotency-Key),
//    so a change is never applied twice, and the time it really happened (X-Offline-At).
// Logging out clears the remembered pages; the changes are kept unless the user
// chooses to discard them.

const DB_NAME = "caremybit-offline";
const MAX_AGE = 24 * 3600 * 1000;          // hospital staff: a day (shared computers)
const PATIENT_MAX_AGE = 30 * 24 * 3600 * 1000; // patients: their own records, on their own phone
const role = () => {
  try { return JSON.parse(localStorage.getItem("hp_session") || "null")?.role || null; } catch { return null; }
};
const maxAge = () => (role() === "citizen" ? PATIENT_MAX_AGE : MAX_AGE);
const RETRY_EVERY = 15000;

// Writes that may be saved offline: [method, path pattern, what it is].
const OFFLINE_WRITES = [
  ["POST", /^\/hospitals\/appointments$/, "Appointment"],
  ["PATCH", /^\/hospitals\/appointments\/[\w-]+$/, "Appointment change"],
  ["POST", /^\/hospitals\/appointments\/[\w-]+\/status$/, "Queue update"],
  ["POST", /^\/hospitals\/vitals$/, "Vitals"],
  ["POST", /^\/visits$/, "Visit note"],
  ["POST", /^\/hospitals\/admissions$/, "Admission"],
  ["PUT", /^\/hospitals\/admissions\/[\w-]+\/discharge$/, "Discharge"],
  ["POST", /^\/hospitals\/referrals$/, "Referral"],
  ["POST", /^\/hospitals\/billing\/bills$/, "Bill"],
  ["POST", /^\/hospitals\/billing\/bills\/[\w-]+\/payments$/, "Payment"],
];
// Pages never kept on the device.
const NO_CACHE = [/^\/auth\//, /^\/admin/, /^\/config/, /api-keys/, /\/download/, /display-link/];

let sender = null;                       // authedFetch, set by api.js
const listeners = new Set();
const syncedListeners = new Set();
// online: the server answered last time. waking: it didn't, but this device has internet,
// so the server is asleep (free hosting sleeps when idle) and is being woken up.
const state = { online: navigator.onLine !== false, waking: false, cachedAt: null, pending: 0, failed: 0, syncing: false };

const uid = () => {
  try { return JSON.parse(localStorage.getItem("hp_session") || "null")?.user_id || null; } catch { return null; }
};
const emit = () => { const s = { ...state }; listeners.forEach((f) => f(s)); };

export function subscribe(fn) { listeners.add(fn); fn({ ...state }); return () => listeners.delete(fn); }
export function onSynced(fn) { syncedListeners.add(fn); return () => syncedListeners.delete(fn); }
export const getState = () => ({ ...state });

// ------------------------------------------------------------------ IndexedDB
let dbp = null;
function db() {
  if (!dbp) {
    dbp = new Promise((resolve, reject) => {
      if (!window.indexedDB) { reject(new Error("No IndexedDB")); return; }
      const r = indexedDB.open(DB_NAME, 1);
      r.onupgradeneeded = () => {
        r.result.createObjectStore("cache");
        r.result.createObjectStore("outbox", { keyPath: "id", autoIncrement: true });
      };
      r.onsuccess = () => resolve(r.result);
      r.onerror = () => reject(r.error);
    });
    dbp.catch(() => { dbp = null; });
  }
  return dbp;
}
async function run(store, mode, op) {
  const d = await db();
  return new Promise((resolve, reject) => {
    const t = d.transaction(store, mode);
    const r = op(t.objectStore(store));
    t.oncomplete = () => resolve(r ? r.result : undefined);
    t.onerror = () => reject(t.error);
    t.onabort = () => reject(t.error);
  });
}
// Walk entries whose key starts with prefix; fn(value, key) returns a new value, null to delete, or undefined to keep.
async function walk(store, prefix, fn) {
  const d = await db();
  return new Promise((resolve) => {
    const t = d.transaction(store, "readwrite");
    const range = prefix == null ? undefined : IDBKeyRange.bound(prefix, prefix + "\uffff");
    const r = t.objectStore(store).openCursor(range);
    r.onsuccess = () => {
      const c = r.result;
      if (!c) return;
      const out = fn(c.value, c.key);
      if (out === null) c.delete(); else if (out !== undefined) c.update(out);
      c.continue();
    };
    t.oncomplete = resolve; t.onerror = resolve; t.onabort = resolve;
  });
}

// ------------------------------------------------------------------ remembered pages
export async function remember(path, data) {
  const u = uid();
  if (!u || NO_CACHE.some((re) => re.test(path))) return;
  try { await run("cache", "readwrite", (s) => s.put({ data, at: Date.now() }, `${u}|${path}`)); } catch { /* storage full or blocked */ }
}

export async function recall(path) {
  const u = uid();
  if (!u) return null;
  try {
    const v = await run("cache", "readonly", (s) => s.get(`${u}|${path}`));
    return v && Date.now() - v.at < maxAge() ? v : null;
  } catch { return null; }
}

function patchCache(prefix, fn) {
  const u = uid();
  if (!u) return Promise.resolve();
  return walk("cache", `${u}|${prefix}`, (v, key) => {
    const next = fn(v.data, key.slice(u.length + 1));
    return next === undefined ? undefined : { ...v, data: next };
  }).catch(() => {});
}

// ------------------------------------------------------------------ connection state
const hasNetwork = () => navigator.onLine !== false;
let probe = null, probeTimer = null;
export function configureProbe(fn) { probe = fn; }
// While the server is waking, ask it every few seconds; when it answers, refresh the page's data.
function watchServer() {
  if (probeTimer || !probe) return;
  const tick = async () => {
    if (!state.waking) { probeTimer = null; return; }
    let up = false;
    try { up = await probe(); } catch { up = false; }
    if (up) { probeTimer = null; setOnline(true); syncedListeners.forEach((f) => f()); return; }
    probeTimer = setTimeout(tick, 4000);
  };
  probeTimer = setTimeout(tick, 2500);
}
export function setOnline(on) {
  if (on) {
    const was = !state.online || state.waking || state.cachedAt;
    state.online = true; state.waking = false; state.cachedAt = null;
    if (was) { emit(); if (state.pending) sync(); }
    return;
  }
  const waking = hasNetwork();
  if (state.online || state.waking !== waking) { state.online = false; state.waking = waking; emit(); }
  if (waking) watchServer();
}
export function servedFromCache(at) {
  state.online = false;
  state.waking = hasNetwork();
  state.cachedAt = Math.min(state.cachedAt || at, at);
  emit();
  if (state.waking) watchServer();
}

// ------------------------------------------------------------------ outbox
export function offlineKind(method, path) {
  const hit = OFFLINE_WRITES.find(([m, re]) => m === method && re.test(path));
  return hit ? hit[2] : null;
}

export function newKey() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

async function items() {
  const u = uid();
  try { return (await run("outbox", "readonly", (s) => s.getAll())).filter((i) => i.uid === u).sort((a, b) => a.id - b.id); }
  catch { return []; }
}
export const outbox = items;

async function counts() {
  const all = await items();
  state.pending = all.filter((i) => i.status === "pending").length;
  state.failed = all.filter((i) => i.status === "failed").length;
  emit();
  return state;
}

export async function hasPending() {
  return (await items()).some((i) => i.status === "pending");
}

const NEXT_STATUS = { check_in: "waiting", start: "in_consultation", complete: "completed", cancel: "cancelled", no_show: "no_show" };
const todayLocal = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

// Show the change on this device straight away, in the pages it already remembers.
async function showLocally(it) {
  const { method, path, body, key, at, preview } = it;
  const pendingBy = "You · waiting to sync";
  const setAppt = (id, change) => patchCache("/hospitals/appointments", (data) =>
    Array.isArray(data) && data.some((r) => r.id === id)
      ? data.map((r) => (r.id === id ? { ...r, ...change(r), _pending: true } : r)) : undefined);
  let m;
  if (method === "POST" && (m = path.match(/^\/hospitals\/appointments\/([\w-]+)\/status$/))) {
    const a = body.action;
    await setAppt(m[1], (r) => ({ status: a === "reopen" ? (r.checked_in_at ? "waiting" : "scheduled") : NEXT_STATUS[a] || r.status,
      ...(a === "start" ? { started_at: at } : {}), ...(a === "check_in" ? { checked_in_at: at } : {}) }));
  } else if (method === "PATCH" && (m = path.match(/^\/hospitals\/appointments\/([\w-]+)$/))) {
    await setAppt(m[1], () => ({ ...(body.reason !== undefined ? { reason: body.reason } : {}),
      ...(body.department !== undefined ? { department: body.department } : {}),
      ...(preview?.doctor !== undefined ? { doctor: preview.doctor } : {}) }));
  } else if (method === "POST" && path === "/hospitals/appointments" && preview && body.walk_in) {
    const row = { ...preview, id: `pending-${key}`, status: "waiting", kind: "walk_in", token_number: null,
      scheduled_at: at, checked_in_at: at, _pending: true };
    await patchCache(`/hospitals/appointments?day=${todayLocal()}`, (data, p) => {
      if (!Array.isArray(data)) return undefined;
      const doc = (p.match(/doctor_id=([\w-]+)/) || [])[1];
      if (p.includes("mine=true") || (doc && doc !== preview.doctor?.id)) return undefined;
      return [...data, row];
    });
  } else if (method === "POST" && path === "/hospitals/vitals") {
    await patchCache(`/hospitals/patients/${body.citizen_id}`, (d) => (d && d.vitals
      ? { ...d, vitals: [{ ...body, id: `pending-${key}`, recorded_at: at, recorded_by_name: pendingBy, own_record: true, hospital_name: "Your hospital", _pending: true }, ...d.vitals] } : undefined));
  } else if (method === "POST" && path === "/visits") {
    const reason = (body.reason || "").trim() || (body.note || []).map((r) => r.value).find((v) => String(v).trim()) || "Visit";
    await patchCache(`/hospitals/patients/${body.citizen_id}`, (d) => (d && d.visits
      ? { ...d, visits: [{ ...body, reason, id: `pending-${key}`, visit_date: at, doctor_name: pendingBy, own_record: true, _pending: true }, ...d.visits] } : undefined));
    if (body.appointment_id) await setAppt(body.appointment_id, () => ({ status: "completed" }));
  }
}

export async function queueWrite({ method, path, body, key, kind, label, preview }) {
  const it = { uid: uid(), method, path, body: body || null, key, kind, label: label || kind,
    at: new Date().toISOString(), status: "pending" };
  await run("outbox", "readwrite", (s) => s.add(it));
  await showLocally({ ...it, preview });
  await counts();
  setTimeout(sync, 300);
  return { offline: true, queued: true, ...(preview || {}) };
}

// Send waiting changes, oldest first. Stops at the first one the server can't take yet.
let syncing = false;
export async function sync() {
  if (syncing || !sender || !uid()) return;
  syncing = true; state.syncing = true; emit();
  let sent = 0;
  try {
    for (const it of await items()) {
      if (it.status !== "pending") continue;
      let res;
      try {
        res = await sender(it.path, {
          method: it.method,
          headers: { "Content-Type": "application/json", "Idempotency-Key": it.key, "X-Offline-At": it.at },
          body: it.body ? JSON.stringify(it.body) : undefined,
        });
      } catch { setOnline(false); break; }
      if (res.ok) {
        await run("outbox", "readwrite", (s) => s.delete(it.id));
        sent += 1;
        setOnline(true);
        continue;
      }
      if (res.status === 401 || res.status === 408 || res.status === 429 || res.status >= 500) break; // try later
      setOnline(true);
      let detail = "";
      try { const j = await res.json(); detail = typeof j.detail === "string" ? j.detail : ""; } catch { /* not JSON */ }
      await run("outbox", "readwrite", (s) => s.put({ ...it, status: "failed", error: detail || `Not saved (error ${res.status})` }));
    }
  } finally {
    syncing = false; state.syncing = false;
    await counts();
    if (sent) syncedListeners.forEach((f) => f());
  }
}

export async function retry(id) {
  await walk("outbox", null, (v) => (v.id === id ? { ...v, status: "pending", error: null } : undefined));
  await counts();
  sync();
}
export async function discard(id) {
  await run("outbox", "readwrite", (s) => s.delete(id));
  await counts();
  syncedListeners.forEach((f) => f());
}

export async function pendingCount() {
  return (await items()).filter((i) => i.status === "pending").length;
}

// Log out: forget this user's remembered pages; drop their unsent changes only if asked.
export async function forgetUser(userId, { changes = false } = {}) {
  if (!userId) return;
  try {
    await walk("cache", `${userId}|`, () => null);
    localStorage.removeItem(`cmb_ready_${userId}`);
    if (changes) await walk("outbox", null, (v) => (v.uid === userId ? null : undefined));
  } catch { /* nothing stored */ }
  state.pending = 0; state.failed = 0; state.cachedAt = null; emit();
}

// A new login: pages remembered for anyone else on this device are removed.
export async function keepOnlyUser(userId) {
  try { await walk("cache", null, (_v, key) => (String(key).startsWith(`${userId}|`) ? undefined : null)); } catch { /* */ }
  counts();
}

export function configure(fetcher) {
  sender = fetcher;
  window.addEventListener("online", () => { setOnline(true); sync(); });
  window.addEventListener("offline", () => setOnline(false));
  setInterval(() => { if (state.pending && !syncing) sync(); }, RETRY_EVERY);
  // Old remembered pages are removed when the app starts.
  walk("cache", null, (v) => (Date.now() - (v?.at || 0) > PATIENT_MAX_AGE ? null : undefined)).catch(() => {});
  counts().then(() => { if (state.pending) sync(); });
}


// ------------------------------------------------------------------ patients: ready offline
// A patient's own records, saved on their phone in the background while online, so the
// health card, history, prescriptions and the rest open even with no internet.
// Most important first: if the connection drops halfway, these are already saved.
const PATIENT_PAGES = [
  "/citizens/dashboard", "/citizens/qr", "/citizens/emergency-profile", "/prescriptions", "/citizens/timeline",
  "/diseases", "/reports", "/certificates", "/vaccinations", "/documents", "/surgeries", "/citizens/profile",
  "/appointments/mine", "/care-access/mine", "/citizens/notifications", "/family", "/family/history",
  "/family/shared-with-me", "/consents", "/consents/verification-requests", "/citizens/access-logs",
  "/citizens/me/deletion", "/billing/mine",
];
const READY_EVERY = 20 * 60 * 1000;

export async function keepPatientReady(force = false) {
  const u = uid();
  if (!u || role() !== "citizen" || !sender || !navigator.onLine) return;
  const mark = `cmb_ready_${u}`;
  if (!force && Date.now() - Number(localStorage.getItem(mark) || 0) < READY_EVERY) return;
  localStorage.setItem(mark, String(Date.now()));
  // A few at a time: quick on a slow connection, without flooding the server.
  const queue = [...PATIENT_PAGES];
  let dropped = false;
  const worker = async () => {
    while (queue.length && !dropped) {
      const path = queue.shift();
      try {
        const res = await sender(path, { method: "GET" });
        if (res.ok) await remember(path, await res.json());
      } catch { dropped = true; } // connection dropped: try again next time
    }
  };
  await Promise.all([worker(), worker(), worker(), worker()]);
  if (dropped) localStorage.removeItem(mark);
}
