import { NavLink, useNavigate, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { api } from "./api";

export function Badge({ status }) {
  const map = {
    active: "green", approved: "green", valid: "green", issued: "green", completed: "green", read: "gray",
    pending: "amber", scheduled: "amber", draft: "gray", unread: "blue",
    rejected: "red", suspended: "red", revoked: "red", expired: "red", invalid: "red", blacklisted: "red", inactive: "gray",
  };
  return <span className={`badge ${map[status] || "blue"}`}>{status}</span>;
}

const NAV = {
  citizen: [
    ["Overview", [["/dashboard", "Dashboard"], ["/profile", "Profile"], ["/history", "Medical History"]]],
    ["Medical records", [
      ["/diseases", "Diseases"], ["/prescriptions", "Prescriptions"], ["/surgeries", "Surgeries"],
      ["/reports", "Reports"], ["/vaccinations", "Vaccinations"], ["/certificates", "Certificates"],
      ["/documents", "Documents"],
    ]],
    ["Sharing & safety", [
      ["/family", "Family"], ["/hospital-access", "Hospital Access"], ["/emergency", "Emergency Profile"], ["/consent", "Consent"],
      ["/requests", "Verification Requests"], ["/notifications", "Notifications"], ["/access-logs", "Access Logs"],
    ]],
  ],
  hospital_admin: [
    ["Hospital", [["/h/dashboard", "Dashboard"], ["/h/patients", "Patient Search"], ["/h/register-patient", "Register Patient"], ["/h/activity", "Activity"]]],
    ["Management", [["/h/doctors", "Doctors"], ["/h/departments", "Departments"], ["/h/appointments", "Appointments"]]],
    ["Integration", [["/h/access", "Patient Access"], ["/h/api-keys", "API Keys"], ["/developers", "Developer Docs"]]],
  ],
  doctor: [
    ["Hospital", [["/h/dashboard", "Dashboard"], ["/h/patients", "Patient Search"], ["/h/register-patient", "Register Patient"], ["/h/activity", "Activity"]]],
    ["Management", [["/h/departments", "Departments"], ["/h/appointments", "Appointments"], ["/h/access", "Patient Access"]]],
  ],
  verifier: [
    ["Verification", [["/v/verify", "Verify"], ["/v/requests", "Request Access"], ["/v/history", "History"]]],
  ],
  admin: [
    ["Regulatory", [["/a/dashboard", "Dashboard"], ["/a/hospitals", "Hospitals"], ["/a/doctors", "Doctors"],
      ["/a/verifiers", "Verifiers"], ["/a/permissions", "Permissions"], ["/a/users", "Users"], ["/a/audit", "Audit Logs"]]],
  ],
  government: [
    ["Regulatory", [["/a/dashboard", "Dashboard"], ["/a/hospitals", "Hospitals"], ["/a/audit", "Audit Logs"]]],
  ],
};

export function Layout({ children }) {
  const { session, logout } = useAuth();
  const nav = useNavigate();
  const sections = NAV[session?.role] || [];
  const doLogout = async () => {
    try { await api.post("/auth/logout", {}); } catch {}
    logout();
    nav("/login");
  };
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">HealthPass<small>One Person. One Medical Identity.</small></div>
        {sections.map(([title, links]) => (
          <div key={title}>
            <div className="navsection">{title}</div>
            {links.map(([to, label]) => (
              <NavLink key={to} to={to} className={({ isActive }) => "navlink" + (isActive ? " active" : "")}>
                {label}
              </NavLink>
            ))}
          </div>
        ))}
        <div style={{ flex: 1 }} />
        <NavLink to="/verify" className="navlink">Public QR Verify</NavLink>
      </aside>
      <div className="main">
        <div className="topbar">
          <div className="who">
            Signed in as <b>{session?.name || session?.role}</b>
            {session?.healthpass_id ? ` · ${session.healthpass_id}` : ""}
            <span className="badge blue" style={{ marginLeft: 8 }}>{session?.role}</span>
          </div>
          <button className="btn ghost" onClick={doLogout}>Log out</button>
        </div>
        <div className="content">{children}</div>
      </div>
    </div>
  );
}

export function Protected({ roles, children }) {
  const { session } = useAuth();
  const loc = useLocation();
  if (!session) return <Navigate to="/login" state={{ from: loc }} replace />;
  if (roles && !roles.includes(session.role))
    return <Layout><div className="card">Your role ({session.role}) cannot access this page.</div></Layout>;
  return <Layout>{children}</Layout>;
}

export function PageTitle({ title, children }) {
  return (
    <div className="page-title">
      <h1 style={{ fontSize: 22 }}>{title}</h1>
      <div className="row" style={{ flex: "0 0 auto" }}>{children}</div>
    </div>
  );
}

export function Empty({ text }) {
  return <div className="list-empty">{text || "Nothing here yet."}</div>;
}

export function Modal({ title, onClose, children }) {
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="page-title"><h2 style={{ fontSize: 18 }}>{title}</h2>
          <button className="btn ghost" onClick={onClose}>✕</button></div>
        {children}
      </div>
    </div>
  );
}
