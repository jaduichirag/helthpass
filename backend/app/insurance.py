"""Health insurance: policies, cashless tie-ups and claims.

A claim moves like this:
  consent   the hospital has filled it in; the patient (or whoever looks after them) allows
            the papers to go to the insurer, in the app or by signing at the desk
  preauth   approval asked; waiting on the insurer
  query     the insurer asked for a document; waiting on the hospital
  approved  the insurer approved an amount; the hospital sends the final bill at discharge
  final     final bill sent; waiting on the insurer
  settled   the insurer paid; its share is a payment on the hospital bill
  rejected / cancelled

An insurer on CareMyBit (an approved 'insurance' organisation) gets claims in its own
screen. An insurer that is not gets an email with a secure link where it can see the
papers and answer without an account.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from . import familycare as fc
from . import services
from .config import settings
from .models import (Admission, Bill, Citizen, Claim, ClaimEvent, Hospital, InsurancePolicy, InsuranceTieUp,
                     Notification, Organization, Payment)

OPEN = ("consent", "preauth", "query", "approved", "final")
WAITING_INSURER = ("preauth", "final")
WAITING_HOSPITAL = ("query", "approved")
CLOSED = ("settled", "rejected", "cancelled")
# Answer times the insurance regulator (IRDAI) asks for in cashless claims.
ANSWER_TIME = {"preauth": timedelta(hours=1), "final": timedelta(hours=3)}
REPLY_DAYS = 30
MAX_RUPEES = 10_000_000
STAGE_LABEL = {"consent": "Waiting for the patient to allow sharing", "preauth": "Approval asked",
               "query": "Insurer asked for a document", "approved": "Approved", "final": "Final bill sent",
               "settled": "Settled", "rejected": "Rejected", "cancelled": "Cancelled"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def p(rupees: float | None) -> int | None:
    return None if rupees is None else int(round(float(rupees) * 100))


def r(paise: int | None) -> float | None:
    return None if paise is None else round(paise / 100, 2)


def inr(paise: int | None) -> str:
    v = (paise or 0) / 100
    return f"₹{v:,.0f}" if v == int(v) else f"₹{v:,.2f}"


def name_of(c: Citizen | None) -> str:
    return fc.full_name(c) if c else "—"


def norm(name: str | None) -> str:
    return " ".join((name or "").lower().split())


def ids(raw: str | None) -> list[str]:
    try:
        v = json.loads(raw) if raw else []
        return [str(x) for x in v] if isinstance(v, list) else []
    except ValueError:
        return []


# ------------------------------------------------------------------ insurers
def insurer_orgs(db: Session) -> list[Organization]:
    return (db.query(Organization).filter(Organization.org_type == "insurance", Organization.status == "approved")
            .order_by(Organization.name).all())


def insurer_org(db: Session, org_id: str | None) -> Organization | None:
    if not org_id:
        return None
    o = db.get(Organization, org_id)
    return o if o and o.org_type == "insurance" and o.status == "approved" else None


# ------------------------------------------------------------------ policies
def covers(pol: InsurancePolicy, citizen_id: str) -> bool:
    return pol.citizen_id == citizen_id or citizen_id in ids(pol.members)


def policies_for(db: Session, citizen_ids: list[str]) -> list[InsurancePolicy]:
    want = set(citizen_ids)
    out = []
    for pol in db.query(InsurancePolicy).filter(InsurancePolicy.status == "active").order_by(InsurancePolicy.created_at):
        if pol.citizen_id in want or want & set(ids(pol.members)):
            out.append(pol)
    return out


def cover_left(pol: InsurancePolicy) -> int:
    return max(0, (pol.sum_insured_paise or 0) - (pol.used_paise or 0))


def policy_row(db: Session, pol: InsurancePolicy) -> dict:
    member_ids = [pol.citizen_id] + [m for m in ids(pol.members) if m != pol.citizen_id]
    members = []
    for mid in member_ids:
        c = db.get(Citizen, mid)
        if c:
            members.append({"citizen_id": c.id, "name": name_of(c), "first_name": c.first_name})
    today = date.today()
    return {
        "id": pol.id, "insurer_org_id": pol.insurer_org_id, "insurer_name": pol.insurer_name,
        "on_caremybit": bool(pol.insurer_org_id), "tpa_name": pol.tpa_name, "policy_number": pol.policy_number,
        "plan_name": pol.plan_name, "policy_type": pol.policy_type,
        "sum_insured": r(pol.sum_insured_paise), "used": r(pol.used_paise), "cover_left": r(cover_left(pol)),
        "room_rent_limit": r(pol.room_rent_limit_paise), "copay_percent": pol.copay_percent,
        "deductible": r(pol.deductible_paise),
        "valid_from": pol.valid_from, "valid_to": pol.valid_to,
        "expired": bool(pol.valid_to and pol.valid_to < today),
        "holder_id": pol.citizen_id, "members": members, "added_by": pol.added_by,
    }


# ------------------------------------------------------------------ tie-ups
def tieups_of(db: Session, hospital_id: str) -> list[InsuranceTieUp]:
    return (db.query(InsuranceTieUp).filter(InsuranceTieUp.hospital_id == hospital_id, InsuranceTieUp.status == "active")
            .order_by(InsuranceTieUp.insurer_name).all())


def tieup_for(db: Session, hospital_id: str, insurer_org_id: str | None, insurer_name: str) -> InsuranceTieUp | None:
    for t in tieups_of(db, hospital_id):
        if (insurer_org_id and t.insurer_org_id == insurer_org_id) or norm(t.insurer_name) == norm(insurer_name):
            return t
    return None


def channel_for(t: InsuranceTieUp | None, insurer_org_id: str | None) -> str:
    """'app' when the insurer works on CareMyBit, else 'email'."""
    return "app" if (t and t.insurer_org_id) or insurer_org_id else "email"


def tieup_row(db: Session, t: InsuranceTieUp) -> dict:
    h = db.get(Hospital, t.hospital_id)
    return {"id": t.id, "hospital_id": t.hospital_id, "hospital_name": h.hospital_name if h else "—",
            "hospital_city": h.city if h else None, "insurer_org_id": t.insurer_org_id, "insurer_name": t.insurer_name,
            "claims_email": t.claims_email, "cashless": t.cashless, "channel": "app" if t.insurer_org_id else "email",
            "added_by": t.added_by, "created_at": t.created_at}


# ------------------------------------------------------------------ claims
def new_number(db: Session) -> str:
    while True:
        n = f"CLM-{utcnow():%y%m}-{secrets.randbelow(10**5):05d}"
        if not db.query(Claim).filter(Claim.claim_number == n).first():
            return n


def event(db: Session, c: Claim, actor: str, actor_name: str | None, action: str, text: str,
          amount: int | None = None) -> None:
    db.add(ClaimEvent(claim_id=c.id, actor=actor, actor_name=actor_name, action=action, text=text, amount_paise=amount))
    c.updated_at = utcnow()


def notify_patient(db: Session, c: Claim, title: str, message: str) -> None:
    """The patient, and anyone who looks after them (a child's parent, an elder's caregiver)."""
    from . import guardians
    pt = db.get(Citizen, c.citizen_id)
    if not pt:
        return
    users = {pt.user_id}
    for g in guardians.active_for_ward(db, pt.id):
        gc = db.get(Citizen, g.guardian_citizen_id)
        if gc:
            users.add(gc.user_id)
    for u in users:
        if u:
            db.add(Notification(user_id=u, title=title, message=message, category="insurance"))


def notify_hospital(db: Session, c: Claim, title: str, message: str) -> None:
    h = db.get(Hospital, c.hospital_id)
    if h and h.admin_user_id:
        db.add(Notification(user_id=h.admin_user_id, title=title, message=message, category="insurance"))


def notify_insurer(db: Session, c: Claim, title: str, message: str) -> None:
    o = insurer_org(db, c.insurer_org_id)
    if o and o.admin_user_id:
        db.add(Notification(user_id=o.admin_user_id, title=title, message=message, category="insurance"))


def waiting_on(c: Claim) -> str | None:
    if c.status == "consent":
        return "patient"
    if c.status in WAITING_INSURER:
        return "insurer"
    if c.status in WAITING_HOSPITAL:
        return "hospital"
    return None


# Bill lines insurers in India usually don't pay for (non-medical items).
NOT_COVERED = (
    (("registration", "file charge", "documentation", "admission kit", "admission charge"), "Registration and paperwork"),
    (("glove", "mask", "toiletr", "diaper", "thermometer", "bed pan", "bedpan", "belt", "brace", "nebuliser kit", "nebulizer kit"),
     "Consumables (gloves, masks, kits)"),
    (("attendant", "food", "diet", "meal"), "Food and attendant charges"),
    (("telephone", "television", " tv", "laundry", "courier"), "Personal comfort items"),
)


def not_covered_reason(description: str) -> str | None:
    d = f" {(description or '').lower()}"
    for words, why in NOT_COVERED:
        if any(w in d for w in words):
            return why
    return None


def is_room(item) -> bool:
    if item.category == "room":
        return True
    d = (item.description or "").lower()
    return any(w in d for w in ("room", "ward", "bed charge", "icu")) and "per day" in d or d.startswith(("room rent", "bed charge"))


def load_cuts(c: Claim) -> list[dict]:
    try:
        rows = json.loads(c.cuts) if c.cuts else []
    except ValueError:
        return []
    return [x for x in rows if isinstance(x, dict) and isinstance(x.get("amount_paise"), int)]


def pay_from(admissible: int, deductible: int, copay_percent: int, cap: int) -> dict:
    """From the amount the policy covers to what the insurer pays: deductible, then co-pay, then the cover left."""
    ded = min(deductible, admissible)
    after = admissible - ded
    copay = after * copay_percent // 100
    after -= copay
    capped = max(0, after - cap)
    return {"deductible": ded, "copay": copay, "over_cover": capped, "pays": after - capped}


def breakdown(db: Session, c: Claim, pol: InsurancePolicy | None, bill: Bill | None) -> dict:
    """Every step from the hospital's bill (or estimate) to what the insurer and the patient pay.
    Amounts in rupees; each step is a deduction shown as a positive number."""
    from .models import BillItem
    items, not_cov, room_extra, listed = [], 0, 0, 0
    limit = (pol.room_rent_limit_paise or 0) if pol else 0
    if bill:
        total = bill.total_paise
        for i in db.query(BillItem).filter(BillItem.bill_id == bill.id):
            why, cut, kind = not_covered_reason(i.description), 0, None
            if why:
                kind = "not_covered"
                cut = i.amount_paise
                not_cov += cut
            elif limit and is_room(i) and i.unit_price_paise > limit:
                cut = (i.unit_price_paise - limit) * (i.quantity or 1)
                why, kind = f"Room costs {inr(i.unit_price_paise)} a day; the policy pays up to {inr(limit)} a day", "room"
                room_extra += cut
            listed += i.amount_paise
            items.append({"label": i.description, "category": i.category, "quantity": i.quantity,
                          "unit": r(i.unit_price_paise), "amount": r(i.amount_paise), "cut": r(cut), "reason": why, "kind": kind})
        # Discounts on the bill: the bill's total is what counts
        if items and listed != total:
            items.append({"label": "Discount on the bill" if listed > total else "Other charges", "category": "discount",
                          "quantity": 1, "unit": r(total - listed), "amount": r(total - listed), "cut": 0, "reason": None})
        basis, basis_label = "bill", f"Final bill {bill.bill_number}"
    else:
        total = c.estimate_paise or 0
        items.append({"label": "Hospital's estimate", "category": "estimate", "quantity": 1, "unit": r(total),
                      "amount": r(total), "cut": 0, "reason": None})
        basis, basis_label = "estimate", "Hospital's estimate"
    cuts = load_cuts(c)
    cut_total = sum(x["amount_paise"] for x in cuts)
    admissible = max(0, total - not_cov - room_extra - cut_total)
    left = cover_left(pol) if pol else admissible
    if c.status == "settled" and c.settled_paise is not None:
        left += c.settled_paise  # its own payment is already counted as used
    ded = (pol.deductible_paise or 0) if pol else 0
    copay = (pol.copay_percent or 0) if pol else 0
    m = pay_from(admissible, ded, copay, left)
    calc = m["pays"]
    decided = c.settled_paise if c.settled_paise is not None else (c.approved_paise if basis == "estimate" else None)
    steps = []
    def step(key, label, amount, detail=None):
        if amount:
            steps.append({"key": key, "label": label, "amount": r(amount), "detail": detail})
    step("not_covered", "Not covered by insurance", not_cov, "Items insurers don't pay for")
    step("room", "Room-rent limit", room_extra, f"Policy pays up to {inr(limit)} a day for the room" if limit else None)
    for x in cuts:
        step("cut", x.get("label") or "Cut by the insurer", x["amount_paise"], x.get("reason"))
    step("deductible", "Deductible", m["deductible"], "The first part of each claim is yours to pay")
    step("copay", f"Co-pay {copay}%", m["copay"], f"You pay {copay}% of what's covered")
    step("over_cover", "More than the cover left", m["over_cover"], f"Only {inr(left)} cover was left on the policy")
    pays, adjust = calc, 0
    if decided is not None:
        pays, adjust = decided, calc - decided
        if adjust:
            steps.append({"key": "adjust" if adjust > 0 else "extra",
                          "label": "Other change by the insurer" if adjust > 0 else "Extra allowed by the insurer",
                          "amount": r(abs(adjust)), "detail": c.last_note})
    return {
        "basis": basis, "basis_label": basis_label, "items": items, "total": r(total),
        "covered": r(admissible), "steps": steps,
        "insurer_pays": r(pays), "patient_pays": r(max(0, total - pays)),
        "calculated": r(calc), "decided": decided is not None,
        "label": ("Insurer paid" if c.settled_paise is not None else "Insurer approved" if decided is not None else "Insurer would pay"),
        # What the insurer's form needs to work the amount out again as cuts are added.
        "math": {"total": r(total), "before_cuts": r(max(0, total - not_cov - room_extra)), "deductible": r(ded),
                 "copay_percent": copay, "cover_left": r(left)},
        "terms": {"room_rent_limit": r(limit) if limit else None, "copay_percent": copay or None,
                  "deductible": r(ded) if ded else None, "sum_insured": r(pol.sum_insured_paise) if pol else None},
    }


def claim_row(db: Session, c: Claim, full: bool = False) -> dict:
    pt = db.get(Citizen, c.citizen_id)
    h = db.get(Hospital, c.hospital_id)
    pol = db.get(InsurancePolicy, c.policy_id)
    bill = db.get(Bill, c.bill_id) if c.bill_id else None
    adm = db.get(Admission, c.admission_id) if c.admission_id else None
    base = c.final_paise if c.final_paise is not None else (bill.total_paise if bill else c.estimate_paise)
    row = {
        "id": c.id, "claim_number": c.claim_number, "status": c.status, "stage": c.stage,
        "status_label": STAGE_LABEL.get(c.status, c.status), "waiting_on": waiting_on(c),
        "kind": c.kind, "channel": c.channel, "claims_email": c.claims_email,
        "insurer_org_id": c.insurer_org_id, "insurer_name": c.insurer_name,
        "hospital_id": c.hospital_id, "hospital_name": h.hospital_name if h else "—",
        "patient": {"citizen_id": c.citizen_id, "name": name_of(pt), "healthpass_id": pt.healthpass_id if pt else None,
                    "dob": pt.dob if pt else None, "gender": pt.gender if pt else None},
        "policy": policy_row(db, pol) if pol else None,
        "diagnosis": c.diagnosis, "treatment": c.treatment,
        "estimate": r(c.estimate_paise), "approved": r(c.approved_paise), "final": r(c.final_paise),
        "settled": r(c.settled_paise), "bill_id": c.bill_id, "bill_number": bill.bill_number if bill else None,
        "bill_total": r(bill.total_paise) if bill else None,
        "patient_pays": r(max(0, base - c.settled_paise)) if c.settled_paise is not None else None,
        "admission": ({"id": adm.id, "reason": adm.reason, "ward": adm.ward, "bed": adm.bed, "status": adm.status,
                       "admitted_at": adm.admitted_at, "discharged_at": adm.discharged_at} if adm else None),
        "consent_at": c.consent_at, "consent_by": c.consent_by, "deadline_at": c.deadline_at,
        "last_note": c.last_note, "attachments_count": len(ids(c.attachments)),
        "created_by": c.created_by_name, "created_at": c.created_at, "updated_at": c.updated_at,
    }
    if full:
        row["breakdown"] = breakdown(db, c, pol, bill)
        if c.stage == "final" or c.settled_paise is not None:
            row["patient_pays"] = row["breakdown"]["patient_pays"]
        row["attachments"] = ids(c.attachments)
        row["history"] = [{"at": e.at, "actor": e.actor, "actor_name": e.actor_name, "action": e.action,
                           "text": e.text, "amount": r(e.amount_paise)}
                          for e in db.query(ClaimEvent).filter(ClaimEvent.claim_id == c.id).order_by(ClaimEvent.at.desc())]
    return row


def attached_records(db: Session, c: Claim) -> list[dict]:
    """The records the hospital attached, as the patient's own Records page shows them."""
    from .routers.citizens import timeline_entries
    want = set(ids(c.attachments))
    pt = db.get(Citizen, c.citizen_id)
    if not want or not pt:
        return []
    return [e.model_dump() for e in timeline_entries(db, pt) if e.ref_id in want]


