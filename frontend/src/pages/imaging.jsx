// Scans (DICOM): bulk upload from a folder or CD, and a viewer in the browser.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, authedFetch } from "../api";
import { useAuth } from "../auth";

const MAX_FILE = 50 * 1024 * 1024;
const CACHE_MAX = 400;       // decoded images kept in memory
const PREFETCH = 60;         // slices loaded ahead and behind
const BATCH_FILES = 20;
const BATCH_BYTES = 16 * 1024 * 1024;
const PARALLEL = 2;

export const fmtBytes = (n) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------------ choosing files
// Walk a dropped folder (Chrome, Edge, Firefox and Safari all support this API).
async function filesFromDrop(dt) {
  const entries = [...(dt.items || [])].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
  if (!entries.length) return [...(dt.files || [])];
  const out = [];
  const walk = async (entry) => {
    if (entry.isFile) {
      await new Promise((res) => entry.file((f) => { out.push(f); res(); }, res));
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      for (;;) {
        const batch = await new Promise((res) => reader.readEntries(res, () => res([])));
        if (!batch.length) break;
        for (const e of batch) await walk(e);
      }
    }
  };
  for (const e of entries) await walk(e);
  return out;
}

// Keep only real DICOM images: the "DICM" marker at byte 128. CDs also carry a
// viewer program, autorun files and a DICOMDIR index, which are skipped here.
async function sortFiles(files, onProgress) {
  const dicom = [], other = [];
  let i = 0;
  for (const f of files) {
    i += 1;
    if (i % 50 === 0) onProgress?.(i);
    const name = (f.webkitRelativePath || f.name || "").toUpperCase();
    if (name.endsWith("DICOMDIR") || f.size < 132) { other.push(f); continue; }
    if (f.size > MAX_FILE) { other.push(f); continue; }
    try {
      const head = new Uint8Array(await f.slice(128, 132).arrayBuffer());
      if (head[0] === 68 && head[1] === 73 && head[2] === 67 && head[3] === 77) dicom.push(f); else other.push(f);
    } catch { other.push(f); }
  }
  return { dicom, other };
}

function batches(files) {
  const out = [];
  let cur = [], size = 0;
  for (const f of files) {
    if (cur.length && (cur.length >= BATCH_FILES || size + f.size > BATCH_BYTES)) { out.push(cur); cur = []; size = 0; }
    cur.push(f); size += f.size;
  }
  if (cur.length) out.push(cur);
  return out;
}

async function sendBatch(studyId, files, signal) {
  const fd = new FormData();
  files.forEach((f, i) => fd.append("files", f, (f.name || `image${i}`).slice(-120)));
  const res = await authedFetch(`/imaging/studies/${studyId}/files`, { method: "POST", body: fd, signal });
  let data = null;
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) {
    const err = new Error((data && data.detail) || `Upload failed (${res.status})`);
    err.retry = res.status >= 500 || res.status === 429 || res.status === 408;
    throw err;
  }
  return data;
}

