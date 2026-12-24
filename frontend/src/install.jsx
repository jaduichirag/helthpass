import { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "./auth";
import { DASHBOARD_PATH } from "./pages/landing";

// "Install as an app". Chrome, Edge and Android browsers offer an install prompt, which we
// keep and show from our own button. iPhone/iPad Safari has no prompt, so we show the steps.
let deferred = null;
const listeners = new Set();
const emit = () => listeners.forEach((f) => f());

if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferred = e; emit(); });
  window.addEventListener("appinstalled", () => { deferred = null; localStorage.setItem("cmb_installed", "1"); emit(); });
}

export const isStandalone = () =>
  window.matchMedia?.("(display-mode: standalone)").matches || window.navigator.standalone === true;
const isIOS = () => /iphone|ipad|ipod/i.test(navigator.userAgent) ||
  (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

export function useInstall() {
  const [, tick] = useState(0);
  useEffect(() => { const f = () => tick((n) => n + 1); listeners.add(f); return () => listeners.delete(f); }, []);
  const installed = isStandalone();
  return {
    installed,
    canPrompt: !installed && !!deferred,
    ios: !installed && isIOS(),
    async prompt() {
      if (!deferred) return false;
      const e = deferred; deferred = null; emit();
      e.prompt();
      const { outcome } = await e.userChoice;
      return outcome === "accepted";
    },
  };
}

function IOSSteps({ onClose }) {
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal install-modal" onClick={(e) => e.stopPropagation()}>
        <div className="page-title"><h2 style={{ fontSize: 18 }}>Add CareMyBit to your Home Screen</h2>
          <button className="btn ghost" onClick={onClose}>✕</button></div>
        <ol className="install-steps">
          <li>Tap the <b>Share</b> button <span className="ios-share" aria-label="Share icon">⬆︎</span> at the bottom of Safari (top right on iPad).</li>
          <li>Scroll down and tap <b>Add to Home Screen</b>.</li>
          <li>Tap <b>Add</b>. CareMyBit appears on your Home Screen and opens like an app.</li>
        </ol>
        <p className="muted small">On iPhone this works in Safari. In another browser, open this page in Safari first.</p>
      </div>
    </div>
  );
}

// The button. variant "header" (in the app) or "landing" (on the website).
export function InstallButton({ variant = "header" }) {
  const app = useInstall();
  const [steps, setSteps] = useState(false);
  if (app.installed || (!app.canPrompt && !app.ios)) return null;
  const go = () => (app.canPrompt ? app.prompt() : setSteps(true));
  const cls = variant === "landing" ? "lp-btn lp-btn-ghost install-btn" : "btn ghost install-btn";
  return (<>
    <button type="button" className={cls} onClick={go} title="Install CareMyBit on this device">
      <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 3a1 1 0 0 1 1 1v9.6l3.3-3.3a1 1 0 1 1 1.4 1.4l-5 5a1 1 0 0 1-1.4 0l-5-5a1 1 0 1 1 1.4-1.4L11 13.6V4a1 1 0 0 1 1-1zM5 19h14a1 1 0 1 1 0 2H5a1 1 0 1 1 0-2z"/></svg>
      <span>Install app</span>
    </button>
    {steps && <IOSSteps onClose={() => setSteps(false)} />}
  </>);
}

// Where the installed app opens: your dashboard, or the login page.
export function AppStart() {
  const { session } = useAuth();
  return <Navigate to={session ? (DASHBOARD_PATH[session.role] || "/login") : "/login"} replace />;
}

// "A new version is ready": shown after an update arrives while the app is open.
export function UpdateReady() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const f = () => setOn(true);
    window.addEventListener("cmb-update-ready", f);
    return () => window.removeEventListener("cmb-update-ready", f);
  }, []);
  if (!on) return null;
  return (
    <div className="update-toast" role="status">
      <span>A new version of CareMyBit is ready.</span>
      <button className="btn sm" onClick={() => window.location.reload()}>Refresh</button>
      <button className="btn sm ghost" onClick={() => setOn(false)} aria-label="Later">Later</button>
    </div>
  );
}
