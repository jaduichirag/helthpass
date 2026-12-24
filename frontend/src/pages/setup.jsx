// Hospital setup (hospital admin): pick a template for the hospital's size, turn
// features on or off, and tick what doctors, nurses and reception may do.
import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useData } from "../hooks";
import { PageTitle, PageLoader } from "../components";
import { setSetup } from "../setup";

const ROLES = [["doctor", "Doctor"], ["nurse", "Nurse"], ["receptionist", "Reception"]];
const ICON = { solo: "🩺", clinic: "🩺🧾", small: "🏥", full: "🏨" };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const norm = (perms, keys) => Object.fromEntries(ROLES.map(([r]) => [r, keys.filter((k) => (perms[r] || []).includes(k))]));

export function HospitalSetup() {
  const q = useData("/hospitals/setup");
  const [draft, setDraft] = useState(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (q.data && !draft) setDraft({ features: q.data.features, perms: q.data.perms }); }, [q.data, draft]);
  const cat = q.data?.catalog;
  const keys = cat ? cat.perms.map((p) => p.key) : [];
  // Which template the draft matches exactly (otherwise "custom").
  const matches = useMemo(() => {
    if (!cat || !draft) return null;
    const t = cat.templates.find((t) => same(t.features, draft.features) && same(norm(t.perms, keys), norm(draft.perms, keys)));
    return t ? t.key : "custom";
  }, [cat, draft]); // eslint-disable-line react-hooks/exhaustive-deps
  if (q.loading && !q.data) return <><PageTitle title="Hospital setup" /><PageLoader /></>;
  if (q.error) return <><PageTitle title="Hospital setup" /><div className="error">{q.error}</div></>;
  if (!draft) return null;
  const dirty = !same(draft.features, q.data.features) || !same(norm(draft.perms, keys), norm(q.data.perms, keys));
  const pick = (t) => { setDraft({ features: { ...t.features }, perms: norm(t.perms, keys) }); setMsg(""); };
  const toggleFeature = (k) => setDraft({ ...draft, features: { ...draft.features, [k]: !draft.features[k] } });
  const togglePerm = (r, k) => {
    const list = draft.perms[r] || [];
    setDraft({ ...draft, perms: { ...draft.perms, [r]: list.includes(k) ? list.filter((x) => x !== k) : [...list, k] } });
  };
  const save = async () => {
    setErr(""); setMsg(""); setBusy(true);
    try {
      const r = await api.put("/hospitals/setup", { template: matches, features: draft.features, perms: draft.perms });
      q.setData(r); setDraft({ features: r.features, perms: r.perms }); setSetup(r);
      setMsg("Saved. Everyone's menus change the next time their page loads.");
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  const tplLabel = (k) => cat.templates.find((t) => t.key === k)?.label || "Custom";
  return (
    <>
      <PageTitle title="Hospital setup" />
      <p className="muted" style={{ marginTop: -6 }}>Make CareMyBit fit your hospital: a one-doctor clinic sees only what it uses, a big hospital splits the work between staff.</p>

      <div className="card section-gap-sm">
        <h3>1. Start from a template</h3>
        <p className="muted small">Pick the one closest to your hospital, then change anything below.</p>
        <div className="tpl-grid">
          {cat.templates.map((t) => (
            <button key={t.key} type="button" className={`tpl ${matches === t.key ? "on" : ""}`} onClick={() => pick(t)} aria-pressed={matches === t.key}>
              <span className="tpl-icon" aria-hidden>{ICON[t.key]}</span>
              <b>{t.label}</b><small className="tpl-who">{t.who}</small>
              <span className="tpl-about">{t.about}</span>
            </button>
          ))}
        </div>
        {matches === "custom" && <p className="small muted">Your own mix (no template matches exactly).</p>}
      </div>

      <div className="card section-gap-sm">
        <h3>2. Features</h3>
        <p className="muted small">A feature that is off disappears from everyone's menu.</p>
        <ul className="switch-list">
          {cat.features.map((f) => (
            <li key={f.key}>
              <div><b>{f.label}</b><small>{f.about}</small></div>
              <label className="switch"><input type="checkbox" checked={!!draft.features[f.key]} onChange={() => toggleFeature(f.key)} aria-label={f.label} /><span /></label>
            </li>
          ))}
        </ul>
      </div>

      <div className="card section-gap-sm table-card">
        <h3>3. Who can do what</h3>
        <p className="muted small" style={{ padding: "0 18px" }}>The hospital admin can always do everything here.</p>
        <table className="perm-table">
          <thead><tr><th>What</th>{ROLES.map(([r, l]) => <th key={r} className="c">{l}</th>)}</tr></thead>
          <tbody>
            {cat.perms.map((p) => {
              const off = p.feature && !draft.features[p.feature];
              return (
                <tr key={p.key} className={off ? "off" : ""}>
                  <td>{p.label}{off && <small>{cat.features.find((f) => f.key === p.feature)?.label} is off</small>}</td>
                  {ROLES.map(([r, l]) => (
                    <td key={r} className="c"><input type="checkbox" disabled={off} checked={!off && (draft.perms[r] || []).includes(p.key)}
                      onChange={() => togglePerm(r, p.key)} aria-label={`${l}: ${p.label}`} /></td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="card section-gap-sm">
        <h3>🔒 Always the same, for patients' safety</h3>
        <ul className="locked-list">{cat.locked.map((x) => <li key={x.what}><b>{x.what}</b><span>{x.who}</span></li>)}</ul>
      </div>

      <div className="save-bar">
        <span className="muted small">{dirty ? `Not saved yet · ${tplLabel(matches)}` : `Current setup: ${tplLabel(q.data.template === "custom" ? "custom" : matches)}`}</span>
        {msg && <span className="ok-text small">{msg}</span>}
        {err && <span className="danger-text small">{err}</span>}
        <button className="btn" disabled={!dirty || busy} onClick={save}>Save setup</button>
      </div>
    </>
  );
}
