// Beds & rooms: every ward and bed, who is in it, how many are free, and moving a
// patient to another bed. The hospital admin lays out the wards; staff whose role may
// "give beds" (Hospital setup) admit into beds, move patients and mark beds clean.
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { Empty, Modal, PageLoader, PageTitle } from "../components";
import { useSetup } from "../setup";
import { t } from "../i18n";

const utc = (v) => (v ? new Date(String(v).match(/Z|[+-]\d\d:\d\d$/) ? v : `${v}Z`) : null);
const day = (v) => Math.max(1, Math.ceil((Date.now() - utc(v)) / 864e5));
const when = (v) => (v ? utc(v).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
const inr = (n) => (n == null ? "" : `₹${Number(n).toLocaleString("en-IN")}`);
export const STATUS = {
  available: ["Free", "free"], occupied: ["Occupied", "occ"], cleaning: ["Being cleaned", "clean"],
  maintenance: ["Under repair", "fix"], reserved: ["Kept aside", "res"],
};
const ASKED = [["doctor", "Doctor's advice"], ["patient", "Patient or family asked"], ["hospital", "Hospital needed the bed"]];
export const bedName = (w, b) => `${w.name} · ${b.room && b.room !== b.label ? `Room ${b.room} · ` : ""}Bed ${b.label}`;

// ---------------------------------------------------------------- bed picker
// Free beds grouped by ward; used to admit into a bed and to move a patient.
export function BedPicker({ board, value, onChange, exclude }) {
  const [cat, setCat] = useState("");
  const wards = (board?.wards || []).filter((w) => !cat || w.category === cat);
  const cats = [...new Set((board?.wards || []).map((w) => w.category))];
  const free = (w) => w.beds.filter((b) => b.status === "available" && b.id !== exclude);
  if (!board) return <PageLoader />;
  if (!board.wards.length) return <p className="muted small">{t("No wards set up yet. The hospital admin adds them under Beds & rooms.")}</p>;
  return (
    <div className="bedpick">
      {cats.length > 1 && (
        <div className="chips" style={{ marginBottom: 8 }}>
          <button type="button" className={`chip ${!cat ? "on" : ""}`} onClick={() => setCat("")}>{t("All")}</button>
          {cats.map((c) => { const w = board.wards.find((x) => x.category === c);
            return <button type="button" key={c} className={`chip ${cat === c ? "on" : ""}`} onClick={() => setCat(c)}>{t(w.category_label || c)}</button>; })}
        </div>
      )}
      {wards.map((w) => (
        <div key={w.id} className="bedpick-ward">
          <div className="bedpick-head"><b>{w.name}</b><span className="muted small">{t(w.category_label)}{w.daily_rate != null && ` · ${inr(w.daily_rate)}/${t("day")}`} · {t("{n} free", { n: free(w).length })}</span></div>
          <div className="bedpick-beds">
            {free(w).length ? free(w).map((b) => (
              <button type="button" key={b.id} className={`bedchip ${value === b.id ? "on" : ""}`} onClick={() => onChange(b.id, bedName(w, b))}
                title={b.features || ""}>{b.room && b.room !== b.label ? `${b.room} · ` : ""}{b.label}</button>
            )) : <span className="muted small">{t("No free beds")}</span>}
          </div>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- move / give a bed
export function MoveModal({ adm, board, onClose }) {
  const first = !adm.bed_id;
  const [to, setTo] = useState(null);
  const [toName, setToName] = useState("");
  const [asked, setAsked] = useState(first ? "hospital" : "doctor");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true); setErr("");
    try { await api.post(`/hospitals/admissions/${adm.admission_id || adm.id}/move`, { to_bed_id: to, requested_by: asked, reason }); onClose(true); }
    catch (x) { setErr(x.message); setBusy(false); }
  };
  return (
    <Modal title={`${first ? t("Give a bed") : t("Move to another bed")} · ${adm.name || adm.patient?.name || ""}`} onClose={() => onClose(false)}>
      {err && <div className="error">{err}</div>}
      {!first && <p className="muted small" style={{ marginTop: 0 }}>{t("Now in")}: <b>{adm.place}</b></p>}
      <label>{t("Choose a free bed")}</label>
      <BedPicker board={board} value={to} exclude={adm.bed_id} onChange={(id, name) => { setTo(id); setToName(name); }} />
      <label>{t("Who asked?")}</label>
      <div className="seg">{ASKED.map(([k, l]) => <button type="button" key={k} className={asked === k ? "on" : ""} onClick={() => setAsked(k)}>{t(l)}</button>)}</div>
      <label>{first ? t("Note (optional)") : t("Reason for the move")}</label>
      <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder={first ? "" : t("e.g. Needs ICU monitoring / Family asked for a private room")} />
      <p className="muted small">{first ? t("The patient is told which bed they are in.") : t("The old bed is marked for cleaning, and the patient is told about the move.")}</p>
      <button className="btn" style={{ width: "100%" }} disabled={busy || !to || (!first && !reason.trim())} onClick={save}>
        {to ? (first ? t("Give {bed}", { bed: toName }) : t("Move to {bed}", { bed: toName })) : t("Choose a bed")}
      </button>
    </Modal>
  );
}

// ---------------------------------------------------------------- one bed
function BedModal({ ward, bed, canManage, onClose, onMove }) {
  const [err, setErr] = useState("");
  const p = bed.patient;
  const hist = useData(p ? `/hospitals/admissions/${p.admission_id}/beds` : null);
  const setStatus = async (s) => { try { await api.put(`/hospitals/beds/${bed.id}/status`, { status: s }); onClose(true); } catch (x) { setErr(x.message); } };
  const [label] = STATUS[bed.status] || [bed.status];
  return (
    <Modal title={bedName(ward, bed)} onClose={() => onClose(false)}>
      {err && <div className="error">{err}</div>}
      <p style={{ marginTop: 0 }}><span className={`bstat ${STATUS[bed.status]?.[1]}`}>{t(label)}</span>
        <span className="muted small"> · {t(ward.category_label)}{ward.daily_rate != null && ` · ${inr(ward.daily_rate)}/${t("day")}`}{bed.features && ` · ${bed.features}`}</span></p>
      {p ? (<>
        <div className="bed-pt">
          <Link to={`/h/patients/${p.citizen_id}`}><b>{p.name}</b></Link>
          <div className="muted small">{p.healthpass_id}{p.gender && ` · ${p.gender}`}</div>
          <div className="small" style={{ marginTop: 6 }}>{t("Admitted {date} · day {n}", { date: when(p.admitted_at), n: day(p.admitted_at) })}{p.doctor_name && ` · ${p.doctor_name}`}</div>
          {p.reason && <div className="small muted">{p.reason}</div>}
        </div>
        {hist.data && hist.data.length > 0 && (<>
          <h4 style={{ margin: "14px 0 6px" }}>{t("Bed history")}</h4>
          <ol className="bed-hist">{hist.data.map((m, i) => (
            <li key={i}><b>{m.to}</b><div className="muted small">{when(m.at)} · {m.by}{m.requested_by && ` · ${t(ASKED.find(([k]) => k === m.requested_by)?.[1] || m.requested_by)}`}{m.reason && ` · ${m.reason}`}</div></li>
          ))}</ol>
        </>)}
        {canManage && <button className="btn section-gap" style={{ width: "100%" }} onClick={() => onMove({ ...p, bed_id: bed.id, place: bedName(ward, bed) })}>{t("Move to another bed")}</button>}
      </>) : canManage && (
        <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
          {bed.status !== "available" && <button className="btn" onClick={() => setStatus("available")}>{bed.status === "cleaning" ? t("Cleaned — ready") : bed.status === "maintenance" ? t("Repair done — ready") : t("Make it free")}</button>}
          {bed.status !== "cleaning" && <button className="btn ghost" onClick={() => setStatus("cleaning")}>{t("Needs cleaning")}</button>}
          {bed.status !== "maintenance" && <button className="btn ghost" onClick={() => setStatus("maintenance")}>{t("Under repair")}</button>}
          {bed.status !== "reserved" && <button className="btn ghost" onClick={() => setStatus("reserved")}>{t("Keep aside")}</button>}
        </div>
      )}
      {!p && bed.status === "available" && <p className="muted small">{t("To put a patient here: admit them from their profile (Add record → Admission), or use “Give a bed” for someone already admitted.")}</p>}
    </Modal>
  );
}

// ---------------------------------------------------------------- wards (admin)
const BLANK = { name: "", category: "general", floor: "", daily_rate: "", notes: "", mode: "beds", beds: 10, prefix: "", rooms: "", beds_per_room: 1, features: "" };

// How an existing ward names its beds, so "add more" carries on the same way.
function styleOf(ward) {
  const beds = ward?.beds || [];
  const roomBeds = beds.filter((b) => b.room);
  if (roomBeds.length && roomBeds.length >= beds.length / 2) {
    const per = {};
    roomBeds.forEach((b) => { per[b.room] = (per[b.room] || 0) + 1; });
    const counts = Object.values(per);
    return { mode: "rooms", beds_per_room: Math.max(1, Math.round(counts.reduce((x, y) => x + y, 0) / counts.length)) };
  }
  const pre = new Set(beds.map((b) => (b.label.match(/^(.*?\D)\d+$/) || [])[1]).filter(Boolean));
  return { mode: "beds", prefix: pre.size === 1 ? [...pre][0] : "" };
}

function WardForm({ ward, cats, onDone, onChanged }) {
  const [f, setF] = useState(() => (ward
    ? { ...BLANK, name: ward.name, category: ward.category, floor: ward.floor || "", notes: ward.notes || "",
      daily_rate: ward.daily_rate ?? "", beds: 0, rooms: "", ...styleOf(ward) }
    : BLANK));
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const rooms = f.rooms.split(/[,\s]+/).filter(Boolean);
  const adding = f.mode === "rooms" ? rooms.length * (Number(f.beds_per_room) || 1) : Number(f.beds) || 0;
  const save = async () => {
    if (busy) return;
    setErr(""); setBusy(true);
    const body = { name: f.name.trim(), category: f.category, floor: f.floor || null, notes: f.notes || null,
      daily_rate: f.daily_rate === "" ? null : Number(f.daily_rate), features: f.features || null,
      ...(f.mode === "rooms" ? { rooms, beds_per_room: Number(f.beds_per_room) || 1 }
        : { beds: Number(f.beds) || 0, prefix: f.prefix || null }) };
    try {
      if (ward) await api.put(`/hospitals/wards/${ward.id}`, body); else await api.post("/hospitals/wards", body);
      onDone();
    } catch (x) { setErr(x.message); setBusy(false); }
  };
  const bedAct = async (bed, kind) => {
    setErr("");
    try {
      if (kind === "rename") {
        const label = window.prompt(t("New name for bed {bed}", { bed: bed.label }), bed.label);
        if (!label || !label.trim() || label.trim() === bed.label) return;
        await api.put(`/hospitals/beds/${bed.id}`, { label: label.trim(), room: bed.room, features: bed.features });
      } else {
        if (!window.confirm(t("Remove bed {bed}?", { bed: bed.label }))) return;
        await api.del(`/hospitals/beds/${bed.id}`);
      }
      onChanged();
    } catch (x) { setErr(x.message); }
  };
  return (<>
    {err && <div className="error">{err}</div>}
    <div className="row"><div style={{ flex: 2 }}><label>{t("Ward or room type name")}</label><input value={f.name} onChange={set("name")} placeholder={t("e.g. General Ward, Private rooms, ICU")} /></div>
      <div style={{ flex: 1 }}><label>{t("Type")}</label><select value={f.category} onChange={set("category")}>{cats.map((c) => <option key={c.key} value={c.key}>{t(c.label)}</option>)}</select></div></div>
    <div className="row"><div style={{ flex: 1 }}><label>{t("Floor / block")}</label><input value={f.floor} onChange={set("floor")} /></div>
      <div style={{ flex: 1 }}><label>{t("Charge per day (₹)")}</label><input type="number" min="0" value={f.daily_rate} onChange={set("daily_rate")} /></div></div>
    {ward && (<>
      <label>{t("Beds in this ward")} <span className="muted small">({ward.beds.length})</span></label>
      {ward.beds.length ? (
        <div className="bed-edit-list">{ward.beds.map((b) => (
          <span key={b.id} className={`bed-edit ${STATUS[b.status]?.[1]}`} title={t(STATUS[b.status]?.[0] || b.status)}>
            <b>{b.room && b.room !== b.label ? `${b.room} · ` : ""}{b.label}</b>
            <button type="button" aria-label={t("Rename")} title={t("Rename")} onClick={() => bedAct(b, "rename")}>✎</button>
            {b.status !== "occupied" && <button type="button" aria-label={t("Remove")} title={t("Remove")} onClick={() => bedAct(b, "remove")}>×</button>}
          </span>
        ))}</div>
      ) : <p className="muted small">{t("No beds yet.")}</p>}
    </>)}
    <label>{ward ? t("Add more beds (optional)") : t("Beds")}</label>
    <div className="seg">{[["beds", "Beds in one hall"], ["rooms", "Rooms"]].map(([k, l]) => <button type="button" key={k} className={f.mode === k ? "on" : ""} onClick={() => setF({ ...f, mode: k })}>{t(l)}</button>)}</div>
    {f.mode === "beds" ? (
      <div className="row"><div style={{ flex: 1 }}><label>{t("How many beds")}</label><input type="number" min="0" max="200" value={f.beds} onChange={set("beds")} /></div>
        <div style={{ flex: 1 }}><label>{t("Bed name starts with")}</label><input value={f.prefix} onChange={set("prefix")} placeholder="G-" /></div></div>
    ) : (
      <div className="row"><div style={{ flex: 2 }}><label>{t("Room numbers")}</label><input value={f.rooms} onChange={set("rooms")} placeholder="201, 202, 203" /></div>
        <div style={{ flex: 1 }}><label>{t("Beds in each room")}</label><input type="number" min="1" max="12" value={f.beds_per_room} onChange={set("beds_per_room")} /></div></div>
    )}
    {ward && <p className="muted small">{adding ? t("{n} new beds will be added. Numbers carry on from the last bed, and rooms that already exist are skipped.", { n: adding }) : t("Leave at 0 to only save the name, type, floor and charge.")}</p>}
    <label>{t("Equipment at these beds (optional)")}</label><input value={f.features} onChange={set("features")} placeholder={t("e.g. Oxygen, Monitor, Ventilator")} />
    <button className="btn section-gap" style={{ width: "100%" }} disabled={busy || !f.name.trim()} onClick={save}>
      {busy ? t("Saving…") : ward ? t("Save ward") : t("Add ward")}</button>
  </>);
}

function WardsModal({ board, onClose }) {
  const [edit, setEdit] = useState(null);   // null list · "new" · ward id
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [changed, setChanged] = useState(false);
  const refresh = () => { setChanged(true); onClose(true, true); };
  const done = () => { setEdit(null); refresh(); };
  const ward = edit && edit !== "new" ? board.wards.find((w) => w.id === edit) : null;
  const del = async (w) => {
    if (busy) return;
    const occupied = w.counts.occupied || 0;
    if (occupied) { setErr(t("Patients are in {name}. Move or discharge them first.", { name: w.name })); return; }
    if (!window.confirm(t("Remove {name} and all its beds?", { name: w.name }))) return;
    setErr(""); setBusy(w.id);
    try { await api.del(`/hospitals/wards/${w.id}`); refresh(); } catch (x) { setErr(x.message); }
    setBusy("");
  };
  const starter = async () => {
    if (busy) return;
    setBusy("starter"); setErr("");
    try { await api.post("/hospitals/wards/starter", {}); refresh(); } catch (x) { setErr(x.message); }
    setBusy("");
  };
  const title = edit === "new" ? t("Add a ward") : ward ? t("Edit {name}", { name: ward.name }) : t("Wards and rooms");
  return (
    <Modal title={title} onClose={() => onClose(changed)}>
      {err && <div className="error">{err}</div>}
      {edit ? (<>
        <button type="button" className="back-link linkish" onClick={() => { setEdit(null); setErr(""); }}>← {t("All wards")}</button>
        {(edit === "new" || ward) && <WardForm key={edit} ward={ward} cats={board.categories} onDone={done} onChanged={refresh} />}
      </>) : (<>
        {board.wards.length ? (
          <ul className="grant-list">{board.wards.map((w) => (
            <li key={w.id}><div className="grant-main"><b>{w.name}</b><div className="muted small">{t(w.category_label)} · {t("{n} beds", { n: w.counts.total })}{w.floor && ` · ${w.floor}`}{w.daily_rate != null && ` · ${inr(w.daily_rate)}/${t("day")}`}</div></div>
              <div className="row grant-acts"><button className="btn sm ghost" onClick={() => { setErr(""); setEdit(w.id); }}>{t("Edit")}</button>
                <button className="btn sm ghost danger-text" disabled={busy === w.id} onClick={() => del(w)}>{busy === w.id ? t("Removing…") : t("Remove")}</button></div></li>
          ))}</ul>
        ) : (
          <div className="card soft" style={{ marginBottom: 12 }}>
            <b>{t("Start with a typical layout")}</b>
            <p className="muted small">{t("General ward (12 beds), Semi-private (4 rooms × 2 beds), Private rooms (4) and ICU (6). Rename, re-price or remove anything after.")}</p>
            <button className="btn" disabled={busy === "starter"} onClick={starter}>{busy === "starter" ? t("Saving…") : t("Use this layout")}</button>
          </div>
        )}
        <button className="btn ghost section-gap" style={{ width: "100%" }} onClick={() => { setErr(""); setEdit("new"); }}>+ {t("Add a ward or room type")}</button>
      </>)}
    </Modal>
  );
}

// ---------------------------------------------------------------- the board
export function BedBoard() {
  const { session } = useAuth();
  const { can } = useSetup();
  const q = useData("/hospitals/beds/board");
  const [cat, setCat] = useState("");
  const [freeOnly, setFreeOnly] = useState(false);
  const [open, setOpen] = useState(null);     // [ward, bed]
  const [move, setMove] = useState(null);
  const [wards, setWards] = useState(false);
  const isAdmin = session?.role === "hospital_admin";
  const canManage = can("beds.manage");
  const b = q.data;
  const shown = useMemo(() => (b?.wards || []).filter((w) => !cat || w.category === cat), [b, cat]);
  if (!b) return (<><PageTitle title={t("Beds & rooms")} />{q.error ? <div className="error">{q.error}</div> : <PageLoader />}</>);
  const T = b.totals;
  return (
    <>
      <PageTitle title={t("Beds & rooms")}>{isAdmin && <button className="btn ghost" onClick={() => setWards(true)}>{t("Wards and rooms")}</button>}</PageTitle>
      <div className="bed-stats">
        {[["available", "Free"], ["occupied", "Occupied"], ["cleaning", "Being cleaned"], ["maintenance", "Under repair"], ["total", "All beds"]].map(([k, l]) => (
          <div key={k} className={`bed-stat ${STATUS[k]?.[1] || ""}`}><b>{T[k]}</b><span>{t(l)}</span></div>
        ))}
      </div>
      {b.by_category.length > 0 && (
        <div className="chips section-gap">
          <button className={`chip ${!cat ? "on" : ""}`} onClick={() => setCat("")}>{t("All wards")}</button>
          {b.by_category.map((c) => (
            <button key={c.category} className={`chip ${cat === c.category ? "on" : ""}`} onClick={() => setCat(c.category)}>
              {t(c.label)} <span className="chip-n">{t("{a} of {b} free", { a: c.available, b: c.total })}</span></button>
          ))}
          <label className="chk" style={{ marginLeft: "auto" }}><input type="checkbox" checked={freeOnly} onChange={(e) => setFreeOnly(e.target.checked)} /> {t("Free beds only")}</label>
        </div>
      )}
      {b.waiting.length > 0 && (
        <div className="card section-gap warn-card">
          <h3 style={{ marginTop: 0 }}>{t("Admitted, waiting for a bed")} ({b.waiting.length})</h3>
          <ul className="grant-list">{b.waiting.map((w) => (
            <li key={w.admission_id}><div className="grant-main"><Link to={`/h/patients/${w.citizen_id}`}><b>{w.name}</b></Link>
              <div className="muted small">{w.healthpass_id} · {t("Admitted {date}", { date: when(w.admitted_at) })}{w.reason && ` · ${w.reason}`}{w.old_place && ` · ${w.old_place}`}</div></div>
              {canManage && <div className="row grant-acts"><button className="btn sm" onClick={() => setMove(w)}>{t("Give a bed")}</button></div>}</li>
          ))}</ul>
        </div>
      )}
      {!b.wards.length ? (
        <Empty text={isAdmin ? t("No wards yet. Open “Wards and rooms” to add your General ward, private rooms, ICU and more, or start from a typical layout.") : t("No wards set up yet. Ask your hospital admin to add them under Beds & rooms.")} />
      ) : shown.map((w) => {
        const beds = w.beds.filter((x) => !freeOnly || x.status === "available");
        return (
          <div key={w.id} className="card section-gap ward">
            <div className="ward-head">
              <div><h3>{w.name}</h3><div className="muted small">{t(w.category_label)}{w.floor && ` · ${w.floor}`}{w.daily_rate != null && ` · ${inr(w.daily_rate)}/${t("day")}`}</div></div>
              <div className="ward-count"><b>{w.counts.available}</b> {t("of {n} free", { n: w.counts.total })}</div>
            </div>
            <div className="bed-grid">
              {beds.map((bed) => {
                const p = bed.patient;
                return (
                  <button key={bed.id} className={`bed ${STATUS[bed.status]?.[1]}`} onClick={() => setOpen([w, bed])} title={bed.features || ""}>
                    <div className="bed-top"><span className="bed-no">{bed.room && bed.room !== bed.label ? `${bed.room} · ` : ""}{bed.label}</span><span className="bed-dot" /></div>
                    {p ? (<><div className="bed-name">{p.name}</div><div className="bed-sub">{t("Day {n}", { n: day(p.admitted_at) })}{p.doctor_name && ` · ${p.doctor_name}`}</div></>)
                      : <div className="bed-sub">{t(STATUS[bed.status]?.[0] || bed.status)}</div>}
                  </button>
                );
              })}
              {!beds.length && <span className="muted small">{t("No free beds in this ward.")}</span>}
            </div>
          </div>
        );
      })}
      {open && <BedModal ward={open[0]} bed={open[1]} canManage={canManage} onMove={(p) => { setOpen(null); setMove(p); }} onClose={(ok) => { setOpen(null); if (ok) q.reload(); }} />}
      {move && <MoveModal adm={move} board={b} onClose={(ok) => { setMove(null); if (ok) q.reload(); }} />}
      {wards && <WardsModal board={b} onClose={(ok, stay) => { if (!stay) setWards(false); if (ok) q.reload(); }} />}
    </>
  );
}