def hospital_record_ids(db: Session, citizen_id: str, hospital_id: str) -> set[str]:
    from .models import (Certificate, Disease, Document, ImagingStudy, Prescription, Referral, Report, Surgery,
                         Visit, VitalSigns)
    found: set[str] = set()
    for model in (Visit, VitalSigns, Admission, Referral, Prescription, Surgery, Report, Disease, Certificate, Document,
                  ImagingStudy):
        found.update(x[0] for x in db.query(model.id).filter(model.citizen_id == citizen_id,
                                                              model.hospital_id == hospital_id))
    return found


# ------------------------------------------------------------------ sending
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def by_reply_token(db: Session, token: str) -> Claim:
    c = db.query(Claim).filter(Claim.reply_token_hash == _hash(token or "")).first() if token else None
    if not c or not c.reply_expires_at or c.reply_expires_at < utcnow() or c.channel != "email":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link has expired or is not valid. Ask the hospital to send the claim again.")
    return c


def email_insurer(db: Session, c: Claim, subject_kind: str) -> dict:
    """Email the claim to an insurer that is not on CareMyBit: a secure link to the papers,
    where they can answer. Emails are only logged until an email service is set up."""
    if not c.claims_email:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Add the insurer's claims email under Insurance desk → Insurers first.")
    token = secrets.token_urlsafe(24)
    c.reply_token_hash = _hash(token)
    c.reply_expires_at = utcnow() + timedelta(days=REPLY_DAYS)
    link = f"{settings.app_url}/claim-reply/{token}"
    h = db.get(Hospital, c.hospital_id)
    pt = db.get(Citizen, c.citizen_id)
    pol = db.get(InsurancePolicy, c.policy_id)
    subject = f"{subject_kind}: {name_of(pt)}, policy {pol.policy_number if pol else ''} — {h.hospital_name if h else ''} ({c.claim_number})"
    body = (f"Dear {c.insurer_name} claims team,\n\n"
            f"{h.hospital_name if h else 'The hospital'} sends you {subject_kind.lower()} for {name_of(pt)} "
            f"(policy {pol.policy_number if pol else '—'}).\n"
            f"Diagnosis: {c.diagnosis}\n"
            f"Amount: {inr(c.final_paise if c.stage == 'final' and c.final_paise is not None else c.estimate_paise)}\n\n"
            f"See the claim form, bills and reports, print them as one PDF, and send your decision here:\n{link}\n\n"
            f"The link works for {REPLY_DAYS} days. The patient allowed sharing these papers for this claim.\n"
            f"Sent with CareMyBit.")
    sent = services.email.send(c.claims_email, subject, body)
    out = {"to": c.claims_email, "subject": subject, "sent": sent, "email_ready": services.email.real}
    if not sent and settings.demo_otp:
        # Demo only: emails aren't really sent yet, so show the link the insurer would get.
        out["demo_link"] = link
    return out


