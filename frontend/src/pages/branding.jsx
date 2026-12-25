// Hospital logo and branding: one page for the admin, and the header that receipts,
// visit notes and the TV use.
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { loadSetup } from "../setup";
import { useAuth } from "../auth";
import { t } from "../i18n";
import { PageTitle, PageLoader } from "../components";

export const COLORS = ["#2f6fd6", "#0e9fb3", "#169a6b", "#0f2a4a", "#7c3aed", "#d9467a", "#dc2626", "#ea7317"];
const initials = (n) => (n || "H").split(/\s+/).filter((w) => /[A-Za-z]/.test(w[0] || "")).map((w) => w[0]).slice(0, 2).join("").toUpperCase();

// The top of a printed page: logo, name, tagline, address and contacts, in the hospital's colour.
export function Letterhead({ h, right, extra }) {
  const color = h?.color || "#0f2a4a";
  return (
    <header className="sheet-head brand-head" style={{ "--brand": color }}>
      <div className="brand-left">
        {h?.logo ? <img className="brand-logo" src={h.logo} alt="" /> : <span className="brand-initials">{initials(h?.name)}</span>}
        <div>
          <h1>{h?.name || "Hospital"}</h1>
          {h?.tagline && <p className="brand-tag">{h.tagline}</p>}
          <p>{[h?.address, ...[h?.city, h?.state].filter((x) => x && !(h?.address || "").toLowerCase().includes(x.toLowerCase()))].filter(Boolean).join(", ")}</p>
          <p>{[h?.contact && `Phone ${h.contact}`, h?.contact_number && `Phone ${h.contact_number}`, h?.email, h?.website, h?.registration && `Reg. ${h.registration}`, ...(extra || [])].filter(Boolean).join(" · ")}</p>
        </div>
      </div>
      {right}
    </header>
  );
}

export function BrandFooterLine({ h }) {
  return h?.print_footer ? <p className="brand-foot" style={{ "--brand": h.color }}>{h.print_footer}</p> : null;
}

