// Settings: the app language (saved to the account, so it follows the person to
// every device and comes back after the next login), and links to login security.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Icon, PageTitle } from "../components";
import { useAuth } from "../auth";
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
  const { session } = useAuth();
  const citizen = session?.role === "citizen";
  const now = LANGS.find((l) => l.code === cur) || LANGS[0];
  const links = [
    citizen && ["/profile", "user", "Profile", "Name, photo, date of birth and blood group"],
    ["/security", "lock", "Login and security", "Mobile number, email, recent sign-ins and signing out of other devices."],
    ["/help", "help", "Help", "Guides for every part of CareMyBit"],
  ].filter(Boolean);
  return (
    <div className="settings">
      <PageTitle title={t("Settings")} />
      <section className="card set-card" aria-labelledby="set-lang">
        <div className="set-head">
          <span className="set-ic"><Icon name="globe" size={20} /></span>
          <div><h2 id="set-lang">{t("Language")}</h2>
            <p className="muted small">{t("Choose the language for menus, buttons and messages. It is saved to your account.")}</p></div>
          <span className="set-now">{now.native}</span>
        </div>
        {err && <div className="error">{err}</div>}
        {msg && <div className="success">{msg}</div>}
        <div className="lang-grid" role="radiogroup" aria-label={t("Language")}>
          {LANGS.map((l) => (
            <button key={l.code} type="button" role="radio" aria-checked={cur === l.code}
              className={`lang-opt ${cur === l.code ? "on" : ""}`} onClick={() => cur !== l.code && pick(l.code)}>
              <span><b>{l.native}</b>{l.name !== l.native && <small>{l.name}</small>}</span>
              <span className="lang-tick" aria-hidden="true">{cur === l.code && <Icon name="check" size={14} />}</span>
            </button>
          ))}
        </div>
      </section>
      <section className="card set-card set-links" aria-label={t("Account")}>
        {links.map(([to, icon, title, sub]) => (
          <Link key={to} to={to} className="set-row">
            <span className="set-ic"><Icon name={icon} size={20} /></span>
            <span className="set-txt"><b>{t(title)}</b><small>{t(sub)}</small></span>
            <Icon name="chevron" size={18} />
          </Link>
        ))}
      </section>
    </div>
  );
}
