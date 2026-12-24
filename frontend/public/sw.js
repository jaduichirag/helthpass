// CareMyBit app shell: lets the app open without internet.
// Only the app's own files are kept here (HTML, JS, CSS, icons). Patient data is never
// stored by this worker; the app keeps its own per-user copy and clears it at log-out.
const SHELL = "caremybit-shell-v3";
const FONTS = "caremybit-fonts-v1";
// Always kept, so the installed app looks right with no internet.
const ALWAYS = ["/manifest.json", "/favicon.svg", "/icon-192.png", "/icon-512.png", "/icon-maskable-512.png", "/apple-touch-icon.png"];

// Save the page and every file it loads (the built JS and CSS), so the app opens
// offline even right after the first visit. Called at install and after each page load,
// so a new release is saved as soon as it is seen.
async function saveShell(res) {
  const cache = await caches.open(SHELL);
  const html = await res.clone().text();
  const files = [...html.matchAll(/(?:src|href)="(\/[^"]+\.(?:js|css|svg|png|ico|webmanifest))"/g)].map((m) => m[1]);
  await cache.put("/", res);
  await Promise.all(ALWAYS.map((f) => cache.match(f).then((hit) => hit || cache.add(f).catch(() => {}))));
  // The Inter font: the stylesheet and the font files it points to.
  const css = html.match(/href="(https:\/\/fonts\.googleapis\.com\/[^"]+)"/);
  if (css) saveFonts(css[1].replace(/&amp;/g, "&")).catch(() => {});
  await Promise.all(files.map((f) => cache.match(f).then((hit) => hit || cache.add(f).catch(() => {}))));
  // Drop the files of older releases.
  if (files.length) {
    for (const k of await cache.keys()) {
      const p = new URL(k.url).pathname;
      if (p.startsWith("/assets/") && !files.includes(p)) await cache.delete(k);
    }
  }
}

async function saveFonts(cssUrl) {
  const fonts = await caches.open(FONTS);
  if (await fonts.match(cssUrl)) return;
  const res = await fetch(cssUrl);
  if (!res.ok) return;
  const text = await res.clone().text();
  await fonts.put(cssUrl, res);
  const files = [...text.matchAll(/url\((https:\/\/fonts\.gstatic\.com\/[^)]+)\)/g)].map((m) => m[1]);
  await Promise.all(files.map((f) => fonts.match(f).then((hit) => hit || fonts.add(f).catch(() => {}))));
}

self.addEventListener("install", (e) => {
  e.waitUntil(fetch("/", { cache: "no-cache" }).then(saveShell).catch(() => {}).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== SHELL && k !== FONTS).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  // Fonts: saved copy first (they never change), fetched and saved the first time.
  if (url.hostname === "fonts.googleapis.com" || url.hostname === "fonts.gstatic.com") {
    e.respondWith(caches.open(FONTS).then((c) => c.match(req).then((hit) => hit || fetch(req).then((res) => {
      if (res.ok || res.type === "opaque") c.put(req, res.clone());
      return res;
    }))));
    return;
  }
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;

  // Pages: always try the network first (new releases show at once), else the saved app.
  if (req.mode === "navigate") {
    e.respondWith(
      fetch(req).then((res) => {
        if (res.ok) e.waitUntil(saveShell(res.clone()).catch(() => {}));
        return res;
      }).catch(() => caches.match("/").then((hit) => hit || Response.error()))
    );
    return;
  }
  // Built files have the version in their name, so a saved copy is always right.
  if (url.pathname.startsWith("/assets/") || /\.(png|svg|ico|webmanifest|woff2?)$/.test(url.pathname)) {
    e.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        if (res.ok) { const copy = res.clone(); caches.open(SHELL).then((c) => c.put(req, copy)); }
        return res;
      }))
    );
  }
});
