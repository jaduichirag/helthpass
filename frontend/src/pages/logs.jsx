// The whole activity log, for admin and government. Pick a way in (day, person, hospital),
// narrow down (an hour, one sign-in), and read every matching entry, a page at a time.
// Nothing is cut off. Government sees patients by initials and CareMyBit ID.
import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { describeAction, roleLabel } from "../activity";
import { Icon, PageLoader, PageTitle } from "../components";

const TZ = -new Date().getTimezoneOffset();
const PAGE = 50;
const dayLabel = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
const time = (s) => new Date(s).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const hh = (h) => `${String(h).padStart(2, "0")}:00`;
const qs = (o) => Object.entries(o).filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");

function useGet(path) {
  const [s, set] = useState({ data: null, loading: !!path });
  useEffect(() => {
    if (!path) { set({ data: null, loading: false }); return undefined; }
    let live = true;
    set((x) => ({ ...x, loading: true }));
    api.get(path).then((d) => live && set({ data: d, loading: false })).catch((e) => live && set({ data: null, loading: false, error: e.message }));
    return () => { live = false; };
  }, [path]);
  return s;
}

function Bars({ rows, pick, picked, label, value, empty }) {
  const max = Math.max(1, ...rows.map(value));
  if (!rows.length) return <p className="muted small">{empty}</p>;
  return (
    <ul className="lg-bars">
      {rows.map((r) => {
        const k = label(r);
        return (
          <li key={k}><button className={picked === k ? "on" : ""} onClick={() => pick(picked === k ? null : k, r)}>
            <span className="lg-bl">{k}</span>
            <span className="lg-bt"><span style={{ width: `${(100 * value(r)) / max}%` }} /></span>
            <span className="lg-bn">{value(r).toLocaleString()}</span>
          </button></li>
        );
      })}
    </ul>
  );
}

