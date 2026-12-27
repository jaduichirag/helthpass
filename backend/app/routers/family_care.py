"""Family care: one health summary for the family, vaccination reminders for children and
medicine reminders for the people I look after (see familycare.py for the rules)."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import familycare as fc
from .. import guardians
from ..database import get_db
from ..deps import CurrentUser, get_current_citizen, get_current_user, write_audit
from ..models import (
    Allergy, Citizen, Disease, EmergencyContact, FamilyMember, MedicineDose, MedicineReminder, PrescriptionItem,
)

router = APIRouter(prefix="/api/v1/family/care", tags=["family"])


def _person(db: Session, me: Citizen, citizen_id: str) -> Citizen:
    c = fc.can_care(db, me, citizen_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You don't look after this person")
    return c


def _head(c: Citizen, relation: str) -> dict:
    return {"citizen_id": c.id, "name": fc.full_name(c), "first_name": c.first_name, "relation": relation,
            "age": guardians.age(c.dob), "gender": c.gender, "healthpass_id": c.healthpass_id}


# ------------------------------------------------------------------ family summary
@router.get("/summary")
def family_summary(request: Request, me: Citizen = Depends(get_current_citizen),
                   current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Blood group, allergies, conditions, medicines and emergency contacts of me, the people
    I look after, and relatives who share with me (only as much as they share)."""
    rows = [(c, rel, "full") for c, rel in fc.cared_for(db, me)]
    for fm in db.query(FamilyMember).filter(FamilyMember.member_citizen_id == me.id,
                                            FamilyMember.shared_scope != "none"):
        owner = db.get(Citizen, fm.citizen_id)
        if owner and all(owner.id != c.id for c, _, _ in rows):
            link = db.query(FamilyMember).filter(FamilyMember.citizen_id == me.id,
                                                 FamilyMember.member_citizen_id == owner.id).first()
            rows.append((owner, link.relationship_type if link else "Relative", fm.shared_scope))
    today = fc.today_ist()
    out = []
    for c, rel, scope in rows:
        d = _head(c, rel)
        d.update({
            "scope": scope, "blood_group": c.blood_group, "organ_donor": c.organ_donor,
            "allergies": [{"allergen": a.allergen, "severity": a.severity}
                          for a in db.query(Allergy).filter(Allergy.citizen_id == c.id)],
            "conditions": [x.disease_name for x in db.query(Disease).filter(Disease.citizen_id == c.id,
                                                                            Disease.status == "active")],
            "emergency_contacts": [{"name": e.name, "relationship": e.relationship_type, "mobile": e.mobile_number}
                                   for e in db.query(EmergencyContact).filter(EmergencyContact.citizen_id == c.id)],
        })
        if scope in ("full", "summary"):
            rems = [r for r in db.query(MedicineReminder).filter(MedicineReminder.citizen_id == c.id,
                                                                 MedicineReminder.active.is_(True))
                    if r.end_date is None or r.end_date >= today]
            d["medicines"] = [{"medicine": r.medicine_name, "dose": r.dose, "times": r.times.split(",")} for r in rems]
            d["medicines"] += [{"medicine": s["medicine"], "dose": s["dose"], "times": s["times"]}
                               for s in fc.suggestions(db, c, today)]
        else:
            d["medicines"] = None
        if scope == "full":
            plan = fc.vaccine_plan(db, c, today)
            d["vaccines_due"] = [v["vaccine"] for v in plan or [] if v["status"] in ("due", "overdue")]
        out.append(d)
        if c.id != me.id and scope != "full":
            write_audit(db, user_id=current.id, role="citizen", action=f"family.viewed.{scope}",
                        request=request, target_citizen_id=c.id)
    return {"people": out, "made_on": today.isoformat()}


# ------------------------------------------------------------------ vaccines
@router.get("/vaccines")
def vaccines(me: Citizen = Depends(get_current_citizen), current: CurrentUser = Depends(get_current_user),
             db: Session = Depends(get_db)):
    fc.refresh_notices(db, current.user)
    out = []
    for c, rel in fc.cared_for(db, me):
        plan = fc.vaccine_plan(db, c)
        if plan is None:
            continue
        counts = {k: sum(1 for v in plan if v["status"] == k) for k in ("done", "due", "overdue", "soon", "missed")}
        out.append({**_head(c, rel), "dob": c.dob.isoformat(), "plan": plan, "counts": counts})
    return {"children": out, "today": fc.today_ist().isoformat()}


class VaccineGiven(BaseModel):
    citizen_id: str
    code: str = Field(max_length=20)
    given_on: date | None = None


