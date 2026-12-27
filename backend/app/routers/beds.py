"""Wards, rooms and beds: which patient is in which bed, how many beds are free,
and moving a patient to another bed (on the doctor's advice or the patient's request).

- The hospital admin lays out the wards (General, Semi-private, Private, ICU, ...) and
  their beds. A private room is a ward entry with one bed per room.
- Staff whose role may "give beds" (Hospital setup) admit into a free bed, move
  patients, and mark beds clean or under repair. A bed that a patient leaves goes to
  "cleaning" until someone marks it ready, so a dirty bed is never given out.
- Every bed given or changed is kept in bed_moves with who asked, why, and who did it.
- Reception sees who is in a bed, never why they were admitted (medical detail).
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import (CLINICAL_ROLES, HOSPITAL_ROLES, STAFF_TITLES, CurrentUser, get_current_hospital,
                    require_active_staff, require_roles, staff_hospital, staff_member, write_audit)
from ..hospital_setup import allowed, needs_feature
from ..models import Admission, Bed, BedMove, Citizen, Doctor, Hospital, Notification, Ward

router = APIRouter(prefix="/api/v1/hospitals", tags=["beds"],
                   dependencies=[Depends(require_active_staff), Depends(needs_feature("inpatients"))])

Admin = require_roles("hospital_admin")
AnyStaff = require_roles(*HOSPITAL_ROLES)
BedStaff = allowed("beds.manage")

CATEGORIES = [
    ("general", "General ward"), ("semi_private", "Semi-private"), ("private", "Private room"),
    ("deluxe", "Deluxe / suite"), ("icu", "ICU"), ("hdu", "HDU (step-down)"), ("nicu", "NICU"),
    ("picu", "PICU"), ("emergency", "Emergency / casualty"), ("maternity", "Maternity / labour"),
    ("isolation", "Isolation"), ("daycare", "Day care"), ("other", "Other"),
]
CAT_KEYS = {k for k, _ in CATEGORIES}
SETTABLE = ("available", "cleaning", "maintenance", "reserved")
REQUESTERS = ("doctor", "patient", "hospital")


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ------------------------------------------------------------------ helpers -- #
def _ward(db: Session, hospital: Hospital, ward_id: str) -> Ward:
    w = db.get(Ward, ward_id)
    if not w or w.hospital_id != hospital.id or not w.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ward not found")
    return w


def _bed(db: Session, hospital: Hospital, bed_id: str, lock: bool = False) -> Bed:
    q = db.query(Bed).filter(Bed.id == bed_id, Bed.hospital_id == hospital.id, Bed.active.is_(True))
    b = (q.with_for_update() if lock else q).first()
    if not b:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bed not found")
    return b


def bed_label(db: Session, b: Bed | None) -> str | None:
    if not b:
        return None
    w = db.get(Ward, b.ward_id)
    room = f"Room {b.room} · " if b.room else ""
    return f"{w.name if w else 'Ward'} · {room}Bed {b.label}"


def _actor(db: Session, current: CurrentUser, hospital: Hospital) -> str:
    _, doctor = staff_hospital(db, current.id)
    if doctor:
        return f"Dr. {doctor.first_name} {doctor.last_name or ''}".strip()
    if current.role in STAFF_TITLES:
        m = staff_member(db, current.id)
        if m:
            return f"{STAFF_TITLES[current.role]} {m.first_name} {m.last_name or ''}".strip()
    return hospital.hospital_name


def take_bed(db: Session, hospital: Hospital, a: Admission, bed_id: str, *, current: CurrentUser,
             requested_by: str | None, reason: str | None) -> Bed:
    """Put an admitted patient in a free bed (first bed, or a move). The old bed goes to cleaning."""
    new = _bed(db, hospital, bed_id, lock=True)
    if new.id == a.bed_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The patient is already in this bed")
    if new.status != "available":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Bed {new.label} is not free ({new.status})")
    old = _bed(db, hospital, a.bed_id, lock=True) if a.bed_id else None
    old_label = bed_label(db, old) if old else (", ".join(x for x in (a.ward, a.bed) if x) or None)
    if old:
        old.status, old.admission_id = "cleaning", None
    new.status, new.admission_id = "occupied", a.id
    w = db.get(Ward, new.ward_id)
    a.bed_id, a.ward, a.bed = new.id, (w.name if w else None), (f"{new.room}/{new.label}" if new.room else new.label)
    db.add(BedMove(hospital_id=hospital.id, admission_id=a.id, citizen_id=a.citizen_id,
                   from_bed_id=old.id if old else None, to_bed_id=new.id, from_label=old_label,
                   to_label=bed_label(db, new), requested_by=requested_by, reason=reason,
                   moved_by_user_id=current.id, moved_by_name=_actor(db, current, hospital)))
    return new


def free_bed(db: Session, hospital: Hospital, a: Admission) -> None:
    """On discharge: the bed needs cleaning before the next patient."""
    if a.bed_id:
        b = db.get(Bed, a.bed_id)
        if b and b.admission_id == a.id:
            b.status, b.admission_id = "cleaning", None


def moves_for(db: Session, admission_id: str) -> list[dict]:
    rows = db.query(BedMove).filter(BedMove.admission_id == admission_id).order_by(BedMove.moved_at).all()
    return [{"from": m.from_label, "to": m.to_label, "requested_by": m.requested_by, "reason": m.reason,
             "by": m.moved_by_name, "at": m.moved_at} for m in rows]


# -------------------------------------------------------------------- board -- #
@router.get("/beds/categories")
def categories(current: CurrentUser = Depends(AnyStaff)):
    return [{"key": k, "label": v} for k, v in CATEGORIES]


@router.get("/beds/board")
def board(current: CurrentUser = Depends(AnyStaff), hospital: Hospital = Depends(get_current_hospital),
          db: Session = Depends(get_db)):
    """Every ward with its beds and who is in them, and free / total counts."""
    clinical = current.role in CLINICAL_ROLES
    wards = db.query(Ward).filter(Ward.hospital_id == hospital.id, Ward.active.is_(True)) \
        .order_by(Ward.sort_order, Ward.created_at).all()
    beds = db.query(Bed).filter(Bed.hospital_id == hospital.id, Bed.active.is_(True)).all()
    adm_ids = [b.admission_id for b in beds if b.admission_id]
    adms = {a.id: a for a in db.query(Admission).filter(Admission.id.in_(adm_ids)).all()} if adm_ids else {}
    cits = {c.id: c for c in db.query(Citizen).filter(Citizen.id.in_([a.citizen_id for a in adms.values()])).all()} if adms else {}
    docs = {d.id: d for d in db.query(Doctor).filter(Doctor.id.in_([a.doctor_id for a in adms.values() if a.doctor_id])).all()} if adms else {}

    def occupant(b: Bed):
        a = adms.get(b.admission_id or "")
        if not a:
            return None
        c, d = cits.get(a.citizen_id), docs.get(a.doctor_id or "")
        out = {"admission_id": a.id, "citizen_id": a.citizen_id, "admitted_at": a.admitted_at,
               "name": f"{c.first_name} {c.last_name or ''}".strip() if c else "Patient",
               "healthpass_id": c.healthpass_id if c else None, "gender": c.gender if c else None,
               "doctor_name": f"Dr. {d.first_name} {d.last_name or ''}".strip() if d else None}
        if clinical:
            out["reason"] = a.reason
        return out

    out, totals = [], {s: 0 for s in ("total", "available", "occupied", "cleaning", "maintenance", "reserved")}
    by_cat: dict[str, dict] = {}
    for w in wards:
        wb = sorted([b for b in beds if b.ward_id == w.id], key=lambda b: ((b.room or ""), len(b.label), b.label))
        counts = {s: sum(1 for b in wb if b.status == s) for s in SETTABLE + ("occupied",)}
        counts["total"] = len(wb)
        for k, v in counts.items():
            totals[k] += v
        cat = by_cat.setdefault(w.category, {"category": w.category, "label": dict(CATEGORIES).get(w.category, w.category),
                                             "total": 0, "available": 0})
        cat["total"] += counts["total"]; cat["available"] += counts["available"]
        out.append({"id": w.id, "name": w.name, "category": w.category, "category_label": dict(CATEGORIES).get(w.category),
                    "floor": w.floor, "daily_rate": w.daily_rate, "notes": w.notes, "counts": counts,
                    "beds": [{"id": b.id, "label": b.label, "room": b.room, "features": b.features,
                              "status": b.status, "patient": occupant(b)} for b in wb]})
    # Admitted patients still waiting for a bed (admitted without one, or before beds were set up).
    waiting = db.query(Admission).filter(Admission.hospital_id == hospital.id, Admission.status == "admitted",
                                         Admission.bed_id.is_(None)).order_by(Admission.admitted_at).all()
    wait_rows = []
    for a in waiting:
        c = db.get(Citizen, a.citizen_id)
        r = {"admission_id": a.id, "citizen_id": a.citizen_id, "admitted_at": a.admitted_at,
             "name": f"{c.first_name} {c.last_name or ''}".strip() if c else "Patient",
             "healthpass_id": c.healthpass_id if c else None, "old_place": ", ".join(x for x in (a.ward, a.bed) if x) or None}
        if clinical:
            r["reason"] = a.reason
        wait_rows.append(r)
    return {"wards": out, "totals": totals, "by_category": list(by_cat.values()), "waiting": wait_rows,
            "categories": [{"key": k, "label": v} for k, v in CATEGORIES]}


@router.get("/admissions/{admission_id}/beds")
def bed_history(admission_id: str, current: CurrentUser = Depends(AnyStaff),
                hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    a = db.get(Admission, admission_id)
    if not a or a.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admission not found")
    return moves_for(db, a.id)


# -------------------------------------------------------- give / move a bed -- #
class MoveBody(BaseModel):
    to_bed_id: str
    requested_by: str = Field(default="doctor")
    reason: str | None = Field(default=None, max_length=255)


@router.post("/admissions/{admission_id}/move")
def move(admission_id: str, body: MoveBody, request: Request, current: CurrentUser = Depends(BedStaff),
         hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """Give an admitted patient a bed, or move them to another one."""
    a = db.get(Admission, admission_id)
    if not a or a.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admission not found")
    if a.status != "admitted":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This patient has been discharged")
    if body.requested_by not in REQUESTERS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Say who asked for the move")
    first = a.bed_id is None
    if not first and not (body.reason or "").strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Give a reason for the move")
    new = take_bed(db, hospital, a, body.to_bed_id, current=current, requested_by=body.requested_by,
                   reason=(body.reason or "").strip() or None)
    c = db.get(Citizen, a.citizen_id)
    if c:
        db.add(Notification(user_id=c.user_id, title="Bed given" if first else "Moved to another bed",
                            message=f"{hospital.hospital_name}: {bed_label(db, new)}.", category="record"))
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="bed.assigned" if first else "bed.moved",
                request=request, target_citizen_id=a.citizen_id)
    return {"bed_id": new.id, "label": bed_label(db, new), "moves": moves_for(db, a.id)}


class BedStatusBody(BaseModel):
    status: str


@router.put("/beds/{bed_id}/status")
def set_status(bed_id: str, body: BedStatusBody, request: Request, current: CurrentUser = Depends(BedStaff),
               hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """Mark a bed ready, being cleaned, under repair, or kept for someone."""
    if body.status not in SETTABLE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown bed status")
    b = _bed(db, hospital, bed_id, lock=True)
    if b.status == "occupied":
        raise HTTPException(status.HTTP_409_CONFLICT, "A patient is in this bed. Move or discharge them first.")
    b.status = body.status
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action=f"bed.{body.status}", request=request)
    return {"id": b.id, "status": b.status}


# ------------------------------------------------------ wards (hospital admin) -- #
class WardBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    category: str = "general"
    floor: str | None = Field(default=None, max_length=50)
    daily_rate: int | None = Field(default=None, ge=0, le=10_000_000)
    notes: str | None = Field(default=None, max_length=255)
    # New beds: either a count with a prefix (G-1 ... G-10), or rooms with N beds each.
    beds: int = Field(default=0, ge=0, le=200)
    prefix: str | None = Field(default=None, max_length=20)
    rooms: list[str] | None = None
    beds_per_room: int = Field(default=1, ge=1, le=12)
    features: str | None = Field(default=None, max_length=255)


def _guess_prefix(labels: list[str]) -> str | None:
    """How this ward names its beds, e.g. "G-" for G-1, G-2 (None if they are room numbers)."""
    import re
    pre = {m.group(1) for l in labels if (m := re.fullmatch(r"(.*?\D)(\d+)", l))}
    return pre.pop() if len(pre) == 1 else None


def _add_beds(db: Session, hospital: Hospital, w: Ward, body: WardBody) -> int:
    """Add beds without ever repeating a bed name in the ward: numbers carry on from the
    highest one in use, and a room that already has beds is skipped."""
    import re
    active = [b for b in db.query(Bed).filter(Bed.ward_id == w.id, Bed.active.is_(True))]
    taken = {b.label.strip().lower() for b in active}
    rooms_taken = {(b.room or "").strip().lower() for b in active if b.room}
    made = 0
    if body.rooms:
        rooms = list(dict.fromkeys(r.strip()[:50] for r in body.rooms if r and r.strip()))
        if len(rooms) * body.beds_per_room > 200:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "At most 200 beds at a time")
        dup = [r for r in rooms if r.lower() in rooms_taken]
        if dup and len(dup) == len(rooms):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"Room {', '.join(dup)} is already in this ward" if len(dup) == 1
                                else f"Rooms {', '.join(dup)} are already in this ward")
        for room in rooms:
            if room.lower() in rooms_taken:
                continue
            for i in range(body.beds_per_room):
                label = room if body.beds_per_room == 1 else f"{room}-{chr(65 + i)}"
                if label.lower() in taken:
                    continue
                db.add(Bed(hospital_id=hospital.id, ward_id=w.id, room=room, label=label, features=body.features))
                taken.add(label.lower())
                made += 1
    elif body.beds:
        prefix = body.prefix.strip() if body.prefix and body.prefix.strip() else \
            (_guess_prefix([b.label for b in active]) or (w.name[:1].upper() + "-"))
        # carry on after the highest number with this prefix, counting removed beds too
        used = [int(m.group(1)) for (l,) in db.query(Bed.label).filter(Bed.ward_id == w.id)
                if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", l.strip(), re.I))]
        n = max(used, default=0)
        while made < body.beds:
            n += 1
            label = f"{prefix}{n}"
            if label.lower() in taken:
                continue
            db.add(Bed(hospital_id=hospital.id, ward_id=w.id, label=label, features=body.features))
            taken.add(label.lower())
            made += 1
    return made


def _name_free(db: Session, hospital: Hospital, name: str, except_id: str | None = None):
    q = db.query(Ward).filter(Ward.hospital_id == hospital.id, Ward.active.is_(True),
                              func.lower(Ward.name) == name.strip().lower())
    if except_id:
        q = q.filter(Ward.id != except_id)
    if q.first():
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a ward called {name.strip()}. Edit that one, or use another name.")


@router.post("/wards")
def create_ward(body: WardBody, request: Request, current: CurrentUser = Depends(Admin),
                hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    if body.category not in CAT_KEYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a ward type from the list")
    _name_free(db, hospital, body.name)
    n = db.query(Ward).filter(Ward.hospital_id == hospital.id).count()
    w = Ward(hospital_id=hospital.id, name=body.name.strip(), category=body.category, floor=body.floor,
             daily_rate=body.daily_rate, notes=body.notes, sort_order=n)
    db.add(w); db.flush()
    made = _add_beds(db, hospital, w, body)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="ward.created", request=request)
    return {"id": w.id, "beds_added": made}


@router.put("/wards/{ward_id}")
def update_ward(ward_id: str, body: WardBody, request: Request, current: CurrentUser = Depends(Admin),
                hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    """Rename or re-price a ward, and add more beds (beds > 0 or rooms)."""
    w = _ward(db, hospital, ward_id)
    if body.category not in CAT_KEYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a ward type from the list")
    _name_free(db, hospital, body.name, except_id=w.id)
    w.name, w.category, w.floor, w.daily_rate, w.notes = body.name.strip(), body.category, body.floor, body.daily_rate, body.notes
    made = _add_beds(db, hospital, w, body)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="ward.updated", request=request)
    return {"id": w.id, "beds_added": made}


@router.delete("/wards/{ward_id}")
def delete_ward(ward_id: str, request: Request, current: CurrentUser = Depends(Admin),
                hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    w = _ward(db, hospital, ward_id)
    if db.query(Bed).filter(Bed.ward_id == w.id, Bed.active.is_(True), Bed.status == "occupied").count():
        raise HTTPException(status.HTTP_409_CONFLICT, "Patients are in this ward. Move or discharge them first.")
    w.active = False
    db.query(Bed).filter(Bed.ward_id == w.id).update({Bed.active: False}, synchronize_session=False)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="ward.removed", request=request)
    return {"message": "Ward removed"}


class BedEdit(BaseModel):
    label: str = Field(min_length=1, max_length=50)
    room: str | None = Field(default=None, max_length=50)
    features: str | None = Field(default=None, max_length=255)


@router.put("/beds/{bed_id}")
def edit_bed(bed_id: str, body: BedEdit, current: CurrentUser = Depends(Admin),
             hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    b = _bed(db, hospital, bed_id)
    label = body.label.strip()
    if db.query(Bed).filter(Bed.ward_id == b.ward_id, Bed.active.is_(True), Bed.id != b.id,
                            func.lower(Bed.label) == label.lower()).first():
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a bed {label} in this ward")
    b.label, b.room, b.features = body.label.strip(), (body.room or "").strip() or None, body.features
    db.commit()
    return {"id": b.id}


@router.delete("/beds/{bed_id}")
def delete_bed(bed_id: str, request: Request, current: CurrentUser = Depends(Admin),
               hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    b = _bed(db, hospital, bed_id, lock=True)
    if b.status == "occupied":
        raise HTTPException(status.HTTP_409_CONFLICT, "A patient is in this bed. Move or discharge them first.")
    b.active = False
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="bed.removed", request=request)
    return {"message": "Bed removed"}


# A quick start for a typical hospital; the admin edits names, rooms and rates after.
STARTER = [
    dict(name="General Ward", category="general", floor="Ground floor", daily_rate=1500, beds=12, prefix="G-"),
    dict(name="Semi-private", category="semi_private", floor="First floor", daily_rate=3000, rooms=["101", "102", "103", "104"], beds_per_room=2),
    dict(name="Private rooms", category="private", floor="First floor", daily_rate=5000, rooms=["201", "202", "203", "204"], beds_per_room=1),
    dict(name="ICU", category="icu", floor="Second floor", daily_rate=12000, beds=6, prefix="ICU-", features="Monitor, Oxygen, Ventilator"),
]


@router.post("/wards/starter")
def starter(request: Request, current: CurrentUser = Depends(Admin),
            hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    if db.query(Ward).filter(Ward.hospital_id == hospital.id, Ward.active.is_(True)).count():
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have wards. Add more one at a time.")
    total = 0
    for i, d in enumerate(STARTER):
        body = WardBody(**d)
        w = Ward(hospital_id=hospital.id, name=body.name, category=body.category, floor=body.floor,
                 daily_rate=body.daily_rate, sort_order=i)
        db.add(w); db.flush()
        total += _add_beds(db, hospital, w, body)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="ward.created", request=request)
    return {"wards": len(STARTER), "beds": total}
