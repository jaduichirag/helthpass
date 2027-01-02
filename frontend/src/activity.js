// Plain-English labels for audit-log action codes (e.g. "patient.profile.viewed:full").
// tone: "view" | "add" | "share" | "warn" | "account" — used for the dot colour.

const EXACT = {
  "auth.login": ["Signed in", "account"],
  "report.self_added": ["Added an old report (self-reported)", "add"],
  "report.sent_for_approval": ["Sent an old report to a hospital to confirm", "add"],
  "report.self_removed": ["Removed a report they added", "warn"],
  "report.approved": ["Confirmed a patient's report", "add"],
  "report.rejected": ["Did not confirm a patient's report", "warn"],
  "records.imported": ["Brought in old records", "add"],
  "records.import_undone": ["Undid a file of old records", "warn"],
  "records.import_patients_told": ["Told patients their old records are in", "share"],
  "auth.login_failed": ["Failed sign-in attempt", "warn"],
  "auth.logout": ["Signed out", "account"],
  "auth.logout_all": ["Signed out of all devices", "account"],
  "auth.password_changed": ["Changed password", "account"],
  "auth.password_change_failed": ["Entered a wrong current password", "warn"],
  "citizen.registered": ["Created the account", "account"],
  "patient.registered": ["Registered the patient", "add"],
  "patient.search": ["Searched for a patient", "view"],
  "patient.profile.viewed": ["Opened the profile", "view"],
  "patient.profile.viewed:full": ["Opened the full medical history", "view"],
  "patient.profile.viewed:own-records": ["Opened the profile (only records it wrote itself)", "view"],
  "visit.recorded": ["Recorded a visit", "add"],
  "record.disease.created": ["Added a diagnosis", "add"],
  "record.prescription.created": ["Added a prescription", "add"],
  "record.report.created": ["Added a lab report", "add"],
  "record.surgery.created": ["Added a surgery", "add"],
  "record.vaccination.created": ["Added a vaccination", "add"],
  "certificate.generated": ["Issued a certificate", "add"],
  "document.downloaded": ["Downloaded a document", "view"],
  "health_card.downloaded": ["Downloaded the health card", "view"],
  "consent.granted": ["Gave consent to an organization", "share"],
  "consent.revoked": ["Withdrew consent", "share"],
  "care_access.granted:otp": ["Got full access with the patient's OTP", "share"],
  "care_access.approve": ["Approved a hospital's access request", "share"],
  "care_access.reject": ["Declined a hospital's access request", "share"],
  "care_access.revoke": ["Revoked a hospital's access", "share"],
  "verify.patient": ["Checked the patient's identity", "view"],
  "verify.patient.full_record": ["Viewed records shared by consent", "view"],
  "verification_request.created": ["Asked for a verification", "share"],
  "verification_request.viewed": ["Viewed a verification result", "view"],
  "verification_request.approved": ["Verification approved", "share"],
  "verification_request.rejected": ["Verification declined", "share"],
  "family.added": ["Added a family member", "add"],
  "api_key.created": ["Created an API key", "account"],
  "doctor.password_reset": ["Reset a doctor's password", "account"],
  "patient.profile.viewed:front-desk": ["Opened the patient at the front desk (no medical records)", "view"],
  "record.vitals.created": ["Recorded vitals", "add"],
  "record.admission.created": ["Admitted the patient", "add"],
  "record.admission.discharged": ["Discharged the patient", "add"],
  "record.referral.created": ["Referred the patient", "add"],
  "record.imaging.created": ["Uploaded scan images", "add"],
  "imaging.viewed": ["Opened scan images", "view"],
  "referral.seen": ["Saw a referral", "view"],
  "referral.closed": ["Closed a referral", "view"],
  "visit.printed": ["Printed a visit note", "view"],
  "display.link_created": ["Made a new waiting-room screen link", "account"],
  "display.link_disabled": ["Turned off the waiting-room screen", "account"],
  "bill.created": ["Made a bill", "add"],
  "bill.paid": ["Received a payment", "add"],
  "bill.refunded": ["Gave a refund", "warn"],
  "bill.cancelled": ["Cancelled a bill", "warn"],
  "bill.printed": ["Printed a bill", "view"],
  "billing.price_added": ["Added to the price list", "add"],
  "billing.price_changed": ["Changed the price list", "view"],
  "appointment.booked": ["Booked an appointment", "add"],
  "appointment.walk_in": ["Checked in a walk-in patient", "add"],
  "appointment.check_in": ["Checked the patient in", "add"],
  "appointment.start": ["Started the consultation", "view"],
  "appointment.complete": ["Finished the consultation", "add"],
  "appointment.cancel": ["Cancelled an appointment", "warn"],
  "appointment.cancelled_by_patient": ["Cancelled their appointment", "warn"],
  "appointment.no_show": ["Marked the patient as no-show", "warn"],
  "appointment.reopen": ["Reopened an appointment", "view"],
  "appointment.reassigned": ["Moved an appointment to another doctor", "share"],
  "appointment.rescheduled": ["Moved an appointment to another time", "share"],
  "appointment.updated": ["Edited an appointment", "view"],
  "staff.added:nurse": ["Added a nurse", "account"],
  "staff.added:receptionist": ["Added a receptionist", "account"],
  "staff.password_reset": ["Reset a staff member's password", "account"],
  "staff.activated": ["Reactivated a staff login", "account"],
  "staff.deactivated": ["Deactivated a staff login", "account"],
  "doctor.visiting_invited": ["Invited a visiting doctor", "account"],
  "doctor.visiting_ended": ["Ended a visiting doctor's arrangement", "account"],
  "doctor.visiting_accept": ["Accepted a visiting invitation", "account"],
  "doctor.visiting_decline": ["Declined a visiting invitation", "account"],
  "doctor.visiting_leave": ["Stopped visiting a hospital", "account"],
  "doctor.switched_hospital": ["Switched to another hospital", "account"],
  "note_template.saved": ["Saved a visit-note format", "account"],
  "note_template.archived": ["Removed a visit-note format", "account"],
  "api_key.revoked": ["Revoked an API key", "account"],
};