// ------------------------------------------------------------------ upload form
export function ScanUploadForm({ citizenId, onDone }) {
  const [desc, setDesc] = useState("");
  const [notes, setNotes] = useState("");
  const [picked, setPicked] = useState(null);     // {dicom, other}
  const [checking, setChecking] = useState(0);
  const [drag, setDrag] = useState(false);
  const [phase, setPhase] = useState("pick");     // pick | upload | review | done
  const [prog, setProg] = useState({ sent: 0, total: 0, files: 0 });
  const [study, setStudy] = useState(null);
  const [skipped, setSkipped] = useState([]);
  const [err, setErr] = useState("");
  const abort = useRef(null);
  const folderInput = useRef(null), filesInput = useRef(null);

  const take = async (list) => {
    setErr(""); setChecking(1);
    const res = await sortFiles(list, (n) => setChecking(n));
    setChecking(0);
    setPicked(res);
    if (!res.dicom.length) setErr(list.length ? "No DICOM images were found in what you chose. Pick the folder from the scan CD or the files the scan centre gave you." : "");
  };

  const cancelStudy = async (s) => { if (s) { try { await api.del(`/imaging/studies/${s.id}`); } catch { /* already gone */ } } };

  const upload = async () => {
    setErr(""); setPhase("upload");
    const ctrl = new AbortController();
    abort.current = ctrl;
    let s = null;
    try {
      s = await api.post("/imaging/studies", { citizen_id: citizenId, description: desc || null, notes: notes || null });
      setStudy(s);
      const total = picked.dicom.reduce((a, f) => a + f.size, 0);
      let sent = 0, files = 0;
      setProg({ sent, total, files });
      const queue = batches(picked.dicom);
      const skippedAll = [];
      let latest = s;
      const worker = async () => {
        while (queue.length) {
          if (ctrl.signal.aborted) return;
          const b = queue.shift();
          let tries = 0;
          for (;;) {
            try {
              const r = await sendBatch(s.id, b, ctrl.signal);
              skippedAll.push(...r.skipped);
              latest = r.study;
              break;
            } catch (e) {
              if (ctrl.signal.aborted) throw e;
              tries += 1;
              if (tries >= 4 || e.retry === false) throw e;
              await sleep(1500 * tries);   // network hiccup or server busy: try the same batch again
            }
          }
          sent += b.reduce((a, f) => a + f.size, 0); files += b.length;
          setProg({ sent, total, files });
        }
      };
      await Promise.all(Array.from({ length: PARALLEL }, worker));
      setSkipped(skippedAll);
      setStudy(latest);
      if (!latest.instance_count) {
        await cancelStudy(s);
        setPhase("pick");
        setErr("None of the files could be read as scan images.");
        return;
      }
      setPhase("review");
    } catch (e) {
      if (ctrl.signal.aborted) { await cancelStudy(s); setPhase("pick"); return; }
      setErr(`${e.message}. Nothing was lost: press Upload to try again, files already sent are skipped.`);
      setPhase("pick");
      // keep the study so a retry continues it
      if (s) setStudy(s);
    }
  };

  const retryInto = async () => {
    // Retry continues the same scan: the server skips images it already has.
    if (!study) return upload();
    setErr(""); setPhase("upload");
    const ctrl = new AbortController();
    abort.current = ctrl;
    try {
      const total = picked.dicom.reduce((a, f) => a + f.size, 0);
      let sent = 0, files = 0, latest = study;
      const skippedAll = [];
      for (const b of batches(picked.dicom)) {
        if (ctrl.signal.aborted) break;
        const r = await sendBatch(study.id, b, ctrl.signal);
        skippedAll.push(...r.skipped); latest = r.study;
        sent += b.reduce((a, f) => a + f.size, 0); files += b.length;
        setProg({ sent, total, files });
      }
      setSkipped(skippedAll); setStudy(latest); setPhase("review");
    } catch (e) {
      if (ctrl.signal.aborted) { await cancelStudy(study); setStudy(null); setPhase("pick"); return; }
      setErr(`${e.message}. Press Upload to try again.`); setPhase("pick");
    }
  };

  const finish = async () => {
    setErr("");
    try { await api.post(`/imaging/studies/${study.id}/complete`, {}); setPhase("done"); setTimeout(() => onDone(true), 900); }
    catch (e) { setErr(e.message); }
  };
  const discard = async () => { await cancelStudy(study); onDone(false); };

  const pct = prog.total ? Math.round((prog.sent / prog.total) * 100) : 0;
  const total = picked ? picked.dicom.reduce((a, f) => a + f.size, 0) : 0;

  if (phase === "upload") return (
    <div className="scan-up">
      <p><b>Uploading {picked.dicom.length} images</b> · {fmtBytes(prog.sent)} of {fmtBytes(prog.total)}</p>
      <div className="bar"><span style={{ width: `${pct}%` }} /></div>
      <p className="muted small">{prog.files} of {picked.dicom.length} files · {pct}%. Keep this window open. A dropped connection is retried by itself.</p>
      <button className="btn ghost" onClick={() => abort.current?.abort()}>Cancel upload</button>
    </div>
  );

  if (phase === "review" || phase === "done") return (
    <div className="scan-up">
      {phase === "done" ? <p className="ok-line">✓ Scan saved. The patient can see it now.</p> : <>
        <p><b>{study.kind}{study.body_part ? ` · ${study.body_part.toLowerCase()}` : ""}</b>: {study.instance_count} images in {study.series_count} series ({fmtBytes(study.total_bytes)})</p>
        {study.dicom_names?.length > 0 && (
          <div className="name-check">
            <b>Check the patient name in the scan files:</b> {study.dicom_names.join(", ")}
            <div className="muted small">If this is someone else, discard the upload.</div>
          </div>
        )}
        {skipped.length > 0 && (
          <details className="small section-gap-sm"><summary>{skipped.length} file{skipped.length > 1 ? "s" : ""} skipped</summary>
            <ul>{skipped.slice(0, 30).map((s, i) => <li key={i}>{s.name}: {s.reason}</li>)}</ul></details>
        )}
        {err && <div className="error">{err}</div>}
        <div className="row section-gap-sm">
          <button className="btn" onClick={finish}>Save scan to record</button>
          <button className="btn ghost" onClick={discard}>Discard</button>
        </div>
      </>}
    </div>
  );

  return (
    <div className="scan-up">
      <label>What scan is this? <span className="muted">(optional)</span>
        <input value={desc} maxLength={255} placeholder="e.g. CT chest with contrast" onChange={(e) => setDesc(e.target.value)} /></label>
      <div
        className={`dropzone${drag ? " on" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={async (e) => { e.preventDefault(); setDrag(false); setStudy(null); await take(await filesFromDrop(e.dataTransfer)); }}
      >
        <div className="dz-big">Drop the scan folder here</div>
        <div className="muted small">X-ray, CT, MRI, ultrasound… DICOM files from a CD, USB or PACS export. Other files on the CD are skipped.</div>
        <div className="row" style={{ justifyContent: "center", marginTop: 10 }}>
          <button type="button" className="btn" onClick={() => folderInput.current.click()}>Choose folder</button>
          <button type="button" className="btn ghost" onClick={() => filesInput.current.click()}>Choose files</button>
        </div>
        <input ref={folderInput} type="file" webkitdirectory="" directory="" multiple hidden
          onChange={(e) => { setStudy(null); take([...e.target.files]); e.target.value = ""; }} />
        <input ref={filesInput} type="file" multiple hidden accept=".dcm,.dicom,application/dicom,*/*"
          onChange={(e) => { setStudy(null); take([...e.target.files]); e.target.value = ""; }} />
      </div>
      {checking > 0 && <p className="muted small">Checking files… {checking > 1 ? checking : ""}</p>}
      {picked && picked.dicom.length > 0 && (
        <p className="found"><b>{picked.dicom.length} scan images</b> found ({fmtBytes(total)})
          {picked.other.length > 0 && <span className="muted"> · {picked.other.length} other files skipped</span>}</p>
      )}
      <label>Note for the patient's record <span className="muted">(optional)</span>
        <textarea rows={2} value={notes} maxLength={2000} placeholder="e.g. Ordered for persistent cough" onChange={(e) => setNotes(e.target.value)} /></label>
      {err && <div className="error">{err}</div>}
      <button className="btn" disabled={!picked?.dicom.length} onClick={study ? retryInto : upload}>
        Upload {picked?.dicom.length ? `${picked.dicom.length} images` : ""}</button>
    </div>
  );
}

// ------------------------------------------------------------------ list (hospital profile / patient)
export function ScanList({ rows, empty = "No scans yet." }) {
  if (!rows?.length) return <div className="empty">{empty}</div>;
  return (
    <div className="scan-list">
      {rows.map((s) => (
        <Link key={s.id} to={`/scans/${s.id}`} className="scan-item">
          <span className="scan-ico">{(s.modality || "IMG").split(",")[0]}</span>
          <span className="scan-main"><b>{s.title}</b>
            <span className="muted small">{s.kind}{s.body_part ? ` · ${s.body_part.toLowerCase()}` : ""} · {s.instance_count} images · {s.series_count} series</span>
            {s.notes && <span className="small">{s.notes}</span>}</span>
          <span className="scan-meta small"><span>{new Date(s.study_date || s.created_date).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</span>
            <span className="muted">{s.hospital_name}</span></span>
          <span className="btn ghost sm">Open</span>
        </Link>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ viewer
const PRESETS = [
  ["Soft tissue", 40, 400], ["Lung", -600, 1500], ["Bone", 400, 1800], ["Brain", 40, 80], ["Liver", 60, 160], ["Mediastinum", 50, 350],
];
const TOOLS = [["wl", "Contrast", "Drag: left/right contrast, up/down brightness"], ["pan", "Move", "Drag to move"],
  ["zoom", "Zoom", "Drag up/down to zoom"], ["measure", "Measure", "Drag to measure a distance"]];

function parseFrame(buf) {
  const dv = new DataView(buf);
  if (dv.getUint32(0, false) !== 0x434d4249) throw new Error("Unexpected image format");
  const n = dv.getUint32(4, true);
  const meta = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, n)));
  const off = 8 + n;
  const data = meta.dtype === "int16" ? new Int16Array(buf, off, meta.rows * meta.cols)
    : meta.dtype === "float32" ? new Float32Array(buf, off, meta.rows * meta.cols)
      : new Uint8Array(buf, off, meta.rows * meta.cols * meta.samples);
  return { meta, data };
}

export function ScanViewer() {
  const { id } = useParams();
  const nav = useNavigate();
  const { session } = useAuth();
  const [study, setStudy] = useState(null);
  const [err, setErr] = useState("");
  const [si, setSi] = useState(0);              // series index
  const [idx, setIdx] = useState(0);            // image index within series
  const [wl, setWl] = useState(null);           // {c, w} or null = the image's own
  const [invert, setInvert] = useState(false);
  const [view, setView] = useState({ zoom: 1, x: 0, y: 0 });
  const [tool, setTool] = useState("wl");
  const [measure, setMeasure] = useState(null); // {a:[x,y], b:[x,y]} in image pixels
  const [playing, setPlaying] = useState(false);
  const [cur, setCur] = useState(null);         // the frame on screen
  const [loaded, setLoaded] = useState(0);
  const [frameErr, setFrameErr] = useState("");
  const [showSeries, setShowSeries] = useState(true);
  const canvas = useRef(null), wrap = useRef(null), off = useRef(null);
  const cache = useRef(new Map()), pending = useRef(new Map());
  const drag = useRef(null);

  useEffect(() => {
    api.get(`/imaging/studies/${id}`).then((s) => { setStudy(s); setShowSeries(s.series.length > 1); }).catch((e) => setErr(e.message));
  }, [id]);

  // Every image of the open series: instances × frames, in order.
  const images = useMemo(() => {
    const s = study?.series?.[si];
    if (!s) return [];
    return s.instances.flatMap((inst) => Array.from({ length: inst.frames || 1 }, (_, f) => ({ id: inst.id, frame: f })));
  }, [study, si]);

  const load = useCallback((img) => {
    const key = `${img.id}:${img.frame}`;
    if (cache.current.has(key)) return Promise.resolve(cache.current.get(key));
    if (pending.current.has(key)) return pending.current.get(key);
    const p = authedFetch(`/imaging/instances/${img.id}/pixels?frame=${img.frame}`).then(async (r) => {
      if (!r.ok) { let m = ""; try { m = (await r.json()).detail; } catch { /* */ } throw new Error(m || `Could not load image (${r.status})`); }
      const f = parseFrame(await r.arrayBuffer());
      cache.current.set(key, f);
      if (cache.current.size > CACHE_MAX) cache.current.delete(cache.current.keys().next().value);
      setLoaded((n) => n + 1);
      return f;
    }).finally(() => pending.current.delete(key));
    pending.current.set(key, p);
    return p;
  }, []);

  // Show the current image; then quietly load the rest of the series, nearest first.
  useEffect(() => {
    if (!images.length) return;
    let alive = true;
    const img = images[Math.min(idx, images.length - 1)];
    load(img).then((f) => { if (alive) { setCur(f); setFrameErr(""); } }).catch((e) => alive && setFrameErr(e.message));
    return () => { alive = false; };
  }, [images, idx, load]);

  useEffect(() => {
    if (!images.length) return;
    let stop = false;
    const order = [...images.keys()].filter((i) => Math.abs(i - idx) <= PREFETCH)
      .sort((a, b) => Math.abs(a - idx) - Math.abs(b - idx));
    let next = 0;
    const worker = async () => {
      while (!stop && next < order.length) {
        const i = order[next++];
        try { await load(images[i]); } catch { /* shown when opened */ }
      }
    };
    const t = setTimeout(() => { for (let k = 0; k < 4; k++) worker(); }, 150);
    return () => { stop = true; clearTimeout(t); };
    // restart when the series changes or the view moves to another stretch of slices
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [images, load, Math.floor(idx / 30)]);

  // Cine: play through the slices.
  useEffect(() => {
    if (!playing || images.length < 2) return;
    const t = setInterval(() => setIdx((i) => (i + 1) % images.length), 100);
    return () => clearInterval(t);
  }, [playing, images.length]);

  const level = cur ? (wl || { c: cur.meta.wc, w: cur.meta.ww }) : null;

  // Pixels → offscreen canvas with the current contrast (window/level).
  useEffect(() => {
    if (!cur) return;
    const { meta, data } = cur;
    const o = off.current || (off.current = document.createElement("canvas"));
    o.width = meta.cols; o.height = meta.rows;
    const ctx = o.getContext("2d");
    const im = ctx.createImageData(meta.cols, meta.rows);
    const px = im.data;
    const lo = level.c - level.w / 2, scale = 255 / Math.max(level.w, 1);
    const inv = invert !== !!meta.invert;
    if (meta.samples === 1) {
      const lut = meta.dtype === "int16" ? new Uint8Array(65536) : null;
      if (lut) for (let v = -32768; v < 32768; v++) {
        let g = (v - lo) * scale; g = g < 0 ? 0 : g > 255 ? 255 : g;
        lut[v + 32768] = inv ? 255 - g : g;
      }
      for (let i = 0, j = 0; i < data.length; i++, j += 4) {
        let g;
        if (lut) g = lut[data[i] + 32768];
        else { g = (data[i] - lo) * scale; g = g < 0 ? 0 : g > 255 ? 255 : g; if (inv) g = 255 - g; }
        px[j] = px[j + 1] = px[j + 2] = g; px[j + 3] = 255;
      }
    } else {
      for (let i = 0, j = 0; j < px.length; i += 3, j += 4) {
        for (let k = 0; k < 3; k++) {
          let g = (data[i + k] - lo) * scale; g = g < 0 ? 0 : g > 255 ? 255 : g;
          px[j + k] = inv ? 255 - g : g;
        }
        px[j + 3] = 255;
      }
    }
    ctx.putImageData(im, 0, 0);
    draw();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cur, level?.c, level?.w, invert]);

  // Where the image sits on screen: fitted, then zoomed and moved.
  const geom = () => {
    const c = canvas.current;
    if (!c || !cur) return null;
    const { rows, cols, spacing } = cur.meta;
    const aspect = spacing ? spacing[0] / spacing[1] : 1;   // row spacing / column spacing
    const ih = rows * aspect;
    const fit = Math.min(c.width / cols, c.height / ih) * 0.96;
    const s = fit * view.zoom;
    return { s, sy: s * aspect, x0: c.width / 2 - (cols * s) / 2 + view.x * devicePixelRatio, y0: c.height / 2 - (ih * s) / 2 + view.y * devicePixelRatio };
  };

  const draw = () => {
    const c = canvas.current;
    if (!c) return;
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#000"; ctx.fillRect(0, 0, c.width, c.height);
    const g = geom();
    if (!g || !off.current) return;
    ctx.imageSmoothingEnabled = g.s < 4;
    ctx.drawImage(off.current, g.x0, g.y0, cur.meta.cols * g.s, cur.meta.rows * g.sy);
    if (measure) {
      const [ax, ay] = measure.a, [bx, by] = measure.b;
      const p = (x, y) => [g.x0 + x * g.s, g.y0 + y * g.sy];
      const [x1, y1] = p(ax, ay), [x2, y2] = p(bx, by);
      ctx.strokeStyle = "#ffd60a"; ctx.lineWidth = 2 * devicePixelRatio;
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
      [[x1, y1], [x2, y2]].forEach(([x, y]) => { ctx.beginPath(); ctx.arc(x, y, 3.5 * devicePixelRatio, 0, 7); ctx.fillStyle = "#ffd60a"; ctx.fill(); });
      const sp = cur.meta.spacing;
      const d = sp ? Math.hypot((bx - ax) * sp[1], (by - ay) * sp[0]) : Math.hypot(bx - ax, by - ay);
      const label = sp ? (d >= 10 ? `${(d / 10).toFixed(1)} cm` : `${d.toFixed(1)} mm`) : `${d.toFixed(0)} px`;
      ctx.font = `${13 * devicePixelRatio}px system-ui, sans-serif`;
      const tw = ctx.measureText(label).width;
      ctx.fillStyle = "rgba(0,0,0,.7)"; ctx.fillRect(x2 + 8 * devicePixelRatio, y2 - 18 * devicePixelRatio, tw + 10 * devicePixelRatio, 20 * devicePixelRatio);
      ctx.fillStyle = "#ffd60a"; ctx.fillText(label, x2 + 13 * devicePixelRatio, y2 - 3 * devicePixelRatio);
    }
  };

  const drawRef = useRef(draw);
  drawRef.current = draw;
  useEffect(draw);  // redraw after any change of view or measurement

  // Keep the canvas sharp at the window's size.
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      const c = canvas.current;
      c.width = Math.max(1, el.clientWidth * devicePixelRatio);
      c.height = Math.max(1, el.clientHeight * devicePixelRatio);
      drawRef.current();
    });
    ro.observe(el);
    return () => ro.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [study]);

  const step = useCallback((d) => setIdx((i) => Math.max(0, Math.min(images.length - 1, i + d))), [images.length]);
  const reset = () => { setWl(null); setInvert(false); setView({ zoom: 1, x: 0, y: 0 }); setMeasure(null); };

  useEffect(() => {
    const onKey = (e) => {
      if (e.target.tagName === "INPUT") return;
      if (e.key === "ArrowDown" || e.key === "ArrowRight" || e.key === "PageDown") { e.preventDefault(); step(1); }
      else if (e.key === "ArrowUp" || e.key === "ArrowLeft" || e.key === "PageUp") { e.preventDefault(); step(-1); }
      else if (e.key === "Home") setIdx(0);
      else if (e.key === "End") setIdx(images.length - 1);
      else if (e.key === " ") { e.preventDefault(); setPlaying((p) => !p); }
      else if (e.key === "i" || e.key === "I") setInvert((v) => !v);
      else if (e.key === "r" || e.key === "R") reset();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step, images.length]);

  // Mouse wheel scrolls through slices; with Ctrl (or a trackpad pinch) it zooms.
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    let acc = 0;
    const onWheel = (e) => {
      e.preventDefault();
      if (e.ctrlKey) { setView((v) => ({ ...v, zoom: Math.max(0.2, Math.min(20, v.zoom * Math.exp(-e.deltaY / 200))) })); return; }
      acc += e.deltaY;
      if (Math.abs(acc) >= 40) { step(Math.sign(acc)); acc = 0; }
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [step, study]);

  const toImage = (e) => {
    const g = geom();
    const r = canvas.current.getBoundingClientRect();
    const x = (e.clientX - r.left) * devicePixelRatio, y = (e.clientY - r.top) * devicePixelRatio;
    return [(x - g.x0) / g.s, (y - g.y0) / g.sy];
  };

  const onDown = (e) => {
    if (!cur) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const t = e.button === 2 ? "zoom" : e.button === 1 ? "pan" : tool;
    drag.current = { t, x: e.clientX, y: e.clientY, wl: level, view, start: t === "measure" ? toImage(e) : null };
    if (t === "measure") setMeasure({ a: drag.current.start, b: drag.current.start });
  };
  const onMove = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (d.t === "wl") {
      const k = Math.max(d.wl.w, 10) / 300;
      setWl({ c: d.wl.c - dy * k, w: Math.max(1, d.wl.w + dx * k * 2) });
    } else if (d.t === "pan") setView({ ...d.view, x: d.view.x + dx, y: d.view.y + dy });
    else if (d.t === "zoom") setView({ ...d.view, zoom: Math.max(0.2, Math.min(20, d.view.zoom * Math.exp(-dy / 150))) });
    else if (d.t === "measure") setMeasure({ a: d.start, b: toImage(e) });
  };
  const onUp = () => { drag.current = null; };

  if (err) return (
    <div className="viewer-msg"><div><h2>Can't open this scan</h2><p>{err}</p><button className="btn" onClick={() => nav(-1)}>Go back</button></div></div>
  );
  if (!study) return <div className="viewer-msg"><p>Opening scan…</p></div>;

  const series = study.series[si];
  const isCT = (series?.modality || study.modality || "").includes("CT");
  const back = session?.role === "citizen" ? "/history" : `/h/patients/${study.citizen_id}?tab=scans`;
  const date = study.study_date || study.created_date;

  return (
    <div className="viewer">
      <header className="vw-bar">
        <Link to={back} className="vw-back" aria-label="Back">←</Link>
        <div className="vw-title"><b>{study.title}</b>
          <span>{study.patient.name} · {new Date(date).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })} · {study.hospital_name}</span></div>
        <div className="vw-tools" role="toolbar" aria-label="Viewer tools">
          {TOOLS.map(([k, l, tip]) => <button key={k} className={tool === k ? "on" : ""} title={tip} onClick={() => setTool(k)}>{l}</button>)}
          <span className="vw-sep" />
          {isCT && (
            <select aria-label="Contrast preset" value="" onChange={(e) => { const p = PRESETS[+e.target.value]; if (p) setWl({ c: p[1], w: p[2] }); }}>
              <option value="">Presets</option>
              {PRESETS.map(([n, c, w], i) => <option key={n} value={i}>{n} ({c}/{w})</option>)}
            </select>
          )}
          <button className={invert ? "on" : ""} onClick={() => setInvert((v) => !v)} title="Invert (I)">Invert</button>
          {images.length > 1 && <button className={playing ? "on" : ""} onClick={() => setPlaying((p) => !p)} title="Play through slices (Space)">{playing ? "Pause" : "Play"}</button>}
          <button onClick={reset} title="Reset (R)">Reset</button>
          {study.series.length > 1 && <button className={showSeries ? "on" : ""} onClick={() => setShowSeries((v) => !v)}>Series</button>}
        </div>
      </header>
      <div className="vw-body">
        {showSeries && study.series.length > 1 && (
          <aside className="vw-series">
            {study.series.map((s, i) => (
              <button key={s.series_uid} className={i === si ? "on" : ""}
                onClick={() => { setSi(i); setIdx(0); setWl(null); setMeasure(null); setPlaying(false); setCur(null); }}>
                <b>{s.description || `Series ${s.number ?? i + 1}`}</b>
                <span>{s.modality} · {s.images} image{s.images > 1 ? "s" : ""}</span>
              </button>
            ))}
          </aside>
        )}
        <div className="vw-stage" ref={wrap}
          onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
          onContextMenu={(e) => e.preventDefault()} style={{ cursor: tool === "pan" ? "grab" : tool === "measure" ? "crosshair" : tool === "zoom" ? "zoom-in" : "ns-resize" }}>
          <canvas ref={canvas} />
          <div className="vw-ov tl">{study.patient.name}<br />{study.patient.healthpass_id}</div>
          <div className="vw-ov tr">{series?.description || ""}<br />{study.kind}{study.body_part ? ` · ${study.body_part}` : ""}</div>
          {level && <div className="vw-ov bl">{cur.meta.samples === 1 ? `W ${Math.round(level.w)} · L ${Math.round(level.c)}` : "Colour"} · {Math.round(view.zoom * 100)}%</div>}
          <div className="vw-ov br">Image {Math.min(idx, images.length - 1) + 1} / {images.length}
            {pending.current.size > 0 && loaded >= 0 && <><br /><span className="muted">loading…</span></>}</div>
          {!cur && !frameErr && <div className="vw-loading">Loading image…</div>}
          {frameErr && <div className="vw-loading">{frameErr}</div>}
        </div>
      </div>
      {images.length > 1 && (
        <footer className="vw-slider">
          <button onClick={() => step(-1)} aria-label="Previous image">‹</button>
          <input type="range" min={0} max={images.length - 1} value={Math.min(idx, images.length - 1)} onChange={(e) => setIdx(+e.target.value)} aria-label="Image" />
          <button onClick={() => step(1)} aria-label="Next image">›</button>
          <span className="vw-hint">Scroll or ↑ ↓ for slices · Ctrl + scroll to zoom · {TOOLS.find((t) => t[0] === tool)[2]}</span>
        </footer>
      )}
    </div>
  );
}
