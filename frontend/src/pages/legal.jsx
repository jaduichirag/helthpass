import { useEffect } from "react";
import { Link } from "react-router-dom";
import { Nav, Footer } from "./landing";
import { usePublicConfig } from "../hooks";

// Plain-language privacy policy and terms, written for India's Digital Personal Data
// Protection Act 2023. The contact address comes from the server (PRIVACY_CONTACT_EMAIL).
const UPDATED = "24 December 2026";

function Contact() {
  const cfg = usePublicConfig();
  return cfg.privacy_contact
    ? <a href={`mailto:${cfg.privacy_contact}`}>{cfg.privacy_contact}</a>
    : <>the contact shown under <i>Help</i> once you log in</>;
}

function LegalPage({ title, intro, sections }) {
  useEffect(() => { document.title = `${title} · CareMyBit`; window.scrollTo(0, 0); }, [title]);
  return (
    <div className="lp">
      <Nav />
      <main className="lp-wrap legal">
        <h1>{title}</h1>
        <p className="legal-updated">Last updated {UPDATED}</p>
        <p className="legal-intro">{intro}</p>
        <nav className="legal-toc" aria-label="Contents">
          {sections.map(([h], i) => <a key={h} href={`#s${i + 1}`}>{i + 1}. {h}</a>)}
        </nav>
        {sections.map(([h, body], i) => (
          <section key={h} id={`s${i + 1}`}><h2>{i + 1}. {h}</h2>{body}</section>
        ))}
      </main>
      <Footer />
    </div>
  );
}

export function Privacy() {
  return <LegalPage title="Privacy policy"
    intro="CareMyBit keeps your medical records from every hospital in one place. They are yours. This page explains, in plain words, what we keep, who can see it and what you can do about it. It follows India's Digital Personal Data Protection Act, 2023."
    sections={[
      ["Who we are", <p>CareMyBit ("we") runs this app and decides how your data is used, so under the law we are the <b>Data Fiduciary</b>. You are the <b>Data Principal</b>. Hospitals that use CareMyBit to write your records are responsible for what they write.</p>],
      ["What we keep", <>
        <ul>
          <li><b>Who you are:</b> name, date of birth, gender, blood group, mobile number and address. Your Aadhaar number is stored <b>encrypted</b>; the app only ever shows its last 4 digits.</li>
          <li><b>Your health records:</b> visits and doctors' notes, conditions, allergies, prescriptions, vital signs, lab reports, scans (X-ray, CT, MRI), vaccinations, surgeries and implants, hospital stays, referrals and certificates. Hospitals that treat you add these.</li>
          <li><b>People you choose:</b> family members, emergency contacts and family medical history.</li>
          <li><b>Security records:</b> when you log in, from which device and network, and <b>every time someone opens your records</b>, so you can see it in your Access log.</li>
        </ul>
        <p>We do not keep your OTPs after they are used, and we never ask for bank or card details.</p>
      </>],
      ["Why we use it", <>
        <ul>
          <li>To keep your health record and show it to you.</li>
          <li>To share it with the hospitals, family members and organizations <b>you choose</b>.</li>
          <li>To help doctors treat you in an emergency (see section 4).</li>
          <li>To keep your account safe, find misuse, and meet legal duties.</li>
        </ul>
        <p><b>We do not sell your data, show you advertising, or use your records for marketing.</b> We do not use your records for research unless you separately agree.</p>
      </>],
      ["Who can see your records", <>
        <ul>
          <li><b>You</b>, always.</li>
          <li><b>A hospital that treated you</b> sees the records it wrote.</li>
          <li><b>Another hospital</b> sees your records from other hospitals only after you agree: you read out an OTP sent to your phone, or you approve the request in the app. You can stop it at any time on the Sharing page.</li>
          <li><b>In an emergency</b>, when you can't agree, a hospital can open your records for a short time ("break-glass"). It must give a reason, you are told straight away, and it is recorded in your Access log.</li>
          <li><b>Family members</b> you share with, at the level you pick (emergency only, basic or full).</li>
          <li><b>Organizations</b> (for example an employer checking a fitness certificate) only after you approve each request.</li>
          <li><b>CareMyBit staff</b> only to fix a problem you report or to protect the service. This is logged.</li>
          <li><b>Our service providers</b> who host the app and store files for us, under contract, only to run CareMyBit.</li>
          <li><b>Authorities</b> only when the law requires it.</li>
        </ul>
        <p>Waiting-room TV screens show token numbers only, never names.</p>
      </>],
      ["How we protect it", <ul>
        <li>All traffic is encrypted (HTTPS). Aadhaar numbers are encrypted in the database.</li>
        <li>Files and scans are in private storage and are only given out after checking who is asking and whether they are allowed.</li>
        <li>Logins are protected by OTP or password, with limits on repeated attempts. You can end every session at once from the Security page.</li>
        <li>Every look at your records is logged, and you can see that log.</li>
      </ul>],
      ["Your rights", <>
        <ul>
          <li><b>See and download your data:</b> <Link to="/my-data">My data</Link> → <i>Download my data</i> gives you a copy of everything, readable and in a standard format.</li>
          <li><b>Correct it:</b> edit your profile yourself. For a medical record, ask the hospital that wrote it; only they can change it.</li>
          <li><b>Withdraw consent:</b> stop sharing with a hospital, family member or organization on the <Link to="/sharing">Sharing</Link> page. This doesn't undo what was already shared.</li>
          <li><b>Delete your account:</b> <Link to="/my-data">My data</Link> → <i>Delete my account</i> (see section 7).</li>
          <li><b>Nominate someone</b> to act for you if you die or can no longer act: write to us (section 11).</li>
          <li><b>Complain</b> to us first (section 11). If you aren't satisfied, you can go to the Data Protection Board of India.</li>
        </ul>
      </>],
      ["How long we keep it", <>
        <p>We keep your records while your account is open.</p>
        <p>If you ask to delete your account, it is closed straight away: hospitals can no longer find you in search, and other hospitals lose access. Your records are then <b>kept safely for a waiting period</b> before being erased for good. The period is at least <b>30 days</b>. If a hospital that treated you has to keep records longer, its period applies: 6 months, 1 year, 5 years, or permanently. My data shows you the exact date. Until then you can log in, download everything, or cancel.</p>
        <p>Security logs (who opened a record, and when) are kept after deletion without your details, so misuse can still be investigated. Hospitals may also keep their own copies in their own systems, as the law requires them to.</p>
      </>],
      ["On your device", <p>The app saves your login and, for hospital staff, a copy of recently opened pages so it can work without internet. These are removed when you log out. We use no advertising or tracking cookies.</p>],
      ["Children", <p>If you are under 18, a parent or guardian must create and manage your account and agree on your behalf.</p>],
      ["Changes to this policy", <p>If we change this policy in a way that matters, we will tell you in the app before it applies. The date at the top shows the latest version.</p>],
      ["Contact and complaints", <p>For questions, to use your rights or to complain, contact our Grievance Officer at <Contact />. We reply within 30 days.</p>],
    ]} />;
}