const PREFIX = [
  ["care_access.requested:break_glass", "Used emergency access (break-glass)", "warn"],
  ["care_access.requested:otp", "Asked for access (OTP at the desk)", "share"],
  ["care_access.requested:app", "Asked for access (approval in the app)", "share"],
  ["document.uploaded:", "Uploaded a document", "add"],
  ["family.access.", "Changed what a family member can see", "share"],
  ["family.viewed.", "Viewed a family member's records", "view"],
  ["hospital.", "Hospital", "account"],
  ["doctor.", "Doctor", "account"],
  ["admin.user_suspended", "Suspended a user", "warn"],
  ["permission.", "Changed a feature permission", "account"],
];

const FHIR = {
  "patient.search": "searched for a patient", "patient.read": "read the patient profile",
  "patient.created": "registered the patient", "patient.matched": "matched an existing patient",
  "patient.everything": "read the full history", "binary.read": "downloaded a document",
};

export function describeAction(code) {
  if (!code) return { text: "Activity", tone: "view" };
  if (code.startsWith("fhir.")) {
    const inner = code.slice(5).replace(/\s*\[key.*$/, "");
    const known = FHIR[inner] || EXACT[inner]?.[0]?.toLowerCase();
    const m = inner.match(/^(\w+)\.(created|read|search)/);
    const text = known || (m ? `${m[2] === "created" ? "added" : m[2] === "read" ? "read" : "searched"} ${m[1]} records` : inner);
    return { text: `Hospital software ${text}`, tone: /created|added|registered/.test(text) ? "add" : "view", api: true };
  }
  if (EXACT[code]) return { text: EXACT[code][0], tone: EXACT[code][1] };
  for (const [p, text, tone] of PREFIX) {
    if (code.startsWith(p)) {
      if (p === "hospital." || p === "doctor.") {
        const verb = code.slice(p.length);
        const past = { approve: "approved", reject: "rejected", suspend: "suspended", blacklist: "blacklisted" }[verb] || verb;
        return { text: `${text} ${past}`, tone: verb === "approve" ? "add" : "warn" };
      }
      if (p === "document.uploaded:") return { text: `Uploaded a document (${code.slice(p.length)})`, tone };
      return { text, tone };
    }
  }
  return { text: code.replace(/[._:]/g, " "), tone: "view" };
}

const ROLE = {
  hospital_admin: "Hospital", doctor: "Doctor", nurse: "Nurse", receptionist: "Reception", citizen: "Patient",
  verifier: "Verifier", admin: "Admin", government: "Government", hospital_api: "Hospital software",
};
export const roleLabel = (r) => ROLE[r] || r || "";

export function when(v) {
  if (!v) return "—";
  const d = new Date(String(v).endsWith("Z") ? v : `${v}Z`);
  return d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}