export default function ActivityLogs() {
  const [view, setView] = useState("day");
  const [f, setF] = useState({ day: null, hour: null, user_id: null, session_id: null, hospital_id: null, q: "" });
  const [names, setNames] = useState({});   // labels for the filter pills
  const [search, setSearch] = useState("");
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(null);
  const [loading, setLoading] = useState(false);
  const [masked, setMasked] = useState(false);

  const set = (k, v, name) => { setF((x) => ({ ...x, [k]: v, ...(k === "day" ? { hour: null } : {}), ...(k === "user_id" ? { session_id: null } : {}) })); if (name) setNames((n) => ({ ...n, [k]: name })); };
  const base = { tz: TZ, day: f.day, hour: f.hour, user_id: f.user_id, session_id: f.session_id, hospital_id: f.hospital_id, q: f.q };
  const key = qs(base);

  const days = useGet(view === "day" ? `/admin/logs/days?${qs({ tz: TZ, user_id: f.user_id, hospital_id: f.hospital_id })}` : null);
  const hours = useGet(view === "day" && f.day ? `/admin/logs/hours?${qs({ tz: TZ, day: f.day, user_id: f.user_id, hospital_id: f.hospital_id })}` : null);
  const people = useGet(view === "person" ? `/admin/logs/people?${qs({ tz: TZ, search, day: f.day, hospital_id: f.hospital_id })}` : null);
  const sessions = useGet(view === "person" && f.user_id ? `/admin/logs/sessions?${qs({ tz: TZ, user_id: f.user_id, day: f.day })}` : null);
  const hospitals = useGet(view === "hospital" ? `/admin/logs/hospitals?${qs({ tz: TZ, day: f.day })}` : null);

  const load = async (offset) => {
    setLoading(true);
    try {
      const r = await api.get(`/admin/logs?${key}&offset=${offset}&limit=${PAGE}`);
      setItems((x) => (offset ? [...x, ...r.items] : r.items)); setTotal(r.total); setMasked(r.masked);
    } catch (e) { alert(e.message); }
    setLoading(false);
  };
  useEffect(() => { load(0); }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  const pills = [
    f.day && ["day", dayLabel(f.day)], f.hour !== null && ["hour", `${hh(f.hour)}–${hh(f.hour + 1)}`],
    f.user_id && ["user_id", names.user_id || "Person"], f.session_id && ["session_id", names.session_id || "One sign-in"],
    f.hospital_id && ["hospital_id", names.hospital_id || "Hospital"], f.q && ["q", `“${f.q}”`],
  ].filter(Boolean);
  const csv = () => api.download(`/admin/logs.csv?${key}`, "caremybit-activity.csv").catch((e) => alert(e.message));

  const rows = useMemo(() => items.map((l) => ({ ...l, d: describeAction(l.action) })), [items]);

  return (
    <>
      <PageTitle title="Activity log" />
      <p className="muted">Every action on CareMyBit, kept in full. Choose a way in, then narrow it down.
        {masked && " Patients are shown by initials and CareMyBit ID."}</p>

      <div className="lg-top">
        <div className="tabs lg-views" role="tablist">
          {[["day", "By day and hour"], ["person", "By person and sign-in"], ["hospital", "By hospital"]].map(([k, l]) => (
            <button key={k} role="tab" aria-selected={view === k} className={"tab" + (view === k ? " active" : "")} onClick={() => setView(k)}>{l}</button>
          ))}
        </div>
        <form className="lg-find" onSubmit={(e) => { e.preventDefault(); set("q", e.target.elements.q.value.trim()); }}>
          <Icon name="search" size={16} /><input name="q" placeholder="Action, e.g. login, prescription, consent" defaultValue={f.q} />
        </form>
      </div>

      {pills.length > 0 && (
        <div className="lg-pills">
          {pills.map(([k, l]) => <button key={k} onClick={() => set(k, null)}>{l} <Icon name="x" size={13} /></button>)}
          <button className="linkbtn" onClick={() => setF({ day: null, hour: null, user_id: null, session_id: null, hospital_id: null, q: "" })}>Clear all</button>
        </div>
      )}

      <div className="lg-grid">
        <aside className="card lg-side">
          {view === "day" && (<>
            <h3>Days</h3>
            {days.loading && !days.data ? <PageLoader /> : <Bars rows={days.data || []} picked={f.day && dayLabel(f.day)} empty="No activity in the last 35 days."
              label={(r) => dayLabel(r.day)} value={(r) => r.count} pick={(k, r) => set("day", k ? r.day : null)} />}
            {f.day && (<>
              <h3 className="section-gap-sm">Hours of {dayLabel(f.day)}</h3>
              {hours.data ? (
                <div className="lg-hours" role="group" aria-label="Entries per hour">
                  {hours.data.map((h) => {
                    const max = Math.max(1, ...hours.data.map((x) => x.count));
                    return (
                      <button key={h.hour} title={`${hh(h.hour)}: ${h.count}`} className={f.hour === h.hour ? "on" : ""} disabled={!h.count}
                        onClick={() => set("hour", f.hour === h.hour ? null : h.hour)}>
                        <span style={{ height: `${Math.max(2, (100 * h.count) / max)}%` }} /><small>{h.hour % 3 === 0 ? h.hour : ""}</small>
                      </button>
                    );
                  })}
                </div>
              ) : <PageLoader />}
            </>)}
          </>)}

          {view === "person" && (<>
            <h3>People</h3>
            <input className="lg-search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search by name or role" />
            {people.loading && !people.data ? <PageLoader /> : (
              <ul className="lg-people">
                {(people.data || []).map((p) => (
                  <li key={p.user_id}><button className={f.user_id === p.user_id ? "on" : ""} onClick={() => set("user_id", f.user_id === p.user_id ? null : p.user_id, p.name)}>
                    <b>{p.name}</b><small>{roleLabel(p.role)} · {p.count.toLocaleString()} {p.count === 1 ? "action" : "actions"} · last {time(p.last)}</small></button></li>
                ))}
                {!(people.data || []).length && <li className="muted small">Nobody found.</li>}
              </ul>
            )}
            {f.user_id && (<>
              <h3 className="section-gap-sm">Sign-ins of {names.user_id}</h3>
              {!sessions.data ? <PageLoader /> : (
                <ul className="lg-sessions">
                  {sessions.data.map((s) => (
                    <li key={s.session_id}><button className={f.session_id === s.session_id ? "on" : ""}
                      onClick={() => set("session_id", f.session_id === s.session_id ? null : s.session_id, `Sign-in ${time(s.start)}`)}>
                      <b>{time(s.start)}{s.end !== s.start ? ` – ${new Date(s.end).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}` : ""}</b>
                      <small>{[s.device, s.ip, `${s.count} ${s.count === 1 ? "action" : "actions"}`, s.signed_out && "signed out"].filter(Boolean).join(" · ")}</small>
                      {!s.exact && <small className="muted">Before sign-in ids: grouped by device and time</small>}
                    </button></li>
                  ))}
                  {!sessions.data.length && <li className="muted small">No sign-ins.</li>}
                </ul>
              )}
            </>)}
          </>)}

          {view === "hospital" && (<>
            <h3>Hospitals</h3>
            {hospitals.loading && !hospitals.data ? <PageLoader /> : (
              <ul className="lg-people">
                {(hospitals.data || []).map((h) => (
                  <li key={h.hospital_id}><button className={f.hospital_id === h.hospital_id ? "on" : ""} onClick={() => set("hospital_id", f.hospital_id === h.hospital_id ? null : h.hospital_id, h.name)}>
                    <b>{h.name}</b><small>{h.count.toLocaleString()} actions · {h.staff} staff · last {time(h.last)}</small></button></li>
                ))}
                {!(hospitals.data || []).length && <li className="muted small">No hospital activity.</li>}
              </ul>
            )}
            {f.hospital_id && <button className="btn ghost sm section-gap-sm" onClick={() => setView("person")}>See its staff one by one</button>}
          </>)}
        </aside>

        <section className="card lg-main">
          <div className="lg-head">
            <b>{total === null ? "…" : `${total.toLocaleString()} ${total === 1 ? "entry" : "entries"}`}</b>
            <button className="btn ghost sm" onClick={csv} disabled={!total}><Icon name="download" size={15} /> Download</button>
          </div>
          {total === 0 ? <p className="muted">Nothing matches.</p> : (
            <div className="lg-scroll"><table className="lg-table">
              <thead><tr><th>When</th><th>Who</th><th>What</th><th>Patient</th><th>Hospital</th><th>Device</th></tr></thead>
              <tbody>{rows.map((l) => (
                <tr key={l.id} className={`t-${l.d.tone}`}>
                  <td data-l="When" className="lg-when">{time(l.at)}</td>
                  <td data-l="Who">{l.user_id ? <button className="linkbtn" onClick={() => { set("user_id", l.user_id, l.actor || "Person"); setView("person"); }}>{l.actor || "Unknown"}</button> : "—"}
                    {l.role && <small className="muted block">{roleLabel(l.role)}</small>}</td>
                  <td data-l="What">{l.d.text}</td>
                  <td data-l="Patient">{l.patient || "—"}</td>
                  <td data-l="Hospital">{l.hospital_id ? <button className="linkbtn" onClick={() => set("hospital_id", l.hospital_id, l.hospital)}>{l.hospital}</button> : "—"}</td>
                  <td data-l="Device" className="small">{[l.device, l.ip].filter(Boolean).join(" · ") || "—"}
                    {l.session_id && <button className="linkbtn block" onClick={() => { set("user_id", l.user_id, l.actor || "Person"); setTimeout(() => set("session_id", l.session_id, `Sign-in of ${time(l.at)}`)); }}>This sign-in</button>}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
          {total > items.length && <button className="btn ghost section-gap-sm" disabled={loading} onClick={() => load(items.length)}>
            {loading ? "Loading…" : `Show ${Math.min(PAGE, total - items.length)} more (${(total - items.length).toLocaleString()} left)`}</button>}
        </section>
      </div>
    </>
  );
}