@router.post("/vaccines")
def mark_vaccine(body: VaccineGiven, request: Request, me: Citizen = Depends(get_current_citizen),
                 current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    c = _person(db, me, body.citizen_id)
    if body.code not in fc._BY_CODE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown vaccine")
    plan = {v["code"]: v for v in fc.vaccine_plan(db, c) or []}
    if body.code not in plan:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The childhood schedule is only for children under 17")
    if plan[body.code]["status"] == "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "This vaccine is already marked as given")
    given = body.given_on or fc.today_ist()
    if given > fc.today_ist() or (c.dob and given < c.dob):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Check the date it was given")
    fc.record_vaccine(db, c, body.code, given)
    db.commit()
    write_audit(db, user_id=current.id, role="citizen", action="family.vaccine.recorded", request=request,
                target_citizen_id=c.id)
    return {"ok": True}


# ------------------------------------------------------------------ medicines
@router.get("/medicines")
def medicines(me: Citizen = Depends(get_current_citizen), current: CurrentUser = Depends(get_current_user),
              db: Session = Depends(get_db)):
    fc.refresh_notices(db, current.user)
    today = fc.today_ist()
    out = []
    for c, rel in fc.cared_for(db, me):
        rems = (db.query(MedicineReminder).filter(MedicineReminder.citizen_id == c.id, MedicineReminder.active.is_(True))
                .order_by(MedicineReminder.created_date).all())
        rems = [r for r in rems if r.end_date is None or r.end_date >= today]
        out.append({**_head(c, rel), "today": fc.doses_today(db, c), "reminders": [fc.reminder_row(r) for r in rems],
                    "suggestions": fc.suggestions(db, c, today)})
    return {"people": out, "now": fc.now_ist().strftime("%H:%M"), "today": today.isoformat()}


class ReminderBody(BaseModel):
    citizen_id: str | None = None
    medicine_name: str = Field(min_length=1, max_length=255)
    dose: str | None = Field(default=None, max_length=100)
    times: list[str]
    instructions: str | None = Field(default=None, max_length=255)
    start_date: date | None = None
    end_date: date | None = None
    prescription_item_id: str | None = None


def _check_dates(start: date, end: date | None):
    if end and end < start:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The last day can't be before the first day")


@router.post("/medicines")
def add_reminder(body: ReminderBody, request: Request, me: Citizen = Depends(get_current_citizen),
                 current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    c = _person(db, me, body.citizen_id or me.id)
    try:
        times = fc.clean_times(body.times)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    start = body.start_date or fc.today_ist()
    _check_dates(start, body.end_date)
    if db.query(MedicineReminder).filter(MedicineReminder.citizen_id == c.id, MedicineReminder.active.is_(True)).count() >= 30:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Up to 30 medicine reminders per person")
    if body.prescription_item_id:
        it = db.get(PrescriptionItem, body.prescription_item_id)
        if not it or it.prescription.citizen_id != c.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That prescription is not this person's")
        if db.query(MedicineReminder).filter(MedicineReminder.prescription_item_id == it.id,
                                             MedicineReminder.active.is_(True)).first():
            raise HTTPException(status.HTTP_409_CONFLICT, "There is already a reminder for this medicine")
    name = body.medicine_name.strip()
    if db.query(MedicineReminder).filter(MedicineReminder.citizen_id == c.id, MedicineReminder.active.is_(True),
                                         MedicineReminder.medicine_name == name).first():
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a reminder for {name}. Edit that one.")
    r = MedicineReminder(citizen_id=c.id, medicine_name=name, dose=(body.dose or "").strip() or None,
                         times=",".join(times), instructions=(body.instructions or "").strip() or None,
                         start_date=start, end_date=body.end_date, prescription_item_id=body.prescription_item_id,
                         created_by_user_id=current.id)
    db.add(r)
    db.commit()
    write_audit(db, user_id=current.id, role="citizen", action="family.medicine.reminder_added", request=request,
                target_citizen_id=c.id)
    return fc.reminder_row(r)


def _reminder(db: Session, me: Citizen, rid: str) -> MedicineReminder:
    r = db.get(MedicineReminder, rid)
    if not r or not r.active or not fc.can_care(db, me, r.citizen_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reminder not found")
    return r


@router.put("/medicines/{rid}")
def edit_reminder(rid: str, body: ReminderBody, me: Citizen = Depends(get_current_citizen),
                  db: Session = Depends(get_db)):
    r = _reminder(db, me, rid)
    try:
        times = fc.clean_times(body.times)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    start = body.start_date or r.start_date
    _check_dates(start, body.end_date)
    r.medicine_name, r.dose = body.medicine_name.strip(), (body.dose or "").strip() or None
    r.times, r.instructions = ",".join(times), (body.instructions or "").strip() or None
    r.start_date, r.end_date = start, body.end_date
    db.commit()
    return fc.reminder_row(r)


@router.delete("/medicines/{rid}")
def stop_reminder(rid: str, me: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    r = _reminder(db, me, rid)
    r.active = False
    db.commit()
    return {"message": "Reminder stopped"}


@router.post("/medicines/{rid}/resume")
def resume_reminder(rid: str, me: Citizen = Depends(get_current_citizen), db: Session = Depends(get_db)):
    """Undo a stop: the same reminder runs again."""
    r = db.get(MedicineReminder, rid)
    if not r or not fc.can_care(db, me, r.citizen_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reminder not found")
    r.active = True
    db.commit()
    return fc.reminder_row(r)


class DoseBody(BaseModel):
    slot: str = Field(pattern=r"^\d{2}:\d{2}$")
    status: str = Field(pattern="^(taken|skipped|undo)$")
    day: date | None = None


@router.post("/medicines/{rid}/dose")
def mark_dose(rid: str, body: DoseBody, me: Citizen = Depends(get_current_citizen),
              current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    r = _reminder(db, me, rid)
    today = fc.today_ist()
    day = body.day or today
    if day > today or day < today - timedelta(days=2):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Doses can be marked for today and the last two days")
    if body.slot not in r.times.split(","):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That isn't one of this medicine's times")
    row = db.query(MedicineDose).filter(MedicineDose.reminder_id == r.id, MedicineDose.day == day,
                                        MedicineDose.slot == body.slot).first()
    if body.status == "undo":
        if row:
            db.delete(row)
    elif row:
        row.status, row.marked_by_user_id = body.status, current.id
    else:
        db.add(MedicineDose(reminder_id=r.id, day=day, slot=body.slot, status=body.status,
                            marked_by_user_id=current.id))
    db.commit()
    c = db.get(Citizen, r.citizen_id)
    return {"today": fc.doses_today(db, c)}
