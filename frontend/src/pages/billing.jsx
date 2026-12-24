// Billing at reception: the billing desk (today's bills, unpaid bills, day totals),
// making a bill from the price list, taking payment (cash, UPI, card), refunds and
// cancelling, the printable receipt, the price list, and the patient's own bills.
import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useData } from "../hooks";
import { PageTitle, Empty, Modal, PageLoader } from "../components";
import { PatientPicker, useDoctors, fmtDay, fmtTime } from "./operations";

const B = "/hospitals/billing";
export const inr = (v) => `₹${Number(v || 0).toLocaleString("en-IN", { minimumFractionDigits: Number(v) % 1 ? 2 : 0, maximumFractionDigits: 2 })}`;
export const BILL_STATUS = { unpaid: ["Unpaid", "red"], partly_paid: ["Part paid", "amber"], paid: ["Paid", "green"],
  refunded: ["Refunded", "gray"], cancelled: ["Cancelled", "gray"] };
export const METHOD = { cash: "Cash", upi: "UPI", card: "Card", other: "Other" };
const CATS = [["consultation", "Consultation"], ["lab", "Lab test"], ["scan", "Scan / X-ray"], ["procedure", "Procedure"],
  ["medicine", "Medicine"], ["room", "Room / bed"], ["other", "Other"]];
const localDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const money = (v) => Math.round(Number(v || 0) * 100) / 100;

export function BillBadge({ status }) {
  const [label, color] = BILL_STATUS[status] || [status, "blue"];
  return <span className={`badge ${color}`}>{label}</span>;
}

