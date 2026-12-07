// Lightweight fetch wrapper with JWT handling. No external HTTP deps.
const TOKEN_KEY = "hp_access";
const REFRESH_KEY = "hp_refresh";
const SESSION_KEY = "hp_session";

// Backend origin. Empty in dev (Vite proxies /api to :8000); set VITE_API_URL
// at build time when the API lives on another domain, e.g. on Render.
const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "") + "/api/v1";

export function saveSession(data) {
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
    })
  );
}

export function getSession() {
  try {
    return JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
  } catch {
    return null;
  }
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(REFRESH_KEY);
  localStorage.removeItem(SESSION_KEY);
}

async function request(method, path, body, auth = true) {
  const headers = { "Content-Type": "application/json" };
  if (auth) {
    const t = localStorage.getItem(TOKEN_KEY);
    if (t) headers["Authorization"] = `Bearer ${t}`;
  }
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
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
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

// Download an authenticated file (PDF / document) and trigger a browser save.
async function downloadFile(path, fallbackName = "download") {
  const t = localStorage.getItem(TOKEN_KEY);
  const res = await fetch(`${API_BASE}${path}`, {
    headers: t ? { Authorization: `Bearer ${t}` } : {},
  });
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
  const t = localStorage.getItem(TOKEN_KEY);
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: t ? { Authorization: `Bearer ${t}` } : {},
    body: formData,
  });
  const text = await res.text();
  let data = null;
  try { data = JSON.parse(text); } catch { data = { detail: text }; }
  if (!res.ok) throw new Error((data && data.detail) || `Upload failed (${res.status})`);
  return data;
}

export const api = {
  get: (p) => request("GET", p),
  post: (p, b, auth = true) => request("POST", p, b, auth),
  put: (p, b) => request("PUT", p, b),
  del: (p) => request("DELETE", p),
  download: downloadFile,
  upload: uploadFile,
};
