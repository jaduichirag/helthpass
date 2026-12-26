import { useEffect, useState } from "react";
import { Link, NavLink, useNavigate, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { usePref } from "./prefs";
import { api, getRefreshToken, onBusy, isActing, backToMyAccount } from "./api";
import { describeAction, roleLabel, when } from "./activity";
import { FIRST_STEPS } from "./guides";
import { HospitalSwitcher } from "./pages/operations";
import { OfflineBar } from "./offlinebar";
import { InstallButton } from "./install";
import { useSetup } from "./setup";
import { t, LANGS, lang, setLang } from "./i18n";
import * as offline from "./offline";

export function Badge({ status }) {
  const map = {
    active: "green", approved: "green", valid: "green", issued: "green", completed: "green", read: "gray",
    pending: "amber", scheduled: "amber", draft: "gray", unread: "blue", waiting: "amber", invited: "amber",
    admitted: "amber", discharged: "green", paid: "green", unpaid: "red", partly_paid: "amber", refunded: "gray", sent: "blue", seen: "green", closed: "gray", cancelled: "gray", no_show: "red",
    rejected: "red", suspended: "red", revoked: "red", expired: "red", invalid: "red", blacklisted: "red", inactive: "gray",
  };
  return <span className={`badge ${map[status] || "blue"}`}>{status}</span>;
}

const NAV = {
  citizen: [
    ["Overview", [["/dashboard", "Dashboard"], ["/history", "Medical history"], ["/documents", "Documents"], ["/bills", "Bills"]]],
    ["My records", [
      ["/diseases", "Conditions"], ["/prescriptions", "Prescriptions"], ["/surgeries", "Surgeries"],
      ["/reports", "Reports"], ["/vaccinations", "Vaccinations"], ["/certificates", "Certificates"],
    ]],
    ["Privacy & sharing", [
      ["/sharing", "Sharing"], ["/access-logs", "Access log"], ["/my-data", "My data"],
    ]],
    ["Account", [
      ["/profile", "Profile"], ["/family", "Family"], ["/emergency", "Emergency profile"], ["/notifications", "Notifications"],
      ["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"],
    ]],
  ],
  hospital_admin: [
    ["Patients", [["/h/dashboard", "Dashboard"], ["/h/appointments", "Queue & appointments"], ["/h/patients", "Find a patient"],
      ["/h/register-patient", "Register patient"], ["/h/access", "Patient access"]]],
    ["Care", [["/h/beds", "Beds & rooms"], ["/h/inpatients", "In-patients"], ["/h/referrals", "Referrals"]]],
    ["Billing", [["/h/billing", "Billing desk"], ["/h/billing/prices", "Price list"]]],
    ["Hospital", [["/h/setup", "Hospital setup"], ["/h/branding", "Logo & branding"], ["/h/staff", "Staff"], ["/h/departments", "Departments"], ["/h/note-formats", "Visit-note formats"], ["/h/tv-screens", "TV screens"], ["/h/record-keeping", "Record keeping"], ["/h/activity", "Activity"]]],
    ["Integration", [["/h/api-keys", "API keys"], ["/developers", "Developer docs"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  doctor: [
    ["Patients", [["/h/dashboard", "Dashboard"], ["/h/appointments", "My queue"], ["/h/patients", "Find a patient"],
      ["/h/register-patient", "Register patient"], ["/h/access", "Patient access"]]],
    ["Care", [["/h/beds", "Beds & rooms"], ["/h/inpatients", "In-patients"], ["/h/referrals", "Referrals"]]],
    ["Billing", [["/h/billing", "Billing desk"], ["/h/billing/prices", "Price list"]]],
    ["Hospital", [["/h/departments", "Departments"], ["/h/activity", "Activity"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  nurse: [
    ["Patients", [["/h/dashboard", "Dashboard"], ["/h/appointments", "Queue"], ["/h/patients", "Find a patient"], ["/h/access", "Patient access"]]],
    ["Care", [["/h/beds", "Beds & rooms"], ["/h/inpatients", "In-patients"], ["/h/referrals", "Referrals"]]],
    ["Billing", [["/h/billing", "Billing desk"], ["/h/billing/prices", "Price list"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  receptionist: [
    ["Front desk", [["/h/dashboard", "Dashboard"], ["/h/appointments", "Queue & appointments"], ["/h/patients", "Find a patient"],
      ["/h/register-patient", "Register patient"], ["/h/access", "Patient access"], ["/h/beds", "Beds & rooms"]]],
    ["Billing", [["/h/billing", "Billing desk"], ["/h/billing/prices", "Price list"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  verifier: [
    ["Verification", [["/v/verify", "Verify a certificate"], ["/v/requests", "Request access"], ["/v/history", "History"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  admin: [
    ["Overview", [["/a/dashboard", "Dashboard"], ["/a/audit", "Audit log"]]],
    ["Approvals", [["/a/hospitals", "Hospitals"], ["/a/doctors", "Doctors"], ["/a/verifiers", "Verifiers"]]],
    ["Platform", [["/a/users", "Users"], ["/a/support", "Patient support"], ["/a/permissions", "Permissions"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  government: [
    ["Oversight", [["/a/dashboard", "Dashboard"], ["/a/hospitals", "Hospitals"], ["/a/audit", "Audit log"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
};

// Menu items that depend on the hospital's setup: [feature, permission].
const NEEDS = {
  "/h/tv-screens": ["tv"], "/h/inpatients": ["inpatients"], "/h/beds": ["inpatients"], "/h/referrals": ["referrals"],
  "/h/note-formats": ["note_formats"], "/h/api-keys": ["api"], "/developers": ["api"],
  "/h/billing": ["billing", "billing.make"], "/h/billing/prices": ["billing", "billing.make"],
  "/h/register-patient": [null, "patients.register"],
};

export const ROLE_LABEL = {
  citizen: "Citizen", hospital_admin: "Hospital admin", doctor: "Doctor", nurse: "Nurse", receptionist: "Receptionist",
  verifier: "Verifier", admin: "Platform admin", government: "Government · read-only",
};

const PORTAL = {
  citizen: "My health", hospital_admin: "Hospital portal", doctor: "Hospital portal", nurse: "Hospital portal", receptionist: "Front desk",
  verifier: "Verifier portal", admin: "Admin console", government: "Oversight console",
};

// Sign out after this long without any activity: shorter for staff, who often
// share a desk computer.
export const IDLE_MINUTES = { citizen: 30 };
const STAFF_IDLE_MINUTES = 15;

function useIdleLogout(role, onIdle) {
  useEffect(() => {
    if (!role) return undefined;
    const limit = (IDLE_MINUTES[role] || STAFF_IDLE_MINUTES) * 60 * 1000;
    const KEY = "hp_last_active";
    const touch = () => localStorage.setItem(KEY, String(Date.now()));
    touch();
    const events = ["mousedown", "keydown", "touchstart", "scroll"];
    let last = 0;
    const onAct = () => { const n = Date.now(); if (n - last > 5000) { last = n; touch(); } };
    events.forEach((e) => window.addEventListener(e, onAct, { passive: true }));
    // Checked across tabs via localStorage, so activity in one tab keeps all alive.
    const timer = setInterval(() => {
      if (Date.now() - Number(localStorage.getItem(KEY) || 0) > limit) onIdle();
    }, 30000);
    return () => { events.forEach((e) => window.removeEventListener(e, onAct)); clearInterval(timer); };
  }, [role]);
}

function initials(name) {
  return (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
}

// The CareMyBit mark: a heart carrying a medical cross.
export function BrandMark({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <path d="M32 54S10 41 10 25a11 11 0 0 1 22-4 11 11 0 0 1 22 4c0 16-22 29-22 29z" fill="#fff" />
      <rect x="28.5" y="20" width="7" height="22" rx="3.5" fill="#1f9bc4" />
      <rect x="21" y="27.5" width="22" height="7" rx="3.5" fill="#1f9bc4" />
    </svg>
  );
}

export function Wordmark() {
  return <>Care<span className="wm-my">My</span>Bit</>;
}

export function Logo({ light }) {
  return (
    <Link to="/" className={`logo ${light ? "light" : ""}`} aria-label="CareMyBit home">
      <span className="logo-mark"><BrandMark size={19} /></span>
      <span><Wordmark /></span>
    </Link>
  );
}

export function LangPicker({ className = "" }) {
  return (
    <label className={`lang-pick ${className}`} title="Language / भाषा">
      <span className="sr-only">Language</span>
      <select value={lang()} onChange={(e) => { setLang(e.target.value); try { sessionStorage.setItem("cmb_lang_picked", "1"); } catch { /* ignore */ } }} aria-label="Language">
        {LANGS.map((l) => <option key={l.code} value={l.code}>{l.native}{l.code !== "en" ? ` · ${l.name}` : ""}</option>)}
      </select>
    </label>
  );
}

export function Layout({ children }) {
  const { session, logout } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => { setOpen(false); }, [loc.pathname]);
  const { has, can, setup } = useSetup();
  const brand = setup?.brand;
  const sections = (NAV[session?.role] || [])
    .map(([title, links]) => [title, links.filter(([to]) => {
      const [f, p] = NEEDS[to] || [];
      return (!f || has(f)) && (!p || can(p));
    })])
    .filter(([, links]) => links.length);
  const acting = isActing();
  const doLogout = async (reason) => {
    // In a family member's account, "log out" goes back to your own.
    if (acting && reason !== "idle") { await backToMyAccount(); return; }
    // Changes made offline and not yet sent: ask before throwing them away. An automatic
    // (idle) log-out keeps them, and they are sent after this user logs in again.
    const unsent = await offline.pendingCount();
    if (unsent && reason !== "idle" && !window.confirm(`${unsent} change${unsent > 1 ? "s" : ""} made offline ${unsent > 1 ? "haven't" : "hasn't"} been sent yet. Log out anyway and discard ${unsent > 1 ? "them" : "it"}?`)) return;
    await offline.forgetUser(session?.user_id, { changes: reason !== "idle" });
    try { await api.post("/auth/logout", { refresh_token: getRefreshToken() }); } catch {}
    logout();
    nav(reason === "idle" ? "/login?idle=1" : "/login");
  };
  useIdleLogout(session?.role, () => doLogout("idle"));
  useEffect(() => {
    if (session?.role !== "citizen") return undefined;
    offline.keepPatientReady();
    const on = () => offline.keepPatientReady(true);
    window.addEventListener("online", on);
    return () => window.removeEventListener("online", on);
  }, [session?.role, session?.user_id]);
  const name = session?.name || ROLE_LABEL[session?.role] || "Account";
  return (
    <div className={`app ${open ? "nav-open" : ""}`}>
      <aside className="sidebar">
        <div className="sidebar-head">
          <Logo />
          <div className="portal-name">{t(PORTAL[session?.role] || "")}</div>
          {brand && (
            <div className="side-brand" style={{ "--brand": brand.color }} title={brand.name}>
              {brand.logo ? <img src={brand.logo} alt="" /> : <span>{(brand.name || "H").split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase()}</span>}
              <b>{brand.name}</b>
            </div>
          )}
        </div>
        <nav className="sidebar-nav">
          {sections.map(([title, links]) => (
            <div key={title} className="navgroup">
              <div className="navsection">{t(title)}</div>
              {links.map(([to, label]) => (
                <NavLink key={to} to={to} end={to === "/h/billing"} className={({ isActive }) => "navlink" + (isActive ? " active" : "")}>
                  {t(label)}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
      </aside>
      <div className="scrim" onClick={() => setOpen(false)} />
      <div className="main">
        <header className="topbar">
          <button className="burger" aria-label={t("Open menu")} onClick={() => setOpen(true)}><span /><span /><span /></button>
          <div className="topbar-spacer" />
          {session?.role === "doctor" && <HospitalSwitcher />}
          <div className="user-chip">
            <span className="avatar">{initials(name)}</span>
            <span className="user-meta">
              <b>{name}</b>
              {(name !== ROLE_LABEL[session?.role] || session?.healthpass_id) && (
                <small>{name !== ROLE_LABEL[session?.role] ? t(ROLE_LABEL[session?.role]) : ""}{session?.healthpass_id ? ` · ${session.healthpass_id}` : ""}</small>
              )}
            </span>
          </div>
          <InstallButton />
          <button className="btn ghost" onClick={() => doLogout()}>{acting ? t("My account") : t("Log out")}</button>
        </header>
        {acting && (
          <div className="acting-bar" role="status">
            <span>{t("You are looking after {name}'s records.", { name: session?.name })}</span>
            <button type="button" className="linkbtn" onClick={() => backToMyAccount()}>{t("Back to my account")}</button>
          </div>
        )}
        <OfflineBar />
        <main className="content">{children}</main>
      </div>
    </div>
  );
}

export function Protected({ roles, children, bare = false }) {
  const { session } = useAuth();
  const loc = useLocation();
  if (!session) return <Navigate to="/login" state={{ from: loc }} replace />;
  if (roles && !roles.includes(session.role))
    return <Layout><div className="card">Your role ({session.role}) cannot access this page.</div></Layout>;
  return bare ? children : <Layout>{children}</Layout>;
}

export function PageTitle({ title, children }) {
  return (
    <div className="page-title">
      <h1 style={{ fontSize: 22 }}>{typeof title === "string" ? t(title) : title}</h1>
      <div className="row" style={{ flex: "0 0 auto" }}>{children}</div>
    </div>
  );
}

// Shown while a page's data is on its way. If the server is slow to answer (a free
// server that was asleep can take up to a minute), say so instead of looking stuck.
export function PageLoader({ text = "Loading…" }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => { const t = setTimeout(() => setSlow(true), 6000); return () => clearTimeout(t); }, []);
  return (
    <div className="page-loader" role="status" aria-live="polite">
      <span className="spinner" />
      <b>{text}</b>
      {slow && <span className="muted small">The server is waking up. The first load can take up to a minute; after that it's quick.</span>}
    </div>
  );
}

// A thin bar at the top while anything is loading or saving (only if it takes a moment).
export function BusyBar() {
  const [on, setOn] = useState(false);
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    let t, t2;
    const off = onBusy((n) => {
      clearTimeout(t); clearTimeout(t2);
      if (n > 0) { t = setTimeout(() => setOn(true), 350); t2 = setTimeout(() => setSlow(true), 6000); }
      else { setOn(false); setSlow(false); }
    });
    return () => { off(); clearTimeout(t); clearTimeout(t2); };
  }, []);
  return (<>
    {on && <div className="busy-bar" aria-hidden="true"><span /></div>}
    {slow && <div className="slow-toast" role="status"><span className="spinner sm" /> Still loading. The server is waking up; the first load can take up to a minute.</div>}
  </>);
}

export function Empty({ text }) {
  return <div className="list-empty">{typeof text === "string" ? t(text) : (text || t("Nothing here yet."))}</div>;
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


// A readable activity feed: who did what, to whom, and when.
// rows: [{ action, actor, role, patient, sub, at }]
export function ActivityFeed({ rows, empty, hideAccount = false }) {
  const [filter, setFilter] = useState(hideAccount ? "work" : "all");
  // Fold runs of the same person doing the same thing to the same patient within 10 minutes.
  const items = [];
  for (const r of rows) {
    const last = items[items.length - 1];
    if (last && last.action === r.action && last.actor === r.actor && last.patient === r.patient
        && Math.abs(new Date(last.at) - new Date(r.at)) < 10 * 60 * 1000) { last.times += 1; continue; }
    items.push({ ...r, times: 1, d: describeAction(r.action) });
  }
  const match = (i, k) => k === "all" || (k === "work" ? i.d.tone !== "account" : i.d.tone === k);
  const tabs = [...(hideAccount ? [["work", "Patient data"]] : []), ["all", "All"], ["view", "Viewed"], ["add", "Added"],
    ["share", "Sharing"], ["warn", "Alerts"], ["account", "Sign-ins & account"]]
    .filter(([k]) => k === "all" || k === "work" || items.some((i) => i.d.tone === k));
  const shown = items.filter((i) => match(i, filter));
  if (!rows.length) return <Empty text={empty} />;
  return (
    <div className="card feed">
      {tabs.length > 2 && (
        <div className="feed-tabs">
          {tabs.map(([k, label]) => (
            <button key={k} className={filter === k ? "on" : ""} onClick={() => setFilter(k)}>
              {label} <span>{items.filter((i) => match(i, k)).reduce((n, i) => n + i.times, 0)}</span>
            </button>
          ))}
        </div>
      )}
      {!shown.length && <div className="list-empty">Nothing here.</div>}
      <ul className="feed-list">
        {shown.map((r, i) => (
          <li key={i} className={`t-${r.d.tone}`}>
            <span className="feed-dot" />
            <div className="feed-main">
              <div>
                {r.actor && <b>{r.actor}</b>}
                {r.actor ? " · " : ""}{r.d.text}
                {r.patient && <> · <span className="feed-patient">{r.patient}</span></>}
                {r.times > 1 && <span className="feed-times">×{r.times}</span>}
              </div>
              <small>
                {[r.role && roleLabel(r.role), r.d.api && "via API", r.sub].filter(Boolean).join(" · ")}
              </small>
            </div>
            <time>{when(r.at)}</time>
          </li>
        ))}
      </ul>
    </div>
  );
}

// First-steps checklist on each dashboard. A step counts as done once it has
// been opened; the whole card can be hidden. Kept per user in this browser.
export function GettingStarted({ role, done: auto = {} }) {
  const { session } = useAuth();
  const steps = FIRST_STEPS[role] || [];
  const [state, save] = usePref("steps", {});
  const isDone = (id) => state[id] || auto[id];
  const done = steps.filter(([id]) => isDone(id)).length;
  if (!steps.length || state.hidden || done === steps.length) return null;
  return (
    <div className="card steps">
      <div className="card-head">
        <div>
          <h3>Get started</h3>
          <p className="muted">{done} of {steps.length} done · <Link to="/help">All guides</Link></p>
        </div>
        <button className="linkbtn" onClick={() => save({ ...state, hidden: true })}>Hide</button>
      </div>
      <div className="steps-bar"><span style={{ width: `${(done / steps.length) * 100}%` }} /></div>
      <ol className="steps-list">
        {steps.map(([id, title, hint, to], i) => (
          <li key={id} className={isDone(id) ? "done" : ""}>
            <span className="step-n">{isDone(id) ? "✓" : i + 1}</span>
            <Link to={to} onClick={() => save({ ...state, [id]: true })}>
              <b>{title}</b><small>{hint}</small>
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}