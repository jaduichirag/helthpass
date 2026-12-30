"""Health insurance for patients, hospitals and insurance companies (see app/insurance.py)."""
from __future__ import annotations

import json
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import familycare as fc
from .. import insurance as ins
from .. import services
from ..database import get_db
from ..deps import (CurrentUser, get_current_citizen, get_current_hospital, get_current_organization, get_current_user,
                    require_active_staff, write_audit)
from ..hospital_setup import allowed, needs_feature
from ..models import (Admission, Bill, Citizen, Claim, Document, Hospital, InsurancePolicy, InsuranceTieUp, Organization,
                      Visit)
from .billing import _staff_name
from .documents import content_disposition

citizen_router = APIRouter(prefix="/api/v1/insurance", tags=["insurance"])
hospital_router = APIRouter(prefix="/api/v1/hospitals/insurance", tags=["insurance"],
                            dependencies=[Depends(require_active_staff), Depends(needs_feature("insurance"))])
insurer_router = APIRouter(prefix="/api/v1/insurer", tags=["insurance"])
reply_router = APIRouter(prefix="/api/v1/claim-reply", tags=["insurance"])

Desk = allowed("insurance.claims")


# ------------------------------------------------------------------ shared bodies
class PolicyIn(BaseModel):
    insurer_org_id: str | None = None
    insurer_name: str | None = Field(None, max_length=200)
    tpa_name: str | None = Field(None, max_length=200)
    policy_number: str = Field(min_length=3, max_length=80)
    plan_name: str | None = Field(None, max_length=200)
    policy_type: Literal["individual", "family"] = "individual"
    sum_insured: float = Field(ge=0, le=ins.MAX_RUPEES)
    room_rent_limit: float | None = Field(None, ge=0, le=ins.MAX_RUPEES)
    copay_percent: int | None = Field(None, ge=0, le=100)
    deductible: float | None = Field(None, ge=0, le=ins.MAX_RUPEES)
    valid_from: date | None = None
    valid_to: date | None = None
    members: list[str] = []


def _fill_policy(db: Session, pol: InsurancePolicy, body: PolicyIn, allowed_members: set[str]) -> None:
    org = ins.insurer_org(db, body.insurer_org_id)
    if not org and body.insurer_name:  # typed the name of an insurer that is on CareMyBit
        org = next((o for o in ins.insurer_orgs(db) if ins.norm(o.name) == ins.norm(body.insurer_name)), None)
    name = (org.name if org else " ".join((body.insurer_name or "").split()))
    if not name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose the insurance company or type its name.")
    if body.valid_from and body.valid_to and body.valid_to < body.valid_from:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The end date is before the start date.")
    pol.insurer_org_id = org.id if org else None
    pol.insurer_name = name
    pol.tpa_name = (body.tpa_name or "").strip() or None
    pol.policy_number = body.policy_number.strip()
    pol.plan_name = (body.plan_name or "").strip() or None
    pol.policy_type = body.policy_type
    pol.sum_insured_paise = ins.p(body.sum_insured) or 0
    pol.room_rent_limit_paise = ins.p(body.room_rent_limit) or None
    pol.copay_percent = body.copay_percent or None
    pol.deductible_paise = ins.p(body.deductible) or None
    pol.valid_from, pol.valid_to = body.valid_from, body.valid_to
    members = [m for m in dict.fromkeys(body.members) if m in allowed_members and m != pol.citizen_id]
    pol.members = json.dumps(members if body.policy_type == "family" else [])


# ================================================================== patients
def _mine(db: Session, me: Citizen) -> list[str]:
    return [c.id for c, _ in fc.cared_for(db, me)]


