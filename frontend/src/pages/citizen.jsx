import { useState } from "react";
import { MobileInput, isMobile } from "../mobile";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useData } from "../hooks";
import { t, locale } from "../i18n";
import { Badge, PageTitle, Empty, Modal, BrandMark, ActivityFeed, GettingStarted, PageLoader } from "../components";
import { PeopleILookAfter, MyCarers } from "./family";
import { MedicinesPanel, VaccinesPanel, SummaryPanel, FamilyToday } from "./familycare";

function Loading({ q }) { return q.loading ? <PageLoader /> : q.error ? <div className="error">{q.error}</div> : null; }

const KIND_LABEL = { visit: "Visit", prescription: "Prescription", surgery: "Surgery", report: "Report",
  diagnosis: "Diagnosis", certificate: "Certificate", vaccination: "Vaccination", document: "Document",
  vitals: "Vitals", admission: "Admission", discharge: "Discharge", referral: "Referral", scan: "Scan" };

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? t("Good morning") : h < 17 ? t("Good afternoon") : t("Good evening");
}

export function CitizenDashboard() {
  const q = useData("/citizens/dashboard");
  const qr = useData("/citizens/qr");
  const photo = useData("/citizens/photo");
  const tl = useData("/citizens/timeline");
  const access = useData("/care-access/mine");
  const notes = useData("/citizens/notifications");
  const ap = useData("/appointments/mine");
  const del = useData("/citizens/me/deletion");
  if (q.loading || q.error) return <><PageTitle title="Dashboard" /><Loading q={q} /></>;
  const d = q.data;
  const first = (d.profile.name || "").split(" ")[0];
  const pending = (access.data || []).filter((g) => g.status === "pending" && g.method === "app");
  const withAccess = (access.data || []).filter((g) => g.status === "active");
  const unread = (notes.data || []).filter((n) => n.status === "unread").length;
  const recent = (tl.data || []).slice(0, 6);

  return (
    <>
      <div className="dash-head">
        <div>
          <h1>{greeting()}, {first}</h1>
          <p className="muted">{new Date().toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long" })}</p>
        </div>
      </div>

      <MyCarers compact />
      <FamilyToday />
      {del.data?.scheduled && (
        <div className="alert-strip danger-strip">
          <div><b>{t("Your account is closed")}</b>{del.data.keep_forever ? `. ${t("Your records are kept permanently.")}` : ` ${t("and will be deleted on {date}.", { date: new Date(del.data.delete_on).toLocaleDateString(locale(), { day: "numeric", month: "long", year: "numeric" }) })}`}</div>
          <Link className="btn" to="/my-data">{t("Keep my account")}</Link>
        </div>
      )}
      {pending.map((g) => (
        <div key={g.id} className="alert-strip">
          <div><b>{g.hospital_name}</b> {t("wants to see your full medical history")}{g.reason ? ` (${g.reason})` : ""}.</div>
          <Link className="btn" to="/sharing">{t("Review")}</Link>
        </div>
      ))}
      {!d.emergency_profile_complete && (
        <div className="alert-strip soft">
          <div><b>{t("Finish your emergency profile.")}</b> {t("Add an emergency contact so doctors can reach your family.")}</div>
          <Link className="btn secondary" to="/emergency">{t("Complete")}</Link>
        </div>
      )}

      <GettingStarted role="citizen" />

      <div className="dash-top">
        <div className="hcard">
          <div className="hcard-top"><span className="hcard-brand"><BrandMark size={15} /> CareMyBit</span><span className="hcard-chip">{t("Health card")}</span></div>
          <div className="hcard-body">
            {photo.data?.photo ? <img className="hcard-photo" src={photo.data.photo} alt="" />
              : photo.data && <Link to="/profile#photo" className="hcard-photo add">{t("Add photo")}</Link>}
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="hcard-name">{d.profile.name}</div>
              <div className="hcard-id">{d.profile.healthpass_id}</div>
              <div className="hcard-meta">
                <div><small>{t("Blood group")}</small><b>{d.profile.blood_group || "—"}</b></div>
                <div><small>{t("Age")}</small><b>{d.profile.age ?? "—"}</b></div>
                <div><small>{t("Gender")}</small><b>{d.profile.gender ? t(d.profile.gender) : "—"}</b></div>
              </div>
            </div>
            {qr.data?.qr_image && <img className="hcard-qr" src={qr.data.qr_image} alt="CareMyBit QR code" />}
          </div>
          <button className="hcard-dl" onClick={() => api.download("/citizens/health-card", "HealthCard.pdf")}>{t("Download card (PDF)")}</button>
          <span className="hcard-note">{t("Two-sided card: front, back, and a sheet to print at home")}</span>
        </div>

        <div className="tiles">
          <Link to="/diseases" className="tile"><b>{d.active_diseases.length}</b><span>{t("Active conditions")}</span></Link>
          <Link to="/prescriptions" className="tile"><b>{d.recent_prescriptions.length}</b><span>{t("Prescriptions")}</span></Link>
          <Link to="/sharing" className="tile"><b>{withAccess.length}</b><span>{t("Hospitals with access")}</span></Link>
          <Link to="/notifications" className="tile"><b>{unread}</b><span>{t("Unread notifications")}</span></Link>
        </div>
      </div>

      <div className="overview-grid" style={{ marginTop: 16 }}>
        <div className="card">
          <div className="card-head"><h3>{t("Recent activity")}</h3><Link to="/history" className="small">{t("View all")} →</Link></div>
          {recent.length ? (
            <ul className="timeline">
              {recent.map((e, i) => (
                <li key={i}>
                  <span className={`tl-dot k-${e.kind}`} />
                  <div className="tl-body">
                    <div className="tl-top"><span className="tl-kind">{t(KIND_LABEL[e.kind] || e.kind)}</span>
                      <span className="tl-date">{new Date(e.date).toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" })}</span></div>
                    <div className="tl-title">{e.kind === "scan" && e.ref_id ? <Link to={`/scans/${e.ref_id}`}>{e.title}</Link> : e.title}</div>
                    {e.description && <div className="tl-sub">{e.description}</div>}
                  </div>
                  {e.hospital && <span className="src-tag">{e.hospital}</span>}
                </li>
              ))}
            </ul>
          ) : <Empty text="Nothing recorded yet. When a hospital treats you, it shows up here." />}
        </div>
        <div className="side-stack">
          <UpcomingCard data={ap.data} reload={ap.reload} />
          <div className="card">
            <h3>{t("Active conditions")}</h3>
            {d.active_diseases.length
              ? <div className="pill-list">{d.active_diseases.map((n) => <span key={n}>{n}</span>)}</div>
              : <p className="muted small">{t("None recorded.")}</p>}
          </div>
          <div className="card">
            <h3>{t("Quick links")}</h3>
            <div className="quick-links">
              {[["/documents", "Documents"], ["/certificates", "Certificates"], ["/family", "Family"], ["/emergency", "Emergency profile"],
                ["/sharing", "Sharing"], ["/access-logs", "Access log"]].map(([to, l]) => <Link key={to} to={to}>{t(l)}</Link>)}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

// The patient's photo: on the health card, and next to their name at the hospital desk.
function PhotoCard({ photo, onChange }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const pick = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true); setMsg(null);
    try {
      const fd = new FormData(); fd.append("file", file);
      const r = await api.upload("/citizens/photo", fd);
      onChange(r.photo); setMsg({ ok: true, text: t("Photo saved. Download your card again to get it with the new photo.") });
    } catch (x) { setMsg({ ok: false, text: x.message }); }
    setBusy(false);
  };
  const remove = async () => {
    if (!window.confirm(t("Remove your photo?"))) return;
    try { await api.del("/citizens/photo"); onChange(null); setMsg(null); } catch (x) { setMsg({ ok: false, text: x.message }); }
  };
  return (
    <div className="card photo-card" id="photo" style={{ marginTop: 16 }}>
      <div className="photo-frame">{photo ? <img src={photo} alt={t("Your photo")} /> : <span>{t("No photo")}</span>}</div>
      <div className="photo-main">
        <h3 style={{ marginTop: 0 }}>{t("Photo for your health card")}</h3>
        <p className="muted small">{t("It appears on your health card and next to your name when a hospital opens your file, so staff can see it's you. Face the camera on a plain background, without sunglasses or a cap.")}</p>
        {msg && <div className={msg.ok ? "success" : "error"} style={{ margin: "8px 0" }}>{msg.text}</div>}
        <div className="row tight" style={{ flexWrap: "wrap" }}>
          <label className={`btn ${busy ? "disabled" : ""}`}>
            {busy ? t("Saving…") : photo ? t("Change photo") : t("Upload photo")}
            <input type="file" accept="image/jpeg,image/png,image/webp" hidden disabled={busy} onChange={pick} />
          </label>
          <label className={`btn ghost mobile-only ${busy ? "disabled" : ""}`}>
            {t("Take a selfie")}
            <input type="file" accept="image/*" capture="user" hidden disabled={busy} onChange={pick} />
          </label>
          {photo && <button className="btn ghost danger-text" onClick={remove}>{t("Remove")}</button>}
        </div>
        <p className="muted small" style={{ marginBottom: 0 }}>{t("JPG, PNG or WebP, up to 8 MB. It is cropped to passport shape and any location data in the file is removed.")}</p>
      </div>
    </div>
  );
}

export function Profile() {
  const q = useData("/citizens/profile");
  const ph = useData("/citizens/photo");
  const photo = ph.data?.photo || null;
  const [form, setForm] = useState(null);
  const [msg, setMsg] = useState(null);
  if (q.loading || q.error) return <><PageTitle title="Profile" /><Loading q={q} /></>;
  const p = form || q.data;
  const dirty = form !== null;
  const set = (k) => (e) => setForm({ ...p, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const save = async () => {
    setMsg(null);
    try { await api.put("/citizens/profile", p); setMsg({ ok: true, text: "Profile saved." }); setForm(null); q.reload(); }
    catch (e) { setMsg({ ok: false, text: e.message }); }
  };
  return (
    <>
      <PageTitle title="Profile" />
      {msg && <div className={msg.ok ? "success" : "error"}>{msg.text}</div>}
      <div className="card patient-head">
        {photo ? <img className="ph-avatar photo" src={photo} alt="" />
          : <div className="ph-avatar">{`${(p.first_name || "?")[0]}${(p.last_name || "")[0] || ""}`.toUpperCase()}</div>}
        <div className="ph-main">
          <h1>{p.first_name} {p.last_name || ""}</h1>
          <div className="ph-id">{p.healthpass_id}</div>
          <div className="ph-chips">
            <span>Aadhaar XXXX-XXXX-{p.aadhaar_last4 || "····"}</span>
            {p.blood_group && <span className="blood">{p.blood_group}</span>}
            {p.organ_donor && <span>Organ donor</span>}
          </div>
        </div>
      </div>

      <PhotoCard photo={photo} onChange={(v) => ph.setData({ photo: v })} />

      <div className="card section-gap-sm" style={{ marginTop: 16 }}>
        <h3>Personal details</h3>
        <div className="form-grid">
          <div><label>First name</label><input value={p.first_name || ""} onChange={set("first_name")} /></div>
          <div><label>Last name</label><input value={p.last_name || ""} onChange={set("last_name")} /></div>
          <div><label>Date of birth</label><input type="date" value={p.dob || ""} onChange={set("dob")} /></div>
          <div><label>Gender</label>
            <select value={p.gender || ""} onChange={set("gender")}><option value="">—</option><option>Male</option><option>Female</option><option>Other</option></select></div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <h3>Medical & insurance</h3>
        <div className="form-grid">
          <div><label>Blood group</label>
            <select value={p.blood_group || ""} onChange={set("blood_group")}><option value="">—</option>{["O+","O-","A+","A-","B+","B-","AB+","AB-"].map((b) => <option key={b}>{b}</option>)}</select></div>
          <div><label>Insurance</label><input value={p.insurance_info || ""} onChange={set("insurance_info")} placeholder="Provider and policy number" /></div>
        </div>
        <label className="check" style={{ marginTop: 14 }}>
          <input type="checkbox" checked={!!p.organ_donor} onChange={set("organ_donor")} /> I am a registered organ donor
        </label>
      </div>

      <div className="save-bar">
        <span className="muted small">{dirty ? "You have unsaved changes." : "Your CareMyBit ID and Aadhaar can't be changed here."}</span>
        <div className="row tight">
          {dirty && <button className="btn ghost" onClick={() => setForm(null)}>Discard</button>}
          <button className="btn" onClick={save} disabled={!dirty}>Save changes</button>
        </div>
      </div>
    </>
  );
}

export function Diseases() {
  const q = useData("/diseases");
  return (
    <>
      <PageTitle title="Diseases" />
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Condition</th><th>Diagnosed</th><th>Status</th><th>Notes</th></tr></thead>
          <tbody>{q.data.map((d) => (
            <tr key={d.id}><td>{d.disease_name}</td><td>{d.diagnosis_date || "—"}</td><td><Badge status={d.status} /></td><td>{d.notes || "—"}</td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No diagnoses yet. When a doctor records a condition, it appears here." />)}
    </>
  );
}

export function Prescriptions() {
  const q = useData("/prescriptions");
  return (
    <>
      <PageTitle title="Prescriptions" />
      <Loading q={q} />
      {q.data && (q.data.length ? q.data.map((rx) => (
        <div className="card section-gap" key={rx.id}>
          <div className="page-title"><h3 style={{ fontSize: 16 }}>{rx.prescription_number}</h3>
            <div className="row" style={{ flex: "0 0 auto", alignItems: "center" }}>
              <span className="muted">{new Date(rx.prescription_date).toLocaleDateString()}</span>
              <button className="btn secondary" onClick={() => api.download(`/prescriptions/${rx.id}/pdf`, `${rx.prescription_number}.pdf`)}>⬇ PDF</button>
            </div></div>
          {rx.diagnosis && <p className="muted">Diagnosis: {rx.diagnosis}</p>}
          <table>
            <thead><tr><th>Medicine</th><th>Dosage</th><th>Frequency</th><th>Duration</th></tr></thead>
            <tbody>{rx.items.map((it) => (
              <tr key={it.id}><td>{it.medicine_name}</td><td>{it.dosage}</td><td>{it.frequency}</td><td>{it.duration}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )) : <Empty text="No prescriptions yet. Medicines your doctors prescribe will be listed here, ready to show at any pharmacy." />)}
    </>
  );
}

export function Surgeries() {
  const q = useData("/surgeries");
  return (
    <>
      <PageTitle title="Surgeries" />
      <Loading q={q} />
      {q.data && (q.data.length ? q.data.map((s) => (
        <div className="card section-gap" key={s.id}>
          <div className="page-title"><h3 style={{ fontSize: 16 }}>{s.surgery_name}</h3>
            <Badge status={s.status} /></div>
          <table><tbody>
            <tr><th>Date</th><td>{new Date(s.surgery_date).toLocaleDateString()}</td></tr>
            <tr><th>Department</th><td>{s.department || "—"}</td></tr>
            <tr><th>Outcome</th><td>{s.outcome || "—"}</td></tr>
          </tbody></table>
          {s.implants?.length > 0 && (
            <div className="section-gap"><b>Implants</b>
              <table><thead><tr><th>Type</th><th>Manufacturer</th><th>Serial</th></tr></thead>
              <tbody>{s.implants.map((i) => <tr key={i.id}><td>{i.implant_type}</td><td>{i.manufacturer}</td><td>{i.serial_number}</td></tr>)}</tbody></table>
            </div>
          )}
        </div>
      )) : <Empty text="No surgeries recorded. Operations and implants added by a hospital show up here." />)}
    </>
  );
}

export function Reports() {
  const q = useData("/reports");
  return (
    <>
      <PageTitle title="Medical Reports" />
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Number</th><th>Type</th><th>Date</th><th>Status</th></tr></thead>
          <tbody>{q.data.map((r) => <tr key={r.id}><td>{r.report_number}</td><td>{r.report_type}</td><td>{new Date(r.report_date).toLocaleDateString()}</td><td><Badge status={r.status} /></td></tr>)}</tbody>
        </table></div>
      ) : <Empty text="No lab reports yet. Blood tests and scans from your hospitals will appear here." />)}
    </>
  );
}

export function Vaccinations() {
  const q = useData("/vaccinations");
  return (
    <>
      <PageTitle title="Vaccinations" />
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Vaccine</th><th>Dose</th><th>Date</th><th>Next due</th></tr></thead>
          <tbody>{q.data.map((v) => <tr key={v.id}><td>{v.vaccine_name}</td><td>{v.dose_number}</td><td>{v.vaccination_date}</td><td>{v.next_due_date || "—"}</td></tr>)}</tbody>
        </table></div>
      ) : <Empty text="No vaccinations yet. Ask your hospital to record vaccines when you get them." />)}
    </>
  );
}

export function Certificates() {
  const q = useData("/certificates");
  const [qr, setQr] = useState(null);
  const showQr = async (id) => {
    const r = await api.get(`/certificates/${id}/qr`);
    setQr(r);
  };
  return (
    <>
      <PageTitle title="Certificates" />
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Type</th><th>Number</th><th>Issued</th><th>Expires</th><th>Status</th><th></th></tr></thead>
          <tbody>{q.data.map((c) => (
            <tr key={c.id}><td>{c.certificate_type}</td><td>{c.certificate_number}</td><td>{c.issue_date}</td>
              <td>{c.expiry_date || "—"}</td><td><Badge status={c.status} /></td>
              <td><button className="btn secondary" onClick={() => showQr(c.id)}>QR</button></td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No certificates yet. Fitness, vaccination or implant certificates from a hospital appear here, each with a QR code anyone can verify." />)}
      {qr && (
        <Modal title={qr.certificate_number} onClose={() => setQr(null)}>
          <div style={{ textAlign: "center" }}>
            <img className="qr" src={qr.qr_image} alt="QR" />
            <p className="muted" style={{ fontSize: 13 }}>{qr.issuing_hospital} · {qr.issuing_doctor}</p>
            <p className="muted" style={{ fontSize: 12 }}>Anyone can validate this at the public verification page.</p>
          </div>
        </Modal>
      )}
    </>
  );
}

export function Emergency() {
  const q = useData("/citizens/emergency-profile");
  const [c, setC] = useState({ name: "", relationship_type: "", mobile_number: "" });
  const add = async () => { await api.post("/citizens/emergency-contacts", c); setC({ name: "", relationship_type: "", mobile_number: "" }); q.reload(); };
  if (q.loading || q.error) return <><PageTitle title="Emergency Profile" /><Loading q={q} /></>;
  const d = q.data;
  return (
    <>
      <PageTitle title="Emergency Profile" />
      <div className="card">
        <table><tbody>
          <tr><th>Blood group</th><td>{d.blood_group || "—"}</td></tr>
          <tr><th>Allergies</th><td>{d.allergies.join(", ") || "None"}</td></tr>
          <tr><th>Critical conditions</th><td>{d.critical_diseases.join(", ") || "None"}</td></tr>
          <tr><th>Organ donor</th><td>{d.organ_donor ? "Yes" : "No"}</td></tr>
          <tr><th>Insurance</th><td>{d.insurance_info || "—"}</td></tr>
        </tbody></table>
      </div>
      <div className="card section-gap">
        <h3>Emergency contacts</h3>
        {d.emergency_contacts.length ? (
          <table><thead><tr><th>Name</th><th>Relationship</th><th>Mobile</th></tr></thead>
            <tbody>{d.emergency_contacts.map((e) => <tr key={e.id}><td>{e.name}</td><td>{e.relationship_type}</td><td>{e.mobile_number}</td></tr>)}</tbody></table>
        ) : <Empty text="No emergency contacts. Add someone doctors can call if you cannot speak." />}
        <div className="row section-gap">
          <input placeholder="Name" value={c.name} onChange={(e) => setC({ ...c, name: e.target.value })} />
          <input placeholder="Relationship" value={c.relationship_type} onChange={(e) => setC({ ...c, relationship_type: e.target.value })} />
          <MobileInput value={c.mobile_number} onChange={(v) => setC({ ...c, mobile_number: v })} placeholder={t("Mobile number")} />
          <button className="btn" onClick={add} disabled={!c.name || (c.mobile_number && !isMobile(c.mobile_number))}>Add</button>
        </div>
      </div>
    </>
  );
}

const CONSENT_LABEL = { one_time: "One time", "24h": "24 hours", "7d": "7 days", "30d": "30 days", permanent: "Until revoked" };

export function Consent({ embedded }) {
  const q = useData("/consents");
  const [form, setForm] = useState({ grantee_label: "", consent_type: "7d", purpose: "", scope: "" });
  const grant = async () => { await api.post("/consents", form); setForm({ grantee_label: "", consent_type: "7d", purpose: "", scope: "" }); q.reload(); };
  const revoke = async (id) => { await api.del(`/consents/${id}`); q.reload(); };
  return (
    <>
      {!embedded && <PageTitle title="Consent" />}
      <div className="card">
        <h3>Share with an organization</h3>
        <p className="muted" style={{ marginTop: 2 }}>For an insurer, employer or school that is not on CareMyBit as a hospital. They can see your shared records until the time runs out or you revoke it.</p>
        <div className="row">
          <input placeholder="Organization name" value={form.grantee_label} onChange={(e) => setForm({ ...form, grantee_label: e.target.value })} />
          <select value={form.consent_type} onChange={(e) => setForm({ ...form, consent_type: e.target.value })}>
            <option value="one_time">One time</option><option value="24h">24 hours</option>
            <option value="7d">7 days</option><option value="30d">30 days</option><option value="permanent">Until I revoke it</option>
          </select>
          <input placeholder="Purpose" value={form.purpose} onChange={(e) => setForm({ ...form, purpose: e.target.value })} />
          <button className="btn" onClick={grant} disabled={!form.grantee_label}>Share</button>
        </div>
      </div>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card section-gap"><table>
          <thead><tr><th>Organization</th><th>For</th><th>Purpose</th><th>Expires</th><th>Status</th><th></th></tr></thead>
          <tbody>{q.data.map((c) => (
            <tr key={c.id}><td>{c.grantee_label}</td><td>{CONSENT_LABEL[c.consent_type] || c.consent_type}</td><td>{c.purpose || "—"}</td>
              <td>{c.end_date ? new Date(c.end_date).toLocaleDateString() : "—"}</td><td><Badge status={c.status} /></td>
              <td>{c.status === "active" && <button className="btn danger" onClick={() => revoke(c.id)}>Revoke</button>}</td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="You haven't shared your records with any organization." />)}
    </>
  );
}

export function VerificationRequests({ embedded }) {
  const q = useData("/consents/verification-requests");
  const respond = async (id, action) => { await api.post(`/consents/verification-requests/${id}/respond`, { action }); q.reload(); };
  return (
    <>
      {!embedded && <PageTitle title="Verification requests" />}
      <p className="muted" style={{ marginTop: 0 }}>Airports, employers and insurers can ask you to confirm a certificate. They see the result only if you approve.</p>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>From</th><th>Type</th><th>Purpose</th><th>Status</th><th></th></tr></thead>
          <tbody>{q.data.map((r) => (
            <tr key={r.id}><td>{r.requester_label}</td><td>{r.request_type}</td><td>{r.purpose || "—"}</td><td><Badge status={r.status} /></td>
              <td>{r.status === "pending" && (<div className="row" style={{ flexWrap: "nowrap" }}>
                <button className="btn green" onClick={() => respond(r.id, "approve")}>Approve</button>
                <button className="btn danger" onClick={() => respond(r.id, "reject")}>Reject</button></div>)}</td></tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No requests. When an organization asks to verify a certificate, it will appear here for you to approve or decline." />)}
    </>
  );
}

export function Notifications() {
  const q = useData("/citizens/notifications");
  const read = async (id) => { await api.put(`/citizens/notifications/${id}/read`, {}); q.reload(); };
  return (
    <>
      <PageTitle title="Notifications" />
      <Loading q={q} />
      {q.data && (q.data.length ? q.data.map((n) => (
        <div className="card section-gap" key={n.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div><b>{n.title}</b> {n.status === "unread" && <Badge status="unread" />}<div className="muted">{n.message}</div>
            <div className="muted" style={{ fontSize: 12 }}>{new Date(n.created_date).toLocaleString()}</div></div>
          {n.status === "unread" && <button className="btn ghost" onClick={() => read(n.id)}>Mark read</button>}
        </div>
      )) : <Empty text="You're all caught up. You'll be told here when a hospital adds a record or asks for access." />)}
    </>
  );
}

export function AccessLogs() {
  const q = useData("/citizens/access-logs");
  return (
    <>
      <PageTitle title="Access log" />
      <p className="muted">Every time someone opens, adds to or shares your records, it shows here. If something looks wrong, revoke the hospital's access under Sharing.</p>
      <Loading q={q} />
      {q.data && (
        <ActivityFeed
          empty="Nobody has opened your records yet. When a hospital or verifier does, you'll see it here."
          rows={q.data.map((l) => ({ action: l.action, actor: l.actor_name, role: l.actor_name === "You" ? null : l.actor_role, at: l.created_date }))}
        />
      )}
    </>
  );
}

const KIND_BADGE = {
  visit: "blue", prescription: "green", surgery: "amber", report: "gray",
  diagnosis: "red", certificate: "green", document: "blue", vaccination: "green",
  vitals: "gray", admission: "amber", discharge: "green", referral: "blue", scan: "amber",
};

function histDate(v) {
  if (!v) return "";
  const d = new Date(v);
  const day = d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  return d.getHours() || d.getMinutes() ? `${day}, ${d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}` : day;
}

const when = (v) => new Date(String(v).match(/Z|[+-]\d\d:\d\d$/) ? v : `${v}Z`);

function UpcomingCard({ data, reload }) {
  if (!data) return null;
  const now = Date.now();
  const upcoming = data.appointments.filter((a) => ["scheduled", "waiting", "in_consultation"].includes(a.status)
    && when(a.scheduled_at) > now - 12 * 3600e3).sort((a, b) => when(a.scheduled_at) - when(b.scheduled_at));
  const follow = data.follow_ups || [];
  if (!upcoming.length && !follow.length) return null;
  const cancel = async (a) => {
    if (!window.confirm(t("Cancel this appointment? The hospital is told."))) return;
    try { await api.post(`/appointments/mine/${a.id}/cancel`, {}); reload(); } catch (e) { alert(e.message); }
  };
  return (
    <div className="card">
      <h3>{t("Coming up")}</h3>
      <ul className="mini-list">
        {upcoming.slice(0, 4).map((a) => (
          <li key={a.id}>
            <b>{when(a.scheduled_at).toLocaleString(locale(), { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}</b>
            <small>{[a.hospital_name, a.doctor?.name, a.token_number && a.status === "waiting" && t("Token {n}", { n: a.token_number })].filter(Boolean).join(" · ")}</small>
            {a.status === "scheduled" && <button className="linkbtn small" onClick={() => cancel(a)}>{t("Cancel")}</button>}
          </li>
        ))}
        {follow.slice(0, 3).map((f, i) => (
          <li key={`f${i}`}>
            <b>{t("Follow-up")} · {new Date(`${f.date}T00:00:00`).toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" })}</b>
            <small>{[f.hospital_name, f.doctor].filter(Boolean).join(" · ")}</small>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function History() {
  const q = useData("/citizens/timeline");
  return (
    <>
      <PageTitle title="Medical history" />
      <p className="muted">Your complete health timeline — every visit and record with date, time and what it was for.</p>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div style={{ position: "relative" }}>
          {q.data.map((e, i) => (
            <div className="card section-gap" key={i}>
              <div className="page-title" style={{ marginBottom: 6 }}>
                <h3 style={{ fontSize: 15 }}>
                  <span className={`badge ${KIND_BADGE[e.kind] || "blue"}`} style={{ marginRight: 8 }}>{e.kind}</span>
                  {e.title}
                </h3>
                <span className="muted" style={{ fontSize: 13 }}>{histDate(e.date)}</span>
              </div>
              {e.description && <div style={{ fontSize: 14 }}>{e.description}</div>}
              {e.kind === "scan" && e.ref_id && <div style={{ margin: "10px 0 4px" }}><Link className="btn sm" to={`/scans/${e.ref_id}`}>View scan images</Link></div>}
              {e.details?.length > 0 && (
                <dl className="note-dl">{e.details.map((r, k) => <div key={k}><dt>{r.label}</dt><dd>{r.value}</dd></div>)}</dl>
              )}
              {(e.hospital || e.doctor) && (
                <div className="hist-src">Recorded by {[e.doctor, e.hospital].filter(Boolean).join(", ")}
                  {e.printable && e.ref_id && <> · <Link to={`/print/visit/${e.ref_id}`}>Print</Link></>}</div>
              )}
            </div>
          ))}
        </div>
      ) : <Empty text="No history yet. Show your CareMyBit ID at your next hospital visit and your records will start building here." />)}
    </>
  );
}

const RELATIONSHIPS = ["Father", "Mother", "Grandfather", "Grandmother", "Husband", "Wife",
  "Son", "Daughter", "Brother", "Sister", "Guardian", "Other"];
const SCOPES = [
  ["none", "Don't share data (only add as family)"],
  ["emergency", "Emergency info only"],
  ["summary", "Medical summary"],
  ["full", "Full records"],
];

const FAMILY_TABS = [["people", "People"], ["medicines", "Medicines"], ["vaccines", "Vaccines"], ["summary", "Health summary"]];

export function Family() {
  const [params, setParams] = useSearchParams();
  const tab = FAMILY_TABS.some(([k]) => k === params.get("tab")) ? params.get("tab") : "people";
  const setTab = (k) => setParams(k === "people" ? {} : { tab: k }, { replace: true });
  const fam = useData("/family");
  const shared = useData("/family/shared-with-me");
  const hist = useData("/family/history");
  const [form, setForm] = useState({ aadhaar_number: "", relationship: "Father", name: "", shared_scope: "none" });
  const [err, setErr] = useState("");
  const [viewing, setViewing] = useState(null);
  const [hForm, setHForm] = useState({ relation: "Father", condition: "", status: "living", notes: "" });

  const add = async () => {
    setErr("");
    try { await api.post("/family", form); setForm({ aadhaar_number: "", relationship: "Father", name: "", shared_scope: "none" }); fam.reload(); }
    catch (e) { setErr(e.message); }
  };
  const setScope = async (id, scope) => { await api.put(`/family/${id}/access`, { shared_scope: scope }); fam.reload(); };
  const removeMember = async (id) => { await api.del(`/family/${id}`); fam.reload(); };
  const viewRecords = async (linkId, name) => {
    try { const d = await api.get(`/family/shared-with-me/${linkId}/records`); setViewing({ ...d, name }); }
    catch (e) { alert(e.message); }
  };
  const addHist = async () => { if (!hForm.condition) return; await api.post("/family/history", hForm); setHForm({ relation: "Father", condition: "", status: "living", notes: "" }); hist.reload(); };
  const delHist = async (id) => { await api.del(`/family/history/${id}`); hist.reload(); };

  return (
    <>
      <PageTitle title="My family" />
      <p className="muted no-print" style={{ marginTop: -6 }}>{t("Look after family members who have no phone, and connect with relatives who have their own CareMyBit.")}</p>
      <div className="seg fam-tabs no-print" role="tablist">{FAMILY_TABS.map(([k, l]) => (
        <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{t(l)}</button>
      ))}</div>
      {tab === "medicines" && <MedicinesPanel />}
      {tab === "vaccines" && <VaccinesPanel />}
      {tab === "summary" && <div className="summary-print"><SummaryPanel /></div>}
      {tab === "people" && (<>
      <MyCarers />
      <PeopleILookAfter />
      {err && <div className="error">{err}</div>}

      <div className="card section-gap">
        <h3>{t("Connect a relative with CareMyBit")}</h3>
        <p className="muted small" style={{ marginTop: 2 }}>{t("For relatives who have their own CareMyBit ID. You choose what they can see of yours; they choose what you can see of theirs.")}</p>
        <div className="row">
          <input placeholder="Aadhaar number (12 digits)" maxLength={12} value={form.aadhaar_number}
            onChange={(e) => setForm({ ...form, aadhaar_number: e.target.value })} />
          <select value={form.relationship} onChange={(e) => setForm({ ...form, relationship: e.target.value })}>
            {RELATIONSHIPS.map((r) => <option key={r}>{r}</option>)}
          </select>
          <input placeholder="Name (optional)" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </div>
        <label>How much of YOUR data should they see?</label>
        <select value={form.shared_scope} onChange={(e) => setForm({ ...form, shared_scope: e.target.value })}>
          {SCOPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <label className="fam-check"><input type="checkbox" checked={!!form.share_history} onChange={(e) => setForm({ ...form, share_history: e.target.checked })} />
          {t("Let their doctors see the names of my long-term conditions (family history)")}</label>
        <button className="btn section-gap" onClick={add} disabled={form.aadhaar_number.length !== 12}>{t("Connect")}</button>
      </div>

      <div className="card section-gap">
        <h3>{t("Connected family")}</h3>
        {!fam.data && !fam.error && <PageLoader />}
        {fam.data && (fam.data.length ? (
          <table><thead><tr><th>Name</th><th>Relationship</th><th>Account</th><th>I share with them</th><th>{t("Family history")}</th><th></th></tr></thead>
            <tbody>{fam.data.map((m) => (
              <tr key={m.id}>
                <td>{m.name}</td><td>{m.relationship}</td>
                <td>{m.linked ? <span className="badge green">Linked</span> : <span className="badge gray">Not registered</span>}</td>
                <td>
                  <select value={m.shared_scope} disabled={!m.linked} onChange={(e) => setScope(m.id, e.target.value)}>
                    {SCOPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                </td>
                <td><label className="fam-check" style={{ margin: 0 }} title={t("Their doctors may see the names of my long-term conditions")}>
                  <input type="checkbox" checked={!!m.share_history} disabled={!m.linked}
                    onChange={async (e) => { await api.put(`/family/${m.id}/access`, { shared_scope: m.shared_scope, share_history: e.target.checked }); fam.reload(); }} />
                  {t("Share")}</label></td>
                <td><button className="btn danger" onClick={() => removeMember(m.id)}>Remove</button></td>
              </tr>
            ))}</tbody></table>
        ) : <Empty text="No connected relatives yet." />)}
      </div>

      <div className="card section-gap">
        <h3>Shared with me</h3>
        <p className="muted" style={{ fontSize: 13 }}>Relatives who allowed you to view their records.</p>
        {!shared.data && !shared.error && <PageLoader />}
        {shared.data && (shared.data.length ? (
          <table><thead><tr><th>Name</th><th>Relationship</th><th>Access level</th><th></th></tr></thead>
            <tbody>{shared.data.map((s) => (
              <tr key={s.link_id}><td>{s.owner_name}</td><td>{s.relationship}</td><td><span className="badge blue">{s.shared_scope}</span></td>
                <td><button className="btn secondary" onClick={() => viewRecords(s.link_id, s.owner_name)}>View records</button></td></tr>
            ))}</tbody></table>
        ) : <Empty text="No one has shared their records with you yet." />)}
      </div>

      <div className="card section-gap">
        <h3>Family medical history</h3>
        <p className="muted" style={{ fontSize: 13 }}>Hereditary / past conditions in your family.</p>
        <div className="row">
          <select value={hForm.relation} onChange={(e) => setHForm({ ...hForm, relation: e.target.value })}>
            {RELATIONSHIPS.map((r) => <option key={r}>{r}</option>)}
          </select>
          <input placeholder="Condition (e.g. Diabetes)" value={hForm.condition} onChange={(e) => setHForm({ ...hForm, condition: e.target.value })} />
          <select value={hForm.status} onChange={(e) => setHForm({ ...hForm, status: e.target.value })}>
            <option value="living">Living</option><option value="deceased">Deceased</option>
          </select>
          <input placeholder="Notes" value={hForm.notes} onChange={(e) => setHForm({ ...hForm, notes: e.target.value })} />
          <button className="btn" onClick={addHist} disabled={!hForm.condition}>Add</button>
        </div>
        {!hist.data && !hist.error && <PageLoader />}
        {hist.data && (hist.data.length ? (
          <table className="section-gap"><thead><tr><th>Relation</th><th>Condition</th><th>Status</th><th>Notes</th><th></th></tr></thead>
            <tbody>{hist.data.map((h) => (
              <tr key={h.id}><td>{h.relation}</td><td>{h.condition}</td><td>{h.status}</td><td>{h.notes || "—"}</td>
                <td><button className="btn ghost" onClick={() => delHist(h.id)}>✕</button></td></tr>
            ))}</tbody></table>
        ) : <Empty text="No family history recorded." />)}
      </div>

      {viewing && (
        <Modal title={`${viewing.name} — ${viewing.scope} access`} onClose={() => setViewing(null)}>
          <table><tbody>
            <tr><th>Name</th><td>{viewing.owner.name}</td></tr>
            <tr><th>Blood group</th><td>{viewing.owner.blood_group || "—"}</td></tr>
            {viewing.owner.address && <tr><th>Address</th><td>{viewing.owner.address}</td></tr>}
          </tbody></table>
          <h4 className="section-gap">Emergency</h4>
          <p>Allergies: {viewing.emergency.allergies.join(", ") || "None"}</p>
          <p>Critical: {viewing.emergency.critical_diseases.join(", ") || "None"}</p>
          {viewing.diseases && (<><h4 className="section-gap">Diseases</h4>
            <p>{viewing.diseases.map((d) => `${d.name} (${d.status})`).join(", ") || "—"}</p></>)}
          {viewing.prescriptions && (<><h4>Prescriptions</h4>
            <p>{viewing.prescriptions.map((p) => p.number).join(", ") || "—"}</p></>)}
          {viewing.visits && (<><h4 className="section-gap">Visits</h4>
            {viewing.visits.map((v, i) => <div key={i} style={{ fontSize: 13 }}>{new Date(v.date).toLocaleDateString()} — {v.reason}</div>)}</>)}
          {viewing.documents && viewing.documents.length > 0 && (<><h4 className="section-gap">Documents</h4>
            {viewing.documents.map((d) => <div key={d.id}><button className="btn secondary" style={{ marginTop: 4 }}
              onClick={() => api.download(`/documents/${d.id}/download`, d.filename).catch((e) => alert(e.message))}>⬇ {d.title || d.filename}</button></div>)}</>)}
        </Modal>
      )}
      </>)}
    </>
  );
}

export function Documents() {
  const q = useData("/documents");
  return (
    <>
      <PageTitle title="My Documents" />
      <p className="muted">Files uploaded by your hospitals and doctors — download anytime.</p>
      <Loading q={q} />
      {q.data && (q.data.length ? (
        <div className="card"><table>
          <thead><tr><th>Category</th><th>Title</th><th>File</th><th>Size</th><th>Uploaded</th><th></th></tr></thead>
          <tbody>{q.data.map((d) => (
            <tr key={d.id}>
              <td><span className="badge blue">{d.category}</span></td>
              <td>{d.title || "—"}</td>
              <td>{d.filename}</td>
              <td>{d.size_bytes ? Math.ceil(d.size_bytes / 1024) + " KB" : "—"}</td>
              <td>{new Date(d.created_date).toLocaleDateString()}</td>
              <td><button className="btn secondary" onClick={() => api.download(`/documents/${d.id}/download`, d.filename)}>⬇ Download</button></td>
            </tr>
          ))}</tbody>
        </table></div>
      ) : <Empty text="No documents yet. Discharge summaries, scans and reports your hospitals upload will be here to download." />)}
    </>
  );
}
