// What a scanned or typed QR text means. CareMyBit health cards hold
// "CAREMYBIT:CMB-..." (cards printed before the rename: "HEALTHPASS:HP-...");
// certificates hold a small JSON object or a verify link.
const cmb = (id) => id.toUpperCase().replace(/^HP-/, "CMB-");
export function parseScan(raw) {
  const text = String(raw || "").trim();
  if (!text) return { kind: "empty" };
  // A patient's share code: "CMBSHARE:482913" in the QR, or the 6 digits typed in.
  const share = text.match(/^CMBSHARE:(\d{6})$/i) || text.match(/^(\d{3})\s?(\d{3})$/);
  if (share) return { kind: "share", code: share[2] ? share[1] + share[2] : share[1] };
  const card = text.match(/^(?:CAREMYBIT|HEALTHPASS):\s*((?:CMB|HP)-[A-Z0-9-]+)$/i);
  if (card) return { kind: "patient", id: cmb(card[1]) };
  if (/^(CMB|HP)-[A-Z]{3}-[A-Z0-9-]+$/i.test(text)) return { kind: "patient", id: cmb(text) };
  if (text.startsWith("{")) {
    try { const j = JSON.parse(text); if (j && j.cert) return { kind: "certificate", payload: text, number: String(j.cert) }; } catch { /* not JSON */ }
  }
  try {
    const u = new URL(text);
    if (u.searchParams.get("cert")) return { kind: "certificate", number: u.searchParams.get("cert") };
  } catch { /* not a link */ }
  return { kind: "text", text };
}

// Turns a scan into a patient search. Returns { patient } or { error }.
export async function findPatientByScan(api, raw, t) {
  const s = parseScan(raw);
  if (s.kind === "certificate") return { error: t("That is a certificate QR, not a patient's health card.") };
  if (s.kind === "share") {
    try {
      const g = await api.post("/care-access/redeem", { code: s.code });
      return { patient: { citizen_id: g.citizen_id, name: g.patient_name, healthpass_id: g.healthpass_id }, shared: g };
    } catch (e) { return { error: e.message }; }
  }
  if (s.kind !== "patient") return { error: t("This QR is not a CareMyBit health card.") };
  const rows = await api.get(`/hospitals/patients/search?q=${encodeURIComponent(s.id)}`);
  return rows.length ? { patient: rows[0] } : { error: t("No patient found for {id}. Ask them to check the card, or register them.", { id: s.id }) };
}