def _my_claim(db: Session, me: Citizen, claim_id: str) -> Claim:
    c = db.get(Claim, claim_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found")
    pol = db.get(InsurancePolicy, c.policy_id)
    mine = set(_mine(db, me))
    if c.citizen_id not in mine and not (pol and pol.citizen_id == me.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found")
    return c


@citizen_router.get("/insurers", response_model=list[dict])
def list_insurers(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Insurance companies on CareMyBit (others can be typed in by name)."""
    return [{"id": o.id, "name": o.name} for o in ins.insurer_orgs(db)]


@citizen_router.get("/policies", response_model=dict)
def my_policies(me: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    people = fc.cared_for(db, me)
    return {
        "policies": [ins.policy_row(db, p) | {"mine": p.citizen_id == me.id}
                     for p in ins.policies_for(db, [c.id for c, _ in people])],
        "people": [{"citizen_id": c.id, "name": fc.full_name(c), "relation": rel} for c, rel in people],
    }


@citizen_router.post("/policies", response_model=dict)
def add_policy(body: PolicyIn, request: Request, me: Citizen = Depends(get_current_citizen),
               db: Session = Depends(get_db)):
    pol = InsurancePolicy(citizen_id=me.id, added_by="patient")
    _fill_policy(db, pol, body, set(_mine(db, me)))
    db.add(pol)
    db.commit()
    write_audit(db, user_id=me.user_id, role="citizen", action="insurance.policy_added", request=request,
                target_citizen_id=me.id)
    return ins.policy_row(db, pol)


def _own_policy(db: Session, me: Citizen, pid: str) -> InsurancePolicy:
    pol = db.get(InsurancePolicy, pid)
    if not pol or pol.status != "active" or pol.citizen_id not in _mine(db, me):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Policy not found")
    return pol


@citizen_router.put("/policies/{pid}", response_model=dict)
def edit_policy(pid: str, body: PolicyIn, me: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    pol = _own_policy(db, me, pid)
    _fill_policy(db, pol, body, set(_mine(db, me)))
    db.commit()
    return ins.policy_row(db, pol)


@citizen_router.delete("/policies/{pid}", response_model=dict)
def remove_policy(pid: str, me: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    pol = _own_policy(db, me, pid)
    if db.query(Claim).filter(Claim.policy_id == pol.id, Claim.status.in_(ins.OPEN)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "This policy has a claim in progress. Remove it after the claim is done.")
    pol.status = "removed"
    db.commit()
    return {"ok": True}


@citizen_router.get("/hospitals", response_model=list[dict])
def where_covered(me: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Approved hospitals, and for each of my policies whether it is cashless there."""
    pols = ins.policies_for(db, _mine(db, me))
    visits: dict[str, int] = {}
    for (hid,) in db.query(Visit.hospital_id).filter(Visit.citizen_id.in_(_mine(db, me))):
        if hid:
            visits[hid] = visits.get(hid, 0) + 1
    out = []
    for h in db.query(Hospital).filter(Hospital.status == "approved"):
        cover = []
        for pol in pols:
            t = ins.tieup_for(db, h.id, pol.insurer_org_id, pol.insurer_name)
            cover.append({"policy_id": pol.id, "insurer_name": pol.insurer_name,
                          "cashless": bool(t and t.cashless), "channel": ins.channel_for(t, pol.insurer_org_id) if t else None})
        out.append({"hospital_id": h.id, "name": h.hospital_name, "city": h.city, "address": h.address,
                    "phone": h.contact_number, "visits": visits.get(h.id, 0), "cover": cover,
                    "cashless": any(x["cashless"] for x in cover)})
    out.sort(key=lambda x: (not x["cashless"], -x["visits"], x["name"].lower()))
    return out


@citizen_router.get("/claims", response_model=list[dict])
def my_claims(me: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    mine = set(_mine(db, me))
    held = {p.id for p in db.query(InsurancePolicy).filter(InsurancePolicy.citizen_id == me.id)}
    rows = [c for c in db.query(Claim).filter(Claim.status != "cancelled").order_by(Claim.created_at.desc())
            if c.citizen_id in mine or c.policy_id in held]
    return [ins.claim_row(db, c) for c in rows]


@citizen_router.get("/claims/{claim_id}", response_model=dict)
def my_claim(claim_id: str, me: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    c = _my_claim(db, me, claim_id)
    return ins.claim_row(db, c, full=True) | {"records": ins.attached_records(db, c),
                                              "can_allow": c.status == "consent" and c.citizen_id in _mine(db, me)}


class ConsentIn(BaseModel):
    allow: bool


@citizen_router.post("/claims/{claim_id}/consent", response_model=dict)
def consent(claim_id: str, body: ConsentIn, request: Request, me: Citizen = Depends(get_current_citizen),
            db: Session = Depends(get_db)):
    c = _my_claim(db, me, claim_id)
    if c.status != "consent" or c.citizen_id not in _mine(db, me):
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing to allow on this claim.")
    pt = db.get(Citizen, c.citizen_id)
    who = fc.full_name(me) + ("" if pt.id == me.id else f" (for {fc.full_name(pt)})")
    if body.allow:
        c.consent_at, c.consent_by = ins.utcnow(), who
        ins.event(db, c, "patient", who, "allowed", "Allowed sharing these papers with " + c.insurer_name)
        ins.notify_hospital(db, c, f"{fc.full_name(pt)} allowed the claim", f"{c.claim_number}: you can send it now.")
    else:
        c.status = "cancelled"
        ins.event(db, c, "patient", who, "declined", "Said no to sharing. The claim was stopped.")
        ins.notify_hospital(db, c, f"{fc.full_name(pt)} said no to the claim", c.claim_number)
    db.commit()
    write_audit(db, user_id=me.user_id, role="citizen", action="insurance.consent_" + ("given" if body.allow else "refused"),
                request=request, target_citizen_id=c.citizen_id)
    return ins.claim_row(db, c)


# ================================================================== hospitals
def _h_claim(db: Session, hospital: Hospital, claim_id: str) -> Claim:
    c = db.get(Claim, claim_id)
    if not c or c.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found")
    return c


def _patient(db: Session, citizen_id: str) -> Citizen:
    pt = db.get(Citizen, citizen_id)
    if not pt:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    return pt


class TieUpIn(BaseModel):
    insurer_org_id: str | None = None
    insurer_name: str | None = Field(None, max_length=200)
    claims_email: str | None = Field(None, max_length=255)
    cashless: bool = True


@hospital_router.get("/tieups", response_model=dict)
def h_tieups(current: CurrentUser = Depends(Desk), hospital: Hospital = Depends(get_current_hospital),
             db: Session = Depends(get_db)):
    return {"tieups": [ins.tieup_row(db, t) for t in ins.tieups_of(db, hospital.id)],
            "insurers": [{"id": o.id, "name": o.name} for o in ins.insurer_orgs(db)]}


@hospital_router.post("/tieups", response_model=dict)
def h_add_tieup(body: TieUpIn, request: Request, current: CurrentUser = Depends(Desk),
                hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    if current.role != "hospital_admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the hospital admin can change the insurer list.")
    org = ins.insurer_org(db, body.insurer_org_id)
    name = org.name if org else (body.insurer_name or "").strip()
    if not name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose the insurer or type its name.")
    email = (body.claims_email or "").strip() or (org.email if org else None)
    if not org and not email:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add the insurer's claims email, so claims can be sent to it.")
    if email and ("@" not in email or " " in email):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That email doesn't look right.")
    t = ins.tieup_for(db, hospital.id, org.id if org else None, name)
    if not t:
        t = InsuranceTieUp(hospital_id=hospital.id, added_by="hospital")
        db.add(t)
    t.insurer_org_id, t.insurer_name, t.claims_email, t.cashless = (org.id if org else None), name, email, body.cashless
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="insurance.tieup_saved", request=request)
    return ins.tieup_row(db, t)


@hospital_router.delete("/tieups/{tid}", response_model=dict)
def h_end_tieup(tid: str, current: CurrentUser = Depends(Desk), hospital: Hospital = Depends(get_current_hospital),
                db: Session = Depends(get_db)):
    if current.role != "hospital_admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the hospital admin can change the insurer list.")
    t = db.get(InsuranceTieUp, tid)
    if not t or t.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    t.status = "ended"
    db.commit()
    return {"ok": True}


@hospital_router.get("/patients/{citizen_id}", response_model=dict)
def h_patient_cover(citizen_id: str, current: CurrentUser = Depends(require_active_staff),
                    hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """A patient's policies, and whether each is cashless here (for check-in and the claim form)."""
    pt = _patient(db, citizen_id)
    pols = []
    for pol in ins.policies_for(db, [pt.id]):
        t = ins.tieup_for(db, hospital.id, pol.insurer_org_id, pol.insurer_name)
        pols.append(ins.policy_row(db, pol) | {"cashless_here": bool(t and t.cashless),
                                               "channel": ins.channel_for(t, pol.insurer_org_id),
                                               "claims_email": t.claims_email if t else None})
    admissions = [{"id": a.id, "reason": a.reason, "status": a.status, "admitted_at": a.admitted_at,
                   "ward": a.ward, "bed": a.bed}
                  for a in db.query(Admission).filter(Admission.citizen_id == pt.id, Admission.hospital_id == hospital.id)
                  .order_by(Admission.admitted_at.desc()).limit(10)]
    bills = [{"id": b.id, "bill_number": b.bill_number, "total": ins.r(b.total_paise), "status": b.status,
              "created_at": b.created_at}
             for b in db.query(Bill).filter(Bill.citizen_id == pt.id, Bill.hospital_id == hospital.id,
                                            Bill.status != "cancelled").order_by(Bill.created_at.desc()).limit(20)]
    claims = [ins.claim_row(db, c) for c in db.query(Claim).filter(Claim.citizen_id == pt.id,
                                                                    Claim.hospital_id == hospital.id)
              .order_by(Claim.created_at.desc()).limit(20)]
    return {"patient": {"citizen_id": pt.id, "name": fc.full_name(pt), "healthpass_id": pt.healthpass_id},
            "policies": pols, "admissions": admissions, "bills": bills, "claims": claims,
            "insurers": [{"id": o.id, "name": o.name} for o in ins.insurer_orgs(db)]}


@hospital_router.get("/patients/{citizen_id}/records", response_model=list[dict])
def h_patient_records(citizen_id: str, current: CurrentUser = Depends(Desk),
                      hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """This hospital's own records for the patient, to attach to a claim."""
    from .citizens import timeline_entries
    pt = _patient(db, citizen_id)
    own = ins.hospital_record_ids(db, pt.id, hospital.id)
    return [{"ref_id": e.ref_id, "kind": e.kind, "title": e.title, "date": e.date, "doctor": e.doctor}
            for e in timeline_entries(db, pt) if e.ref_id in own][:200]


@hospital_router.post("/patients/{citizen_id}/policies", response_model=dict)
def h_add_policy(citizen_id: str, body: PolicyIn, request: Request, current: CurrentUser = Depends(Desk),
                 hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """The desk adds a policy from the patient's insurance card."""
    pt = _patient(db, citizen_id)
    body.members = []
    if body.policy_type == "family":
        body.policy_type = "individual"  # family members are added by the patient in the app
    pol = InsurancePolicy(citizen_id=pt.id, added_by="hospital", added_by_hospital_id=hospital.id)
    _fill_policy(db, pol, body, set())
    db.add(pol)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="insurance.policy_added", request=request,
                target_citizen_id=pt.id)
    return ins.policy_row(db, pol)


class ClaimIn(BaseModel):
    citizen_id: str
    policy_id: str
    kind: Literal["cashless", "reimbursement"] = "cashless"
    admission_id: str | None = None
    bill_id: str | None = None
    diagnosis: str = Field(min_length=2, max_length=255)
    treatment: str | None = Field(None, max_length=2000)
    estimate: float = Field(0, ge=0, le=ins.MAX_RUPEES)
    attachments: list[str] = Field(default_factory=list, max_length=200)
    signed_at_desk: bool = False


@hospital_router.get("/claims", response_model=dict)
def h_claims(current: CurrentUser = Depends(Desk), hospital: Hospital = Depends(get_current_hospital),
             db: Session = Depends(get_db)):
    rows = [ins.claim_row(db, c) for c in db.query(Claim).filter(Claim.hospital_id == hospital.id)
            .order_by(Claim.updated_at.desc()).limit(300)]
    since = ins.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return {"claims": rows, "counts": {
        "insurer": sum(1 for r in rows if r["waiting_on"] == "insurer"),
        "hospital": sum(1 for r in rows if r["waiting_on"] == "hospital"),
        "patient": sum(1 for r in rows if r["waiting_on"] == "patient"),
        "settled_month": sum(1 for r in rows if r["status"] == "settled" and r["updated_at"] >= since)}}


@hospital_router.get("/claims/{claim_id}", response_model=dict)
def h_claim(claim_id: str, current: CurrentUser = Depends(Desk), hospital: Hospital = Depends(get_current_hospital),
            db: Session = Depends(get_db)):
    c = _h_claim(db, hospital, claim_id)
    bills = [{"id": b.id, "bill_number": b.bill_number, "total": ins.r(b.total_paise), "status": b.status}
             for b in db.query(Bill).filter(Bill.citizen_id == c.citizen_id, Bill.hospital_id == hospital.id,
                                            Bill.status != "cancelled").order_by(Bill.created_at.desc()).limit(20)]
    return ins.claim_row(db, c, full=True) | {"records": ins.attached_records(db, c), "bills": bills}


@hospital_router.post("/claims", response_model=dict)
def h_new_claim(body: ClaimIn, request: Request, current: CurrentUser = Depends(Desk),
                hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    pt = _patient(db, body.citizen_id)
    pol = db.get(InsurancePolicy, body.policy_id)
    if not pol or pol.status != "active" or not ins.covers(pol, pt.id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a policy that covers this patient.")
    if pol.valid_to and pol.valid_to < date.today():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This policy has ended. Ask the patient for their current policy.")
    if body.admission_id:
        a = db.get(Admission, body.admission_id)
        if not a or a.citizen_id != pt.id or a.hospital_id != hospital.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That admission isn't this patient's at your hospital.")
    bill = None
    if body.bill_id:
        bill = db.get(Bill, body.bill_id)
        if not bill or bill.hospital_id != hospital.id or bill.citizen_id != pt.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That bill isn't this patient's.")
    if body.kind == "cashless" and not body.estimate:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter the cost estimate to ask approval for.")
    if body.kind == "reimbursement" and not bill:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick the bill to claim back.")
    t = ins.tieup_for(db, hospital.id, pol.insurer_org_id, pol.insurer_name)
    if body.kind == "cashless" and not (t and t.cashless):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"{pol.insurer_name} isn't cashless at your hospital. Make it a claim-back claim, or add the tie-up first.")
    own = ins.hospital_record_ids(db, pt.id, hospital.id)
    attach = [i for i in dict.fromkeys(body.attachments) if i in own]
    who = _staff_name(db, current)
    c = Claim(claim_number=ins.new_number(db), hospital_id=hospital.id, citizen_id=pt.id, policy_id=pol.id,
              insurer_org_id=pol.insurer_org_id or (t.insurer_org_id if t else None),
              insurer_name=t.insurer_name if t else pol.insurer_name,
              kind=body.kind, admission_id=body.admission_id, bill_id=bill.id if bill else None,
              diagnosis=body.diagnosis.strip(), treatment=(body.treatment or "").strip() or None,
              estimate_paise=ins.p(body.estimate) or (bill.total_paise if bill else 0),
              attachments=json.dumps(attach), created_by_name=who, status="consent", stage="preauth")
    c.channel = "app" if c.insurer_org_id else "email"
    c.claims_email = (t.claims_email if t else None)
    if c.channel == "app" and not c.claims_email:
        org = ins.insurer_org(db, c.insurer_org_id)
        c.claims_email = org.email if org else None
    db.add(c)
    db.flush()
    ins.event(db, c, "hospital", who, "created",
              f"Claim started: {c.diagnosis} · {'cashless' if c.kind == 'cashless' else 'claim back'}",
              c.estimate_paise)
    if body.signed_at_desk:
        c.consent_at, c.consent_by = ins.utcnow(), f"{fc.full_name(pt)} (signed at the desk)"
        ins.event(db, c, "patient", c.consent_by, "allowed", "Signed the consent form at the desk")
    else:
        ins.notify_patient(db, c, f"{hospital.hospital_name} wants to send your papers to {c.insurer_name}",
                           f"For {c.diagnosis}. Open Insurance to see what's sent and tap Allow.")
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="insurance.claim_created", request=request,
                target_citizen_id=pt.id)
    return ins.claim_row(db, c, full=True)


class SendIn(BaseModel):
    bill_id: str | None = None
    attachments: list[str] | None = Field(None, max_length=200)


@hospital_router.post("/claims/{claim_id}/send", response_model=dict)
def h_send(claim_id: str, body: SendIn, request: Request, current: CurrentUser = Depends(Desk),
           hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    c = _h_claim(db, hospital, claim_id)
    bill = None
    if body.bill_id:
        bill = db.get(Bill, body.bill_id)
        if not bill or bill.hospital_id != hospital.id or bill.citizen_id != c.citizen_id or bill.status == "cancelled":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That bill isn't this patient's.")
    if body.attachments is not None:
        own = ins.hospital_record_ids(db, c.citizen_id, hospital.id)
        c.attachments = json.dumps([i for i in dict.fromkeys(body.attachments) if i in own])
    mail = ins.send(db, c, _staff_name(db, current), bill)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="insurance.claim_sent", request=request,
                target_citizen_id=c.citizen_id)
    return ins.claim_row(db, c, full=True) | {"email": mail}


class AnswerIn(BaseModel):
    note: str | None = Field(None, max_length=1000)
    attachments: list[str] = Field(default_factory=list, max_length=200)


@hospital_router.post("/claims/{claim_id}/answer", response_model=dict)
def h_answer(claim_id: str, body: AnswerIn, request: Request, current: CurrentUser = Depends(Desk),
             hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    c = _h_claim(db, hospital, claim_id)
    own = ins.hospital_record_ids(db, c.citizen_id, hospital.id)
    add = [i for i in body.attachments if i in own]
    if not add and not (body.note or "").strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Attach the record they asked for, or write a note.")
    mail = ins.answer_query(db, c, _staff_name(db, current), (body.note or "").strip() or None, add)
    db.commit()
    return ins.claim_row(db, c, full=True) | {"email": mail}


class CutIn(BaseModel):
    label: str = Field(max_length=120)
    amount: float = Field(ge=0, le=ins.MAX_RUPEES)
    reason: str | None = Field(None, max_length=200)


class DecisionIn(BaseModel):
    action: Literal["approve", "query", "reject"]
    amount: float | None = Field(None, ge=0, le=ins.MAX_RUPEES)
    note: str | None = Field(None, max_length=1000)
    cuts: list[CutIn] | None = Field(None, max_length=20)


@hospital_router.post("/claims/{claim_id}/record-decision", response_model=dict)
def h_record_decision(claim_id: str, body: DecisionIn, request: Request, current: CurrentUser = Depends(Desk),
                      hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """An insurer without CareMyBit answered by phone or its own email: the desk types it in."""
    c = _h_claim(db, hospital, claim_id)
    if c.channel != "email":
        raise HTTPException(status.HTTP_409_CONFLICT, f"{c.insurer_name} answers in CareMyBit.")
    who = f"{c.insurer_name} (typed in by {_staff_name(db, current)})"
    ins.decide(db, c, body.action, body.amount, body.note, "insurer", who, [x.model_dump() for x in body.cuts] if body.cuts is not None else None)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="insurance.decision_recorded", request=request,
                target_citizen_id=c.citizen_id)
    return ins.claim_row(db, c, full=True)


@hospital_router.post("/claims/{claim_id}/desk-consent", response_model=dict)
def h_desk_consent(claim_id: str, request: Request, current: CurrentUser = Depends(Desk),
                   hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """The patient (or their family) signed the paper consent form at the desk."""
    c = _h_claim(db, hospital, claim_id)
    if c.status != "consent" or c.consent_at:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing to allow on this claim.")
    pt = db.get(Citizen, c.citizen_id)
    c.consent_at, c.consent_by = ins.utcnow(), f"{fc.full_name(pt)} (signed at the desk)"
    ins.event(db, c, "patient", c.consent_by, "allowed", f"Consent form signed at the desk, seen by {_staff_name(db, current)}")
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="insurance.consent_at_desk", request=request,
                target_citizen_id=c.citizen_id)
    return ins.claim_row(db, c, full=True)


@hospital_router.post("/claims/{claim_id}/cancel", response_model=dict)
def h_cancel(claim_id: str, current: CurrentUser = Depends(Desk), hospital: Hospital = Depends(get_current_hospital),
             db: Session = Depends(get_db)):
    c = _h_claim(db, hospital, claim_id)
    if c.status in ins.CLOSED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This claim is already closed.")
    c.status, c.deadline_at = "cancelled", None
    ins.event(db, c, "hospital", _staff_name(db, current), "cancelled", "Claim cancelled by the hospital")
    if c.channel == "app":
        ins.notify_insurer(db, c, f"Claim withdrawn: {c.claim_number}", "The hospital cancelled this claim.")
    db.commit()
    return ins.claim_row(db, c, full=True)


# ================================================================== insurance companies
def _insurer(org: Organization = Depends(get_current_organization)) -> Organization:
    if org.org_type != "insurance":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only insurance companies have claims.")
    if org.status != "approved":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your organisation is waiting for approval.")
    return org


def _i_claim(db: Session, org: Organization, claim_id: str) -> Claim:
    c = db.get(Claim, claim_id)
    if not c or c.insurer_org_id != org.id or c.status in ("consent",):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found")
    return c


@insurer_router.get("/me", response_model=dict)
def i_me(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Is this account an insurance company? (The verifier menu shows Claims only for insurers.)"""
    org = db.query(Organization).filter(Organization.admin_user_id == current.id).first() if current.role == "verifier" else None
    return {"insurer": bool(org and org.org_type == "insurance"), "approved": bool(org and org.status == "approved"),
            "name": org.name if org else None}


@insurer_router.get("/claims", response_model=dict)
def i_claims(org: Organization = Depends(_insurer), db: Session = Depends(get_db)):
    rows = [ins.claim_row(db, c) for c in db.query(Claim).filter(Claim.insurer_org_id == org.id,
                                                                  Claim.status != "consent")
            .order_by(Claim.updated_at.desc()).limit(500)]
    waiting = sorted([r for r in rows if r["waiting_on"] == "insurer"], key=lambda r: r["deadline_at"] or r["updated_at"])
    return {"insurer": org.name, "waiting": waiting, "others": [r for r in rows if r["waiting_on"] != "insurer"]}


@insurer_router.get("/claims/{claim_id}", response_model=dict)
def i_claim(claim_id: str, request: Request, current: CurrentUser = Depends(get_current_user),
            org: Organization = Depends(_insurer), db: Session = Depends(get_db)):
    c = _i_claim(db, org, claim_id)
    write_audit(db, user_id=current.id, role=current.role, action="insurance.claim_viewed", request=request,
                target_citizen_id=c.citizen_id)
    return ins.claim_row(db, c, full=True) | {"records": ins.attached_records(db, c)}


@insurer_router.post("/claims/{claim_id}/decide", response_model=dict)
def i_decide(claim_id: str, body: DecisionIn, request: Request, current: CurrentUser = Depends(get_current_user),
             org: Organization = Depends(_insurer), db: Session = Depends(get_db)):
    c = _i_claim(db, org, claim_id)
    who = org.authorized_representative or org.name
    ins.decide(db, c, body.action, body.amount, body.note, "insurer", f"{org.name}" if who == org.name else f"{who}, {org.name}", [x.model_dump() for x in body.cuts] if body.cuts is not None else None)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="insurance.claim_" + body.action, request=request,
                target_citizen_id=c.citizen_id)
    return ins.claim_row(db, c, full=True) | {"records": ins.attached_records(db, c)}


def _doc_response(db: Session, c: Claim, doc_id: str) -> Response:
    if doc_id not in ins.ids(c.attachments):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not attached to this claim")
    doc = db.get(Document, doc_id)
    if not doc or doc.citizen_id != c.citizen_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    content = services.storage.load(doc.file_path)
    if content is None:
        raise HTTPException(status.HTTP_410_GONE, "File no longer available")
    return Response(content, media_type=doc.content_type or "application/octet-stream",
                    headers={"Content-Disposition": content_disposition(doc.filename)})


@insurer_router.get("/claims/{claim_id}/files/{doc_id}")
def i_file(claim_id: str, doc_id: str, request: Request, current: CurrentUser = Depends(get_current_user),
           org: Organization = Depends(_insurer), db: Session = Depends(get_db)):
    c = _i_claim(db, org, claim_id)
    write_audit(db, user_id=current.id, role=current.role, action="insurance.file_opened", request=request,
                target_citizen_id=c.citizen_id)
    return _doc_response(db, c, doc_id)


@insurer_router.get("/hospitals", response_model=dict)
def i_hospitals(org: Organization = Depends(_insurer), db: Session = Depends(get_db)):
    ties = (db.query(InsuranceTieUp).filter(InsuranceTieUp.status == "active",
                                            (InsuranceTieUp.insurer_org_id == org.id) | (InsuranceTieUp.insurer_name == org.name))
            .all())
    linked = {t.hospital_id for t in ties}
    return {"tieups": [ins.tieup_row(db, t) for t in sorted(ties, key=lambda t: t.created_at)],
            "hospitals": [{"id": h.id, "name": h.hospital_name, "city": h.city}
                          for h in db.query(Hospital).filter(Hospital.status == "approved").order_by(Hospital.hospital_name)
                          if h.id not in linked]}


class HospitalTie(BaseModel):
    hospital_id: str
    cashless: bool = True


@insurer_router.post("/hospitals", response_model=dict)
def i_add_hospital(body: HospitalTie, org: Organization = Depends(_insurer), db: Session = Depends(get_db)):
    h = db.get(Hospital, body.hospital_id)
    if not h or h.status != "approved":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hospital not found")
    t = ins.tieup_for(db, h.id, org.id, org.name)
    if not t:
        t = InsuranceTieUp(hospital_id=h.id, added_by="insurer")
        db.add(t)
    t.insurer_org_id, t.insurer_name, t.cashless = org.id, org.name, body.cashless
    t.claims_email = t.claims_email or org.email
    db.commit()
    return ins.tieup_row(db, t)


@insurer_router.delete("/hospitals/{tid}", response_model=dict)
def i_end_hospital(tid: str, org: Organization = Depends(_insurer), db: Session = Depends(get_db)):
    t = db.get(InsuranceTieUp, tid)
    if not t or not (t.insurer_org_id == org.id or t.insurer_name == org.name):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    t.status = "ended"
    db.commit()
    return {"ok": True}


# ================================================================== insurers without CareMyBit (email link)
@reply_router.get("/{token}", response_model=dict)
def r_claim(token: str, db: Session = Depends(get_db)):
    c = ins.by_reply_token(db, token)
    row = ins.claim_row(db, c, full=True) | {"records": ins.attached_records(db, c)}
    row["patient"].pop("citizen_id", None)
    return row


@reply_router.post("/{token}", response_model=dict)
def r_decide(token: str, body: DecisionIn, request: Request, db: Session = Depends(get_db)):
    from ..ratelimit import check as rate_check
    rate_check(request, "claim-reply", per_ip=(30, 3600))
    c = ins.by_reply_token(db, token)
    ins.decide(db, c, body.action, body.amount, body.note, "insurer", f"{c.insurer_name} (by email link)", [x.model_dump() for x in body.cuts] if body.cuts is not None else None)
    db.commit()
    row = ins.claim_row(db, c, full=True) | {"records": ins.attached_records(db, c)}
    row["patient"].pop("citizen_id", None)
    return row


@reply_router.get("/{token}/files/{doc_id}")
def r_file(token: str, doc_id: str, db: Session = Depends(get_db)):
    return _doc_response(db, ins.by_reply_token(db, token), doc_id)