export function Terms() {
  return <LegalPage title="Terms of use"
    intro="These terms are the agreement between you and CareMyBit when you use the app or website. Please read them with the Privacy policy."
    sections={[
      ["What CareMyBit is", <p>CareMyBit is a place to keep and share your medical records. It is <b>not a doctor and does not give medical advice</b>. Always ask a qualified doctor about your health. <b>In an emergency, call 112 or 108</b>; don't rely on the app.</p>],
      ["Your account", <ul>
        <li>Give true details. One account per person.</li>
        <li>Keep your phone, OTPs and passwords to yourself. Tell us at once if you think someone else used your account.</li>
        <li>You are responsible for who you choose to share your records with.</li>
      </ul>],
      ["Records in the app", <p>Each hospital is responsible for the records it writes. CareMyBit shows them as they were written and records who wrote them and when. If something is wrong, ask that hospital to correct it.</p>],
      ["Hospitals, doctors and staff", <ul>
        <li>Only register a hospital you are allowed to represent. Hospitals are approved before they can use the app.</li>
        <li>Open a patient's records only to treat them or for another lawful reason. Ask for the patient's consent where the app requires it, and use emergency ("break-glass") access only in a real emergency, with an honest reason.</li>
        <li>Keep staff logins and API keys secret, and remove staff who leave.</li>
        <li>Choose how long patients' records are kept after they delete their account (Hospital → Record keeping) in line with the law that applies to you.</li>
        <li>Every look at a record is logged and shown to the patient.</li>
      </ul>],
      ["Fair use", <p>Don't try to get into accounts or data that aren't yours, break or overload the service, copy it, or use it for anything illegal. We may suspend accounts that do.</p>],
      ["The service", <p>We work to keep CareMyBit available and safe, but it may sometimes be slow or unavailable, for example during maintenance. Keep your own copy of important documents; you can download all your data at any time.</p>],
      ["Our responsibility", <p>As far as the law allows, CareMyBit is not liable for decisions made using records in the app, for records written by hospitals, or for losses caused by events outside our control. Nothing here limits rights you have under Indian consumer or data-protection law.</p>],
      ["Ending your use", <p>You can delete your account at any time from My data. We may suspend or close accounts that break these terms; where we can, we will tell you first.</p>],
      ["Changes", <p>We may update these terms. If a change matters, we will tell you in the app before it applies.</p>],
      ["Law", <p>These terms are governed by the laws of India. Questions: <Contact />.</p>],
    ]} />;
}
