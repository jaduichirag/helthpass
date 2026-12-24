// In-app instructions: the first-steps checklist on each dashboard and the
// step-by-step guides on the Help page, per role.

export const FIRST_STEPS = {
  citizen: [
    ["profile", "Check your profile", "Name, date of birth, blood group and address.", "/profile"],
    ["emergency", "Add emergency details", "Allergies, conditions and who to call. Doctors see this first.", "/emergency"],
    ["sharing", "See who can view your records", "Approve or revoke hospitals and organizations.", "/sharing"],
    ["family", "Add your family", "Link a parent, child or partner and choose what they can see.", "/family"],
    ["security", "Check your account security", "Recent sign-ins and sign out of other devices.", "/security"],
  ],
  hospital_admin: [
    ["departments", "Add your departments", "Cardiology, OPD, Emergency…", "/h/departments"],
    ["doctors", "Add your doctors", "Each gets a one-time password; the platform verifies them.", "/h/doctors"],
    ["patient", "Find or register a patient", "By CareMyBit ID, mobile or Aadhaar.", "/h/patients"],
    ["access", "Learn how patient access works", "OTP at the desk, app approval or emergency.", "/help#access"],
    ["api", "Connect your hospital software (optional)", "Create an API key for your HIS or EMR.", "/h/api-keys"],
  ],
  doctor: [
    ["password", "Change your one-time password", "Use a password only you know.", "/security"],
    ["patient", "Open a patient", "Search by CareMyBit ID or mobile number.", "/h/patients"],
    ["records", "Add a visit or record", "Use Add record on the patient's profile.", "/help#records"],
    ["access", "Ask for the full history", "The patient reads out an OTP or approves in the app.", "/help#access"],
  ],
  verifier: [
    ["verify", "Verify a certificate", "Enter the number or scan the QR code.", "/v/verify"],
    ["request", "Ask a person for consent", "To see more than the certificate's validity.", "/v/requests"],
    ["history", "Review your checks", "Every verification is logged.", "/v/history"],
  ],
  admin: [
    ["hospitals", "Review pending hospitals", "Check registration details, then approve.", "/a/hospitals"],
    ["doctors", "Verify doctors", "Match the medical registration number.", "/a/doctors"],
    ["verifiers", "Approve verifiers", "Airports, insurers, employers.", "/a/verifiers"],
    ["audit", "Watch the audit log", "Who did what, to which patient.", "/a/audit"],
  ],
  government: [
    ["dashboard", "See platform numbers", "Citizens, hospitals, doctors, verifications.", "/a/dashboard"],
    ["hospitals", "Browse hospitals", "Read-only view of every hospital and its status.", "/a/hospitals"],
    ["audit", "Read the audit log", "Every access to patient data is recorded.", "/a/audit"],
  ],
};
FIRST_STEPS.nurse = FIRST_STEPS.doctor;

