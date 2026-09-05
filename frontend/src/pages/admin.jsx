import { useState } from "react";
import { api } from "../api";
import { useData } from "../hooks";
import { Badge, PageTitle, Empty } from "../components";

function Loading({ q }) { return q.loading ? <div className="card">Loading…</div> : q.error ? <div className="error">{q.error}</div> : null; }

export function AdminDashboard() {
  const q = useData("/admin/dashboard");
  if (q.loading || q.error) return <><PageTitle title="Regulatory Dashboard" /><Loading q={q} /></>;
  const d = q.data;
  return (
    <>
      <PageTitle title="Regulatory Dashboard" />
      <div className="grid">
        <div className="card"><div className="stat">{d.citizens}</div><div className="stat-label">Citizens</div></div>
        <div className="card"><div className="stat">{d.hospitals.approved}</div><div className="stat-label">Approved hospitals</div></div>
        <div className="card"><div className="stat" style={{ color: "var(--amber)" }}>{d.hospitals.pending}</div><div className="stat-label">Pending hospitals</div></div>
        <div className="card"><div className="stat">{d.doctors.approved}</div><div className="stat-label">Approved doctors</div></div>
        <div className="card"><div className="stat" style={{ color: "var(--amber)" }}>{d.doctors.pending}</div><div className="stat-label">Pending doctors</div></div>
        <div className="card"><div className="stat">{d.certificates_issued}</div><div className="stat-label">Certificates issued</div></div>
        <div className="card"><div className="stat">{d.verifications}</div><div className="stat-label">Verifications</div></div>
        <div className="card"><div className="stat" style={{ color: "var(--amber)" }}>{d.verifiers.pending}</div><div className="stat-label">Pending verifiers</div></div>
      </div>
    </>
  );
}

function ApprovalTable({ q, endpoint, columns, actions }) {
  const act = async (id, action) => { await api.post(`${endpoint}/${id}/action`, { action }); q.reload(); };
  return (
    <>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr>{columns.map((c) => <th key={c[0]}>{c[1]}</th>)}<th>Actions</th></tr></thead>
          <tbody>{q.data.map((row) => (
            <tr key={row.id}>
              {columns.map(([k]) => <td key={k}>{k === "status" ? <Badge status={row[k]} /> : (row[k] ?? "—")}</td>)}
              <td><div className="row" style={{ flexWrap: "nowrap" }}>
                {actions.map((a) => (
                  <button key={a} className={`btn ${a === "approve" ? "green" : a === "reject" || a === "suspend" ? "danger" : "ghost"}`}
                    style={{ padding: "5px 10px", fontSize: 12 }} onClick={() => act(row.id, a)}>{a}</button>
                ))}
              </div></td>
            </tr>
          ))}</tbody>
        </table></div>
      ) : <Empty />)}
    </>
  );
}

export function AdminHospitals() {
  const q = useData("/admin/hospitals");
  return (<><PageTitle title="Hospital Approvals" />
    <ApprovalTable q={q} endpoint="/admin/hospitals"
      columns={[["hospital_name","Hospital"],["registration_number","Reg."],["city","City"],["status","Status"]]}
      actions={["approve","reject","suspend"]} /></>);
}

export function AdminDoctors() {
  const q = useData("/admin/doctors");
  return (<><PageTitle title="Doctor Approvals" />
    <ApprovalTable q={q} endpoint="/admin/doctors"
      columns={[["first_name","First"],["last_name","Last"],["specialization","Specialization"],["registration_number","Reg."],["status","Status"]]}
      actions={["approve","reject","suspend"]} /></>);
}

export function AdminVerifiers() {
  const q = useData("/admin/verifiers");
  return (<><PageTitle title="Verifier Approvals" />
    <ApprovalTable q={q} endpoint="/admin/verifiers"
      columns={[["name","Organization"],["org_type","Type"],["email","Email"],["status","Status"]]}
      actions={["approve","reject","suspend"]} /></>);
}

export function AdminPermissions() {
  const q = useData("/admin/permissions");
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState("");
  const toggle = async (key, enabled) => {
    setBusy(key); setMsg("");
    try {
      await api.put(`/admin/permissions/${key}`, { enabled });
      setMsg(`${key} ${enabled ? "enabled" : "disabled"}.`);
      q.reload();
    } catch (e) { setMsg(e.message); }
    finally { setBusy(null); }
  };
  const groups = {};
  (q.data || []).forEach((f) => { (groups[f.module] ||= []).push(f); });
  return (
    <>
      <PageTitle title="Permissions" />
      <p className="muted">Enable or disable each feature per role. Disabled features are blocked for that role across the platform (admins are never affected).</p>
      {msg && <div className="success">{msg}</div>}
      <Loading q={q} />
      {Object.entries(groups).map(([module, feats]) => (
        <div className="card section-gap" key={module}>
          <h3>{module}</h3>
          <table>
            <thead><tr><th>Feature</th><th>Applies to roles</th><th style={{ textAlign: "right" }}>Status</th></tr></thead>
            <tbody>{feats.map((f) => (
              <tr key={f.key}>
                <td><b>{f.label}</b><div className="muted" style={{ fontSize: 12 }}>{f.key}</div></td>
                <td>{f.roles.map((r) => <span key={r} className="badge gray" style={{ marginRight: 4 }}>{r}</span>)}</td>
                <td style={{ textAlign: "right" }}>
                  <button
                    className={`btn ${f.enabled ? "green" : "ghost"}`}
                    disabled={busy === f.key}
                    onClick={() => toggle(f.key, !f.enabled)}
                    style={{ minWidth: 92 }}
                  >
                    {f.enabled ? "● ON" : "○ OFF"}
                  </button>
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      ))}
    </>
  );
}

export function AdminUsers() {
  const q = useData("/admin/users");
  const act = async (id, path) => { await api.post(`/admin/users/${id}/${path}`, {}); q.reload(); };
  return (
    <>
      <PageTitle title="User Management" />
      <Loading q={q} />
      {q.data && (
        <div className="card"><table>
          <thead><tr><th>Type</th><th>Email / Mobile</th><th>Status</th><th>Last login</th><th></th></tr></thead>
          <tbody>{q.data.map((u) => (
            <tr key={u.id}><td>{u.user_type}</td><td>{u.email || u.mobile || "—"}</td><td><Badge status={u.status} /></td>
              <td>{u.last_login ? new Date(u.last_login).toLocaleString() : "—"}</td>
              <td>{u.status === "suspended"
                ? <button className="btn green" style={{ padding: "5px 10px", fontSize: 12 }} onClick={() => act(u.id, "activate")}>activate</button>
                : <button className="btn danger" style={{ padding: "5px 10px", fontSize: 12 }} onClick={() => act(u.id, "suspend")}>suspend</button>}</td></tr>
          ))}</tbody>
        </table></div>
      )}
    </>
  );
}

export function AdminAudit() {
  const q = useData("/admin/audit");
  return (
    <>
      <PageTitle title="Audit Logs" />
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Action</th><th>Role</th><th>IP</th><th>When</th></tr></thead>
          <tbody>{q.data.map((l) => <tr key={l.id}><td>{l.action}</td><td>{l.actor_role || "—"}</td><td>{l.ip_address || "—"}</td><td>{new Date(l.created_date).toLocaleString()}</td></tr>)}</tbody>
        </table></div>
      ) : <Empty text="No audit entries." />)}
    </>
  );
}
