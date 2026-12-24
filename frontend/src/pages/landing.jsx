import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { InstallButton } from "../install";
import { useAuth } from "../auth";
import { BrandMark, Wordmark } from "../components";
import {
  CitizenArt, HospitalArt, VerifierArt, FamilyArt, RegulatorArt, QRCode, Icons,
} from "../illustrations";
import "../landing.css";

export const DASHBOARD_PATH = {
  citizen: "/dashboard", hospital_admin: "/h/dashboard", doctor: "/h/dashboard", nurse: "/h/dashboard", receptionist: "/h/dashboard",
  verifier: "/v/verify", admin: "/a/dashboard", government: "/a/dashboard",
};

const AUDIENCES = [
  {
    key: "citizens", label: "Citizens", Art: CitizenArt, accent: "blue",
    title: "Your whole medical history, in your pocket",
    intro: "No more carrying files between hospitals or trying to remember which medicine you were given. Everything a hospital records is saved to your CareMyBit ID.",
    points: [
      "See diseases, prescriptions, surgeries, lab reports and vaccinations in one timeline",
      "Download your Health Card and prescriptions as PDFs, with a QR code",
      "Keep an emergency profile ready: blood group, allergies and emergency contacts",
      "Approve or reject every request to see your data, and check who looked at it",
    ],
    cta: { to: "/register", label: "Create your CareMyBit ID" },
  },
  {
    key: "hospitals", label: "Hospitals & doctors", Art: HospitalArt, accent: "green",
    title: "Treat patients with their full history in front of you",
    intro: "Look a patient up by CareMyBit ID and, once they agree by OTP or in their app, see what every other hospital recorded. Everything your staff adds is saved once and goes with the patient to their next hospital.",
    points: [
      "Record visits, diagnoses, prescriptions, surgeries and implants, lab reports and vaccinations",
      "Issue digitally signed medical certificates with a QR code that cannot be forged",
      "Upload scans, discharge summaries and other documents to the patient's record",
      "Connect your own HIS or EMR through a standard FHIR R4 API, so records flow in automatically",
      "Manage doctors, departments and appointments, with a full activity log",
    ],
    cta: { to: "/register-hospital", label: "Register your hospital" },
  },
  {
    key: "verifiers", label: "Verifiers", Art: VerifierArt, accent: "amber",
    title: "Check a medical certificate in seconds",
    intro: "Airports, insurers, employers and universities can confirm that a certificate is genuine, without phoning the hospital and without seeing private medical data.",
    points: [
      "Scan the QR code or type the certificate number to get valid, expired or invalid",
      "Confirm a person's identity with name, age and gender only",
      "Request access to records; you see them only after the citizen approves",
      "Keep a history of every verification your organization has done",
    ],
    cta: { to: "/verify", label: "Verify a certificate" },
  },
  {
    key: "families", label: "Families", Art: FamilyArt, accent: "coral",
    title: "Look after the people you love",
    intro: "Link parents, children or a partner by their Aadhaar number. Each person decides how much of their own record the others may see.",
    points: [
      "Choose a sharing level for each relative: none, emergency only, summary or full",
      "In an emergency, family can see blood group, allergies and critical conditions",
      "Record hereditary conditions in your family medical history",
      "Change or stop sharing at any time",
    ],
    cta: { to: "/register", label: "Get started" },
  },
  {
    key: "regulators", label: "Regulators", Art: RegulatorArt, accent: "violet",
    title: "Oversight built in from day one",
    intro: "Only approved hospitals, doctors and verifiers can use the platform, and every action leaves a trace.",
    points: [
      "Approve or reject hospitals, doctors and verifier organizations",
      "Full audit trail of logins, record changes and data access",
      "Turn individual features on or off for each role, platform-wide",
      "Platform-wide statistics on registrations and activity",
    ],
    cta: { to: "/login?as=staff", label: "Admin log in" },
  },
];