function MethodPicker({ value, onChange }) {
  return (
    <div className="pay-methods" role="radiogroup" aria-label="Payment method">
      {Object.entries(METHOD).map(([k, l]) => (
        <button key={k} type="button" role="radio" aria-checked={value === k} className={`pay-method ${value === k ? "on" : ""}`} onClick={() => onChange(k)}>{l}</button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ new bill
export function NewBillModal({ patient, appointment, onClose }) {
  const fees = useData(`${B}/fees`);
  const doctors = useDoctors();
  const active = (fees.data || []).filter((f) => f.active);
  const [p, setP] = useState(patient || null);
  const [noAccount, setNoAccount] = useState(false);
  const [guest, setGuest] = useState({ name: "", ref: "" });
  const [doctor, setDoctor] = useState(appointment?.doctor?.id || "");
  const [lines, setLines] = useState([]);
  const [pick, setPick] = useState("");
  const [discount, setDiscount] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [payNow, setPayNow] = useState(true);
  const [amount, setAmount] = useState(null); // null: follows the total
  const [method, setMethod] = useState("cash");
  const [ref, setRef] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(null);

  // From the queue: start with the doctor's consultation fee.
  useEffect(() => {
    if (!appointment || lines.length || !active.length) return;
    const fee = active.find((f) => f.category === "consultation" && f.doctor_id && f.doctor_id === appointment.doctor?.id)
      || active.find((f) => f.category === "consultation");
    if (fee) setLines([{ fee_item_id: fee.id, description: fee.name, quantity: 1, unit_price: fee.price }]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fees.data]);

  const subtotal = money(lines.reduce((s, l) => s + (Number(l.unit_price) || 0) * (Number(l.quantity) || 0), 0));
  const disc = money(discount);
  const total = money(Math.max(0, subtotal - disc));
  const payAmount = amount === null ? total : money(amount);
  const setLine = (i, k) => (e) => setLines(lines.map((l, j) => (j === i ? { ...l, [k]: e.target.value } : l)));
  const addFee = (id) => {
    const f = active.find((x) => x.id === id);
    if (!f) return;
    const at = lines.findIndex((l) => l.fee_item_id === f.id);
    if (at >= 0) setLines(lines.map((l, j) => (j === at ? { ...l, quantity: Number(l.quantity || 1) + 1 } : l)));
    else setLines([...lines, { fee_item_id: f.id, description: f.name, quantity: 1, unit_price: f.price }]);
    setPick("");
  };
  const who = noAccount ? guest.name.trim() : p;
  const ok = who && lines.length && lines.every((l) => String(l.description).trim() && l.unit_price !== "" && Number(l.quantity) >= 1)
    && disc <= subtotal && (!disc || reason.trim()) && (!payNow || (payAmount > 0 && payAmount <= total) || total === 0);

  const save = async () => {
    setErr(""); setBusy(true);
    try {
      const body = {
        ...(noAccount ? { patient_name: guest.name.trim(), patient_ref: guest.ref.trim() || null } : { citizen_id: p.citizen_id }),
        appointment_id: appointment?.id && !String(appointment.id).startsWith("pending-") ? appointment.id : null,
        doctor_id: doctor || null,
        items: lines.map((l) => ({ fee_item_id: l.fee_item_id || null, description: String(l.description).trim(),
          quantity: Number(l.quantity), unit_price: Number(l.unit_price) })),
        discount: disc, discount_reason: disc ? reason.trim() : null, note: note.trim() || null,
        payment: payNow && total > 0 ? { amount: payAmount, method, reference: ref.trim() || null } : null,
      };
      const r = await api.post(`${B}/bills`, body, true, { label: `Bill: ${noAccount ? guest.name : p.name} (${inr(total)})` });
      if (r?.queued) setSaved(r); else onClose(r);
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };

  if (saved) {
    return (
      <Modal title="Bill saved on this device" onClose={() => onClose(null)}>
        <p>There's no internet right now. The bill for <b>{inr(total)}</b>{payNow && total > 0 ? <> and the {METHOD[method]} payment of <b>{inr(payAmount)}</b></> : null} {payNow && total > 0 ? "are" : "is"} saved on this computer and will be sent automatically when the internet is back. The bill number and receipt come then.</p>
        <button className="btn" style={{ width: "100%" }} onClick={() => onClose(null)}>OK</button>
      </Modal>
    );
  }
  return (
    <Modal title="New bill" onClose={() => onClose(null)}>
      {err && <div className="error">{err}</div>}
      <label>Patient</label>
      {noAccount ? (
        <div className="row">
          <input style={{ flex: 2 }} value={guest.name} onChange={(e) => setGuest({ ...guest, name: e.target.value })} placeholder="Patient's name" aria-label="Patient's name" />
          <input style={{ flex: 1 }} value={guest.ref} onChange={(e) => setGuest({ ...guest, ref: e.target.value })} placeholder="Mobile (optional)" aria-label="Mobile" inputMode="tel" />
        </div>
      ) : <PatientPicker value={p} onChange={setP} />}
      {!patient && <button type="button" className="linkbtn small" onClick={() => setNoAccount(!noAccount)}>
        {noAccount ? "Choose a CareMyBit patient instead" : "No CareMyBit account? Type the name instead"}</button>}

      <label>Doctor</label>
      <select value={doctor} onChange={(e) => setDoctor(e.target.value)}>
        <option value="">—</option>
        {doctors.map((d) => <option key={d.id} value={d.id}>Dr. {d.first_name} {d.last_name || ""}</option>)}
      </select>

      <label>Items</label>
      {lines.length > 0 && (
        <table className="bill-lines">
          <thead><tr><th>Item</th><th className="num">Qty</th><th className="num">Price ₹</th><th className="num">Amount</th><th /></tr></thead>
          <tbody>{lines.map((l, i) => (
            <tr key={i}>
              <td>{l.fee_item_id ? <b>{l.description}</b> : <input value={l.description} onChange={setLine(i, "description")} placeholder="What is it for?" aria-label="Item" />}</td>
              <td className="num"><input type="number" min="1" max="999" value={l.quantity} onChange={setLine(i, "quantity")} aria-label="Quantity" /></td>
              <td className="num"><input type="number" min="0" step="0.01" value={l.unit_price} onChange={setLine(i, "unit_price")} aria-label="Price" /></td>
              <td className="num">{inr((Number(l.unit_price) || 0) * (Number(l.quantity) || 0))}</td>
              <td><button type="button" className="linkbtn danger-text" onClick={() => setLines(lines.filter((_, j) => j !== i))} aria-label="Remove">✕</button></td>
            </tr>
          ))}</tbody>
        </table>
      )}
      <div className="row">
        <select style={{ flex: 2 }} value={pick} onChange={(e) => addFee(e.target.value)} aria-label="Add from price list">
          <option value="">+ Add from price list…</option>
          {CATS.map(([k, l]) => {
            const list = active.filter((f) => f.category === k);
            return list.length ? <optgroup key={k} label={l}>{list.map((f) => <option key={f.id} value={f.id}>{f.name}{f.doctor_name ? ` (${f.doctor_name})` : ""} · {inr(f.price)}</option>)}</optgroup> : null;
          })}
        </select>
        <button type="button" className="btn ghost" onClick={() => setLines([...lines, { fee_item_id: null, description: "", quantity: 1, unit_price: "" }])}>+ Other item</button>
      </div>
      {fees.data && !active.length && <p className="muted small">The price list is empty. The hospital admin can fill it under Billing → Price list; you can still type items.</p>}

      <div className="row section-gap-sm">
        <div style={{ flex: 1 }}><label>Discount ₹</label><input type="number" min="0" step="0.01" value={discount} onChange={(e) => setDiscount(e.target.value)} placeholder="0" /></div>
        {disc > 0 && <div style={{ flex: 2 }}><label>Why the discount?</label><input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Senior citizen, staff family" /></div>}
      </div>
      {disc > subtotal && <div className="error">The discount is more than the bill.</div>}

      <div className="bill-total"><span>Total</span><b>{inr(total)}</b></div>

      {total > 0 && (
        <div className="pay-box">
          <label className="check"><input type="checkbox" checked={payNow} onChange={(e) => setPayNow(e.target.checked)} /> Take payment now</label>
          {payNow && <>
            <MethodPicker value={method} onChange={setMethod} />
            <div className="row">
              <div style={{ flex: 1 }}><label>Amount received ₹</label>
                <input type="number" min="0" step="0.01" value={amount === null ? total : amount} onChange={(e) => setAmount(e.target.value)} /></div>
              {method !== "cash" && <div style={{ flex: 1 }}><label>{method === "upi" ? "UPI reference" : method === "card" ? "Card slip / last 4 digits" : "Reference"}</label>
                <input value={ref} onChange={(e) => setRef(e.target.value)} placeholder="Optional" /></div>}
            </div>
            {payAmount > 0 && payAmount < total && <p className="muted small">Part payment: {inr(total - payAmount)} stays due on this bill.</p>}
            {payAmount > total && <div className="error">That is more than the bill.</div>}
          </>}
        </div>
      )}
      <label>Note (optional)</label><input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Shown on the receipt" />
      <button className="btn section-gap" style={{ width: "100%" }} disabled={!ok || busy} onClick={save}>
        {payNow && total > 0 ? `Save bill and receive ${inr(payAmount)}` : "Save bill"}
      </button>
    </Modal>
  );
}

// ------------------------------------------------------------------ one bill: pay, print, cancel, refund
export function BillModal({ id, onClose }) {
  const { session } = useAuth();
  const admin = session?.role === "hospital_admin";
  const q = useData(`${B}/bills/${id}`);
  const [mode, setMode] = useState(null); // pay | refund | cancel
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("cash");
  const [ref, setRef] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [changed, setChanged] = useState(false);
  const b = q.data;
  const close = () => onClose(changed);
  const run = async (path, body, label) => {
    setErr(""); setBusy(true);
    try {
      const r = await api.post(path, body, true, { label });
      if (r?.queued) { setErr("No internet: saved on this device and sent when it's back."); setMode(null); }
      else { q.setData(r); setMode(null); setAmount(""); setRef(""); setReason(""); }
      setChanged(true);
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  const open = (m) => { setMode(m); setErr(""); setAmount(m === "pay" ? String(b.balance) : m === "refund" ? String(b.paid) : ""); };
  return (
    <Modal title={b ? `Bill ${b.bill_number}` : "Bill"} onClose={close}>
      {q.loading && !b && <PageLoader />}
      {q.error && <div className="error">{q.error}</div>}
      {b && <>
        <div className="bill-head">
          <div><b>{b.patient.name}</b><small>{[b.patient.ref, fmtDay(b.created_at) + ", " + fmtTime(b.created_at), b.doctor].filter(Boolean).join(" · ")}</small></div>
          <BillBadge status={b.status} />
        </div>
        <table className="bill-lines read">
          <thead><tr><th>Item</th><th className="num">Qty</th><th className="num">Price</th><th className="num">Amount</th></tr></thead>
          <tbody>{b.items.map((i) => <tr key={i.id}><td>{i.description}</td><td className="num">{i.quantity}</td><td className="num">{inr(i.unit_price)}</td><td className="num">{inr(i.amount)}</td></tr>)}</tbody>
        </table>
        <dl className="bill-sums">
          {b.discount > 0 && <><dt>Subtotal</dt><dd>{inr(b.subtotal)}</dd><dt>Discount{b.discount_reason ? ` (${b.discount_reason})` : ""}</dt><dd>−{inr(b.discount)}</dd></>}
          <dt><b>Total</b></dt><dd><b>{inr(b.total)}</b></dd>
          <dt>Paid</dt><dd>{inr(b.paid)}</dd>
          {b.balance > 0 && b.status !== "cancelled" && <><dt className="due">Balance due</dt><dd className="due">{inr(b.balance)}</dd></>}
        </dl>
        {b.payments.length > 0 && (
          <ul className="pay-list">{b.payments.map((p) => (
            <li key={p.id} className={p.kind}>
              <span>{p.kind === "refund" ? "Refund" : "Paid"} · {METHOD[p.method] || p.method}{p.reference ? ` · ${p.reference}` : ""}{p.note ? ` · ${p.note}` : ""}</span>
              <span>{p.kind === "refund" ? "−" : ""}{inr(p.amount)}</span>
              <small>{fmtDay(p.paid_at)}, {fmtTime(p.paid_at)} · {p.received_by}</small>
            </li>))}</ul>
        )}
        {b.status === "cancelled" && <p className="muted">Cancelled: {b.cancel_reason}</p>}
        {b.note && <p className="muted small">Note: {b.note}</p>}
        {err && <div className="error">{err}</div>}

        {mode === "pay" && (
          <div className="pay-box">
            <MethodPicker value={method} onChange={setMethod} />
            <div className="row">
              <div style={{ flex: 1 }}><label>Amount ₹</label><input type="number" min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></div>
              {method !== "cash" && <div style={{ flex: 1 }}><label>Reference</label><input value={ref} onChange={(e) => setRef(e.target.value)} placeholder="Optional" /></div>}
            </div>
            <button className="btn" style={{ width: "100%" }} disabled={busy || !(money(amount) > 0 && money(amount) <= b.balance)}
              onClick={() => run(`${B}/bills/${b.id}/payments`, { amount: money(amount), method, reference: ref.trim() || null }, `Payment: ${b.bill_number}`)}>
              Receive {inr(amount)}</button>
          </div>
        )}
        {mode === "refund" && (
          <div className="pay-box">
            <MethodPicker value={method} onChange={setMethod} />
            <div className="row">
              <div style={{ flex: 1 }}><label>Refund ₹</label><input type="number" min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></div>
              <div style={{ flex: 2 }}><label>Reason</label><input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Test not done" /></div>
            </div>
            <button className="btn danger" style={{ width: "100%" }} disabled={busy || !(money(amount) > 0 && money(amount) <= b.paid) || reason.trim().length < 3}
              onClick={() => run(`${B}/bills/${b.id}/refund`, { amount: money(amount), method, reason: reason.trim() }, `Refund: ${b.bill_number}`)}>
              Refund {inr(amount)}</button>
          </div>
        )}
        {mode === "cancel" && (
          <div className="pay-box">
            <label>Why cancel this bill?</label><input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Made for the wrong patient" />
            <p className="muted small">The bill keeps its number and shows as cancelled.</p>
            <button className="btn danger" style={{ width: "100%" }} disabled={busy || reason.trim().length < 3}
              onClick={() => run(`${B}/bills/${b.id}/cancel`, { reason: reason.trim() }, `Cancel bill: ${b.bill_number}`)}>Cancel bill</button>
          </div>
        )}
        {!mode && (
          <div className="row section-gap-sm bill-actions">
            {b.balance > 0 && b.status !== "cancelled" && <button className="btn" onClick={() => open("pay")}>Receive payment</button>}
            <Link className="btn ghost" to={`/print/bill/${b.id}`}>Print receipt</Link>
            {admin && b.paid > 0 && <button className="btn ghost" onClick={() => open("refund")}>Refund</button>}
            {b.paid <= 0 && b.status !== "cancelled" && <button className="btn ghost danger-text" onClick={() => open("cancel")}>Cancel bill</button>}
          </div>
        )}
        {mode && <button className="linkbtn small section-gap-sm" onClick={() => setMode(null)}>← Back</button>}
      </>}
    </Modal>
  );
}

// ------------------------------------------------------------------ billing desk
function Tiles({ s }) {
  if (!s) return null;
  return (
    <div className="grid bill-tiles">
      <div className="card"><div className="stat">{inr(s.billed)}</div><div className="stat-label">Billed · {s.bills} bill{s.bills === 1 ? "" : "s"}</div></div>
      <div className="card"><div className="stat">{inr(s.net)}</div><div className="stat-label">Collected{s.refunded > 0 ? ` (after ${inr(s.refunded)} refunds)` : ""}</div></div>
      <div className="card"><div className="stat">{inr(s.cash_in_hand)}</div><div className="stat-label">Cash in the drawer</div></div>
      <div className="card"><div className={`stat ${s.outstanding.amount > 0 ? "due" : ""}`}>{inr(s.outstanding.amount)}</div><div className="stat-label">Unpaid · {s.outstanding.bills} bill{s.outstanding.bills === 1 ? "" : "s"} (all days)</div></div>
    </div>
  );
}

function BillTable({ rows, onOpen, showDay }) {
  if (!rows.length) return null;
  return (
    <div className="card table-card">
      <table className="bill-table">
        <thead><tr><th>Bill</th><th>Patient</th><th className="num">Total</th><th className="num">Paid</th><th>Status</th><th>By</th></tr></thead>
        <tbody>{rows.map((b) => (
          <tr key={b.id} onClick={() => onOpen(b.id)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && onOpen(b.id)}>
            <td><b>{b.bill_number}</b><small>{showDay ? `${fmtDay(b.created_at)}, ` : ""}{fmtTime(b.created_at)}</small></td>
            <td>{b.patient.name}<small>{b.patient.ref}</small></td>
            <td className="num">{inr(b.total)}</td>
            <td className="num">{inr(b.paid)}{b.balance > 0 && b.status !== "cancelled" && <small className="due">{inr(b.balance)} due</small>}</td>
            <td><BillBadge status={b.status} /></td>
            <td className="muted small">{b.created_by}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

export function DayTotals({ day, s }) {
  if (!s) return <PageLoader />;
  const methods = s.by_method.filter((m) => m.received || m.refunded);
  return (
    <div className="day-totals">
      <div className="card section-gap-sm">
        <h3>By payment method</h3>
        {methods.length ? <table className="bill-table plain"><thead><tr><th>Method</th><th className="num">Received</th><th className="num">Refunded</th><th className="num">Net</th></tr></thead>
          <tbody>{methods.map((m) => <tr key={m.method}><td>{METHOD[m.method] || m.method}</td><td className="num">{inr(m.received)}</td><td className="num">{m.refunded ? `−${inr(m.refunded)}` : "—"}</td><td className="num"><b>{inr(m.net)}</b></td></tr>)}
            <tr className="sum"><td>Total</td><td className="num">{inr(s.received)}</td><td className="num">{s.refunded ? `−${inr(s.refunded)}` : "—"}</td><td className="num"><b>{inr(s.net)}</b></td></tr></tbody></table>
          : <p className="muted">No money received on this day.</p>}
      </div>
      <div className="card section-gap-sm">
        <h3>By staff member (for closing the cash drawer)</h3>
        {s.by_staff.length ? <table className="bill-table plain"><thead><tr><th>Staff</th><th className="num">Payments</th><th className="num">Received</th><th className="num">Cash to hand over</th></tr></thead>
          <tbody>{s.by_staff.map((x) => <tr key={x.name}><td>{x.name}</td><td className="num">{x.count}</td><td className="num">{inr(x.received - x.refunded)}</td><td className="num"><b>{inr(x.cash)}</b></td></tr>)}</tbody></table>
          : <p className="muted">Nothing yet.</p>}
      </div>
      <div className="card section-gap-sm">
        <h3>Billed by type</h3>
        {s.by_category.length ? <table className="bill-table plain"><tbody>{s.by_category.map((c) => <tr key={c.category}><td>{c.label}</td><td className="num">{inr(c.amount)}</td></tr>)}
          {s.discounts > 0 && <tr><td>Discounts given</td><td className="num">−{inr(s.discounts)}</td></tr>}
          <tr className="sum"><td>Billed</td><td className="num"><b>{inr(s.billed)}</b></td></tr></tbody></table>
          : <p className="muted">No bills on this day.</p>}
        {s.cancelled > 0 && <p className="muted small">{s.cancelled} cancelled bill{s.cancelled === 1 ? "" : "s"} not counted.</p>}
      </div>
      <Link className="btn ghost no-print" to={`/print/day-totals?day=${day}`}>Print day totals</Link>
    </div>
  );
}

export function BillingDesk() {
  const { session } = useAuth();
  const [day, setDay] = useState(localDay());
  const [tab, setTab] = useState("bills");
  const [search, setSearch] = useState("");
  const [term, setTerm] = useState("");
  const [open, setOpen] = useState(null);
  const [making, setMaking] = useState(false);
  const path = term ? `${B}/bills?q=${encodeURIComponent(term)}` : tab === "unpaid" ? `${B}/bills?unpaid=true` : `${B}/bills?day=${day}`;
  const q = useData(path);
  const s = useData(`${B}/summary?day=${day}`);
  const reload = () => { q.reload(); s.reload(); };
  useEffect(() => { const t = setInterval(() => { q.reload(); s.reload(); }, 60000); return () => clearInterval(t); }, [q.reload, s.reload]);
  const rows = q.data || [];
  const today = day === localDay();
  return (
    <>
      <PageTitle title="Billing">
        {session?.role === "hospital_admin" && <Link className="btn ghost" to="/h/billing/prices">Price list</Link>}
        <button className="btn" onClick={() => setMaking(true)}>+ New bill</button>
      </PageTitle>
      <div className="queue-bar">
        <input type="date" value={day} max={localDay()} onChange={(e) => { setDay(e.target.value || localDay()); setTerm(""); }} aria-label="Day" />
        <form className="row bill-search" onSubmit={(e) => { e.preventDefault(); setTerm(search.trim()); }}>
          <input value={search} onChange={(e) => { setSearch(e.target.value); if (!e.target.value) setTerm(""); }} placeholder="Bill number, patient name or ID" aria-label="Search bills" />
          <button className="btn ghost" disabled={search.trim().length < 2}>Search</button>
        </form>
      </div>
      <Tiles s={s.data} />
      <div className="tabs">
        {[["bills", today ? "Today's bills" : `Bills on ${fmtDay(day)}`], ["unpaid", "Unpaid"], ["totals", "Day totals"]].map(([k, l]) => (
          <button key={k} className={`tab ${tab === k && !term ? "active" : ""}`} onClick={() => { setTab(k); setTerm(""); setSearch(""); }}>{l}</button>
        ))}
      </div>
      {term && <p className="muted small">Results for “{term}”. <button className="linkbtn" onClick={() => { setTerm(""); setSearch(""); }}>Clear</button></p>}
      {tab === "totals" && !term ? <DayTotals day={day} s={s.data} /> : <>
        {q.loading && !q.data && <PageLoader />}
        {q.error && <div className="error">{q.error}</div>}
        {q.data && !rows.length && <Empty text={term ? "No bill matches." : tab === "unpaid" ? "No unpaid bills. Everything is settled." : today ? "No bills yet today. Click + New bill, or Bill next to a patient in the queue." : "No bills on this day."} />}
        <BillTable rows={rows} onOpen={setOpen} showDay={tab === "unpaid" || !!term} />
      </>}
      {making && <NewBillModal onClose={(r) => { setMaking(false); if (r) { reload(); setOpen(r.id); } }} />}
      {open && <BillModal id={open} onClose={(changed) => { setOpen(null); if (changed) reload(); }} />}
    </>
  );
}

// ------------------------------------------------------------------ price list
function FeeModal({ fee, onClose }) {
  const doctors = useDoctors();
  const [f, setF] = useState(fee ? { ...fee } : { name: "", category: "consultation", price: "", doctor_id: "", active: true });
  const [err, setErr] = useState("");
  const save = async () => {
    setErr("");
    try {
      const body = { name: f.name.trim(), category: f.category, price: Number(f.price), doctor_id: f.doctor_id || null, active: f.active };
      onClose(fee ? await api.put(`${B}/fees/${fee.id}`, body) : await api.post(`${B}/fees`, body));
    } catch (x) { setErr(x.message); }
  };
  return (
    <Modal title={fee ? "Change price" : "Add to price list"} onClose={() => onClose(null)}>
      {err && <div className="error">{err}</div>}
      <label>Name</label><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. Lipid profile" />
      <div className="row">
        <div style={{ flex: 1 }}><label>Type</label><select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{CATS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div style={{ flex: 1 }}><label>Price ₹</label><input type="number" min="0" step="0.01" value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} /></div>
      </div>
      {f.category === "consultation" && <><label>Doctor (optional)</label>
        <select value={f.doctor_id || ""} onChange={(e) => setF({ ...f, doctor_id: e.target.value })}>
          <option value="">Any doctor</option>
          {doctors.map((d) => <option key={d.id} value={d.id}>Dr. {d.first_name} {d.last_name || ""}</option>)}
        </select><p className="muted small">A doctor's own fee is used first when billing from their queue.</p></>}
      <label className="check"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> In use (uncheck to hide it from new bills)</label>
      <button className="btn section-gap" style={{ width: "100%" }} disabled={!f.name.trim() || f.price === "" || Number(f.price) < 0} onClick={save}>Save</button>
    </Modal>
  );
}

export function PriceList() {
  const { session } = useAuth();
  const admin = session?.role === "hospital_admin";
  const q = useData(`${B}/fees`);
  const [edit, setEdit] = useState(null);
  const [err, setErr] = useState("");
  const rows = q.data || [];
  const starter = async () => { setErr(""); try { q.setData(await api.post(`${B}/fees/starter`, {})); } catch (x) { setErr(x.message); } };
  return (
    <>
      <PageTitle title="Price list">
        <Link className="btn ghost" to="/h/billing">← Billing</Link>
        {admin && <button className="btn" onClick={() => setEdit({})}>+ Add</button>}
      </PageTitle>
      <p className="muted" style={{ marginTop: -6 }}>What reception picks from when making a bill. Changing a price doesn't change bills already made.</p>
      {err && <div className="error">{err}</div>}
      {q.loading && !q.data && <PageLoader />}
      {q.data && !rows.length && (
        <div className="card empty-start">
          <p>No prices yet.</p>
          {admin && <><button className="btn" onClick={starter}>Add a starter list</button>
            <p className="muted small">17 common items (consultations, blood tests, X-ray, ECG, dressing, ward bed) with typical prices. Edit them to your own.</p></>}
        </div>
      )}
      {CATS.map(([k, l]) => {
        const list = rows.filter((f) => f.category === k);
        return list.length > 0 && (
          <div key={k} className="card section-gap-sm table-card">
            <h3>{l}</h3>
            <table className="bill-table plain"><tbody>{list.map((f) => (
              <tr key={f.id} className={f.active ? "" : "off"} onClick={admin ? () => setEdit(f) : undefined}>
                <td>{f.name}{f.doctor_name && <small>{f.doctor_name}</small>}{!f.active && <small>Not in use</small>}</td>
                <td className="num"><b>{inr(f.price)}</b></td>
                {admin && <td className="num"><button className="linkbtn">Edit</button></td>}
              </tr>
            ))}</tbody></table>
          </div>
        );
      })}
      {edit && <FeeModal fee={edit.id ? edit : null} onClose={(r) => { setEdit(null); if (r) q.reload(); }} />}
    </>
  );
}

// ------------------------------------------------------------------ printable receipt
function ReceiptSheet({ b }) {
  const h = b.hospital;
  return (
    <article className="sheet receipt">
      <header className="sheet-head">
        <div>
          <h1>{h?.name || b.hospital_name || "Hospital"}</h1>
          <p>{[h?.address, h?.city, h?.state].filter(Boolean).join(", ")}</p>
          <p>{[h?.contact && `Phone ${h.contact}`, h?.email, h?.registration && `Reg. ${h.registration}`, h?.gst && `GSTIN ${h.gst}`].filter(Boolean).join(" · ")}</p>
        </div>
        <div className="sheet-doc"><b>{b.status === "paid" ? "Receipt" : "Bill"}</b><span>{b.bill_number}</span><span>{fmtDay(b.created_at)}, {fmtTime(b.created_at)}</span></div>
      </header>
      <section className="sheet-patient">
        <div><small>Patient</small><b>{b.patient.name}</b></div>
        <div><small>CareMyBit ID / mobile</small><b>{b.patient.ref || "—"}</b></div>
        <div><small>Doctor</small><b>{b.doctor || "—"}</b></div>
      </section>
      <table className="receipt-items">
        <thead><tr><th>#</th><th>Item</th><th className="num">Qty</th><th className="num">Rate</th><th className="num">Amount</th></tr></thead>
        <tbody>{b.items.map((i, k) => <tr key={i.id}><td>{k + 1}</td><td>{i.description}</td><td className="num">{i.quantity}</td><td className="num">{inr(i.unit_price)}</td><td className="num">{inr(i.amount)}</td></tr>)}</tbody>
      </table>
      <div className="receipt-bottom">
      <div className={`stamp ${b.status}`}>{(BILL_STATUS[b.status] || [b.status])[0]}</div>
      <dl className="receipt-sums">
        {b.discount > 0 && <><dt>Subtotal</dt><dd>{inr(b.subtotal)}</dd><dt>Discount{b.discount_reason ? ` (${b.discount_reason})` : ""}</dt><dd>−{inr(b.discount)}</dd></>}
        <dt className="grand">Total</dt><dd className="grand">{inr(b.total)}</dd>
        <dt>Paid</dt><dd>{inr(b.paid)}</dd>
        {b.status !== "cancelled" && <><dt>Balance</dt><dd>{inr(b.balance)}</dd></>}
      </dl>
      </div>
      {b.payments.length > 0 && <section className="receipt-pays"><h4>Payments</h4>
        {b.payments.map((p) => <p key={p.id}>{fmtDay(p.paid_at)}, {fmtTime(p.paid_at)} · {p.kind === "refund" ? "Refund" : "Received"} {p.kind === "refund" ? "−" : ""}{inr(p.amount)} by {METHOD[p.method] || p.method}{p.reference ? ` (${p.reference})` : ""}{p.note ? ` · ${p.note}` : ""}</p>)}</section>}
      {b.note && <p className="sheet-follow"><b>Note:</b> {b.note}</p>}
      <footer className="sheet-foot">
        <span>Made on CareMyBit{b.created_by ? ` by ${b.created_by}` : ""} · This is a computer-generated receipt.</span>
        <span className="sign">Authorised signatory</span>
      </footer>
    </article>
  );
}

function PrintShell({ q, children }) {
  return (
    <div className="print-page">
      <div className="print-tools no-print">
        <button className="btn ghost" onClick={() => window.history.back()}>← Back</button>
        {q.data && <button className="btn" onClick={() => window.print()}>Print</button>}
      </div>
      {q.loading && !q.data && <PageLoader />}
      {q.error && <div className="error">{q.error}</div>}
      {q.data && children(q.data)}
    </div>
  );
}

export function PrintBill() {
  const { id } = useParams();
  const { session } = useAuth();
  const citizen = session?.role === "citizen";
  const q = useData(session ? (citizen ? `/billing/mine/${id}` : `${B}/bills/${id}/print`) : null);
  if (!session) return <Navigate to="/login" replace />;
  return <PrintShell q={q}>{(b) => <ReceiptSheet b={b} />}</PrintShell>;
}

export function PrintDayTotals() {
  const [params] = useSearchParams();
  const day = params.get("day") || localDay();
  const { session } = useAuth();
  const q = useData(session ? `${B}/summary?day=${day}` : null);
  if (!session) return <Navigate to="/login" replace />;
  return (
    <PrintShell q={q}>{(s) => (
      <article className="sheet">
        <header className="sheet-head"><div><h1>{s.hospital || "Day totals"}</h1><p>Billing and collection</p></div>
          <div className="sheet-doc"><b>Day totals</b><span>{fmtDay(`${day}T12:00:00`)}</span><span>Printed {fmtDay(new Date().toISOString())}, {fmtTime(new Date().toISOString())}</span></div></header>
        <section className="sheet-patient">
          <div><small>Billed</small><b>{inr(s.billed)} · {s.bills} bills</b></div>
          <div><small>Collected</small><b>{inr(s.net)}</b></div>
          <div><small>Cash in the drawer</small><b>{inr(s.cash_in_hand)}</b></div>
        </section>
        <DayTotals day={day} s={s} />
        <footer className="sheet-foot"><span>CareMyBit</span><span className="sign">Checked by</span></footer>
      </article>
    )}</PrintShell>
  );
}

// ------------------------------------------------------------------ patient: my bills
export function MyBills() {
  const q = useData("/billing/mine");
  const rows = q.data || [];
  const due = useMemo(() => rows.filter((b) => ["unpaid", "partly_paid"].includes(b.status)).reduce((s, b) => s + b.balance, 0), [rows]);
  return (
    <>
      <PageTitle title="Bills and receipts" />
      {due > 0 && <div className="card due-strip">You have <b>{inr(due)}</b> to pay at the hospital desk.</div>}
      {q.loading && !q.data && <PageLoader />}
      {q.error && <div className="error">{q.error}</div>}
      {q.data && !rows.length && <Empty text="No bills yet. When a hospital bills you on CareMyBit, the bill and receipt appear here." />}
      {rows.map((b) => (
        <div key={b.id} className="card section-gap-sm my-bill">
          <div className="bill-head">
            <div><b>{b.hospital}</b><small>{b.bill_number} · {fmtDay(b.created_at)}</small></div>
            <BillBadge status={b.status} />
          </div>
          <p className="small muted">{b.items.map((i) => i.quantity > 1 ? `${i.description} × ${i.quantity}` : i.description).join(", ")}</p>
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <span><b>{inr(b.total)}</b>{b.balance > 0 && b.status !== "cancelled" ? <span className="due"> · {inr(b.balance)} due</span> : null}</span>
            <Link className="btn sm ghost" to={`/print/my-bill/${b.id}`}>{b.status === "paid" ? "Receipt" : "View bill"}</Link>
          </div>
        </div>
      ))}
    </>
  );
}