export function Branding() {
  const { session } = useAuth();
  const [b, setB] = useState(null);
  const [f, setF] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const file = useRef(null);
  const admin = session?.role === "hospital_admin";
  const take = (d) => {
    setB(d);
    setF({ color: d.color, tagline: d.tagline || "", website: d.website || "", print_footer: d.print_footer || "",
      address: d.address || "", contact_number: d.contact_number || "" });
  };
  useEffect(() => { api.get("/hospitals/branding").then(take).catch((e) => setErr(e.message)); }, []);
  const refreshMenu = () => loadSetup(session?.user_id, true);
  const upload = async (e) => {
    const fl = e.target.files?.[0]; e.target.value = "";
    if (!fl) return;
    setErr(""); setMsg(""); setBusy(true);
    try {
      const fd = new FormData(); fd.append("file", fl);
      take(await api.upload("/hospitals/branding/logo", fd)); setMsg(t("Logo saved.")); refreshMenu();
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  const removeLogo = async () => {
    setErr(""); try { take(await api.del("/hospitals/branding/logo")); refreshMenu(); } catch (x) { setErr(x.message); }
  };
  const save = async (e) => {
    e.preventDefault(); setErr(""); setMsg(""); setBusy(true);
    try { take(await api.put("/hospitals/branding", f)); setMsg(t("Branding saved.")); refreshMenu(); }
    catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  if (!b || !f) return <><PageTitle title="Logo & branding" />{err ? <div className="error">{err}</div> : <PageLoader />}</>;
  const preview = { ...b, ...f, contact: null, color: f.color };
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return (
    <>
      <PageTitle title="Logo & branding" />
      <p className="muted" style={{ marginTop: -6 }}>{t("Your logo and colour appear on receipts, visit notes, the waiting-room TV and the staff menu. Patients see them on the receipts they open.")}</p>
      {err && <div className="error">{err}</div>}
      {msg && <div className="success">{msg}</div>}
      <div className="brand-grid">
        <form className="card" onSubmit={save}>
          <h3>{t("Logo")}</h3>
          <div className="logo-pick">
            <div className="logo-box">{b.logo ? <img src={b.logo} alt={t("Current logo")} /> : <span className="brand-initials big" style={{ "--brand": f.color }}>{initials(b.name)}</span>}</div>
            <div>
              <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={upload} />
              {admin && <button type="button" className="btn" disabled={busy} onClick={() => file.current?.click()}>{b.logo ? t("Change logo") : t("Upload logo")}</button>}
              {admin && b.logo && <button type="button" className="linkbtn" onClick={removeLogo}>{t("Remove")}</button>}
              <p className="muted small">{t("PNG, JPG or WebP, under 2 MB. A square or wide logo on a transparent background looks best. We resize it for you.")}</p>
            </div>
          </div>

          <h3 className="section-gap">{t("Colour")}</h3>
          <div className="swatches" role="radiogroup" aria-label={t("Colour")}>
            {COLORS.map((c) => (
              <button key={c} type="button" role="radio" aria-checked={f.color === c} aria-label={c} className={`swatch ${f.color === c ? "on" : ""}`}
                style={{ background: c }} disabled={!admin} onClick={() => setF({ ...f, color: c })} />
            ))}
            <label className="swatch-custom" title={t("Your own colour")}>
              <input type="color" value={f.color} disabled={!admin} onChange={set("color")} aria-label={t("Your own colour")} />
              <span>{f.color}</span>
            </label>
          </div>

          <label htmlFor="br-tag">{t("Tagline")} <span className="muted" style={{ fontWeight: 400 }}>{t("(optional)")}</span></label>
          <input id="br-tag" value={f.tagline} onChange={set("tagline")} maxLength={120} placeholder={t("e.g. Multi-speciality hospital · Since 1998")} disabled={!admin} />
          <div className="row">
            <div><label htmlFor="br-ph">{t("Phone on prints")}</label><input id="br-ph" value={f.contact_number} onChange={set("contact_number")} maxLength={15} disabled={!admin} /></div>
            <div><label htmlFor="br-web">{t("Website")}</label><input id="br-web" value={f.website} onChange={set("website")} maxLength={120} placeholder="cityhospital.in" disabled={!admin} /></div>
          </div>
          <label htmlFor="br-ad">{t("Address on prints")}</label>
          <input id="br-ad" value={f.address} onChange={set("address")} maxLength={300} disabled={!admin} />
          <label htmlFor="br-ft">{t("Line at the bottom of prints")} <span className="muted" style={{ fontWeight: 400 }}>{t("(optional)")}</span></label>
          <input id="br-ft" value={f.print_footer} onChange={set("print_footer")} maxLength={240} placeholder={t("e.g. Emergency 24x7: 1800 000 111 · OPD 9 am to 8 pm")} disabled={!admin} />
          {admin ? <button className="btn btn-block section-gap" disabled={busy}>{t("Save")}</button>
            : <p className="muted small section-gap">{t("Only the hospital admin can change this.")}</p>}
        </form>

        <div>
          <div className="preview-label">{t("Preview: printed receipt or visit note")}</div>
          <article className="sheet brand-preview">
            <Letterhead h={preview} right={<div className="sheet-doc"><b>{t("Receipt")}</b><span>BILL-2026-000123</span><span>{new Date().toLocaleDateString()}</span></div>} />
            <section className="sheet-patient">
              <div><small>{t("Patient")}</small><b>Ravi Patel</b></div>
              <div><small>{t("CareMyBit ID")}</small><b>CMB-IND-GJ-2026-00000001</b></div>
            </section>
            <div className="preview-lines"><span /><span /><span /></div>
            <BrandFooterLine h={preview} />
          </article>
          <div className="preview-label section-gap">{t("Preview: waiting-room TV")}</div>
          <div className="tv-preview" style={{ "--brand": f.color }}>
            {b.logo ? <img src={b.logo} alt="" /> : <span className="brand-initials">{initials(b.name)}</span>}
            <div><b>{b.name}</b><span>{f.tagline || t("Waiting room")}</span></div>
            <em>A-12</em>
          </div>
        </div>
      </div>
    </>
  );
}
