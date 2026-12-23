import { useSearchParams } from "react-router-dom";
import { PageTitle } from "../components";
import { useData } from "../hooks";
import { HospitalAccess } from "./interop";
import { Consent, VerificationRequests } from "./citizen";

const TABS = [
  ["hospitals", "Hospitals", "Which hospitals can see your full history"],
  ["organizations", "Organizations", "Insurers, employers and others you share with"],
  ["requests", "Verification requests", "Certificate checks waiting for your answer"],
];

// One place for everything a patient shares: hospitals, organizations, requests.
export function Sharing() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.some(([k]) => k === params.get("tab")) ? params.get("tab") : "hospitals";
  const hospitals = useData("/care-access/mine");
  const requests = useData("/consents/verification-requests");
  const pending = {
    hospitals: (hospitals.data || []).filter((g) => g.status === "pending").length,
    requests: (requests.data || []).filter((r) => r.status === "pending").length,
  };
  return (
    <>
      <PageTitle title="Sharing" />
      <p className="muted" style={{ marginTop: -6 }}>You decide who sees your records, and for how long. Every view is in your Access log.</p>
      <div className="share-tabs" role="tablist">
        {TABS.map(([k, label, hint]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""}
            onClick={() => setParams(k === "hospitals" ? {} : { tab: k })}>
            <b>{label}{pending[k] ? <span className="count">{pending[k]}</span> : null}</b>
            <small>{hint}</small>
          </button>
        ))}
      </div>
      {tab === "hospitals" && <HospitalAccess embedded />}
      {tab === "organizations" && <Consent embedded />}
      {tab === "requests" && <VerificationRequests embedded />}
    </>
  );
}