const FEATURES = [
  { Icon: Icons.id, title: "One CareMyBit ID", text: "A unique ID for every citizen, linked to their Aadhaar and mobile number." },
  { Icon: Icons.history, title: "Medical history timeline", text: "Every visit with date, reason and notes, from every hospital, in one place." },
  { Icon: Icons.pill, title: "Digital prescriptions", text: "Medicines, dosage and duration, downloadable as a PDF." },
  { Icon: Icons.qr, title: "QR-verified certificates", text: "Fitness, vaccination and other certificates, digitally signed by the hospital." },
  { Icon: Icons.alert, title: "Emergency profile", text: "Blood group, allergies, conditions and emergency contacts when it matters most." },
  { Icon: Icons.family, title: "Family sharing", text: "Link relatives and choose exactly how much each one can see." },
  { Icon: Icons.file, title: "Documents & reports", text: "Lab reports, scans and discharge summaries stored securely with your record." },
  { Icon: Icons.eye, title: "Access log", text: "See who viewed your data and when. Nothing is hidden from you." },
];

const STEPS = [
  { n: 1, title: "Register in minutes", text: "Sign up with your Aadhaar number and mobile OTP. You get your CareMyBit ID straight away." },
  { n: 2, title: "Hospitals add your care", text: "When you visit a registered hospital, doctors record diagnoses, prescriptions, reports and certificates on your ID." },
  { n: 3, title: "You stay in control", text: "View everything, download your Health Card, set your emergency profile and decide what family can see." },
  { n: 4, title: "Share only with consent", text: "Verifiers check certificates by QR. Anything more needs your approval, and every access is logged." },
];

const FAQS = [
  { q: "What do I need to register?", a: "Your 12-digit Aadhaar number and a mobile number to receive a one-time password (OTP). Your CareMyBit ID is created as soon as you verify the OTP." },
  { q: "Who can see my medical records?", a: "You, and the hospitals you allow. A hospital always sees your name, CareMyBit ID and the records it wrote itself. To see what other hospitals recorded, it needs your OK: you read out an OTP at the desk or approve the request in the app, and you can revoke it any time. In an emergency a hospital can open your history for 24 hours; you are told immediately. Verifiers such as insurers only see records after you approve their request. Every access is recorded in your access log." },
  { q: "What happens when I move to another hospital?", a: "Nothing to carry. The new hospital finds you by CareMyBit ID, you approve access, and it sees your visits, diagnoses, prescriptions, reports and documents from every hospital, each marked with the hospital that recorded it. What the new hospital records is added to the same history." },
  { q: "How does a verifier check my certificate?", a: "Every certificate carries a QR code and a certificate number, signed by the issuing hospital. The verifier scans it or types the number and instantly sees whether it is valid, expired or invalid, along with the issuing hospital and doctor, but none of your other medical data." },
  { q: "Can I add my parents or children?", a: "Yes. Add a relative by their Aadhaar number and relationship. If they also have a CareMyBit, the accounts are linked and each of you chooses how much the other can see." },
  { q: "How is my Aadhaar number protected?", a: "It is encrypted (AES-256) before it is stored and only ever shown masked, like XXXX-XXXX-1234." },
  { q: "How does a hospital join?", a: "Register your hospital with its details and registration number. Once a platform administrator approves it, your staff can use the CareMyBit portal right away, and your IT team can create an API key to connect your existing hospital software through the FHIR R4 integration API." },
];

export function Nav() {
  const { session } = useAuth();
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  return (
    <header className="lp-nav">
      <div className="lp-wrap lp-nav-inner">
        <Link to="/" className="lp-logo" onClick={close}>
          <span className="lp-logo-mark"><BrandMark size={21} /></span>
          <span><Wordmark /></span>
        </Link>
        <nav className={`lp-links ${open ? "open" : ""}`}>
          <a href="/#how" onClick={close}>How it works</a>
          <a href="/#who" onClick={close}>Who it's for</a>
          <a href="/#security" onClick={close}>Security</a>
          <Link to="/developers" onClick={close}>Developers</Link>
          <Link to="/verify" onClick={close}>Verify</Link>
          <div className="lp-nav-cta">
            <InstallButton variant="landing" />
            {session ? (
              <Link className="lp-btn lp-btn-primary" to={DASHBOARD_PATH[session.role] || "/login"}>Open dashboard</Link>
            ) : (
              <>
                <Link className="lp-btn lp-btn-ghost" to="/login">Log in</Link>
                <Link className="lp-btn lp-btn-primary" to="/register">Get started</Link>
              </>
            )}
          </div>
        </nav>
        <button className="lp-burger" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}>
          <span /><span /><span />
        </button>
      </div>
    </header>
  );
}

