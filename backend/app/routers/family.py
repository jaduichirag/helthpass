"""Family management (SRS 28).

- Add a family member by Aadhaar number + relationship. If the relative is a
  registered CareMyBit citizen, the two accounts are linked.
- The owner controls how much of THEIR data the relative may view via
  `shared_scope`: none / emergency / summary / full (data restriction).
- A relative can view the owner's data only when the owner shared it
  ("see each other only if the person allows").
- Self-reported family / hereditary medical history.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .. import schemas, services
from ..database import get_db
from ..deps import get_current_citizen, write_audit
from ..models import (
    Address,
    Allergy,
    Certificate,
    Citizen,
    Disease,
    Document,
    EmergencyContact,
    FamilyHistory,
    FamilyMember,
    Prescription,
    Report,
    Surgery,
    Vaccination,
    Visit,
)

router = APIRouter(prefix="/api/v1/family", tags=["family"])


def _age(dob):
    if not dob:
        return None
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def _full_name(c: Citizen) -> str:
    return f"{c.first_name} {c.last_name or ''}".strip()


# --------------------------- Manage my family --------------------------- #
@router.post("", response_model=schemas.FamilyMemberOut)
def add_family(
    body: schemas.FamilyAddRequest,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
    request: Request = None,
):
    if body.relationship not in schemas.RELATIONSHIPS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"relationship must be one of {schemas.RELATIONSHIPS}")
    if body.shared_scope not in schemas.SHARE_SCOPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid shared_scope")
    if not services.aadhaar.verify(body.aadhaar_number):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid Aadhaar number")

    last4 = services.aadhaar.last4(body.aadhaar_number)
    # resolve to a registered citizen (match on encrypted Aadhaar)
    member = None
    for c in db.query(Citizen).filter(Citizen.aadhaar_last4 == last4):
        if services.aadhaar.matches(c.aadhaar_encrypted, body.aadhaar_number):
            member = c
            break
    if member and member.id == citizen.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot add yourself")

    fm = FamilyMember(
        citizen_id=citizen.id,
        member_citizen_id=member.id if member else None,
        member_healthpass_id=member.healthpass_id if member else None,
        member_aadhaar_last4=last4,
        name=body.name or (_full_name(member) if member else "Family member"),
        relationship_type=body.relationship,
        shared_scope=body.shared_scope,
        access_granted=body.shared_scope != "none",
        share_history=body.share_history,
    )
    db.add(fm)
    db.commit()
    db.refresh(fm)
    write_audit(db, user_id=citizen.user_id, role="citizen", action="family.added",
                request=request, target_citizen_id=citizen.id)
    return schemas.FamilyMemberOut(
        id=fm.id, name=fm.name, relationship=fm.relationship_type,
        member_healthpass_id=fm.member_healthpass_id, linked=bool(fm.member_citizen_id),
        shared_scope=fm.shared_scope, share_history=bool(fm.share_history),
    )


@router.get("", response_model=list[schemas.FamilyMemberOut])
def my_family(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    rows = db.query(FamilyMember).filter(FamilyMember.citizen_id == citizen.id).all()
    # People I look after are listed under dependents instead.
    from ..models import Guardianship as _G
    wards = {g.ward_citizen_id for g in db.query(_G).filter(_G.guardian_citizen_id == citizen.id, _G.status == "active")}
    return [
        schemas.FamilyMemberOut(
            id=r.id, name=r.name, relationship=r.relationship_type,
            member_healthpass_id=r.member_healthpass_id, linked=bool(r.member_citizen_id),
            shared_scope=r.shared_scope, share_history=bool(r.share_history),
        )
        for r in rows
        if not (r.member_citizen_id and r.member_citizen_id in wards)
    ]


@router.put("/{member_id}/access", response_model=schemas.FamilyMemberOut)
def set_access(
    member_id: str,
    body: schemas.FamilyAccessUpdate,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
    request: Request = None,
):
    if body.shared_scope not in schemas.SHARE_SCOPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid shared_scope")
    fm = db.get(FamilyMember, member_id)
    if not fm or fm.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Family member not found")
    fm.shared_scope = body.shared_scope
    fm.access_granted = body.shared_scope != "none"
    if body.share_history is not None:
        fm.share_history = body.share_history
    db.commit()
    db.refresh(fm)
    write_audit(db, user_id=citizen.user_id, role="citizen",
                action=f"family.access.{body.shared_scope}", request=request, target_citizen_id=citizen.id)
    return schemas.FamilyMemberOut(
        id=fm.id, name=fm.name, relationship=fm.relationship_type,
        member_healthpass_id=fm.member_healthpass_id, linked=bool(fm.member_citizen_id),
        shared_scope=fm.shared_scope, share_history=bool(fm.share_history),
    )


@router.delete("/{member_id}", response_model=schemas.MessageResponse)
def remove_family(member_id: str, citizen: Citizen = Depends(get_current_citizen),
                  db: Session = Depends(get_db)):
    fm = db.get(FamilyMember, member_id)
    if not fm or fm.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Family member not found")
    db.delete(fm)
    db.commit()
    return schemas.MessageResponse(message="Family member removed")


# --------------------------- Data shared WITH me --------------------------- #
@router.get("/shared-with-me", response_model=list[schemas.SharedWithMe])
def shared_with_me(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Relatives who have allowed me to view their data."""
    rows = db.query(FamilyMember).filter(
        FamilyMember.member_citizen_id == citizen.id,
        FamilyMember.shared_scope != "none",
    ).all()
    out = []
    for r in rows:
        owner = db.get(Citizen, r.citizen_id)
        if owner:
            out.append(schemas.SharedWithMe(
                link_id=r.id, owner_name=_full_name(owner), owner_healthpass_id=owner.healthpass_id,
                relationship=r.relationship_type, shared_scope=r.shared_scope))
    return out


