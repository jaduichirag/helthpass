"""Billing at reception: the hospital's price list, bills, payments, refunds and day totals.

* The hospital admin keeps the price list (consultation fees, tests, scans, procedures).
* Reception (or the admin) makes a bill from the price list or with free-text lines,
  can give a discount, and takes payment in cash, UPI, card or other; part payments are fine.
* A bill with no money taken can be cancelled, with a reason. Money already taken is
  given back as a refund, which only the hospital admin can do.
* The day's totals show what was billed and what was collected, by payment method
  and by staff member, for closing the cash drawer.
* Patients see their own bills and receipts in the app.
Amounts are whole paise in the database; the API takes and returns rupees.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import branding
from ..database import get_db
from ..deps import (CurrentUser, action_time, get_current_citizen, get_current_hospital, require_active_staff,
                    require_roles, staff_member, write_audit)
from ..hospital_setup import allowed, needs_feature
from ..models import Appointment, Bill, BillItem, Citizen, Doctor, FeeItem, Hospital, Notification, Payment, User

router = APIRouter(prefix="/api/v1/hospitals/billing", tags=["billing"],
                   dependencies=[Depends(require_active_staff), Depends(needs_feature("billing"))])
citizen_router = APIRouter(prefix="/api/v1/billing", tags=["billing"])

# What each role may do is the hospital's choice (Hospital setup).
Desk = allowed("billing.make")
Refunder = allowed("billing.refund")
PriceEditor = allowed("prices.edit")
LOCAL_TZ = timezone(timedelta(hours=5, minutes=30))  # Indian time, as in the queue
CATEGORIES = ("consultation", "lab", "scan", "procedure", "medicine", "room", "other")
CATEGORY_LABEL = {"consultation": "Consultation", "lab": "Lab test", "scan": "Scan / X-ray", "procedure": "Procedure",
                  "medicine": "Medicine", "room": "Room / bed", "other": "Other"}
METHODS = ("cash", "upi", "card", "other")
MAX_RUPEES = 10_000_000  # ₹1 crore: anything above is a typing mistake

# A starter price list a new hospital can add with one click and then edit.
STARTER_FEES = [
    ("General consultation", "consultation", 500), ("Follow-up consultation", "consultation", 300),
    ("Specialist consultation", "consultation", 800), ("Emergency consultation", "consultation", 1000),
    ("Complete blood count (CBC)", "lab", 350), ("Blood sugar (fasting)", "lab", 100),
    ("HbA1c", "lab", 500), ("Lipid profile", "lab", 600), ("Thyroid profile (T3, T4, TSH)", "lab", 550),
    ("Urine routine", "lab", 150), ("X-ray (one view)", "scan", 400), ("ECG", "scan", 300),
    ("Ultrasound abdomen", "scan", 1200), ("Dressing", "procedure", 200), ("Injection charge", "procedure", 100),
    ("General ward (per day)", "room", 1500), ("Registration charge", "other", 50),
]


# ------------------------------------------------------------------ helpers
def _p(rupees: float) -> int:
    return int(round(float(rupees) * 100))


def _r(paise: int | None) -> float:
    return round((paise or 0) / 100, 2)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, datetime.min.time(), LOCAL_TZ).astimezone(timezone.utc).replace(tzinfo=None)
    return start, start + timedelta(days=1)


def _today() -> date:
    return datetime.now(LOCAL_TZ).date()


def _fin_year(dt: datetime) -> str:
    """Indian financial year (April to March), e.g. 2026-27 -> '2627'."""
    local = dt.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ)
    y = local.year if local.month >= 4 else local.year - 1
    return f"{y % 100:02d}{(y + 1) % 100:02d}"


def _staff_name(db: Session, current: CurrentUser) -> str:
    m = staff_member(db, current.id)
    if m:
        return f"{m.first_name} {m.last_name or ''}".strip()
    d = db.query(Doctor).filter(Doctor.user_id == current.id).first()
    if d:
        return f"Dr. {d.first_name} {d.last_name or ''}".strip()
    return "Hospital admin" if current.role == "hospital_admin" else current.role


def _doc_name(d: Doctor | None) -> str | None:
    return f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None


def _set_status(b: Bill) -> None:
    if b.status == "cancelled":
        return
    if b.paid_paise <= 0:
        b.status = "refunded" if b.total_paise > 0 and _has_refund(b) else "unpaid"
    elif b.paid_paise >= b.total_paise:
        b.status = "paid"
    else:
        b.status = "partly_paid"


def _has_refund(b: Bill) -> bool:
    return any(p.kind == "refund" for p in getattr(b, "_payments", []))


def _fee_row(f: FeeItem, doctors: dict | None = None) -> dict:
    return {"id": f.id, "name": f.name, "category": f.category, "category_label": CATEGORY_LABEL.get(f.category, f.category),
            "price": _r(f.price_paise), "doctor_id": f.doctor_id,
            "doctor_name": (doctors or {}).get(f.doctor_id), "active": f.active}


def _bill_row(db: Session, b: Bill, full: bool = False) -> dict:
    row = {
        "id": b.id, "bill_number": b.bill_number, "status": b.status, "created_at": b.created_at,
        "patient": {"citizen_id": b.citizen_id, "name": b.patient_name, "ref": b.patient_ref},
        "appointment_id": b.appointment_id,
        "subtotal": _r(b.subtotal_paise), "discount": _r(b.discount_paise), "discount_reason": b.discount_reason,
        "total": _r(b.total_paise), "paid": _r(b.paid_paise), "balance": _r(max(0, b.total_paise - b.paid_paise)),
        "created_by": b.created_by_name, "note": b.note, "cancel_reason": b.cancel_reason, "cancelled_at": b.cancelled_at,
    }
    if full:
        d = db.get(Doctor, b.doctor_id) if b.doctor_id else None
        row["doctor"] = _doc_name(d)
        row["items"] = [{"id": i.id, "description": i.description, "category": i.category, "quantity": i.quantity,
                         "unit_price": _r(i.unit_price_paise), "amount": _r(i.amount_paise)}
                        for i in db.query(BillItem).filter(BillItem.bill_id == b.id)]
        row["payments"] = [{"id": p.id, "kind": p.kind, "amount": _r(p.amount_paise), "method": p.method,
                            "reference": p.reference, "note": p.note, "received_by": p.received_by_name,
                            "paid_at": p.paid_at}
                           for p in db.query(Payment).filter(Payment.bill_id == b.id).order_by(Payment.paid_at)]
    return row


def _get_bill(db: Session, hospital: Hospital, bill_id: str) -> Bill:
    b = db.get(Bill, bill_id)
    if not b or b.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bill not found")
    return b


def _recount(db: Session, b: Bill) -> None:
    pays = db.query(Payment).filter(Payment.bill_id == b.id).all()
    b.paid_paise = sum(p.amount_paise if p.kind == "payment" else -p.amount_paise for p in pays)
    b._payments = pays
    _set_status(b)


def _notify(db: Session, b: Bill, title: str, message: str) -> None:
    c = db.get(Citizen, b.citizen_id) if b.citizen_id else None
    if c:
        db.add(Notification(user_id=c.user_id, title=title, message=message, category="billing"))


def _inr(paise: int) -> str:
    v = paise / 100
    return f"₹{v:,.0f}" if v == int(v) else f"₹{v:,.2f}"


# ------------------------------------------------------------------ price list
class FeeIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: Literal[CATEGORIES] = "other"  # type: ignore[valid-type]
    price: float = Field(ge=0, le=MAX_RUPEES)
    doctor_id: str | None = None
    active: bool = True


@router.get("/fees", response_model=list[dict])
def list_fees(current: CurrentUser = Depends(require_roles("hospital_admin", "receptionist", "doctor", "nurse")),
              hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    fees = db.query(FeeItem).filter(FeeItem.hospital_id == hospital.id).all()
    ids = {f.doctor_id for f in fees if f.doctor_id}
    doctors = {d.id: _doc_name(d) for d in db.query(Doctor).filter(Doctor.id.in_(ids))} if ids else {}
    fees.sort(key=lambda f: (not f.active, CATEGORIES.index(f.category) if f.category in CATEGORIES else 99, f.name.lower()))
    return [_fee_row(f, doctors) for f in fees]


@router.post("/fees", response_model=dict)
def add_fee(body: FeeIn, request: Request, current: CurrentUser = Depends(PriceEditor),
            hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    f = FeeItem(hospital_id=hospital.id, name=body.name.strip(), category=body.category, price_paise=_p(body.price),
                doctor_id=body.doctor_id or None, active=body.active)
    db.add(f)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="billing.price_added", request=request)
    return _fee_row(f)


@router.post("/fees/starter", response_model=list[dict])
def add_starter_fees(request: Request, current: CurrentUser = Depends(PriceEditor),
                     hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """Add a typical starter price list (skips names already on the list)."""
    have = {f.name.lower() for f in db.query(FeeItem).filter(FeeItem.hospital_id == hospital.id)}
    for name, cat, price in STARTER_FEES:
        if name.lower() not in have:
            db.add(FeeItem(hospital_id=hospital.id, name=name, category=cat, price_paise=price * 100))
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="billing.price_added", request=request)
    return list_fees(current, hospital, db)


@router.put("/fees/{fee_id}", response_model=dict)
def edit_fee(fee_id: str, body: FeeIn, request: Request, current: CurrentUser = Depends(PriceEditor),
             hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    f = db.get(FeeItem, fee_id)
    if not f or f.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Price not found")
    f.name, f.category, f.price_paise = body.name.strip(), body.category, _p(body.price)
    f.doctor_id, f.active = body.doctor_id or None, body.active
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="billing.price_changed", request=request)
    return _fee_row(f)


# ------------------------------------------------------------------ bills
class LineIn(BaseModel):
    fee_item_id: str | None = None
    description: str | None = Field(default=None, max_length=200)
    quantity: int = Field(default=1, ge=1, le=999)
    unit_price: float | None = Field(default=None, ge=0, le=MAX_RUPEES)


class PayIn(BaseModel):
    amount: float = Field(gt=0, le=MAX_RUPEES)
    method: Literal[METHODS] = "cash"  # type: ignore[valid-type]
    reference: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=255)


class BillIn(BaseModel):
    citizen_id: str | None = None
    patient_name: str | None = Field(default=None, max_length=200)  # for someone without a CareMyBit account
    patient_ref: str | None = Field(default=None, max_length=60)
    appointment_id: str | None = None
    doctor_id: str | None = None
    items: list[LineIn] = Field(min_length=1, max_length=100)
    discount: float = Field(default=0, ge=0, le=MAX_RUPEES)
    discount_reason: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=1000)
    payment: PayIn | None = None  # take payment straight away


def _next_number(db: Session, hospital_id: str, when: datetime) -> str:
    fy = _fin_year(when)
    prefix = f"BILL-{fy}-"
    last = (db.query(Bill.bill_number).filter(Bill.hospital_id == hospital_id, Bill.bill_number.like(f"{prefix}%"))
            .order_by(Bill.bill_number.desc()).first())
    n = int(last[0].rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{n:06d}"


def _add_payment(db: Session, b: Bill, body: PayIn, current: CurrentUser, name: str, when: datetime) -> Payment:
    balance = b.total_paise - b.paid_paise
    amt = _p(body.amount)
    if balance <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This bill is already fully paid")
    if amt > balance:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"That is more than the balance of {_inr(balance)}")
    p = Payment(bill_id=b.id, hospital_id=b.hospital_id, kind="payment", amount_paise=amt, method=body.method,
                reference=(body.reference or "").strip() or None, note=body.note, received_by_user_id=current.id,
                received_by_name=name, paid_at=when)
    db.add(p)
    db.flush()
    _recount(db, b)
    return p


@router.post("/bills", response_model=dict)
def create_bill(body: BillIn, request: Request, current: CurrentUser = Depends(Desk),
                hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    when = action_time(request).replace(tzinfo=None)
    c = None
    if body.citizen_id:
        c = db.get(Citizen, body.citizen_id)
        if not c:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
        u = db.get(User, c.user_id)
        if u and u.status == "deleted":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
        name, ref = f"{c.first_name} {c.last_name or ''}".strip(), c.healthpass_id
    else:
        name, ref = (body.patient_name or "").strip(), (body.patient_ref or "").strip() or None
        if not name:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a patient or type the patient's name")
    appt = None
    if body.appointment_id:
        appt = db.get(Appointment, body.appointment_id)
        if not appt or appt.hospital_id != hospital.id or (c and appt.citizen_id != c.id):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That appointment isn't this patient's at this hospital")
    lines = []
    for li in body.items:
        fee = None
        if li.fee_item_id:
            fee = db.get(FeeItem, li.fee_item_id)
            if not fee or fee.hospital_id != hospital.id:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "An item is not on this hospital's price list")
        desc = (li.description or (fee.name if fee else "")).strip()
        if not desc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Every line needs a description")
        unit = _p(li.unit_price) if li.unit_price is not None else (fee.price_paise if fee else None)
        if unit is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Enter a price for “{desc}”")
        lines.append(BillItem(fee_item_id=fee.id if fee else None, description=desc,
                              category=fee.category if fee else "other", quantity=li.quantity,
                              unit_price_paise=unit, amount_paise=unit * li.quantity))
    subtotal = sum(li.amount_paise for li in lines)
    discount = _p(body.discount)
    if discount > subtotal:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The discount is more than the bill")
    if discount and not (body.discount_reason or "").strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Say why the discount is given")
    staff = _staff_name(db, current)
    doctor_id = body.doctor_id or (appt.doctor_id if appt else None)
    for attempt in range(5):  # two desks billing at the same moment: take the next number
        b = Bill(hospital_id=hospital.id, citizen_id=c.id if c else None, appointment_id=appt.id if appt else None,
                 doctor_id=doctor_id, bill_number=_next_number(db, hospital.id, when), patient_name=name,
                 patient_ref=ref, subtotal_paise=subtotal, discount_paise=discount,
                 discount_reason=(body.discount_reason or "").strip() or None, total_paise=subtotal - discount,
                 paid_paise=0, status="unpaid", note=body.note, created_by_user_id=current.id,
                 created_by_name=staff, created_at=when)
        db.add(b)
        try:
            db.flush()
            break
        except IntegrityError:
            db.rollback()
    else:
        raise HTTPException(status.HTTP_409_CONFLICT, "Couldn't number the bill; please try again")
    for li in lines:
        li.bill_id = b.id
        db.add(li)
    db.flush()
    _recount(db, b)
    if b.total_paise == 0:
        b.status = "paid"
    if body.payment:
        _add_payment(db, b, body.payment, current, staff, when)
    _notify(db, b, "New bill", f"{hospital.hospital_name}: bill {b.bill_number} for {_inr(b.total_paise)}"
            + (" — paid, thank you." if b.status == "paid" else "."))
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="bill.created", request=request,
                target_citizen_id=b.citizen_id)
    return _bill_row(db, b, full=True)


@router.get("/bills", response_model=list[dict])
def list_bills(day: date | None = None, status_: str | None = Query(None, alias="status"), q: str | None = None, unpaid: bool = False,
               citizen_id: str | None = None, current: CurrentUser = Depends(Desk),
               hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """One day's bills (today by default), or every unpaid bill, or one patient's bills, or a search."""
    query = db.query(Bill).filter(Bill.hospital_id == hospital.id)
    if citizen_id:
        query = query.filter(Bill.citizen_id == citizen_id)
    elif unpaid:
        query = query.filter(Bill.status.in_(("unpaid", "partly_paid")))
    elif q and len(q.strip()) >= 2:
        like = f"%{q.strip()}%"
        query = query.filter(Bill.bill_number.ilike(like) | Bill.patient_name.ilike(like) | Bill.patient_ref.ilike(like))
    else:
        start, end = _day_bounds(day or _today())
        query = query.filter(Bill.created_at >= start, Bill.created_at < end)
    if status_:
        query = query.filter(Bill.status == status_)
    return [_bill_row(db, b) for b in query.order_by(Bill.created_at.desc()).limit(500)]


@router.get("/bills/{bill_id}", response_model=dict)
def get_bill(bill_id: str, current: CurrentUser = Depends(Desk),
             hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    return _bill_row(db, _get_bill(db, hospital, bill_id), full=True)


@router.post("/bills/{bill_id}/payments", response_model=dict)
def pay(bill_id: str, body: PayIn, request: Request, current: CurrentUser = Depends(Desk),
        hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    b = _get_bill(db, hospital, bill_id)
    if b.status == "cancelled":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This bill was cancelled")
    _recount(db, b)
    when = action_time(request).replace(tzinfo=None)
    p = _add_payment(db, b, body, current, _staff_name(db, current), when)
    _notify(db, b, "Payment received", f"{hospital.hospital_name}: {_inr(p.amount_paise)} received for bill "
            f"{b.bill_number}" + (" — fully paid, thank you." if b.status == "paid" else
                                  f". Balance {_inr(b.total_paise - b.paid_paise)}."))
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="bill.paid", request=request,
                target_citizen_id=b.citizen_id)
    return _bill_row(db, b, full=True)


class RefundIn(BaseModel):
    amount: float = Field(gt=0, le=MAX_RUPEES)
    method: Literal[METHODS] = "cash"  # type: ignore[valid-type]
    reason: str = Field(min_length=3, max_length=255)


@router.post("/bills/{bill_id}/refund", response_model=dict)
def refund(bill_id: str, body: RefundIn, request: Request, current: CurrentUser = Depends(Refunder),
           hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """Give money back (the hospital admin, or a role the hospital allows). A reason is required."""
    b = _get_bill(db, hospital, bill_id)
    _recount(db, b)
    amt = _p(body.amount)
    if amt > b.paid_paise:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Only {_inr(b.paid_paise)} has been paid on this bill")
    db.add(Payment(bill_id=b.id, hospital_id=hospital.id, kind="refund", amount_paise=amt, method=body.method,
                   note=body.reason.strip(), received_by_user_id=current.id,
                   received_by_name=_staff_name(db, current), paid_at=action_time(request).replace(tzinfo=None)))
    db.flush()
    _recount(db, b)
    _notify(db, b, "Refund", f"{hospital.hospital_name}: {_inr(amt)} refunded on bill {b.bill_number}.")
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="bill.refunded", request=request,
                target_citizen_id=b.citizen_id)
    return _bill_row(db, b, full=True)


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=255)


@router.post("/bills/{bill_id}/cancel", response_model=dict)
def cancel(bill_id: str, body: CancelIn, request: Request, current: CurrentUser = Depends(Desk),
           hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """Cancel a bill made by mistake. The bill and its number are kept, marked cancelled."""
    b = _get_bill(db, hospital, bill_id)
    _recount(db, b)
    if b.status == "cancelled":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Already cancelled")
    if b.paid_paise > 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Money was taken on this bill. Refund it first (hospital admin).")
    b.status, b.cancelled_at, b.cancel_reason = "cancelled", _utcnow(), body.reason.strip()
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="bill.cancelled", request=request,
                target_citizen_id=b.citizen_id)
    return _bill_row(db, b, full=True)


# ------------------------------------------------------------------ day totals
@router.get("/summary", response_model=dict)
def summary(day: date | None = None, current: CurrentUser = Depends(Desk),
            hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """The day's billing and collection, for closing the cash drawer."""
    d = day or _today()
    start, end = _day_bounds(d)
    bills = db.query(Bill).filter(Bill.hospital_id == hospital.id, Bill.created_at >= start, Bill.created_at < end).all()
    live = [b for b in bills if b.status != "cancelled"]
    pays = db.query(Payment).filter(Payment.hospital_id == hospital.id, Payment.paid_at >= start, Payment.paid_at < end).all()
    by_method = {m: {"received": 0, "refunded": 0} for m in METHODS}
    by_staff: dict[str, dict] = {}
    for p in pays:
        k = "received" if p.kind == "payment" else "refunded"
        by_method.setdefault(p.method, {"received": 0, "refunded": 0})[k] += p.amount_paise
        s = by_staff.setdefault(p.received_by_name or "—", {"name": p.received_by_name or "—", "received": 0,
                                                            "refunded": 0, "cash": 0, "count": 0})
        s[k] += p.amount_paise
        s["count"] += 1
        if p.method == "cash":
            s["cash"] += p.amount_paise if p.kind == "payment" else -p.amount_paise
    by_cat: dict[str, int] = {}
    if live:
        for i in db.query(BillItem).filter(BillItem.bill_id.in_([b.id for b in live])):
            by_cat[i.category or "other"] = by_cat.get(i.category or "other", 0) + i.amount_paise
    received = sum(v["received"] for v in by_method.values())
    refunded = sum(v["refunded"] for v in by_method.values())
    unpaid_all = db.query(Bill).filter(Bill.hospital_id == hospital.id, Bill.status.in_(("unpaid", "partly_paid"))).all()
    return {
        "day": d.isoformat(), "hospital": hospital.hospital_name,
        "bills": len(live), "cancelled": len(bills) - len(live),
        "billed": _r(sum(b.total_paise for b in live)), "discounts": _r(sum(b.discount_paise for b in live)),
        "received": _r(received), "refunded": _r(refunded), "net": _r(received - refunded),
        "cash_in_hand": _r(by_method["cash"]["received"] - by_method["cash"]["refunded"]),
        "by_method": [{"method": m, "received": _r(v["received"]), "refunded": _r(v["refunded"]),
                       "net": _r(v["received"] - v["refunded"])} for m, v in by_method.items()],
        "by_category": [{"category": k, "label": CATEGORY_LABEL.get(k, k), "amount": _r(v)}
                        for k, v in sorted(by_cat.items(), key=lambda kv: -kv[1])],
        "by_staff": [{**s, "received": _r(s["received"]), "refunded": _r(s["refunded"]), "cash": _r(s["cash"])}
                     for s in sorted(by_staff.values(), key=lambda s: -s["received"])],
        "outstanding": {"bills": len(unpaid_all), "amount": _r(sum(b.total_paise - b.paid_paise for b in unpaid_all))},
    }