function HeroCard() {
  return (
    <div className="lp-hero-art" aria-hidden="true">
      <div className="lp-blob" />
      <div className="lp-card3d">
        <div className="lp-hcard">
          <div className="lp-hcard-top">
            <span className="lp-hcard-brand"><BrandMark size={14} /> CareMyBit</span>
            <span className="lp-hcard-chip">Health Card</span>
          </div>
          <div className="lp-hcard-body">
            <div>
              <div className="lp-hcard-name">Ananya Verma</div>
              <div className="lp-hcard-id">CMB-IND-GJ-2026-00004821</div>
              <div className="lp-hcard-meta">
                <div><small>Blood group</small><b>B+</b></div>
                <div><small>Age</small><b>34</b></div>
                <div><small>Aadhaar</small><b>XXXX-1234</b></div>
              </div>
            </div>
            <div className="lp-hcard-qr"><QRCode size={88} /></div>
          </div>
        </div>
      </div>
      <div className="lp-float lp-float-1">
        <span className="lp-dot green"><Icons.check size={14} /></span>
        <div><b>Certificate valid</b><small>Medical Fitness · verified</small></div>
      </div>
      <div className="lp-float lp-float-2">
        <span className="lp-dot blue"><Icons.syringe size={14} /></span>
        <div><b>Vaccination added</b><small>City General Hospital</small></div>
      </div>
      <div className="lp-float lp-float-3">
        <span className="lp-dot amber"><Icons.lock size={14} /></span>
        <div><b>Access request</b><small>Insurer · awaiting your approval</small></div>
      </div>
    </div>
  );
}

function Audiences() {
  const [active, setActive] = useState(AUDIENCES[0].key);
  const a = AUDIENCES.find((x) => x.key === active);
  return (
    <section id="who" className="lp-section">
      <div className="lp-wrap">
        <div className="lp-head">
          <span className="lp-eyebrow">Who it's for</span>
          <h2>Built for everyone in the care journey</h2>
          <p>One shared, trusted record helps patients, the people treating them and the organizations that need proof.</p>
        </div>
        <div className="lp-tabs" role="tablist">
          {AUDIENCES.map((x) => (
            <button key={x.key} role="tab" aria-selected={x.key === active}
                    className={`lp-tab ${x.key === active ? "active" : ""}`} onClick={() => setActive(x.key)}>
              {x.label}
            </button>
          ))}
        </div>
        <div className={`lp-aud lp-accent-${a.accent}`} key={a.key}>
          <div className="lp-aud-art"><a.Art /></div>
          <div className="lp-aud-text">
            <h3>{a.title}</h3>
            <p>{a.intro}</p>
            <ul className="lp-checks">
              {a.points.map((p) => <li key={p}><span><Icons.check size={14} /></span>{p}</li>)}
            </ul>
            <Link className="lp-btn lp-btn-primary" to={a.cta.to}>{a.cta.label} <Icons.arrow size={16} /></Link>
          </div>
        </div>
      </div>
    </section>
  );
}

function VerifyBand() {
  const nav = useNavigate();
  const [cert, setCert] = useState("");
  const go = (e) => {
    e.preventDefault();
    nav(cert.trim() ? `/verify?cert=${encodeURIComponent(cert.trim())}` : "/verify");
  };
  return (
    <section className="lp-section lp-verify">
      <div className="lp-wrap lp-verify-inner">
        <div>
          <span className="lp-eyebrow light">For airports, insurers, employers & universities</span>
          <h2>Got a certificate to check?</h2>
          <p>Enter the certificate number printed on it. You'll see instantly whether it is genuine, and who issued it.</p>
        </div>
        <form className="lp-verify-form" onSubmit={go}>
          <input value={cert} onChange={(e) => setCert(e.target.value)} placeholder="Certificate number, e.g. MF-2026-000123" aria-label="Certificate number" />
          <button className="lp-btn lp-btn-white">Verify <Icons.arrow size={16} /></button>
        </form>
      </div>
    </section>
  );
}