// [id, title, steps[], tip?]
export const GUIDES = {
  citizen: [
    ["start", "Show your ID at a hospital", [
      "Open your Dashboard. Your health card shows your CareMyBit ID and a QR code.",
      "Show it at the registration desk, or tell them your mobile number.",
      "The hospital adds your visit, prescriptions and reports to your record. You get a notification each time.",
    ], "Download the card as a PDF from the Dashboard to keep it offline."],
    ["access", "Let a new hospital see your full history", [
      "A new hospital can see your name, ID, age and blood group, and the records it wrote itself. Everything else, including allergies, needs your permission.",
      "To see records from other hospitals, it asks for access. Either read out the 6-digit OTP sent to your phone at the desk, or open Sharing → Hospitals and tap Approve.",
      "Choose how long: the hospital asks for a number of days, and access ends automatically.",
      "Change your mind any time: Sharing → Hospitals → Revoke.",
    ], "Never share an OTP with anyone who calls you. Only read it out to staff in front of you."],
    ["emergency", "Emergency access", [
      "If you are unconscious, a hospital can open your history for 24 hours without asking. It must give a reason.",
      "You are notified straight away, and it shows in Sharing → Hospitals with a red Emergency label.",
      "If it was not a real emergency, revoke it and tell us.",
    ]],
    ["records", "Find your records", [
      "Medical history shows everything in date order: visits, diagnoses, prescriptions, reports, certificates.",
      "Each record shows which hospital and doctor wrote it.",
      "Documents has every file your hospitals uploaded; tap Download.",
    ]],
    ["share", "Share with an insurer or employer", [
      "Sharing → Organizations → enter who it is for, how long and why, then Share.",
      "When an organization asks to verify a certificate, it appears in Sharing → Verification requests. Approve or decline.",
    ]],
    ["family", "Add family members", [
      "Family → enter their Aadhaar number and relationship.",
      "Choose what they can see of your records: nothing, emergency details only, or everything.",
      "If they are on CareMyBit too, they can choose what you see of theirs.",
    ]],
    ["log", "See who looked at your records", [
      "Access log lists every view, record added and permission change, with the hospital's name and time.",
      "If something looks wrong, revoke that hospital's access under Sharing and contact us.",
    ]],
  ],
  hospital_admin: [
    ["setup", "Set up your hospital", [
      "After registering, the CareMyBit team reviews your hospital (usually 1–2 working days). Patient records stay locked until then.",
      "Add your departments under Departments.",
      "Add each doctor under Doctors. Give them the one-time password shown, in person. They change it after logging in.",
      "Doctors can open patient records once the platform has verified their medical registration.",
    ]],
    ["patient", "Find or register a patient", [
      "Find a patient → enter their CareMyBit ID, mobile number, full 12-digit Aadhaar, or at least 3 letters of their name.",
      "Not found? Register patient creates their CareMyBit ID. If the Aadhaar already exists, you get the existing patient instead of a duplicate.",
    ]],
    ["access", "Get the patient's full history", [
      "On the patient's profile, without consent you see their identity and your own hospital's records.",
      "Click Request access and choose: \"Patient is here: send an OTP\" (they read out a code from their phone), \"Ask in the CareMyBit app\" (they approve on their phone), or Emergency (break-glass).",
      "For OTP, type the code the patient reads out. Access starts immediately and ends after the days you chose.",
      "Emergency access lasts 24 hours, needs a written reason, and the patient is told immediately. Use it only when the patient cannot consent.",
    ], "Patient access in the menu lists every patient who has let you in, and requests still waiting."],
    ["records", "Add visits and records", [
      "Open the patient → Add record → choose Visit, Diagnosis, Prescription, Lab report, Surgery, Vaccination, Certificate or Document.",
      "Fill in the form and save. The patient is notified and it appears in their history, marked as recorded by your hospital.",
      "Files: PDF, images, DICOM, Word or text, up to 10 MB.",
    ]],
    ["api", "Connect your hospital software", [
      "API keys → Create key → choose read, write or both. Copy it now: it is shown once.",
      "Give it to your IT team with the Developer docs. Your HIS/EMR can then search patients, read history (with consent) and send records automatically.",
      "Revoke a key straight away if it may have leaked.",
    ]],
    ["activity", "See what your staff did", [
      "Activity lists every search, record view and record added by your staff and connected software.",
    ]],
  ],
  doctor: [
    ["start", "Your first login", [
      "Log in with the email and one-time password from your hospital admin.",
      "Go to Security → Change password and choose your own.",
      "If your dashboard says your account is awaiting verification, patient records unlock once the platform has checked your registration number.",
    ]],
    ["patient", "Open a patient", [
      "Find a patient → enter their CareMyBit ID or mobile number → Open.",
      "Your dashboard lists today's appointments and patients you opened recently.",
    ]],
    ["access", "Get the full history", [
      "Without consent you see identity and your hospital's own records. Click Request access on the profile.",
      "Easiest at the desk: choose \"Patient is here: send an OTP\", ask the patient to read out the code from their phone, and type it in.",
      "Emergency access is for patients who cannot consent. It lasts 24 hours and the patient is told.",
    ]],
    ["records", "Add a visit, diagnosis or prescription", [
      "On the patient's profile click Add record and pick the type.",
      "For a prescription, add each medicine with dosage, frequency and duration.",
      "Save. It appears in the patient's history with your name and hospital.",
    ]],
  ],
  verifier: [
    ["verify", "Verify a certificate", [
      "Verify a certificate → enter the certificate number (e.g. MF-2026-000123) or the text from its QR code.",
      "You see whether it is valid, expired or revoked, and who issued it. No medical details are shown.",
    ]],
    ["identity", "Check a person's identity", [
      "Enter their CareMyBit ID under Verify a patient identity. You see only name, age, gender and status.",
    ]],
    ["consent", "Ask for more with consent", [
      "Request access → their CareMyBit ID, what you need verified and why → Send request.",
      "They approve or decline on their phone. Once approved, open the result from My requests.",
    ]],
  ],
  admin: [
    ["approve", "Approve hospitals, doctors and verifiers", [
      "Hospitals, Doctors and Verifiers list everyone waiting. Check their registration numbers before approving.",
      "Suspend immediately ends their access to patient records.",
    ]],
    ["audit", "Investigate activity", [
      "Audit log shows the latest 300 actions: who, what, which patient, and from which IP address. Filter by Viewed, Added, Sharing or Alerts.",
    ]],
    ["users", "Users and permissions", [
      "Users lets you suspend an account; their sessions end at once.",
      "Permissions turns features on or off for each role.",
    ]],
  ],
  government: [
    ["overview", "What you can see", [
      "Dashboard: platform totals. Hospitals: every hospital and its status. Audit log: every access to patient data.",
      "Your access is read-only: approvals are made by the platform admin.",
    ]],
  ],
};
GUIDES.nurse = GUIDES.doctor;

export const FAQ = [
  ["Is my data safe?", "Records are only visible to hospitals you allow, Aadhaar is encrypted, and every view is logged. See Security for your sign-in history."],
  ["I didn't get the OTP.", "Wait a minute and tap Resend. Codes expire after 5 minutes and stop working after 5 wrong tries."],
  ["I think someone else used my account.", "Go to Security → Sign out of all devices, then change your password (staff) and contact support."],
];
