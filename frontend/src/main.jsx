import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import "./styles.css";
import { initLang, lang, onLang } from "./i18n";

// The app's address is caremybit.in. Anyone opening the old Render address is sent
// there, to the same page, so the old address never shows in links, QR codes or TV steps.
const OLD_HOSTS = ["healthpass-app.onrender.com"];
if (OLD_HOSTS.includes(window.location.hostname)) {
  window.location.replace("https://caremybit.in" + window.location.pathname + window.location.search + window.location.hash);
}
import { AuthProvider, useAuth } from "./auth";
import { API_BASE } from "./api";

// Wake the server as soon as the app opens. On the free plan it sleeps after 15 minutes
// without visitors and needs about a minute to start; this way it starts while the person
// is still typing their number, not after they tap Send OTP.
try { fetch(`${API_BASE}/health`, { cache: "no-store", credentials: "omit" }).catch(() => {}); } catch {}
import { Protected, BusyBar, AccountTabs, Toasts } from "./components";
import { Records } from "./pages/records";
import { LabTrends } from "./pages/lab";
import { Consult } from "./pages/consult";

import { Login, Register, HospitalRegister, PublicVerify } from "./pages/auth";
import { Landing } from "./pages/landing";
import { Security } from "./pages/security";
import { Settings } from "./pages/settings";
import { Sharing } from "./pages/sharing";
import { Help } from "./pages/help";
import { Developers } from "./pages/developers";
import { HospitalAccess, ApiKeys, HospitalGrants } from "./pages/interop";
import ImportRecords from "./pages/imports";
import Approvals from "./pages/approvals";
import ActivityLogs from "./pages/logs";
import {
  CitizenDashboard, Profile, Diseases, Prescriptions, Surgeries, Reports,
  Vaccinations, Certificates, Emergency, Consent, VerificationRequests,
  Notifications, AccessLogs, History, Documents, Family,
} from "./pages/citizen";
import {
  HospitalDashboard, PatientSearch, RegisterPatient, PatientProfile,
  Departments, HospitalActivity,
} from "./pages/hospital";
import { Queue, Staff, Inpatients, Referrals, NoteFormats, PrintVisit } from "./pages/operations";
import { BedBoard } from "./pages/beds";
import { ScanViewer } from "./pages/imaging";
import { TokenScreen, PairedTV, TvScreens } from "./pages/display";
import { Privacy, Terms } from "./pages/legal";
import { MyData, RecordKeeping } from "./pages/mydata";
import { HospitalSetup } from "./pages/setup";
import { BillingDesk, PriceList, PrintBill, PrintDayTotals, MyBills } from "./pages/billing";
import { AppStart, UpdateReady } from "./install";
import { VerifierVerify, VerifierRequests, VerifierHistory } from "./pages/verifier";
import { Insurance, MyClaim, InsuranceDesk, PrintClaim, VerifierHome, InsurerClaims, InsurerHospitals, ClaimReply } from "./pages/insurance";
import { SupportPage } from "./pages/contact";
import { Branding } from "./pages/branding";
import {
  AdminDashboard, AdminHospitals, AdminDoctors, AdminVerifiers, AdminUsers,
  AdminAudit, AdminPermissions,
} from "./pages/admin";

const C = ["citizen"], H = ["hospital_admin", "doctor", "nurse", "receptionist"], CL = ["hospital_admin", "doctor", "nurse"], V = ["verifier"], A = ["admin", "government"];

// Changing the language redraws every screen in the new language.
function LangRoot({ children }) {
  const [code, setCode] = React.useState(lang());
  React.useEffect(() => onLang(setCode), []);
  return <React.Fragment key={code}>{children}</React.Fragment>;
}