def send(db: Session, c: Claim, who: str, bill: Bill | None = None) -> dict | None:
    """Send the claim to the insurer: the approval request, or the final bill."""
    if not c.consent_at:
        raise HTTPException(status.HTTP_409_CONFLICT, "The patient hasn't allowed sharing yet.")
    now = utcnow()
    if c.status == "consent":
        if c.kind == "cashless":
            c.stage, c.status = "preauth", "preauth"
        else:
            if not bill:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick the bill to claim back.")
            c.bill_id, c.final_paise = bill.id, bill.total_paise
            c.stage, c.status = "final", "final"
    elif c.status == "approved":
        if not bill:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick the final bill to send.")
        c.bill_id, c.final_paise = bill.id, bill.total_paise
        c.stage, c.status = "final", "final"
    else:
        raise HTTPException(status.HTTP_409_CONFLICT, "This claim can't be sent now.")
    c.deadline_at = now + ANSWER_TIME[c.stage]
    c.last_note = None
    what = "Approval request" if c.stage == "preauth" else ("Final bill" if c.kind == "cashless" else "Claim")
    amount = c.estimate_paise if c.stage == "preauth" else c.final_paise
    how = "in CareMyBit" if c.channel == "app" else f"by email to {c.claims_email}"
    event(db, c, "hospital", who, "sent_" + c.stage, f"{what} sent to {c.insurer_name} {how}", amount)
    mail = None
    if c.channel == "app":
        pt = db.get(Citizen, c.citizen_id)
        notify_insurer(db, c, f"New {what.lower()}: {name_of(pt)}",
                       f"{c.diagnosis} · {inr(amount)} · answer by {c.deadline_at:%d %b %H:%M} UTC")
    else:
        mail = email_insurer(db, c, what)
    notify_patient(db, c, f"{what} sent to {c.insurer_name}", f"For {c.diagnosis}. We'll tell you when they answer.")
    return mail


