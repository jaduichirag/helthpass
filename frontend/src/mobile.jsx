// One mobile-number box for the whole app: Indian numbers, 10 digits.
import { useState } from "react";
import { t } from "./i18n";

// Keep only the 10-digit number: drops spaces and dashes, and a +91 / 91 / 0 in front
// when someone pastes or types the full form.
export function toMobile(raw) {
  let d = String(raw || "").replace(/\D/g, "");
  if (d.length > 10 && d.startsWith("91")) d = d.slice(2);
  else if (d.length > 10 && d.startsWith("0")) d = d.slice(1);
  return d.slice(0, 10);
}

export const isMobile = (m) => /^[6-9]\d{9}$/.test(m || "");

// What is wrong with it, or "" when fine (and nothing to say while the box is empty).
export function mobileProblem(m, required = true) {
  if (!m) return required ? t("Enter a 10-digit mobile number") : "";
  if (!/^[6-9]/.test(m)) return t("Indian mobile numbers start with 6, 7, 8 or 9");
  if (m.length < 10) return t("{n} more digits needed", { n: 10 - m.length });
  return "";
}

// Shows "+91" in front, takes digits only, stops at 10, and says what is missing once the
// person leaves the box (or tries to send the form).
export function MobileInput({ value, onChange, id, required = false, placeholder = "98765 43210", autoFocus, disabled, className = "", label }) {
  const [touched, setTouched] = useState(false);
  const problem = touched ? mobileProblem(value, required) : "";
  return (
    <div className={`mobile-field ${className}`}>
      <div className={`mobile-box ${problem ? "bad" : ""} ${isMobile(value) ? "ok" : ""}`}>
        <span className="mobile-cc" aria-hidden="true">+91</span>
        <input id={id} type="tel" inputMode="numeric" autoComplete="tel-national" maxLength={10}
          pattern="[6-9][0-9]{9}" title={t("Enter a 10-digit mobile number")}
          aria-label={label || t("Mobile number")} aria-invalid={problem ? "true" : undefined}
          value={value || ""} placeholder={placeholder} required={required} autoFocus={autoFocus} disabled={disabled}
          onChange={(e) => onChange(toMobile(e.target.value))}
          onPaste={(e) => { e.preventDefault(); onChange(toMobile(e.clipboardData.getData("text"))); }}
          onBlur={() => setTouched(true)} onInvalid={() => setTouched(true)} />
        {value && <span className="mobile-count" aria-hidden="true">{value.length}/10</span>}
      </div>
      {problem && <div className="field-hint bad" role="alert">{problem}</div>}
    </div>
  );
}
