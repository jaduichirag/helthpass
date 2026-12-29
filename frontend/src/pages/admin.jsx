import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { Badge, PageTitle, Empty, ActivityFeed, GettingStarted, PageLoader } from "../components";

function Loading({ q }) { return q.loading ? <PageLoader /> : q.error ? <div className="error">{q.error}</div> : null; }

function EmailCheck() {
  const q = useData("/admin/email");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  if (!q.data) return null;
  const test = async () => {
    setBusy(true); setMsg("");
    try { const r = await api.post("/admin/email/test", {}); setMsg(r.sent ? `Test email sent to ${r.to}. Check the inbox (and spam).` : "The email service refused the email. Check the key and the sender address in Render, then look at the server log."); }
    catch (e) { setMsg(e.message); } finally { setBusy(false); }
  };
  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <h3>Email service</h3>
      {q.data.ready
        ? <p className="small">Sending with <b>{q.data.provider === "brevo" ? "Brevo" : "Resend"}</b> from <b>{q.data.from}</b>.</p>
        : <p className="small">Not set up: emails are only written to the server log. Add BREVO_API_KEY (or RESEND_API_KEY) and EMAIL_FROM to the API service in Render.</p>}
      {q.data.ready && <button className="btn ghost sm" disabled={busy} onClick={test}>Send me a test email</button>}
      {msg && <p className="small">{msg}</p>}
    </div>
  );
}

export function AdminDashboard() {
  const { session } = useAuth();
  const q = useData("/admin/dashboard");
  if (q.loading || q.error) return <><PageTitle title="Regulatory Dashboard" /><Loading q={q} /></>;
  const d = q.data;
  return (
    <>
      <PageTitle title={session?.role === "admin" ? "Admin dashboard" : "Regulatory dashboard"} />
      <GettingStarted role={session?.role} />
      {session?.role === "admin" && <EmailCheck />}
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
  const { session } = useAuth();
  const readOnly = session?.role !== "admin";
  const [err, setErr] = useState("");
  const act = async (id, action) => {
    setErr("");
    try { await api.post(`${endpoint}/${id}/action`, { action }); q.reload(); } catch (e) { setErr(e.message); }
  };
  return (
    <>
      {readOnly && <div className="alert-strip soft"><div>You have <b>read-only</b> access. Approvals are made by the platform admin.</div></div>}
      {err && <div className="error">{err}</div>}
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr>{columns.map((c) => <th key={c[0]}>{c[1]}</th>)}{!readOnly && <th>Actions</th>}</tr></thead>
          <tbody>{q.data.map((row) => (
            <tr key={row.id}>
              {columns.map(([k]) => <td key={k}>{k === "status" ? <Badge status={row[k]} /> : (row[k] ?? "—")}</td>)}
              {!readOnly && <td><div className="row tight" style={{ flexWrap: "nowrap" }}>
                {actions.filter((a) => !(a === "approve" && row.status === "approved")
                  && !(a === "suspend" && row.status === "suspended") && !(a === "reject" && row.status === "rejected")).map((a) => (
                  <button key={a} className={`btn ${a === "approve" ? "green" : "ghost"}`}
                    style={{ padding: "5px 12px", fontSize: 12.5, textTransform: "capitalize" }} onClick={() => act(row.id, a)}>{a}</button>
                ))}
              </div></td>}
            </tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="Nothing waiting for review." />)}
    </>
  );
}

export function AdminHospitals() {
  const q = useData("/admin/hospitals");
  return (<><PageTitle title="Hospitals" />
    <ApprovalTable q={q} endpoint="/admin/hospitals"
      columns={[["hospital_name","Hospital"],["registration_number","Reg."],["city","City"],["status","Status"]]}
      actions={["approve","reject","suspend"]} /></>);
}

export function AdminDoctors() {
  const q = useData("/admin/doctors");
  return (<><PageTitle title="Doctors" />
    <ApprovalTable q={q} endpoint="/admin/doctors"
      columns={[["first_name","First"],["last_name","Last"],["specialization","Specialization"],["registration_number","Reg."],["status","Status"]]}
      actions={["approve","reject","suspend"]} /></>);
}

export function AdminVerifiers() {
  const q = useData("/admin/verifiers");
  return (<><PageTitle title="Verifiers" />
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
      <PageTitle title="Audit log" />
      <p className="muted">The latest 300 actions across the platform: who did what, to which patient, and from where.</p>
      <Loading q={q} />
      {q.data && (
        <ActivityFeed
          hideAccount
          empty="No audit entries yet."
          rows={q.data.map((l) => ({ action: l.action, actor: l.actor_name, role: l.actor_role, patient: l.target_name, sub: l.ip_address, at: l.created_date }))}
        />
      )}
    </>
  );
}