function Faq() {
  const [open, setOpen] = useState(0);
  return (
    <section id="faq" className="lp-section">
      <div className="lp-wrap lp-faq-wrap">
        <div className="lp-head left">
          <span className="lp-eyebrow">FAQ</span>
          <h2>Questions people ask</h2>
          <p>Can't find your answer? Hospitals and verifier organizations can register online; a platform administrator reviews every application.</p>
        </div>
        <div className="lp-faq">
          {FAQS.map((f, i) => (
            <div key={f.q} className={`lp-faq-item ${open === i ? "open" : ""}`}>
              <button aria-expanded={open === i} onClick={() => setOpen(open === i ? -1 : i)}>
                {f.q}<span className="lp-faq-sign">{open === i ? "−" : "+"}</span>
              </button>
              {open === i && <p>{f.a}</p>}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

const SECURITY_LEVELS = [
  ["Who you are", ["One-time codes by SMS, burned after 5 wrong tries", "Strong passwords, stored with bcrypt",
    "Rate limits on every sign-in"]],
  ["What you can open", ["Approved hospitals and verified doctors only", "Patient consent before full history",
    "Search finds one patient, never a list"]],
  ["How data is kept", ["Aadhaar encrypted with AES-256", "Signed, tamper-proof certificates",
    "Uploads checked by content, max 10 MB"]],
  ["Who looked, and when", ["Every view and download logged", "Your sign-in history on the Security page",
    "Auto sign-out when idle, sign out of all devices"]],
];

export function Footer() {
  return (
    <footer className="lp-footer">
      <div className="lp-wrap lp-footer-grid">
        <div>
          <div className="lp-logo light"><span className="lp-logo-mark"><BrandMark size={21} /></span><span><Wordmark /></span></div>
          <p>Every bit of your health, in one place.</p>
        </div>
        <div>
          <h4>For you</h4>
          <Link to="/register">Create your ID</Link>
          <Link to="/login?as=patient">Log in</Link>
          <a href="/#faq">FAQ</a>
        </div>
        <div>
          <h4>For organizations</h4>
          <Link to="/register-hospital">Register a hospital</Link>
          <Link to="/verify">Verify a certificate</Link>
          <Link to="/login?as=staff">Staff log in</Link>
        </div>
        <div>
          <h4>Platform</h4>
          <a href="/#how">How it works</a>
          <a href="/#security">Privacy & security</a>
          <a href="/#who">Who it's for</a>
          <Link to="/developers">Hospital integration API</Link>
        </div>
      </div>
      <div className="lp-wrap lp-copy">© {new Date().getFullYear()} CareMyBit. All rights reserved.
        <span className="lp-legal"><Link to="/privacy">Privacy policy</Link><Link to="/terms">Terms of use</Link></span></div>
    </footer>
  );
}

export function Landing() {
  return (
    <div className="lp">
      <Nav />

      {/* Hero */}
      <section className="lp-hero">
        <div className="lp-wrap lp-hero-inner">
          <div className="lp-hero-text">
            <span className="lp-pill"><span className="lp-pulse" /> Digital health identity for India</span>
            <h1>One person.<br /><span>One medical identity.</span></h1>
            <p className="lp-lead">
              Your prescriptions, reports, vaccinations and certificates in one secure ID.
              Every hospital adds to it, and nothing is shared without your consent.
            </p>
            <div className="lp-hero-cta">
              <Link className="lp-btn lp-btn-primary lp-btn-lg" to="/register">Get your CareMyBit ID <Icons.arrow size={18} /></Link>
              <Link className="lp-btn lp-btn-ghost lp-btn-lg" to="/register-hospital">Register a hospital</Link>
            </div>
            <ul className="lp-trust">
              <li><Icons.shield size={16} /> Consent-first sharing</li>
              <li><Icons.qr size={16} /> QR-verified certificates</li>
              <li><Icons.lock size={16} /> Encrypted Aadhaar</li>
            </ul>
          </div>
          <HeroCard />
        </div>
      </section>

      {/* Value strip */}
      <section className="lp-strip">
        <div className="lp-wrap lp-strip-grid">
          {[
            ["1 ID", "for every record, from every hospital"],
            ["Seconds", "to verify a certificate by QR"],
            ["You decide", "who sees what, and for how long"],
            ["100%", "of access to your data is logged"],
          ].map(([big, small]) => (
            <div key={big}><b>{big}</b><span>{small}</span></div>
          ))}
        </div>
      </section>

      {/* Problem / solution */}
      <section className="lp-section">
        <div className="lp-wrap lp-split">
          <div className="lp-problem">
            <span className="lp-eyebrow">The problem</span>
            <h2>Medical records today are scattered</h2>
            <ul className="lp-x">
              <li>Paper files get lost, and every new hospital starts from zero</li>
              <li>Tests are repeated because earlier reports can't be found</li>
              <li>In an emergency, doctors don't know your blood group or allergies</li>
              <li>Fake medical certificates are hard to spot</li>
            </ul>
          </div>
          <div className="lp-solution">
            <span className="lp-eyebrow">The CareMyBit way</span>
            <h2>One trusted record that follows you</h2>
            <ul className="lp-checks">
              <li><span><Icons.check size={14} /></span>Every hospital adds to the same record, so your history is always complete</li>
              <li><span><Icons.check size={14} /></span>Earlier reports and prescriptions are one tap away</li>
              <li><span><Icons.check size={14} /></span>Your emergency profile is ready when it's needed</li>
              <li><span><Icons.check size={14} /></span>Certificates are signed by the hospital and verified by QR</li>
            </ul>
          </div>
        </div>
      </section>

      {/* How it works */}
      <section id="how" className="lp-section lp-soft">
        <div className="lp-wrap">
          <div className="lp-head">
            <span className="lp-eyebrow">How it works</span>
            <h2>From sign-up to sharing, in four steps</h2>
          </div>
          <ol className="lp-steps">
            {STEPS.map((s) => (
              <li key={s.n}>
                <span className="lp-step-n">{s.n}</span>
                <h3>{s.title}</h3>
                <p>{s.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <Audiences />

      {/* Features */}
      <section id="features" className="lp-section lp-soft">
        <div className="lp-wrap">
          <div className="lp-head">
            <span className="lp-eyebrow">Features</span>
            <h2>Everything your health record needs</h2>
          </div>
          <div className="lp-features">
            {FEATURES.map(({ Icon, title, text }) => (
              <div key={title} className="lp-feature">
                <span className="lp-feature-icon"><Icon /></span>
                <h3>{title}</h3>
                <p>{text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Security */}
      <section id="security" className="lp-section lp-dark">
        <div className="lp-wrap">
          <div className="lp-head">
            <span className="lp-eyebrow light">Privacy & security</span>
            <h2>Private by design</h2>
            <p>Your health data is sensitive. CareMyBit is built so that you stay in control of it.</p>
          </div>
          <div className="lp-sec-grid">
            {[
              [Icons.shield, "Consent first", "Organizations see your records only after you approve, and only until the consent expires."],
              [Icons.lock, "Encrypted Aadhaar", "Aadhaar numbers are encrypted with AES-256 and only ever shown masked."],
              [Icons.qr, "Tamper-proof certificates", "Each certificate is digitally signed by the issuing hospital, so edits are detected."],
              [Icons.eye, "Full transparency", "Every view of your data is logged, and you can see the log yourself."],
              [Icons.hospital, "Approved providers only", "Hospitals, doctors and verifiers are reviewed before they can use the platform."],
              [Icons.id, "Minimum data", "Identity checks reveal only name, age and gender. No medical data without consent."],
            ].map(([Icon, t, d]) => (
              <div key={t} className="lp-sec">
                <span className="lp-sec-icon"><Icon /></span>
                <h3>{t}</h3>
                <p>{d}</p>
              </div>
            ))}
          </div>

          <div className="lp-levels">
            <h3>Four levels of protection</h3>
            <ol>
              {SECURITY_LEVELS.map(([title, items], i) => (
                <li key={title}>
                  <span className="lp-level-n">Level {i + 1}</span>
                  <b>{title}</b>
                  <ul>{items.map((x) => <li key={x}>{x}</li>)}</ul>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </section>

      <VerifyBand />
      <Faq />

      {/* Final CTA */}
      <section className="lp-section">
        <div className="lp-wrap">
          <div className="lp-final">
            <div>
              <h2>Your health record, finally in one place</h2>
              <p>Create your CareMyBit ID today. It takes a few minutes.</p>
            </div>
            <div className="lp-final-cta">
              <Link className="lp-btn lp-btn-white lp-btn-lg" to="/register">Create your CareMyBit ID</Link>
              <Link className="lp-btn lp-btn-outline-white lp-btn-lg" to="/login">Log in</Link>
            </div>
          </div>
        </div>
      </section>

      <Footer />
    </div>
  );
}