@router.get("/shared-with-me/{link_id}/records", response_model=dict)
def view_relative_records(
    link_id: str,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """View a relative's data, restricted to the scope they granted me."""
    fm = db.get(FamilyMember, link_id)
    if not fm or fm.member_citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such shared record")
    if fm.shared_scope == "none":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This relative has not shared data with you")

    owner = db.get(Citizen, fm.citizen_id)
    scope = fm.shared_scope
    write_audit(db, user_id=citizen.user_id, role="citizen",
                action=f"family.viewed.{scope}", request=request, target_citizen_id=owner.id)

    data: dict = {"scope": scope, "owner": {
        "name": _full_name(owner), "healthpass_id": owner.healthpass_id,
        "age": _age(owner.dob), "gender": owner.gender, "blood_group": owner.blood_group,
    }}

    # emergency (always included for any non-none scope)
    data["emergency"] = {
        "blood_group": owner.blood_group,
        "allergies": [a.allergen for a in db.query(Allergy).filter(Allergy.citizen_id == owner.id)],
        "critical_diseases": [d.disease_name for d in db.query(Disease).filter(
            Disease.citizen_id == owner.id, Disease.status == "active")],
        "organ_donor": owner.organ_donor,
        "emergency_contacts": [{"name": e.name, "relationship": e.relationship_type, "mobile": e.mobile_number}
                               for e in db.query(EmergencyContact).filter(EmergencyContact.citizen_id == owner.id)],
    }
    if scope in ("summary", "full"):
        data["diseases"] = [{"name": d.disease_name, "status": d.status, "date": str(d.diagnosis_date)}
                            for d in db.query(Disease).filter(Disease.citizen_id == owner.id)]
        data["prescriptions"] = [{"number": p.prescription_number, "diagnosis": p.diagnosis,
                                  "date": p.prescription_date.isoformat()}
                                 for p in db.query(Prescription).filter(Prescription.citizen_id == owner.id)]
        data["certificates"] = [{"type": c.certificate_type, "number": c.certificate_number, "status": c.status}
                                for c in db.query(Certificate).filter(Certificate.citizen_id == owner.id)]
    if scope == "full":
        data["surgeries"] = [{"name": s.surgery_name, "outcome": s.outcome, "date": s.surgery_date.isoformat()}
                             for s in db.query(Surgery).filter(Surgery.citizen_id == owner.id)]
        data["reports"] = [{"number": r.report_number, "type": r.report_type, "date": r.report_date.isoformat()}
                           for r in db.query(Report).filter(Report.citizen_id == owner.id)]
        data["vaccinations"] = [{"vaccine": v.vaccine_name, "dose": v.dose_number}
                                for v in db.query(Vaccination).filter(Vaccination.citizen_id == owner.id)]
        data["visits"] = [{"type": v.visit_type, "reason": v.reason, "description": v.description,
                           "date": v.visit_date.isoformat()}
                          for v in db.query(Visit).filter(Visit.citizen_id == owner.id).order_by(Visit.visit_date.desc())]
        addr = db.query(Address).filter(Address.citizen_id == owner.id).first()
        data["owner"]["address"] = ", ".join(filter(None, [addr.address_line1, addr.city, addr.state, addr.pincode])) if addr else None
        data["documents"] = [{"id": d.id, "category": d.category, "title": d.title, "filename": d.filename}
                             for d in db.query(Document).filter(Document.citizen_id == owner.id)]
    return data


# --------------------------- Family medical history --------------------------- #
@router.get("/history", response_model=list[schemas.FamilyHistoryEntry])
def list_history(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    return db.query(FamilyHistory).filter(FamilyHistory.citizen_id == citizen.id).all()


@router.post("/history", response_model=schemas.FamilyHistoryEntry)
def add_history(
    body: schemas.FamilyHistoryEntry,
    citizen: Citizen = Depends(get_current_citizen),
    db: Session = Depends(get_db),
):
    fh = FamilyHistory(citizen_id=citizen.id, relation=body.relation, condition=body.condition,
                       status=body.status, notes=body.notes)
    db.add(fh)
    db.commit()
    db.refresh(fh)
    return fh


@router.delete("/history/{history_id}", response_model=schemas.MessageResponse)
def delete_history(history_id: str, citizen: Citizen = Depends(get_current_citizen),
                   db: Session = Depends(get_db)):
    fh = db.get(FamilyHistory, history_id)
    if not fh or fh.citizen_id != citizen.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found")
    db.delete(fh)
    db.commit()
    return schemas.MessageResponse(message="Removed")


# ===================== People I look after (no phone of their own) ===================== #
from datetime import datetime as _dt  # noqa: E402

from pydantic import BaseModel, Field  # noqa: E402

from .. import guardians, ratelimit  # noqa: E402
from ..deps import CurrentUser, get_current_user, no_family_acting  # noqa: E402
from ..models import Guardianship, User  # noqa: E402
from ..security import create_access_token, create_refresh_token  # noqa: E402

WARD_RELATIONSHIPS = ["Son", "Daughter", "Father", "Mother", "Grandfather", "Grandmother",
                      "Husband", "Wife", "Brother", "Sister", "Other"]


class DependentCreate(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    dob: date
    gender: str | None = Field(default=None, max_length=20)
    blood_group: str | None = Field(default=None, max_length=10)
    relationship: str
    aadhaar_number: str | None = Field(default=None, max_length=12)
    share_history: bool = False   # doctors treating them may see the names of MY long-term conditions


class PhoneBody(BaseModel):
    mobile_number: str = Field(min_length=10, max_length=15)
    otp: str | None = Field(default=None, max_length=6)


class ShareHistoryBody(BaseModel):
    share_history: bool


class DecisionBody(BaseModel):
    stay: bool
    shared_scope: str = "emergency"   # what the former guardian may see of me, if I stay
    share_history: bool = False


def _clean_mobile(m: str) -> str:
    digits = "".join(ch for ch in m if ch.isdigit())
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if len(digits) != 10:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a 10-digit mobile number")
    return digits


def _my_guardianship(db: Session, citizen: Citizen, gid: str) -> Guardianship:
    g = db.get(Guardianship, gid)
    if not g or g.guardian_citizen_id != citizen.id or g.status != "active":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return g


def _link_from(db: Session, owner_id: str, member_id: str) -> FamilyMember | None:
    return (db.query(FamilyMember)
            .filter(FamilyMember.citizen_id == owner_id, FamilyMember.member_citizen_id == member_id).first())


def _dependent_row(db: Session, g: Guardianship) -> dict:
    ward = db.get(Citizen, g.ward_citizen_id)
    user = db.get(User, ward.user_id)
    a = guardians.age(ward.dob)
    link = _link_from(db, g.guardian_citizen_id, ward.id)
    others = [db.get(Citizen, o.guardian_citizen_id) for o in guardians.active_for_ward(db, ward.id)
              if o.guardian_citizen_id != g.guardian_citizen_id]
    return {
        "id": g.id, "citizen_id": ward.id, "healthpass_id": ward.healthpass_id, "name": _full_name(ward),
        "relationship": g.relationship_type, "age": a, "gender": ward.gender,
        "stage": guardians.stage(db, g), "own_phone": guardians.mask(user.mobile_number if user else None),
        "can_open": guardians.can_manage(db, g),
        "can_add_phone": (a is not None and a >= guardians.OWN_PHONE_AGE and not (user and user.mobile_number)),
        "share_history": bool(link and link.share_history),
        "other_guardians": [_full_name(o) for o in others if o],
    }


@router.get("/dependents", response_model=list[dict])
def list_dependents(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    rows = (db.query(Guardianship)
            .filter(Guardianship.guardian_citizen_id == citizen.id, Guardianship.status == "active")
            .order_by(Guardianship.created_date).all())
    return [_dependent_row(db, g) for g in rows]


@router.post("/dependents", response_model=dict)
def add_dependent(body: DependentCreate, request: Request, citizen: Citizen = Depends(get_current_citizen),
                  current: CurrentUser = Depends(no_family_acting), db: Session = Depends(get_db)):
    """Create a CareMyBit ID for a child or elder who has no phone, looked after by me."""
    ratelimit.check(request, "add-dependent", citizen.id, per_id=(10, 24 * 3600))
    if body.relationship not in WARD_RELATIONSHIPS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose who they are to you")
    if body.dob > date.today():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Date of birth cannot be in the future")
    if body.dob.year < 1900:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Check the date of birth")
    count = db.query(Guardianship).filter(Guardianship.guardian_citizen_id == citizen.id,
                                          Guardianship.status == "active").count()
    if count >= guardians.MAX_DEPENDENTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"You can look after up to {guardians.MAX_DEPENDENTS} people")
    aadhaar = (body.aadhaar_number or "").strip() or None
    if aadhaar:
        if not services.aadhaar.verify(aadhaar):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Aadhaar must be 12 digits")
        for c in db.query(Citizen).filter(Citizen.aadhaar_last4 == services.aadhaar.last4(aadhaar)):
            if services.aadhaar.matches(c.aadhaar_encrypted, aadhaar):
                raise HTTPException(status.HTTP_409_CONFLICT,
                                    "This person already has a CareMyBit ID. Connect with them as family instead.")
    user = User(user_type="citizen", mobile_number=None, status="active")
    db.add(user)
    db.flush()
    ward = Citizen(
        user_id=user.id, healthpass_id=services.gen_healthpass_id(db),
        aadhaar_encrypted=services.aadhaar.encrypt(aadhaar) if aadhaar else None,
        aadhaar_last4=services.aadhaar.last4(aadhaar) if aadhaar else None,
        first_name=body.first_name.strip(), last_name=(body.last_name or "").strip() or None,
        dob=body.dob, gender=body.gender or None, blood_group=body.blood_group or None,
    )
    db.add(ward)
    db.flush()
    g = Guardianship(ward_citizen_id=ward.id, guardian_citizen_id=citizen.id, relationship_type=body.relationship)
    db.add(g)
    # Ordinary family link as well, so family history and sharing work the usual way.
    db.add(FamilyMember(citizen_id=citizen.id, member_citizen_id=ward.id, member_healthpass_id=ward.healthpass_id,
                        member_aadhaar_last4=ward.aadhaar_last4, name=_full_name(ward),
                        relationship_type=body.relationship, shared_scope="none", access_granted=False,
                        share_history=body.share_history))
    db.commit()
    write_audit(db, user_id=citizen.user_id, role="citizen", action="family.dependent.added",
                request=request, target_citizen_id=ward.id)
    return _dependent_row(db, g)


@router.post("/dependents/{gid}/open", response_model=schemas.TokenResponse)
def open_dependent(gid: str, request: Request, citizen: Citizen = Depends(get_current_citizen),
                   current: CurrentUser = Depends(no_family_acting), db: Session = Depends(get_db)):
    """A session as the person I look after. It stops working as soon as I no longer look after them."""
    g = _my_guardianship(db, citizen, gid)
    if not guardians.can_manage(db, g):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account now belongs to them.")
    ward = db.get(Citizen, g.ward_citizen_id)
    user = db.get(User, ward.user_id)
    write_audit(db, user_id=current.id, role="citizen", action="family.dependent.opened",
                request=request, target_citizen_id=ward.id)
    return schemas.TokenResponse(
        access_token=create_access_token(user.id, "citizen", user.token_version or 0, act=current.id),
        refresh_token=create_refresh_token(user.id, "citizen", user.token_version or 0, act=current.id),
        role="citizen", user_id=user.id, profile_id=ward.id, healthpass_id=ward.healthpass_id, name=_full_name(ward),
    )


@router.put("/dependents/{gid}/share-history", response_model=dict)
def dependent_share_history(gid: str, body: ShareHistoryBody, citizen: Citizen = Depends(get_current_citizen),
                            current: CurrentUser = Depends(no_family_acting), db: Session = Depends(get_db)):
    g = _my_guardianship(db, citizen, gid)
    link = _link_from(db, citizen.id, g.ward_citizen_id)
    if link:
        link.share_history = body.share_history
        db.commit()
    return _dependent_row(db, g)


@router.post("/dependents/{gid}/phone", response_model=dict)
def dependent_phone(gid: str, body: PhoneBody, request: Request, citizen: Citizen = Depends(get_current_citizen),
                    current: CurrentUser = Depends(no_family_acting), db: Session = Depends(get_db)):
    """Give a child of 14+ (or an elder) their own login. First call sends an OTP to
    the new number; the second call, with the OTP, saves it."""
    g = _my_guardianship(db, citizen, gid)
    ward = db.get(Citizen, g.ward_citizen_id)
    user = db.get(User, ward.user_id)
    a = guardians.age(ward.dob)
    if a is None or a < guardians.OWN_PHONE_AGE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"They can have their own login from age {guardians.OWN_PHONE_AGE}.")
    if user.mobile_number:
        raise HTTPException(status.HTTP_409_CONFLICT, "They already have their own phone.")
    mobile = _clean_mobile(body.mobile_number)
    if db.query(User).filter(User.mobile_number == mobile).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "This number is already used by another CareMyBit account.")
    key = f"dependent-phone:{g.id}:{mobile}"
    if not body.otp:
        ratelimit.check(request, "dependent-phone", citizen.id, per_id=(5, 3600))
        services.otp.send(key, db=db)
        return {"otp_sent": True, "to": guardians.mask(mobile)}
    if not services.otp.verify(key, body.otp.strip(), db=db):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Wrong or expired OTP")
    user.mobile_number = mobile
    db.commit()
    write_audit(db, user_id=current.id, role="citizen", action="family.dependent.own_phone",
                request=request, target_citizen_id=ward.id)
    row = _dependent_row(db, g)
    row["saved"] = True
    return row


# --------------------- The person looked after: my guardians --------------------- #
@router.get("/guardians", response_model=list[dict])
def my_guardians(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    out = []
    for g in guardians.active_for_ward(db, citizen.id):
        gc = db.get(Citizen, g.guardian_citizen_id)
        if gc:
            out.append({"id": g.id, "name": _full_name(gc),
                        "relationship": guardians.inverse(g.relationship_type, gc.gender),
                        "stage": guardians.stage(db, g), "needs_choice": guardians.needs_choice(db, g)})
    return out


@router.post("/guardians/{gid}/decision", response_model=schemas.MessageResponse)
def guardian_decision(gid: str, body: DecisionBody, request: Request, citizen: Citizen = Depends(get_current_citizen),
                      current: CurrentUser = Depends(no_family_acting), db: Session = Depends(get_db)):
    """Grown up with my own phone: stay connected with the family member who looked after me, or leave."""
    g = db.get(Guardianship, gid)
    if not g or g.ward_citizen_id != citizen.id or g.status != "active":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if not guardians.needs_choice(db, g):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            f"You can choose this from age {guardians.ADULT_AGE}, with your own phone.")
    if body.shared_scope not in schemas.SHARE_SCOPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid shared_scope")
    gc = db.get(Citizen, g.guardian_citizen_id)
    if body.stay:
        guardians.end(g, "grown_up_stayed")
        link = _link_from(db, citizen.id, gc.id) or FamilyMember(
            citizen_id=citizen.id, member_citizen_id=gc.id, member_healthpass_id=gc.healthpass_id,
            member_aadhaar_last4=gc.aadhaar_last4, name=_full_name(gc),
            relationship_type=guardians.inverse(g.relationship_type, gc.gender))
        link.shared_scope = body.shared_scope
        link.access_granted = body.shared_scope != "none"
        link.share_history = body.share_history
        db.add(link)
        msg = f"You stayed connected with {_full_name(gc)}."
    else:
        guardians.end(g, "left")
        for fm in db.query(FamilyMember).filter(
                ((FamilyMember.citizen_id == citizen.id) & (FamilyMember.member_citizen_id == gc.id))
                | ((FamilyMember.citizen_id == gc.id) & (FamilyMember.member_citizen_id == citizen.id))):
            db.delete(fm)
        msg = f"You left {_full_name(gc)}'s family. They can no longer see or manage anything of yours."
    db.commit()
    write_audit(db, user_id=current.id, role="citizen",
                action="family.grown_up." + ("stayed" if body.stay else "left"), request=request,
                target_citizen_id=citizen.id)
    return schemas.MessageResponse(message=msg)


# --------------------- Family history, as a doctor sees it --------------------- #
def family_history_for(db: Session, citizen: Citizen) -> list[dict]:
    """Self-reported family history, plus the NAMES of long-term conditions of
    relatives who allowed it. No dates, notes, reports or prescriptions."""
    out = [{"relative": h.relation, "condition": h.condition, "source": "family",
            "note": h.notes or None} for h in db.query(FamilyHistory).filter(FamilyHistory.citizen_id == citizen.id)]
    for fm in db.query(FamilyMember).filter(FamilyMember.member_citizen_id == citizen.id,
                                            FamilyMember.share_history.is_(True)):
        rel = db.get(Citizen, fm.citizen_id)
        if not rel:
            continue
        label = f"{guardians.inverse(fm.relationship_type, rel.gender)} ({rel.first_name})"
        seen = set()
        for d in db.query(Disease).filter(Disease.citizen_id == rel.id):
            name = (d.disease_name or "").strip()
            if not name or (d.status or "").lower() in ("resolved", "cured") or name.lower() in seen:
                continue
            seen.add(name.lower())
            out.append({"relative": label, "condition": name, "source": "record", "note": None})
    return out