initLang().finally(() => ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
   <LangRoot>
    <AuthProvider>
      <BrowserRouter>
        <BusyBar />
        <Toasts />
        <UpdateReady />
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/register-hospital" element={<HospitalRegister />} />
          <Route path="/verify" element={<PublicVerify />} />
          <Route path="/developers" element={<Developers />} />

          {/* Citizen */}
          <Route path="/dashboard" element={<Protected roles={C}><CitizenDashboard /></Protected>} />
          <Route path="/profile" element={<Protected roles={C}><AccountTabs><Profile /></AccountTabs></Protected>} />
          <Route path="/history" element={<Protected roles={C}><Records /></Protected>} />
          <Route path="/lab-trends" element={<Protected roles={C}><LabTrends /></Protected>} />
          <Route path="/account" element={<Navigate to="/profile" replace />} />
          <Route path="/documents" element={<Protected roles={C}><Documents /></Protected>} />
          <Route path="/family" element={<Protected roles={C}><Family /></Protected>} />
          <Route path="/diseases" element={<Navigate to="/history?type=Conditions" replace />} />
          <Route path="/prescriptions" element={<Navigate to="/history?type=Prescriptions" replace />} />
          <Route path="/surgeries" element={<Navigate to="/history?type=Visits" replace />} />
          <Route path="/reports" element={<Navigate to="/history?type=Reports" replace />} />
          <Route path="/vaccinations" element={<Navigate to="/history?type=Vaccinations" replace />} />
          <Route path="/certificates" element={<Navigate to="/history?type=Certificates" replace />} />
          <Route path="/emergency" element={<Protected roles={C}><AccountTabs><Emergency /></AccountTabs></Protected>} />
          <Route path="/sharing" element={<Protected roles={C}><AccountTabs><Sharing /></AccountTabs></Protected>} />
          <Route path="/consent" element={<Navigate to="/sharing?tab=organizations" replace />} />
          <Route path="/requests" element={<Navigate to="/sharing?tab=requests" replace />} />
          <Route path="/notifications" element={<Protected roles={C}><Notifications /></Protected>} />
          <Route path="/access-logs" element={<Protected roles={C}><AccessLogs /></Protected>} />
          <Route path="/hospital-access" element={<Navigate to="/sharing" replace />} />

          {/* Hospital */}
          <Route path="/h/dashboard" element={<Protected roles={H}><HospitalDashboard /></Protected>} />
          <Route path="/h/patients" element={<Protected roles={H}><PatientSearch /></Protected>} />
          <Route path="/h/register-patient" element={<Protected roles={H}><RegisterPatient /></Protected>} />
          <Route path="/h/patients/:id" element={<Protected roles={H}><PatientProfile /></Protected>} />
          <Route path="/h/consult/:id" element={<Protected roles={CL}><Consult /></Protected>} />
          <Route path="/h/activity" element={<Protected roles={H}><HospitalActivity /></Protected>} />
          <Route path="/h/doctors" element={<Navigate to="/h/staff" replace />} />
          <Route path="/h/staff" element={<Protected roles={["hospital_admin"]}><Staff /></Protected>} />
          <Route path="/h/inpatients" element={<Protected roles={CL}><Inpatients /></Protected>} />
          <Route path="/h/beds" element={<Protected roles={H}><BedBoard /></Protected>} />
          <Route path="/h/referrals" element={<Protected roles={CL}><Referrals /></Protected>} />
          <Route path="/h/tv-screens" element={<Protected roles={["hospital_admin"]}><TvScreens /></Protected>} />
          <Route path="/h/note-formats" element={<Protected roles={["hospital_admin"]}><NoteFormats /></Protected>} />
          <Route path="/print/visit/:id" element={<PrintVisit />} />
          <Route path="/display/:key" element={<TokenScreen />} />
          <Route path="/tv" element={<PairedTV />} />
          <Route path="/app" element={<AppStart />} />
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/terms" element={<Terms />} />
          <Route path="/my-data" element={<Protected roles={["citizen"]}><AccountTabs><MyData /></AccountTabs></Protected>} />
          <Route path="/h/record-keeping" element={<Protected roles={["hospital_admin"]}><RecordKeeping /></Protected>} />
          <Route path="/scans/:id" element={<Protected roles={[...C, ...CL]} bare><ScanViewer /></Protected>} />
          <Route path="/h/departments" element={<Protected roles={H}><Departments /></Protected>} />
          <Route path="/h/appointments" element={<Protected roles={H}><Queue /></Protected>} />
          <Route path="/h/billing" element={<Protected roles={H}><BillingDesk /></Protected>} />
          <Route path="/h/setup" element={<Protected roles={["hospital_admin"]}><HospitalSetup /></Protected>} />
          <Route path="/h/branding" element={<Protected roles={["hospital_admin"]}><Branding /></Protected>} />
          <Route path="/h/billing/prices" element={<Protected roles={H}><PriceList /></Protected>} />
          <Route path="/print/bill/:id" element={<PrintBill />} />
          <Route path="/print/my-bill/:id" element={<PrintBill />} />
          <Route path="/print/day-totals" element={<PrintDayTotals />} />
          <Route path="/bills" element={<Navigate to="/history?type=Bills" replace />} />
          <Route path="/h/insurance" element={<Protected roles={H}><InsuranceDesk /></Protected>} />
          <Route path="/print/claim/:id" element={<Protected roles={H} bare><PrintClaim /></Protected>} />
          <Route path="/insurance" element={<Protected roles={C}><AccountTabs><Insurance /></AccountTabs></Protected>} />
          <Route path="/insurance/claims/:id" element={<Protected roles={C}><MyClaim /></Protected>} />
          <Route path="/claim-reply/:token" element={<ClaimReply />} />
          <Route path="/h/access" element={<Protected roles={H}><HospitalGrants /></Protected>} />
          <Route path="/h/api-keys" element={<Protected roles={["hospital_admin"]}><ApiKeys /></Protected>} />
          <Route path="/h/import" element={<Protected roles={["hospital_admin"]}><ImportRecords /></Protected>} />
          <Route path="/h/approvals" element={<Protected roles={H}><Approvals /></Protected>} />

          {/* Verifier */}
          <Route path="/v/home" element={<Protected roles={V} bare><VerifierHome /></Protected>} />
          <Route path="/v/claims" element={<Protected roles={V}><InsurerClaims /></Protected>} />
          <Route path="/v/hospitals" element={<Protected roles={V}><InsurerHospitals /></Protected>} />
          <Route path="/v/verify" element={<Protected roles={V}><VerifierVerify /></Protected>} />
          <Route path="/v/requests" element={<Protected roles={V}><VerifierRequests /></Protected>} />
          <Route path="/v/history" element={<Protected roles={V}><VerifierHistory /></Protected>} />

          {/* Admin / Government */}
          <Route path="/a/dashboard" element={<Protected roles={A}><AdminDashboard /></Protected>} />
          <Route path="/a/hospitals" element={<Protected roles={A}><AdminHospitals /></Protected>} />
          <Route path="/a/doctors" element={<Protected roles={A}><AdminDoctors /></Protected>} />
          <Route path="/a/verifiers" element={<Protected roles={A}><AdminVerifiers /></Protected>} />
          <Route path="/a/permissions" element={<Protected roles={A}><AdminPermissions /></Protected>} />
          <Route path="/a/users" element={<Protected roles={A}><AdminUsers /></Protected>} />
          <Route path="/a/support" element={<Protected roles={["admin"]}><SupportPage /></Protected>} />
          <Route path="/a/audit" element={<Protected roles={A}><ActivityLogs /></Protected>} />

          <Route path="/security" element={<Protected><AccountTabs><Security /></AccountTabs></Protected>} />
          <Route path="/settings" element={<Protected><AccountTabs><Settings /></AccountTabs></Protected>} />
          <Route path="/help" element={<Protected><AccountTabs><Help /></AccountTabs></Protected>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
   </LangRoot>
  </React.StrictMode>
));

// Lets the app open without internet (see public/sw.js). Production builds only.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  // A newer version took over: offer a refresh (only if an older one was running).
  let hadController = !!navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (hadController) window.dispatchEvent(new Event("cmb-update-ready"));
    hadController = true;
  });
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").then((reg) => {
      // Installed apps can stay open for days: look for a new version now and then.
      const check = () => { if (navigator.onLine) reg.update().catch(() => {}); };
      setInterval(check, 30 * 60 * 1000);
      document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") check(); });
    }).catch(() => {});
  });
}
