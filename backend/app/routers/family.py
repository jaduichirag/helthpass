"""Family management (SRS 28).

- Add a family member by Aadhaar number + relationship. If the relative is a
  registered HealthPass citizen, the two accounts are linked.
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
    enc = services.aadhaar.encrypt(body.aadhaar_number)
    # resolve to a registered citizen (match on encrypted Aadhaar)
    member = None
    for c in db.query(Citizen).filter(Citizen.aadhaar_last4 == last4):
        if c.aadhaar_encrypted == enc:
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
    )
    db.add(fm)
    db.commit()
    db.refresh(fm)
    write_audit(db, user_id=citizen.user_id, role="citizen", action="family.added",
                request=request, target_citizen_id=citizen.id)
    return schemas.FamilyMemberOut(
        id=fm.id, name=fm.name, relationship=fm.relationship_type,
        member_healthpass_id=fm.member_healthpass_id, linked=bool(fm.member_citizen_id),
        shared_scope=fm.shared_scope,
    )


@router.get("", response_model=list[schemas.FamilyMemberOut])
def my_family(citizen: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    rows = db.query(FamilyMember).filter(FamilyMember.citizen_id == citizen.id).all()
    return [
        schemas.FamilyMemberOut(
            id=r.id, name=r.name, relationship=r.relationship_type,
            member_healthpass_id=r.member_healthpass_id, linked=bool(r.member_citizen_id),
            shared_scope=r.shared_scope,
        )
        for r in rows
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
    db.commit()
    db.refresh(fm)
    write_audit(db, user_id=citizen.user_id, role="citizen",
                action=f"family.access.{body.shared_scope}", request=request, target_citizen_id=citizen.id)
    return schemas.FamilyMemberOut(
        id=fm.id, name=fm.name, relationship=fm.relationship_type,
        member_healthpass_id=fm.member_healthpass_id, linked=bool(fm.member_citizen_id),
        shared_scope=fm.shared_scope,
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
