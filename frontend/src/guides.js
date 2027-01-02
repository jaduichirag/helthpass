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
    ["doctors", "Add your doctors", "Each gets a one-time password; the platform verifies them.", "/h/staff"],
    ["staff", "Add nurses and reception", "Each gets their own login with the right access.", "/h/staff?tab=nurse"],
    ["formats", "Set up your visit-note format", "Start from a ready-made one or design your own.", "/h/note-formats"],
    ["patient", "Find or register a patient", "By CareMyBit ID, mobile or Aadhaar.", "/h/patients"],
    ["access", "Learn how patient access works", "OTP at the desk, app approval or emergency.", "/help#access"],
    ["api", "Connect your hospital software (optional)", "Create an API key for your HIS or EMR.", "/h/api-keys"],
    ["import", "Bring in your old records (optional)", "Patients and their history from Excel or CSV.", "/h/import"],
  ],
  doctor: [
    ["password", "Change your one-time password", "Use a password only you know.", "/security"],
    ["queue", "Open your queue", "Patients reception checked in for you, by token.", "/h/appointments"],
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
FIRST_STEPS.nurse = [
  ["password", "Change your one-time password", "Use a password only you know.", "/security"],
  ["queue", "Open the queue", "See who is waiting and for which doctor.", "/h/appointments"],
  ["vitals", "Record vitals", "Open a patient → Add record → Vitals.", "/help#vitals"],
];
FIRST_STEPS.receptionist = [
  ["password", "Change your one-time password", "Use a password only you know.", "/security"],
  ["queue", "Open the queue", "Walk-ins, bookings and tokens for the day.", "/h/appointments"],
  ["billing", "Make a bill", "Click Bill next to a patient in the queue.", "/h/billing"],
  ["patient", "Find or register a patient", "By CareMyBit ID, mobile or Aadhaar.", "/h/patients"],
  ["consent", "Learn how to ask for consent", "The patient reads out an OTP at the desk.", "/help#consent"],
];

// [id, title, steps[], tip?]
const OFFLINE_GUIDE = ["offline", "When the internet goes down", [
    "Keep working: pages you opened today still show, with a yellow \"You're offline\" bar at the top.",
    "Reception can check patients in and change the queue. Doctors and nurses can also record vitals and write visit notes, admissions and referrals. Each shows \"waiting to sync\".",
    "When the internet is back they are sent by themselves, with the time you really did them. Walk-ins get their token number then.",
    "If one can't be saved (someone changed the same thing first), a red bar appears: open Review to try again or discard it.",
    "Patients you haven't opened on this computer, and anything that needs the patient's OTP, wait for the internet.",
  ], "Don't log out while changes are waiting to be sent: logging out asks before discarding them."];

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
      "Scans (X-ray, CT, MRI) open in the scan viewer: tap View scan images in Medical history. Scroll through the slices and drag to change brightness.",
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
    ["staff", "Add nurses, reception and visiting doctors", [
      "Staff → Nurses or Reception → enter their name and email → Add. Give them the one-time password shown, in person.",
      "Reception can find and register patients, run the queue and ask for consent, but never sees medical records. Nurses see records (with consent), record vitals and visit notes, but can't prescribe.",
      "Visiting doctors: Staff → Visiting doctors → enter the doctor code and medical registration number they give you. They accept from their dashboard, then pick your hospital from the top bar when they work here.",
      "Deactivate signs a person out at once. Reset password gives them a new one-time password.",
    ]],
    ["formats", "Use your own visit-note format", [
      "Visit-note formats → Add ready-made formats (general OPD, follow-up, antenatal), or + New format.",
      "Add the fields your doctors fill in, in order: short text, paragraph, number with unit, choice, yes/no or date. Mark the ones that must be filled.",
      "Tick \"Use this format by default\". Doctors and nurses can still pick another when they record a visit.",
      "Every visit note can be printed on your letterhead (hospital name, address, doctor and registration number) from the patient's Visits tab.",
    ], "Changing a format later never changes notes already written."],
    ["queue", "Run the queue", [
      "Queue & appointments → + Walk-in for patients at the desk: they get the next token number. + Book for a later date and time.",
      "Check in booked patients when they arrive. They join the doctor's waiting list by token.",
      "Change moves an appointment to another doctor or time; the patient is told. Cancel, No-show and Reopen fix mistakes.",
      "Waiting-room TVs: on the TV's web browser open this site's address with /tv at the end; it shows a 6-digit code. Then Hospital → TV screens → Add TV, type the code, name the TV and pick what it shows (all doctors, one department or one doctor) and the announcement language. The list shows which TVs are online. Remove a TV to stop it at once. TVs show token numbers only, never names.",
    ]],
    ["care", "Admissions, discharge and referrals", [
      "Admit from the patient's profile: Add record → Admission (ward and bed). In-patients lists everyone admitted.",
      "Discharge from In-patients with a summary, advice and follow-up date. The patient sees it in their history.",
      "Refer with Add record → Referral. A hospital on CareMyBit sees it under Referrals → Received.",
    ]],
    ["activity", "See what your staff did", [
      "Activity lists every search, record view and record added by your staff, visiting doctors and connected software at your hospital.",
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
    ["queue", "See your patients one by one", [
      "My queue lists patients checked in for you, by token, and later bookings.",
      "Click Start to call the next patient in: their profile opens.",
      "Write the visit note: saving it finishes the appointment. Or click Done in the queue.",
    ]],
    ["records", "Add a visit, diagnosis or prescription", [
      "On the patient's profile click Add record and pick the type.",
      "Visit note uses your hospital's format. Add a follow-up date if you want to see them again; the patient sees it on their dashboard.",
      "For a prescription, add each medicine with dosage, frequency and duration.",
      "Print the visit note on the hospital's letterhead from the Visits tab.",
    ]],
    ["visiting", "Work at more than one hospital", [
      "A hospital invites you as a visiting doctor with your doctor code and registration number. Accept on your dashboard.",
      "Choose where you are working from \"Working at\" in the top bar. Records you write are tagged with that hospital.",
      "You see that hospital's queue and records, and the patient's other records only with their permission, as usual.",
    ]],
    ["scans", "Upload and view X-ray, CT and MRI scans", [
      "On the patient's profile click Add record → Scan images (DICOM).",
      "Drop the folder from the scan CD or USB, or click Choose folder. Other files on the CD (the viewer program, DICOMDIR) are skipped by themselves.",
      "Large scans upload in parts; if the connection drops, it retries. Check the patient name read from the files, then Save scan to record.",
      "Open it from the Scans tab. Scroll for slices, drag for contrast, use Presets (lung, bone, brain) on CT, Zoom, Move and Measure.",
    ], "Each file can be up to 50 MB. JPEG and JPEG 2000 compressed scans work too."],
    ["care", "Admit, discharge and refer", [
      "Add record → Admission to admit to a ward and bed. Discharge from In-patients with a summary and follow-up date.",
      "Add record → Referral to send the patient to another doctor or hospital.",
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
      "Dashboard: platform totals. Hospitals: every hospital and its status. Activity log: every action on the platform, by day, person or hospital.",
      "Your access is read-only: approvals are made by the platform admin.",
    ]],
  ],
};
GUIDES.nurse = [
  ["start", "Your first login", [
    "Log in with the email and one-time password from your hospital admin, then change it under Security.",
  ]],
  ["vitals", "Record vitals", [
    "Open the patient from the Queue or Find a patient → Add record → Vitals.",
    "Enter what you measured: BP, pulse, temperature, SpO₂, breathing, weight, height, sugar. BMI is worked out for you.",
    "The doctor sees the latest vitals at the top of the patient's profile.",
  ]],
  ["records", "What nurses can add", [
    "Visit notes, vitals, lab reports, vaccinations, scan images (DICOM) and documents. Prescriptions, diagnoses, admissions and certificates are for doctors.",
    "You see the patient's other hospitals' records only while the patient has given your hospital access.",
  ]],
];
// Billing at reception, for the front desk and the hospital admin.
const BILLING_GUIDE = ["billing", "Bills and payments", [
    "From the queue: click Bill next to the patient. Their doctor's consultation fee is already added; add tests or other items from the price list, or + Other item for anything not on it.",
    "Or open Billing desk → + New bill. A patient without a CareMyBit account? Type their name instead.",
    "Give a discount if needed (say why), then take payment: Cash, UPI, Card or Other. Part payments are fine; the rest stays due.",
    "Print receipt gives a receipt on your letterhead. The patient also sees the bill and receipt in their app.",
    "Made a mistake? Cancel the bill (only before any money is taken). Money already taken is refunded by the hospital admin.",
    "Day totals shows what was billed and collected, by payment method and by staff member: use it to close the cash drawer.",
  ], "No internet? Bills and payments are saved on the computer and sent when it's back. The bill number comes then."];
GUIDES.receptionist = [
  ["start", "Your first login", [
    "Log in with the email and one-time password from your hospital admin, then change it under Security.",
  ]],
  ["queue", "Walk-ins and bookings", [
    "Queue & appointments → + Walk-in: find the patient, choose the doctor and reason. They get the next token number.",
    "+ Book for later: pick the date and time. The patient gets a notification.",
    "When a booked patient arrives, click Check in to give them a token.",
  ]],
  ["change", "Change an appointment by hand", [
    "Change moves it to another doctor, time or department. The patient is told.",
    "No-show if they didn't come, Cancel if they cancelled. Reopen undoes either.",
  ]],
  ["patient", "Find or register a patient", [
    "Find a patient → CareMyBit ID, mobile number, full Aadhaar or 3+ letters of the name.",
    "Not found? Register patient creates their CareMyBit ID.",
    "You see the patient's identity and appointments. Medical records are for doctors and nurses only.",
  ]],
  ["consent", "Ask for the patient's consent", [
    "On the patient's page click Request access → \"Patient is here: send an OTP\".",
    "The patient reads out the code from their phone; type it in. The doctor then sees the full history for the days chosen.",
  ], "Emergency access is only for doctors and nurses."],
];

export const FAQ = [
  ["Is my data safe?", "Records are only visible to hospitals you allow, Aadhaar is encrypted, and every view is logged. See Security for your sign-in history."],
  ["I didn't get the OTP.", "Wait a minute and tap Resend. Codes expire after 5 minutes and stop working after 5 wrong tries."],
  ["I think someone else used my account.", "Go to Security → Sign out of all devices, then change your password (staff) and contact support."],
];

for (const r of ["hospital_admin", "receptionist"]) {
  if (GUIDES[r]) GUIDES[r].push(BILLING_GUIDE);
}
GUIDES.hospital_admin.push(["prices", "Set up your price list", [
  "Billing → Price list → Add a starter list gives 17 common items with typical prices. Click any item to change its price or name.",
  "For a doctor's own consultation fee, add a Consultation item and choose the doctor: it is used first when billing from that doctor's queue.",
  "Uncheck In use to hide an item from new bills. Changing a price never changes bills already made.",
  "Only the hospital admin can change prices and give refunds.",
]]);
GUIDES.hospital_admin.unshift(["setup", "Set up CareMyBit for your hospital", [
  "Hospital → Hospital setup. Pick a template: One doctor, Doctor + reception, Small hospital or Full hospital.",
  "Turn off what you don't use (TV screens, billing, in-patients, referrals, scans, visit-note formats, API access). It disappears from everyone's menu.",
  "Tick what doctors, nurses and reception may do: the queue, registering patients, vitals, bills, refunds and prices. In a one-doctor clinic the doctor gets everything.",
  "Some rules never change: only doctors and nurses see medical records, and only doctors prescribe.",
], "No TV? Reception opens Queue → Calling panel: it shows each doctor's current and next token and says \"Token 5, please go to Doctor Sharma\" aloud."]);
for (const r of ["receptionist", "nurse"]) {
  GUIDES[r]?.push(["calling", "Call patients without a TV", [
    "Queue & appointments → 📢 Calling panel. Each doctor shows who is with them now and the next token.",
    "Click Call token 8: the computer says \"Token number 8, please go to Doctor Sharma\". Repeat says it again.",
    "Only the token number and doctor are said aloud, never the patient's name. Turn the sound off with 🔊.",
  ]]);
}
GUIDES.citizen.push(["bills", "Your bills and receipts", [
  "Bills shows every bill a hospital made for you on CareMyBit, what you paid and anything still due.",
  "Open Receipt to see or print it. You also get a notification when a bill is made or a payment is received.",
]]);
// Offline mode, for everyone who works at a hospital.
for (const r of ["hospital_admin", "doctor", "nurse", "receptionist"]) {
  if (GUIDES[r]) GUIDES[r].push(OFFLINE_GUIDE);
}

GUIDES.citizen.push(["mydata", "Download or delete your data", [
  "My data → Download my data gives you one ZIP file with everything we hold about you, including the documents your hospitals uploaded. Open summary.html in any browser to read it.",
  "My data → Delete my account closes your account. You confirm with an OTP sent to your phone.",
  "Your records aren't erased straight away: they are kept for a waiting period (at least 30 days, longer if a hospital that treated you must keep records). My data shows the date.",
  "Changed your mind? Log in before then and choose Keep my account.",
], "Read the Privacy policy (link at the bottom of the home page) to see who can see your records."]);
GUIDES.hospital_admin.push(["import", "Bring in old records from your old system", [
  "More → Bring in old records. Pick what is in the file: patients, visits, diagnoses, medicines, lab results, allergies, vaccines or surgeries. Download the template if you need one.",
  "Start with the patients file, with your old patient number (MRN / UHID) in it. The other files then find each patient by that number.",
  "Choose an Excel (.xlsx) or CSV file, up to 5 MB and 5,000 rows. Check each column match: the last column shows a value from your file. Say whether dates are written DD/MM or MM/DD.",
  "Click Check the file. Nothing is saved yet: you see how many rows will come in, which are already here and which will be skipped, with the reason. Download the skipped rows, fix them and bring them in later as a new file.",
  "Click Bring in. Old records keep their dates and are marked \"From old records\". Patients get no alerts, old medicines never show as current and start no refill reminders, and old allergies say \"check with patient\".",
  "Old reports as PDFs or photos? Choose Old reports and files, and pick up to 200 at once. Name each file with the patient first, like F-77_12-03-2021_Blood test.pdf. Every file needs its date. You can fix the patient, date, title and type of any file before Check the files.",
  "When everything is in, click Tell patients next to the file. Each patient gets one message in the app (and by email if they have one) saying their old records are here. You can do this once per file.",
  "Made a mistake? Files brought in → Undo removes everything that file added. New patients it made go too, unless they have signed in.",
], "Tell patients after the last file, so each one gets a single message, not one per file."]);
GUIDES.citizen.push(["oldrecords", "Records marked \"From old records\"", [
  "A hospital you visited before may bring in your history from its old system. Those records keep their old dates and are marked \"From old records\".",
  "You get no alert for each record. The hospital may send you one message saying your old records are here.",
  "Old medicines are not shown as medicines you take now. Old reports and files are under Records, with their old dates.",
  "If something looks wrong, ask that hospital: they can correct it or remove the whole file they brought in.",
]]);
GUIDES.citizen.push(["addreport", "Add an old report yourself", [
  "Records → Add an old report. Choose the PDF or photo, give it a title and the date of the report, and pick its type.",
  "Where is it from? If it is a hospital on CareMyBit, search for it by name or city. The hospital is asked to confirm it, and it shows \"Waiting for\" that hospital until they answer.",
  "From a clinic or lab not on CareMyBit, or you don't know: it is added at once and marked \"Self-reported\".",
  "You get one message when the hospital answers. \"Confirmed by\" the hospital means it is now the hospital's own record. \"Not confirmed\" means they said no: you keep your copy, and the reason they gave is shown under it.",
  "Doctors always see these labels, so they know who added each report. You can remove a report you added until a hospital confirms it.",
], "Give the real date of the report, not today's, so it sits in the right place in your history."]);
const APPROVALS_GUIDE = ["approvals", "Confirm reports patients add", [
  "Patients can add old reports and say they came from your hospital. They wait in Approvals; the number next to it shows how many.",
  "Each request shows the patient, their CareMyBit ID, the report date and whether they visited you within 30 days of it. Click View to see the file.",
  "Confirm makes it your hospital's record, marked \"Confirmed by\" your hospital. Tick several and click Confirm selected to do many at once.",
  "Reject asks for a reason: pick one or write your own. The patient keeps their copy, marked \"Not confirmed\", and sees your reason.",
  "The patient and their family caregivers get one message for each answer. Answered shows who decided and when.",
], "The hospital admin and doctors can answer by default. Change who can in Hospital setup → What each role can do."];
GUIDES.doctor = GUIDES.doctor || [];
for (const r of ["hospital_admin", "doctor"]) GUIDES[r].push(APPROVALS_GUIDE);
const LOG_GUIDE = ["activitylog", "Read the full activity log", [
  "Activity log keeps every action, with nothing cut off. Choose a way in: By day and hour, By person and sign-in, or By hospital.",
  "By day: each bar is one day with its number of actions. Click a day for its 24 hours, then click an hour to see only those actions.",
  "By person: search a name or role, pick the person, then pick one sign-in to see everything done in it, with the device and IP address.",
  "By hospital: pick a hospital for its actions and staff. Filters add up, and show as chips at the top: click one to remove it.",
  "Search the action (login, prescription, consent) to narrow any view. Show more loads the next 50. Download saves everything that matches as a CSV file.",
], "Actions from before sign-in ids were added are grouped by device and time, and are marked so."];
GUIDES.admin = GUIDES.admin.filter((g) => g[0] !== "audit");
GUIDES.admin.push(LOG_GUIDE);
GUIDES.government.push([LOG_GUIDE[0], LOG_GUIDE[1], [...LOG_GUIDE[2], "As government you see patients only by initials and CareMyBit ID, and you cannot change anything."], LOG_GUIDE[3]]);
GUIDES.hospital_admin.push(["retention", "Record keeping after a patient leaves", [
  "Hospital → Record keeping: choose how long a patient's records are kept after they delete their account: 30 days, 6 months, 1 year, 5 years, or never.",
  "If a patient was treated at several hospitals, the longest period among them applies.",
  "During that time the records stay complete, the patient can download them or reopen the account, and they no longer appear in patient search.",
], "Pick the period your state's medical-records rules require."]);

const INSTALL_GUIDE = ["install", "Install CareMyBit as an app", [
  "Android phone, or Chrome / Edge on a computer: tap Install app at the top of the screen, then Install.",
  "iPhone or iPad: open CareMyBit in Safari, tap Share, then Add to Home Screen.",
  "It then opens from its own icon, full screen, like any other app, and you stay logged in.",
  "Long-press the icon (Android) or right-click it (computer) for shortcuts: health card, medical history, hospital queue.",
], "No app store needed, and it updates by itself."];
for (const r of Object.keys(GUIDES)) GUIDES[r].push(INSTALL_GUIDE);
