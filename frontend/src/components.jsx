import { useEffect, useRef, useState } from "react";
import { Link, NavLink, useNavigate, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { usePref } from "./prefs";
import { api, getRefreshToken, onBusy, isActing, backToMyAccount } from "./api";
import { describeAction, roleLabel, when } from "./activity";
import { FIRST_STEPS } from "./guides";
import { HospitalSwitcher } from "./pages/operations";
import { useInsurer } from "./pages/insurance";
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
      ["/h/register-patient", "Register patient"], ["/h/access", "Patient access"], ["/h/approvals", "Approvals"]]],
    ["Care", [["/h/beds", "Beds & rooms"], ["/h/inpatients", "In-patients"], ["/h/referrals", "Referrals"]]],
    ["Billing", [["/h/billing", "Billing desk"], ["/h/insurance", "Insurance desk"], ["/h/billing/prices", "Price list"]]],
    ["Hospital", [["/h/setup", "Hospital setup"], ["/h/branding", "Logo & branding"], ["/h/staff", "Staff"], ["/h/departments", "Departments"], ["/h/note-formats", "Visit-note formats"], ["/h/tv-screens", "TV screens"], ["/h/record-keeping", "Record keeping"], ["/h/activity", "Activity"]]],
    ["Integration", [["/h/import", "Bring in old records"], ["/h/api-keys", "API keys"], ["/developers", "Developer docs"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  doctor: [
    ["Patients", [["/h/dashboard", "Dashboard"], ["/h/appointments", "My queue"], ["/h/patients", "Find a patient"],
      ["/h/register-patient", "Register patient"], ["/h/access", "Patient access"], ["/h/approvals", "Approvals"]]],
    ["Care", [["/h/beds", "Beds & rooms"], ["/h/inpatients", "In-patients"], ["/h/referrals", "Referrals"]]],
    ["Billing", [["/h/billing", "Billing desk"], ["/h/insurance", "Insurance desk"], ["/h/billing/prices", "Price list"]]],
    ["Hospital", [["/h/departments", "Departments"], ["/h/activity", "Activity"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  nurse: [
    ["Patients", [["/h/dashboard", "Dashboard"], ["/h/appointments", "Queue"], ["/h/patients", "Find a patient"], ["/h/access", "Patient access"], ["/h/approvals", "Approvals"]]],
    ["Care", [["/h/beds", "Beds & rooms"], ["/h/inpatients", "In-patients"], ["/h/referrals", "Referrals"]]],
    ["Billing", [["/h/billing", "Billing desk"], ["/h/insurance", "Insurance desk"], ["/h/billing/prices", "Price list"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  receptionist: [
    ["Front desk", [["/h/dashboard", "Dashboard"], ["/h/appointments", "Queue & appointments"], ["/h/patients", "Find a patient"],
      ["/h/register-patient", "Register patient"], ["/h/access", "Patient access"], ["/h/approvals", "Approvals"], ["/h/beds", "Beds & rooms"]]],
    ["Billing", [["/h/billing", "Billing desk"], ["/h/insurance", "Insurance desk"], ["/h/billing/prices", "Price list"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  verifier: [
    ["Insurance", [["/v/claims", "Claims"], ["/v/hospitals", "Cashless hospitals"]]],
    ["Verification", [["/v/verify", "Verify a certificate"], ["/v/requests", "Request access"], ["/v/history", "History"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  admin: [
    ["Overview", [["/a/dashboard", "Dashboard"], ["/a/audit", "Activity log"]]],
    ["Approvals", [["/a/hospitals", "Hospitals"], ["/a/doctors", "Doctors"], ["/a/verifiers", "Verifiers"]]],
    ["Platform", [["/a/users", "Users"], ["/a/support", "Patient support"], ["/a/permissions", "Permissions"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
  government: [
    ["Oversight", [["/a/dashboard", "Dashboard"], ["/a/hospitals", "Hospitals"], ["/a/audit", "Activity log"]]],
    ["Account", [["/settings", "Settings"], ["/security", "Security"], ["/help", "Help"]]],
  ],
};


// Line icons for the menu, top bar and phone tab bar.
const ICON = {
  home: "M3 11 12 4l9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  records: "M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6",
  family: "M9 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM17 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM3 20c0-3.3 2.7-6 6-6s6 2.7 6 6M15.5 16c2.5-.6 5.5.8 5.5 4",
  shield: "M12 3 4 6v6c0 4.5 3.4 8 8 9 4.6-1 8-4.5 8-9V6zM9 12l2 2 4-4",
  bill: "M3 7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18M7 15h4",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 13a7.6 7.6 0 0 0 0-2l2-1.5-2-3.5-2.4 1a7 7 0 0 0-1.7-1L15 3.5h-4L10.7 6a7 7 0 0 0-1.7 1l-2.4-1-2 3.5 2 1.5a7.6 7.6 0 0 0 0 2l-2 1.5 2 3.5 2.4-1a7 7 0 0 0 1.7 1l.3 2.5h4l.3-2.5a7 7 0 0 0 1.7-1l2.4 1 2-3.5z",
  bell: "M6 16v-5a6 6 0 1 1 12 0v5l2 2H4zM10 21h4",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  card: "M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M8 12h8",
  menu: "M4 6h16M4 12h16M4 18h16",
  heart: "M12 21s-7-4.5-9.3-9A5 5 0 0 1 12 6a5 5 0 0 1 9.3 6c-2.3 4.5-9.3 9-9.3 9z",
  logout: "M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 17l5-5-5-5M15 12H4",
  patients: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  care: "M3 12h4l3-8 4 16 3-8h4",
  building: "M4 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16M16 9h2a2 2 0 0 1 2 2v10M8 7h4M8 11h4M8 15h4M2 21h20",
  plug: "M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4",
  check: "M20 6 9 17l-5-5",
  chart: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  pill: "M10.5 20.5a4.95 4.95 0 0 1-7-7l6-6a4.95 4.95 0 0 1 7 7zM8.5 8.5l7 7",
  syringe: "M18 2l4 4M15 5l4 4M4 20l3-3M7 17l-2-2 9-9 4 4-9 9zM10 10l2 2",
  flask: "M9 3h6M10 3v6L4.5 18.5A2 2 0 0 0 6.2 21.5h11.6a2 2 0 0 0 1.7-3L14 9V3M7 15h10",
  scan: "M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M7 12h10M12 7v10",
  cert: "M12 15a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM8.5 14 7 22l5-3 5 3-1.5-8",
  visit: "M5 3v6a5 5 0 0 0 10 0V3M5 3H3M15 3h2M10 14v2a5 5 0 0 0 10 0v-3M20 13a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  calendar: "M3 7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18M8 3v4M16 3v4",
  plus: "M12 5v14M5 12h14",
  share: "M4 12v7a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-7M12 3v13M7 8l5-5 5 5",
  download: "M12 3v12M7 10l5 5 5-5M5 21h14",
  alert: "M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  noon: "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v3M12 20v3M1 12h3M20 12h3",
  moon: "M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z",
  bed: "M3 18V6M3 13h18v5M21 13v-2a3 3 0 0 0-3-3h-7v5M7 11a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z",
  chevron: "M9 6l6 6-6 6",
  globe: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3.6 9h16.8M3.6 15h16.8M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18",
  lock: "M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4",
  help: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01",
  x: "M18 6L6 18M6 6l12 12",
  back: "M15 18l-6-6 6-6",
  warn: "M12 9v4M12 17h.01M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  repeat: "M17 1l4 4-4 4M3 11V9a4 4 0 0 1 4-4h14M7 23l-4-4 4-4M21 13v2a4 4 0 0 1-4 4H3",
  undo: "M9 14L4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11",
  user: "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  qr: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h3v3h-3zM20 14v.01M14 20h.01M17 17h4v4h-4",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  print: "M6 9V3h12v6M6 18H4a1 1 0 0 1-1-1v-6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v6a1 1 0 0 1-1 1h-2M6 14h12v7H6z",
};
export function Icon({ name, size = 18, stroke = 2 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={stroke}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="ico"><path d={ICON[name] || ICON.records} /></svg>
  );
}
const SECTION_ICON = { Patients: "patients", "Front desk": "patients", Care: "care", Billing: "bill", Hospital: "building",
  Integration: "plug", Account: "gear", Verification: "check", Insurance: "shield", Overview: "chart", Approvals: "check", Platform: "building", Oversight: "chart" };

// Patients get six sections; the pages inside a section open under it.
const CITIZEN_MENU = [
  { to: "/dashboard", label: "Home", icon: "home" },
  { to: "/history", label: "Records", icon: "records", also: ["/documents", "/diseases", "/prescriptions", "/surgeries", "/reports",
    "/vaccinations", "/certificates", "/bills", "/scans"] },
  { to: "/family", label: "Family", icon: "family", badge: "family" },
  { to: "/profile", label: "Me", icon: "user", also: ["/account", "/sharing", "/access-logs", "/insurance", "/emergency", "/security", "/settings", "/my-data", "/help", "/notifications"] },
];
// Staff see five places; everything else sits under "More".
const HOSPITAL_ROLES = ["hospital_admin", "doctor", "nurse", "receptionist"];
const STAFF_MAIN = [
  { to: "/h/dashboard", label: "Today", icon: "home", also: ["/h/appointments"] },
  { to: "/h/patients", label: "Patients", icon: "patients", also: ["/h/register-patient", "/h/access"] },
  { to: "/h/beds", label: "Beds", icon: "bed", also: ["/h/inpatients"] },
  { to: "/h/billing", label: "Billing", icon: "bill", also: ["/h/insurance", "/h/billing/prices"] },
];
function staffPlaces(role, sections) {
  const all = sections.flatMap(([title, links]) => links.map(([to, label]) => ({ to, label, section: title })));
  let main;
  if (HOSPITAL_ROLES.includes(role)) {
    main = STAFF_MAIN.filter((m) => all.some((l) => l.to === m.to));
    // Billing off but the insurance desk on: the Billing place opens the insurance desk.
    if (!main.some((m) => m.to === "/h/billing") && all.some((l) => l.to === "/h/insurance"))
      main.push({ to: "/h/insurance", label: "Billing", icon: "bill" });
  } else {
    const work = all.filter((l) => l.section !== "Account");
    main = (work.length <= 5 ? work : work.slice(0, 4)).map((l) => ({ to: l.to, label: l.label, icon: SECTION_ICON[l.section] || "records" }));
  }
  const covered = new Set(main.flatMap((m) => [m.to, ...(m.also || [])]));
  const more = sections.map(([title, links]) => [title, links.filter(([to]) => !covered.has(to))]).filter(([, l]) => l.length);
  return { main, more };
}

// The "More" button in the staff top bar: the rarer pages, grouped.
function StaffMore({ more, path }) {
  const [open, setOpen] = useState(false);
  useEffect(() => { setOpen(false); }, [path]);
  if (!more.length) return null;
  const on = more.some(([, links]) => links.some(([to]) => path === to || path.startsWith(to + "/")));
  return (
    <div className="menu-wrap">
      <button type="button" className={"snav" + (on ? " on" : "")} aria-expanded={open} onClick={() => setOpen(!open)}>
        {t("More")}<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {open && (<>
        <div className="menu-scrim" onClick={() => setOpen(false)} />
        <div className="snav-more" role="menu">
          {more.map(([title, links]) => (
            <div key={title} className="snav-group">
              <div className="snav-head"><Icon name={SECTION_ICON[title] || "records"} size={15} />{t(title)}</div>
              {links.map(([to, label]) => <Link key={to} role="menuitem" to={to} className={path === to ? "on" : ""}>{t(label)}{to === "/h/approvals" && <WaitingCount />}</Link>)}
            </div>
          ))}
        </div>
      </>)}
    </div>
  );
}

// Pages the top search can jump to.
const SEARCH_PAGES = [["/dashboard", "Home"], ["/history", "Records"], ["/history?type=Prescriptions", "Prescriptions"],
  ["/history?type=Reports", "Reports"], ["/history?type=Scans", "Scans"], ["/history?type=Certificates", "Certificates"],
  ["/history?type=Vaccinations", "Vaccinations"], ["/history?type=Conditions", "Conditions"], ["/history?type=Bills", "Bills"],
  ["/family", "Family"], ["/insurance", "Insurance"], ["/insurance?tab=hospitals", "Cashless hospitals"], ["/insurance?tab=claims", "Insurance claims"], ["/sharing", "Sharing"], ["/sharing?share=1", "Share with a doctor"], ["/access-logs", "Access log"],
  ["/profile", "Profile"], ["/emergency", "Emergency profile"], ["/security", "Security"], ["/settings", "Settings"],
  ["/my-data", "My data"], ["/notifications", "Notifications"], ["/help", "Help"]];
// The Account pages, shown as tabs at the top of each.
export const ACCOUNT_TABS = [["/profile", "Profile"], ["/sharing", "Sharing"], ["/insurance", "Insurance"], ["/emergency", "Emergency profile"], ["/security", "Security"],
  ["/settings", "Language and settings"], ["/my-data", "My data"], ["/help", "Help"]];
const inMenu = (m, path) => [m.to, ...(m.also || [])].some((to) => path === to || path.startsWith(to + "/"));

// Unread notifications and missed family doses, for the bell and the Family badge.
// Kept for a minute so moving between pages doesn't ask the server each time.
let counts = { at: 0, data: null, user: null };
function useCounts(session) {
  const [c, setC] = useState(counts.user === session?.user_id ? counts.data : null);
  useEffect(() => {
    if (session?.role !== "citizen") return undefined;
    let live = true;
    const load = async (force) => {
      if (!force && counts.user === session.user_id && Date.now() - counts.at < 60000) { setC(counts.data); return; }
      try {
        const [n, m] = await Promise.all([api.get("/citizens/notifications"), api.get("/family/care/medicines").catch(() => null)]);
        const data = { unread: n.filter((x) => x.status === "unread").length,
          family: (m?.people || []).filter((p) => p.relation !== "You").reduce((k, p) => k + p.today.filter((d) => d.status === "missed").length, 0) };
        counts = { at: Date.now(), data, user: session.user_id };
        if (live) setC(data);
      } catch { /* the bell just shows no count */ }
    };
    load(false);
    const on = () => load(true);
    window.addEventListener("cmb:counts", on);
    return () => { live = false; window.removeEventListener("cmb:counts", on); };
  }, [session?.user_id]);
  return c || {};
}
export const refreshCounts = () => { counts.at = 0; window.dispatchEvent(new Event("cmb:counts")); };

// Search in the top bar: jumps to a page, or searches the patient's records.
function TopSearch() {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  const pages = SEARCH_PAGES;
  const s = q.trim().toLowerCase();
  const hits = s ? pages.filter(([, l]) => t(l).toLowerCase().includes(s) || l.toLowerCase().includes(s)).slice(0, 5) : [];
  const go = (to) => { setQ(""); setOpen(false); nav(to); };
  useEffect(() => {
    const key = (e) => { if (e.key === "/" && !/input|textarea|select/i.test(document.activeElement?.tagName)) { e.preventDefault(); document.getElementById("top-search")?.focus(); } };
    window.addEventListener("keydown", key); return () => window.removeEventListener("keydown", key);
  }, []);
  return (
    <form className="top-search" role="search" onSubmit={(e) => { e.preventDefault(); if (s) go(hits.length && !/\s/.test(s) && hits[0][1].toLowerCase().startsWith(s) ? hits[0][0] : `/history?q=${encodeURIComponent(q.trim())}`); }}>
      <Icon name="search" />
      <input id="top-search" value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} placeholder={t("Search records, medicines, doctors…")} aria-label={t("Search")} autoComplete="off" />
      <kbd>/</kbd>
      {open && s && (
        <div className="top-search-menu">
          {hits.map(([to, l]) => <button type="button" key={to} onMouseDown={() => go(to)}><Icon name="records" size={16} />{t(l)}</button>)}
          <button type="button" onMouseDown={() => go(`/history?q=${encodeURIComponent(q.trim())}`)}><Icon name="search" size={16} />{t("Search my records for “{q}”", { q: q.trim() })}</button>
        </div>
      )}
    </form>
  );
}

// Menu items that depend on the hospital's setup: [feature, permission].
const NEEDS = {
  "/h/tv-screens": ["tv"], "/h/inpatients": ["inpatients"], "/h/beds": ["inpatients"], "/h/referrals": ["referrals"],
  "/h/note-formats": ["note_formats"], "/h/api-keys": ["api"], "/developers": ["api"],
  "/h/billing": ["billing", "billing.make"], "/h/insurance": ["insurance", "insurance.claims"], "/h/billing/prices": ["billing", "billing.make"],
  "/h/register-patient": [null, "patients.register"], "/h/approvals": [null, "records.approve"],
};

// The number of reports waiting at Approvals, shown next to the menu item.
let waitingCache = { n: 0, at: 0 };
function WaitingCount() {
  const [n, setN] = useState(waitingCache.n);
  useEffect(() => {
    if (Date.now() - waitingCache.at < 60000) return;
    api.get("/hospitals/approvals/count").then((r) => { waitingCache = { n: r.waiting, at: Date.now() }; setN(r.waiting); }).catch(() => {});
  }, []);
  return n ? <span className="nav-count" aria-label={t("{n} waiting", { n })}>{n}</span> : null;
}
export function refreshWaiting() { waitingCache.at = 0; }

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
  const insurer = useInsurer(session?.role);
  const isInsurer = !!insurer?.insurer;
  const portal = isInsurer ? "Insurer portal" : PORTAL[session?.role] || "";
  const sections = (NAV[session?.role] || [])
    .map(([title, links]) => [title, links.filter(([to]) => {
      if (to.startsWith("/v/claims") || to.startsWith("/v/hospitals")) return !!(insurer?.insurer && insurer?.approved);
      const [f, p] = NEEDS[to] || [];
      return (!f || has(f)) && (!p || can(p));
    })])
    .filter(([, links]) => links.length);
  const places = staffPlaces(session?.role, sections);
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
  const citizen = session?.role === "citizen";
  const c = useCounts(session);
  const path = loc.pathname;
  return (
    <div className={`app ${open ? "nav-open" : ""} ${citizen ? "is-citizen" : "is-staff"}`}>
      <aside className="sidebar">
        <div className="sidebar-head">
          <Logo light />
          <div className="portal-name">{t(portal)}</div>
          {brand && (
            <div className="side-brand" style={{ "--brand": brand.color }} title={brand.name}>
              {brand.logo ? <img src={brand.logo} alt="" /> : <span>{(brand.name || "H").split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase()}</span>}
              <b>{brand.name}</b>
            </div>
          )}
        </div>
        <nav className="sidebar-nav" aria-label={t("Main")}>
          {citizen ? CITIZEN_MENU.map((m) => {
            const on = inMenu(m, path);
            const badge = m.badge && c[m.badge];
            return (
              <div key={m.to} className={`navgroup ${on ? "open" : ""}`}>
                <NavLink to={m.to} className={"navlink top" + (on ? " active" : "")} aria-current={on ? "page" : undefined}>
                  <Icon name={m.icon} />{t(m.label)}{badge ? <span className="nav-badge" aria-label={t("{n} need attention", { n: badge })}>{badge}</span> : null}
                </NavLink>
                {on && m.kids && (
                  <div className="navkids">{m.kids.map(([to, label]) => (
                    <NavLink key={to} to={to} className={({ isActive }) => "navkid" + (isActive ? " active" : "")}>{t(label)}{to === "/h/approvals" && <WaitingCount />}</NavLink>
                  ))}</div>
                )}
              </div>
            );
          }) : <>
            {places.main.map((m) => {
              const on = inMenu(m, path);
              return <NavLink key={m.to} to={m.to} className={"navlink top" + (on ? " active" : "")} aria-current={on ? "page" : undefined}><Icon name={m.icon} />{t(m.label)}</NavLink>;
            })}
            {places.more.length > 0 && <div className="navsection nav-more-head">{t("More")}</div>}
            {places.more.map(([title, links]) => (
            <div key={title} className="navgroup">
              <div className="navsection"><Icon name={SECTION_ICON[title] || "records"} size={15} />{t(title)}</div>
              {links.map(([to, label]) => (
                <NavLink key={to} to={to} end={to === "/h/billing"} className={({ isActive }) => "navlink" + (isActive ? " active" : "")}>
                  {t(label)}{to === "/h/approvals" && <WaitingCount />}
                </NavLink>
              ))}
            </div>
          ))}
          </>}
        </nav>
        {citizen && (
          <div className="side-sos">
            <b>{t("In an emergency")}</b>
            <span>{t("Doctors can scan your card to see blood group, allergies and contacts.")}</span>
            <Link to="/emergency">{t("Open emergency card")}</Link>
          </div>
        )}
      </aside>
      <div className="scrim" onClick={() => setOpen(false)} />
      <div className="main">
        <header className="topbar">
          <button className="burger" aria-label={t("Open menu")} onClick={() => setOpen(true)}><span /><span /><span /></button>
          {citizen ? <TopSearch /> : <>
            <div className="topbar-title">{t(portal)}</div>
            <Link to={places.main[0]?.to || "/"} className="staff-brand" title={brand?.name || "CareMyBit"}>
              {brand?.logo ? <img src={brand.logo} alt="" /> : <span className="logo-mark"><BrandMark size={18} /></span>}
              <b>{brand?.name || t(portal)}</b>
            </Link>
            <nav className="staff-nav" aria-label={t("Main")}>
              {places.main.map((m) => <NavLink key={m.to} to={m.to} className={"snav" + (inMenu(m, path) ? " on" : "")} aria-current={inMenu(m, path) ? "page" : undefined}>{t(m.label)}</NavLink>)}
              <StaffMore more={places.more} path={path} />
            </nav>
          </>}
          <div className="topbar-spacer" />
          {session?.role === "doctor" && <HospitalSwitcher />}
          {citizen && (
            <Link to="/notifications" className="icon-btn" aria-label={c.unread ? t("Notifications, {n} unread", { n: c.unread }) : t("Notifications")}>
              <Icon name="bell" size={20} />{c.unread ? <span className="dot" /> : null}
            </Link>
          )}
          <div className="user-chip">
            <span className="avatar">{initials(name)}</span>
            <span className="user-meta">
              <b>{name}</b>
              {(name !== ROLE_LABEL[session?.role] || session?.healthpass_id) && (
                <small>{citizen && session?.healthpass_id ? session.healthpass_id
                  : `${name !== ROLE_LABEL[session?.role] ? t(isInsurer ? "Insurance company" : ROLE_LABEL[session?.role]) : ""}${session?.healthpass_id ? ` · ${session.healthpass_id}` : ""}`}</small>
              )}
            </span>
          </div>
          <InstallButton />
          <button className="btn ghost logout-btn" onClick={() => doLogout()} aria-label={acting ? t("My account") : t("Log out")}>
            <Icon name="logout" size={17} /><span>{acting ? t("My account") : t("Log out")}</span></button>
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
      {citizen && (
        <nav className="tabbar" aria-label={t("Quick menu")}>
          <NavLink to="/dashboard" className={"tab-i" + (path === "/dashboard" ? " on" : "")}><Icon name="home" size={22} /><span>{t("Home")}</span></NavLink>
          <NavLink to="/history" className={"tab-i" + (inMenu(CITIZEN_MENU[1], path) ? " on" : "")}><Icon name="records" size={22} /><span>{t("Records")}</span></NavLink>
          <NavLink to="/family" className={"tab-i" + (path === "/family" ? " on" : "")}><Icon name="family" size={22} /><span>{t("Family")}</span>{c.family ? <span className="dot" /> : null}</NavLink>
          <NavLink to="/profile" className={"tab-i" + (inMenu(CITIZEN_MENU[3], path) ? " on" : "")}><Icon name="user" size={22} /><span>{t("Me")}</span></NavLink>
        </nav>
      )}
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
      <span className="loader-mark"><BrandMark size={26} /></span>
      <b>{t(text)}</b>
      {slow && <span className="muted small">{t("The server is waking up. The first load can take up to a minute; after that it's quick.")}</span>}
      <div className="skel" aria-hidden="true"><i /><i /><i /></div>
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
    {slow && <div className="slow-toast" role="status"><span className="spinner sm" /> {t("Still loading. The server is waking up; the first load can take up to a minute.")}</div>}
  </>);
}

export function Empty({ text }) {
  return <div className="list-empty">{typeof text === "string" ? t(text) : (text || t("Nothing here yet."))}</div>;
}

// A dialog; on a phone it slides up from the bottom as a sheet. Esc closes it.
export function Modal({ title, onClose, children }) {
  const box = useRef(null);
  useEffect(() => {
    const back = document.activeElement;
    const el = box.current?.querySelector("input:not([type=hidden]), select, textarea, button:not(.modal-x)");
    (el || box.current)?.focus?.();
    const key = (e) => { if (e.key === "Escape") onClose?.(); };
    window.addEventListener("keydown", key);
    document.body.classList.add("has-modal");
    return () => { window.removeEventListener("keydown", key); document.body.classList.remove("has-modal"); back?.focus?.(); };
  }, []);
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : undefined} tabIndex={-1} ref={box} onClick={(e) => e.stopPropagation()}>
        <span className="sheet-grab" aria-hidden="true" />
        <div className="page-title"><h2 style={{ fontSize: 18 }}>{title}</h2>
          <button className="btn ghost modal-x" aria-label={t("Close")} onClick={onClose}>✕</button></div>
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
// Account: one place for profile, emergency details, security, settings and data.
export function AccountTabs({ children }) {
  const { session } = useAuth();
  const loc = useLocation();
  if (session?.role !== "citizen") return children;
  return (
    <>
      <nav className="acct-tabs no-print" aria-label={t("Account")}>
        {ACCOUNT_TABS.map(([to, label]) => (
          <Link key={to} to={to} className={loc.pathname === to ? "on" : ""} aria-current={loc.pathname === to ? "page" : undefined}>{t(label)}</Link>
        ))}
      </nav>
      {children}
    </>
  );
}

// Setup as one line: "Profile 3 of 5 done · Continue" that opens the next step.
export function SetupLine({ role = "citizen" }) {
  const steps = FIRST_STEPS[role] || [];
  const [state, save] = usePref("steps", {});
  const done = steps.filter(([id]) => state[id]).length;
  const next = steps.find(([id]) => !state[id]);
  if (!next || state.hidden) return null;
  return (
    <div className="setup-line">
      <span className="setup-ring" style={{ "--p": `${(done / steps.length) * 100}%` }} aria-hidden="true" />
      <span>{t("Setup {n} of {total} done", { n: done, total: steps.length })}<small>{t(next[1])}</small></span>
      <Link to={next[3]} onClick={() => save({ ...state, [next[0]]: true })}>{t("Continue")}</Link>
    </div>
  );
}

// Small messages at the bottom of the screen. toast("Saved") or, for something that
// can be taken back, toast("Cancelled", { undo: () => ... }) instead of an "Are you sure?" box.
const toastSubs = new Set();
let toastId = 0;
export function toast(text, opts = {}) {
  const item = { id: ++toastId, text, ...opts };
  toastSubs.forEach((fn) => fn(item));
  return item.id;
}
export function Toasts() {
  const [items, setItems] = useState([]);
  useEffect(() => {
    const add = (it) => {
      setItems((xs) => [...xs.slice(-2), it]);
      setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== it.id)), it.undo ? 7000 : 3500);
    };
    toastSubs.add(add); return () => toastSubs.delete(add);
  }, []);
  const close = (id) => setItems((xs) => xs.filter((x) => x.id !== id));
  return (
    <div className="toasts no-print" role="status" aria-live="polite">
      {items.map((it) => (
        <div key={it.id} className={`toast ${it.tone || ""}`}>
          <Icon name={it.tone === "bad" ? "alert" : "check"} size={18} />
          <span>{it.text}</span>
          {it.undo && <button onClick={() => { close(it.id); it.undo(); }}><Icon name="undo" size={16} />{t("Undo")}</button>}
        </div>
      ))}
    </div>
  );
}
