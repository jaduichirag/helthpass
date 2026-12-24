import { useEffect, useRef, useState } from "react";
import { t } from "../i18n";

// Reads a QR code with the device camera. Uses the browser's own detector
// where there is one (Chrome, Android) and the jsQR library elsewhere
// (Safari on iPhone, Firefox). A photo of the code also works.
let jsqrPromise;
const loadJsqr = () => (jsqrPromise ||= import("jsqr").then((m) => m.default));

async function makeDetector() {
  if ("BarcodeDetector" in window) {
    try {
      const formats = await window.BarcodeDetector.getSupportedFormats?.();
      if (!formats || formats.includes("qr_code")) {
        const d = new window.BarcodeDetector({ formats: ["qr_code"] });
        return async (source) => (await d.detect(source))[0]?.rawValue || null;
      }
    } catch { /* fall back */ }
  }
  const jsQR = await loadJsqr();
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  return async (source) => {
    const w = source.videoWidth || source.naturalWidth || source.width, h = source.videoHeight || source.naturalHeight || source.height;
    if (!w || !h) return null;
    const scale = Math.min(1, 900 / Math.max(w, h));
    canvas.width = Math.round(w * scale); canvas.height = Math.round(h * scale);
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    return jsQR(img.data, img.width, img.height, { inversionAttempts: "attemptBoth" })?.data || null;
  };
}

export function QrScanner({ title, hint, onResult, onClose }) {
  const video = useRef(null);
  const [state, setState] = useState("starting"); // starting | live | denied | nocamera | insecure
  const [err, setErr] = useState("");
  const done = useRef(false);

  const finish = (text) => {
    if (done.current || !text) return;
    done.current = true;
    navigator.vibrate?.(60);
    onResult(text);
  };

  useEffect(() => {
    let stream, timer, stopped = false;
    (async () => {
      if (!window.isSecureContext) { setState("insecure"); return; }
      if (!navigator.mediaDevices?.getUserMedia) { setState("nocamera"); return; }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } }, audio: false });
      } catch (e) {
        setState(e?.name === "NotAllowedError" || e?.name === "SecurityError" ? "denied" : "nocamera"); return;
      }
      if (stopped) { stream.getTracks().forEach((tr) => tr.stop()); return; }
      const v = video.current; v.srcObject = stream; v.setAttribute("playsinline", ""); await v.play().catch(() => {});
      setState("live");
      const detect = await makeDetector();
      const tick = async () => {
        if (stopped || done.current) return;
        try { if (v.readyState >= 2) finish(await detect(v)); } catch { /* keep trying */ }
        timer = setTimeout(tick, 180);
      };
      tick();
    })();
    return () => { stopped = true; clearTimeout(timer); stream?.getTracks().forEach((tr) => tr.stop()); };
  }, []); // eslint-disable-line

  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc); return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  const fromPhoto = async (e) => {
    const file = e.target.files?.[0]; e.target.value = ""; if (!file) return;
    setErr("");
    try {
      const img = new Image(); const url = URL.createObjectURL(file);
      await new Promise((ok, bad) => { img.onload = ok; img.onerror = bad; img.src = url; });
      const text = await (await makeDetector())(img); URL.revokeObjectURL(url);
      if (text) finish(text); else setErr(t("No QR code found in that photo. Hold the card flat and try again."));
    } catch { setErr(t("Could not read that photo.")); }
  };

  return (
    <div className="modal-overlay qr-back" role="dialog" aria-modal="true" aria-label={title || t("Scan QR code")} onClick={onClose}>
      <div className="qr-modal" onClick={(e) => e.stopPropagation()}>
        <div className="qr-head">
          <b>{title || t("Scan QR code")}</b>
          <button type="button" className="qr-x" onClick={onClose} aria-label={t("Close")}>✕</button>
        </div>
        <div className="qr-view">
          <video ref={video} muted playsInline aria-hidden="true" style={{ display: state === "live" ? "block" : "none" }} />
          {state === "live" && <div className="qr-frame" aria-hidden="true"><i /><i /><i /><i /></div>}
          {state === "starting" && <div className="qr-msg">{t("Starting camera…")}</div>}
          {state === "denied" && <div className="qr-msg">{t("Camera permission is off. Allow the camera for this site in your browser settings, or take a photo of the QR code instead.")}</div>}
          {state === "nocamera" && <div className="qr-msg">{t("No camera found on this device. Take or choose a photo of the QR code instead, or type the ID.")}</div>}
          {state === "insecure" && <div className="qr-msg">{t("The camera only works on the secure https address. Take a photo of the QR code instead.")}</div>}
        </div>
        <p className="qr-hint">{hint || t("Hold the QR code inside the square. It is read by itself.")}</p>
        {err && <div className="error">{err}</div>}
        <label className="btn ghost btn-block qr-photo">
          {t("Use a photo instead")}
          <input type="file" accept="image/*" capture="environment" onChange={fromPhoto} hidden />
        </label>
      </div>
    </div>
  );
}

export function ScanButton({ onClick, label, className = "btn ghost" }) {
  return (
    <button type="button" className={`${className} scan-btn`} onClick={onClick}>
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        <path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3" /><path d="M7 12h10" />
      </svg>
      {label || t("Scan QR")}
    </button>
  );
}