# ------------------------------------------------------------------ receipt (staff and patient)
def _receipt(db: Session, b: Bill) -> dict:
    h = db.get(Hospital, b.hospital_id)
    out = _bill_row(db, b, full=True)
    out["hospital"] = {"name": h.hospital_name, "address": h.address, "city": h.city, "state": h.state,
                       "contact": h.contact_number, "email": h.email, "registration": h.registration_number,
                       "gst": h.gst_number, **branding.brand(h)} if h else None
    return out


@router.get("/bills/{bill_id}/print", response_model=dict)
def print_bill(bill_id: str, request: Request, current: CurrentUser = Depends(Desk),
               hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    b = _get_bill(db, hospital, bill_id)
    write_audit(db, user_id=current.id, role=current.role, action="bill.printed", request=request,
                target_citizen_id=b.citizen_id)
    return _receipt(db, b)


@citizen_router.get("/mine", response_model=list[dict])
def my_bills(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    bills = db.query(Bill).filter(Bill.citizen_id == citizen.id).order_by(Bill.created_at.desc()).limit(500).all()
    names = {h.id: h.hospital_name for h in db.query(Hospital).filter(Hospital.id.in_({b.hospital_id for b in bills}))} if bills else {}
    return [{**_bill_row(db, b, full=True), "hospital": names.get(b.hospital_id)} for b in bills]


@citizen_router.get("/mine/{bill_id}", response_model=dict)
def my_bill(bill_id: str, citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    b = db.get(Bill, bill_id)
    if not b or b.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bill not found")
    return _receipt(db, b)


def bills_for_appointments(db: Session, ids: list[str]) -> dict[str, dict]:
    """For the queue: each appointment's latest bill (status and balance)."""
    if not ids:
        return {}
    out: dict[str, dict] = {}
    for b in db.query(Bill).filter(Bill.appointment_id.in_(ids), Bill.status != "cancelled").order_by(Bill.created_at):
        out[b.appointment_id] = {"id": b.id, "status": b.status, "balance": _r(max(0, b.total_paise - b.paid_paise)),
                                 "total": _r(b.total_paise)}
    return out
