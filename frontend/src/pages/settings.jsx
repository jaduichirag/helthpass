// Settings: the app language (saved to the account, so it follows the person to
// every device and comes back after the next login), and links to login security.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { PageTitle } from "../components";
import { LANGS, lang, onLang, t } from "../i18n";
import { saveLanguage } from "../prefs";

// The whole app redraws when the language changes, so the result of the last
// save is kept here, outside the page, for the redrawn page to show.
const last = { code: null, at: 0, err: "" };

export function Settings() {
  const [cur, setCur] = useState(lang());
  const [, redraw] = useState(0);
  useEffect(() => onLang(setCur), []);
  const pick = async (code) => {
    Object.assign(last, { code, at: Date.now(), err: "" });
    try { await saveLanguage(code); }
    catch (e) { last.err = e.message; last.code = null; }
    redraw((n) => n + 1);
  };
  const recent = Date.now() - last.at < 15000;
  const err = recent ? last.err : "";
  const msg = recent && last.code === cur ? t("Saved. CareMyBit will open in this language on all your devices.") : "";
  return (
    <>
      <PageTitle title={t("Settings")} />
      <div className="card">
        <h3>{t("Language")}</h3>
        <p className="muted small">{t("Choose the language for menus, buttons and messages. It is saved to your account.")}</p>
        {err && <div className="error">{err}</div>}
        {msg && <div className="success">{msg}</div>}
        <div className="lang-grid" role="radiogroup" aria-label={t("Language")}>
          {LANGS.map((l) => (
            <button key={l.code} type="button" role="radio" aria-checked={cur === l.code}
              className={`lang-opt ${cur === l.code ? "on" : ""}`} onClick={() => pick(l.code)}>
              <b>{l.native}</b>{l.code !== "en" && <small>{l.name}</small>}
            </button>
          ))}
        </div>
      </div>
      <div className="card section-gap">
        <h3>{t("Login and security")}</h3>
        <p className="muted small">{t("Mobile number, email, recent sign-ins and signing out of other devices.")}</p>
        <Link className="btn ghost" to="/security">{t("Open Security")}</Link>
      </div>
    </>
  );
}