def answer_query(db: Session, c: Claim, who: str, note: str | None, add: list[str]) -> dict | None:
    if c.status != "query":
        raise HTTPException(status.HTTP_409_CONFLICT, "The insurer hasn't asked for anything.")
    have = ids(c.attachments)
    c.attachments = json.dumps(have + [i for i in add if i not in have])
    c.status = c.stage
    c.deadline_at = utcnow() + ANSWER_TIME[c.stage]
    c.last_note = None
    event(db, c, "hospital", who, "answered", "Sent what the insurer asked for" + (f": {note}" if note else ""))
    if c.channel == "app":
        notify_insurer(db, c, f"Documents added: {c.claim_number}", note or "The hospital sent what you asked for.")
        return None
    return email_insurer(db, c, "More documents")


def decide(db: Session, c: Claim, action: str, amount: float | None, note: str | None,
           actor: str, actor_name: str | None, cuts: list[dict] | None = None) -> None:
    """The insurer's answer: approve an amount, ask for a document, or reject.
    Approving the final bill settles the claim and puts the insurer's share on the bill."""
    if c.status not in WAITING_INSURER:
        raise HTTPException(status.HTTP_409_CONFLICT, "This claim isn't waiting for a decision.")
    note = (note or "").strip() or None
    pol = db.get(InsurancePolicy, c.policy_id)
    if action in ("query", "reject") and not note:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Say what document you need." if action == "query" else "Give the reason.")
    if action == "query":
        c.status, c.last_note, c.deadline_at = "query", note, None
        event(db, c, actor, actor_name, "query", f"Asked for: {note}")
        notify_hospital(db, c, f"{c.insurer_name} asked for a document", f"{c.claim_number}: {note}")
        notify_patient(db, c, f"{c.insurer_name} asked the hospital for a document", note)
        return
    if action == "reject":
        c.status, c.last_note, c.deadline_at = "rejected", note, None
        event(db, c, actor, actor_name, "rejected", f"Rejected: {note}")
        notify_hospital(db, c, f"{c.insurer_name} rejected {c.claim_number}", note)
        notify_patient(db, c, f"{c.insurer_name} didn't approve your claim", note)
        return
    if action != "approve":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Approve, ask for a document, or reject.")
    paise = p(amount)
    if not paise or paise <= 0 or paise > MAX_RUPEES * 100:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter the amount you approve.")
    if cuts is not None:
        clean = [{"label": (x.get("label") or "").strip()[:120] or "Cut by the insurer", "amount_paise": p(x.get("amount")) or 0,
                  "reason": (x.get("reason") or "").strip()[:200] or None} for x in cuts[:20]]
        clean = [x for x in clean if x["amount_paise"] > 0]
        if any(x["amount_paise"] > MAX_RUPEES * 100 for x in clean):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "A cut is too large.")
        c.cuts = json.dumps(clean) if clean else None
    left = cover_left(pol) if pol else 0
    if paise > left:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"That is more than the cover left on this policy ({inr(left)}).")
    if c.stage == "preauth":
        c.status, c.approved_paise, c.last_note, c.deadline_at = "approved", paise, note, None
        event(db, c, actor, actor_name, "approved", f"Approved {inr(paise)}" + (f" ({note})" if note else ""), paise)
        notify_hospital(db, c, f"{c.insurer_name} approved {inr(paise)}", f"{c.claim_number} · {c.diagnosis}")
        notify_patient(db, c, f"{c.insurer_name} approved {inr(paise)}",
                       "The hospital will send the final bill when you're discharged.")
        return
    # Final bill: settle.
    if c.final_paise is not None and paise > c.final_paise:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"That is more than the bill ({inr(c.final_paise)}).")
    c.status, c.settled_paise, c.last_note, c.deadline_at = "settled", paise, note, None
    if pol:
        pol.used_paise = (pol.used_paise or 0) + paise
    bill = db.get(Bill, c.bill_id) if c.bill_id else None
    rest = None
    if bill and c.kind == "cashless" and bill.status != "cancelled":
        from .routers.billing import _recount
        due = max(0, bill.total_paise - bill.paid_paise)
        put = min(paise, due)
        if put > 0:
            db.add(Payment(bill_id=bill.id, hospital_id=bill.hospital_id, kind="payment", amount_paise=put,
                           method="insurance", reference=c.claim_number, note=f"Paid by {c.insurer_name}",
                           received_by_name=c.insurer_name))
            db.flush()
        _recount(db, bill)
        rest = max(0, bill.total_paise - bill.paid_paise)
    event(db, c, actor, actor_name, "settled",
          f"Paid {inr(paise)}" + (f". Patient pays {inr(rest)}" if rest is not None else "") + (f" ({note})" if note else ""),
          paise)
    notify_hospital(db, c, f"{c.insurer_name} paid {inr(paise)}", f"{c.claim_number} · {c.diagnosis}")
    if c.kind == "cashless":
        notify_patient(db, c, f"{c.insurer_name} paid {inr(paise)}",
                       f"You pay {inr(rest)} at the hospital." if rest else "Nothing more to pay for this bill.")
    else:
        notify_patient(db, c, f"{c.insurer_name} approved your claim: {inr(paise)}", "They pay it back to you.")
