"""Family care: vaccination reminders for children, medicine reminders for the people I
look after, and the reminder notifications for both.

Times are India time. There is no background job on the free server, so notifications are
made when someone opens the app (their notifications, dashboard or family page), and each
one only once (CareNotice remembers it).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import guardians
from .models import (
    CareNotice, Citizen, Guardianship, MedicineDose, MedicineReminder, Notification, Prescription,
    PrescriptionItem, User, Vaccination,
)

IST = ZoneInfo("Asia/Kolkata")
MISSED_AFTER = timedelta(minutes=60)     # a dose not marked an hour after its time is missed
VACCINE_NOTICE_DAYS = 7                  # tell the parent a week before a vaccine is due


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def today_ist() -> date:
    return now_ist().date()


def full_name(c: Citizen) -> str:
    return f"{c.first_name} {c.last_name or ''}".strip()


# ------------------------------------------------------------------ who I look after
def cared_for(db: Session, me: Citizen) -> list[tuple[Citizen, str]]:
    """Me, and everyone whose account I manage (children, elders without a phone)."""
    out = [(me, "You")]
    for g in (db.query(Guardianship).filter(Guardianship.guardian_citizen_id == me.id,
                                            Guardianship.status == "active").order_by(Guardianship.created_date)):
        if guardians.can_manage(db, g):
            ward = db.get(Citizen, g.ward_citizen_id)
            if ward:
                out.append((ward, g.relationship_type))
    return out


def can_care(db: Session, me: Citizen, citizen_id: str) -> Citizen | None:
    for c, _ in cared_for(db, me):
        if c.id == citizen_id:
            return c
    return None


# ------------------------------------------------------------------ vaccines (India UIP)
def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y += d.year
    m += 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    return date(y, m, 28)


# (code, name, dose, due at (weeks, months, years), give until (months) or None, note)
_W, _M, _Y = "w", "m", "y"
SCHEDULE = [
    ("bcg", "BCG", 1, (0, _W), 12, "Birth (up to 1 year)"),
    ("hepb0", "Hepatitis B birth dose", 1, (0, _W), 0, "Within 24 hours of birth"),
    ("opv0", "OPV", 0, (0, _W), 0, "Within 15 days of birth"),
    ("opv1", "OPV", 1, (6, _W), 60, None),
    ("penta1", "Pentavalent", 1, (6, _W), 12, "Diphtheria, tetanus, whooping cough, Hep B, Hib"),
    ("rota1", "Rotavirus", 1, (6, _W), 12, None),
    ("fipv1", "fIPV", 1, (6, _W), 60, "Injected polio vaccine"),
    ("pcv1", "PCV", 1, (6, _W), 12, "Pneumonia vaccine"),
    ("opv2", "OPV", 2, (10, _W), 60, None),
    ("penta2", "Pentavalent", 2, (10, _W), 12, None),
    ("rota2", "Rotavirus", 2, (10, _W), 12, None),
    ("opv3", "OPV", 3, (14, _W), 60, None),
    ("penta3", "Pentavalent", 3, (14, _W), 12, None),
    ("rota3", "Rotavirus", 3, (14, _W), 12, None),
    ("fipv2", "fIPV", 2, (14, _W), 60, None),
    ("pcv2", "PCV", 2, (14, _W), 12, None),
    ("mr1", "MR (measles, rubella)", 1, (9, _M), 60, None),
    ("fipv3", "fIPV", 3, (9, _M), 60, "For children born from 2023"),
    ("pcvb", "PCV booster", 1, (9, _M), 24, None),
    ("je1", "JE (Japanese encephalitis)", 1, (9, _M), 180, "Only in some districts: ask your health centre"),
    ("mr2", "MR (measles, rubella)", 2, (16, _M), 60, None),
    ("je2", "JE (Japanese encephalitis)", 2, (16, _M), 180, "Only in some districts: ask your health centre"),
    ("dptb1", "DPT booster", 1, (16, _M), 84, None),
    ("opvb", "OPV booster", 1, (16, _M), 60, None),
    ("dptb2", "DPT booster", 2, (5, _Y), 84, "At 5 to 6 years"),
    ("td10", "Td (tetanus, diphtheria)", 1, (10, _Y), None, "At 10 years"),
    ("td16", "Td (tetanus, diphtheria)", 2, (16, _Y), None, "At 16 years"),
]
_BY_CODE = {s[0]: s for s in SCHEDULE}
VACCINE_AGE_LIMIT = 17   # the schedule ends at 16
OPTIONAL = {"je1", "je2"}            # given only in some districts: never "overdue"
BORN_FROM = {"fipv3": date(2023, 1, 1)}   # added to the schedule later


_SPECIAL = {"bcg": "BCG", "hepb0": "Hepatitis B birth dose", "opv0": "OPV birth dose",
            "pcvb": "PCV booster", "opvb": "OPV booster", "td10": "Td (10 years)", "td16": "Td (16 years)"}


def label(code: str) -> str:
    _, name, dose, _, _, _ = _BY_CODE[code]
    return _SPECIAL.get(code) or f"{name} {dose}"


def _due(dob: date, n: int, unit: str) -> date:
    if unit == _W:
        return dob + timedelta(weeks=n)
    if unit == _M:
        return _add_months(dob, n)
    return _add_months(dob, n * 12)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _matches(code: str, v: Vaccination) -> bool:
    """A recorded vaccine counts for this dose if it has the same name (and dose number)."""
    _, name, dose, _, _, _ = _BY_CODE[code]
    got = _norm(v.vaccine_name)
    return got == _norm(label(code)) or (got == _norm(name) and v.dose_number == dose)


def vaccine_plan(db: Session, c: Citizen, today: date | None = None) -> list[dict] | None:
    """The child's schedule with what is done, due, overdue, coming up or missed.
    None for people older than the childhood schedule (or with no date of birth)."""
    today = today or today_ist()
    if not c.dob:
        return None
    a = guardians.age(c.dob)
    if a is None or a >= VACCINE_AGE_LIMIT:
        return None
    given = db.query(Vaccination).filter(Vaccination.citizen_id == c.id).all()
    out = []
    for code, name, dose, (n, unit), until_m, note in SCHEDULE:
        if code in BORN_FROM and c.dob < BORN_FROM[code]:
            continue
        due = _due(c.dob, n, unit)
        hit = next((v for v in given if _matches(code, v)), None)
        late_from = due + timedelta(days=28)
        stop = _add_months(c.dob, until_m) if until_m is not None else None
        if hit:
            status = "done"
        elif code in OPTIONAL:
            status = "optional" if today >= due - timedelta(days=60) else "later"
        elif stop is not None and today > max(stop, late_from):
            status = "missed"      # past the age it is given at: ask the doctor about catch-up
        elif today < due - timedelta(days=60):
            status = "later"
        elif today < due:
            status = "soon"
        elif today <= late_from:
            status = "due"
        else:
            status = "overdue"
        out.append({"code": code, "vaccine": label(code), "due_date": due.isoformat(), "status": status,
                    "note": note, "given_on": hit.vaccination_date.isoformat() if hit and hit.vaccination_date else None,
                    "days": (due - today).days})
    return out


def record_vaccine(db: Session, c: Citizen, code: str, given_on: date) -> Vaccination:
    _, name, dose, _, _, _ = _BY_CODE[code]
    v = Vaccination(citizen_id=c.id, vaccine_name=label(code), dose_number=dose, vaccination_date=given_on)
    db.add(v)
    return v


# ------------------------------------------------------------------ medicines
MORNING, NOON, AFTERNOON, EVENING, NIGHT = "08:00", "13:00", "14:00", "17:00", "21:00"


def parse_frequency(freq: str | None) -> list[str] | None:
    """Turn what the doctor wrote into dose times. None: not a regular schedule (as needed)."""
    f = (freq or "").strip().lower()
    if not f:
        return [MORNING]
    if re.search(r"\b(sos|prn|as needed|when needed|if needed|stat)\b", f):
        return None
    m = re.fullmatch(r"\s*([0-9½.]+)\s*-\s*([0-9½.]+)\s*-\s*([0-9½.]+)(?:\s*-\s*([0-9½.]+))?.*", f)
    if m:
        parts = [p for p in m.groups() if p is not None]
        slots = [MORNING, AFTERNOON, NIGHT] if len(parts) == 3 else [MORNING, NOON, EVENING, NIGHT]
        return [s for s, p in zip(slots, parts) if p not in ("0", "0.0")] or [MORNING]
    if re.search(r"\b(qid|qds|four times|4 times)\b", f):
        return ["08:00", "12:00", "16:00", "20:00"]
    if re.search(r"\b(tds|tid|thrice|three times|3 times)\b", f):
        return [MORNING, AFTERNOON, "20:00"]
    if re.search(r"\b(bd|bid|twice|two times|2 times|every 12)\b", f):
        return [MORNING, "20:00"]
    if re.search(r"\b(hs|bedtime|at night|night)\b", f):
        return [NIGHT]
    return [MORNING]   # once a day / daily / OD / anything else: morning, the family can change it


def parse_duration(text: str | None) -> timedelta | None:
    m = re.search(r"(\d+)\s*(day|week|month)", (text or "").lower())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    return timedelta(days=n * {"day": 1, "week": 7, "month": 30}[unit])


def clean_times(times: list[str]) -> list[str]:
    out = []
    for t in times or []:
        m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", t or "")
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ValueError("Times must look like 08:00")
        out.append(f"{int(m.group(1)):02d}:{m.group(2)}")
    out = sorted(set(out))
    if not out or len(out) > 8:
        raise ValueError("Give between 1 and 8 dose times")
    return out


def _active_on(r: MedicineReminder, day: date) -> bool:
    return r.active and r.start_date <= day and (r.end_date is None or r.end_date >= day)


def doses_today(db: Session, c: Citizen, now: datetime | None = None) -> list[dict]:
    now = now or now_ist()
    day = now.date()
    rems = [r for r in db.query(MedicineReminder).filter(MedicineReminder.citizen_id == c.id,
                                                         MedicineReminder.active.is_(True)) if _active_on(r, day)]
    if not rems:
        return []
    marks = {(d.reminder_id, d.slot): d for d in db.query(MedicineDose).filter(
        MedicineDose.reminder_id.in_([r.id for r in rems]), MedicineDose.day == day)}
    out = []
    for r in rems:
        for slot in r.times.split(","):
            at = datetime.combine(day, datetime.strptime(slot, "%H:%M").time())
            mark = marks.get((r.id, slot))
            if mark:
                status = mark.status
            elif now < at:
                status = "upcoming"
            elif now - at <= MISSED_AFTER:
                status = "due"
            else:
                status = "missed"
            out.append({"reminder_id": r.id, "medicine": r.medicine_name, "dose": r.dose,
                        "instructions": r.instructions, "slot": slot, "status": status})
    return sorted(out, key=lambda x: (x["slot"], x["medicine"]))


def reminder_row(r: MedicineReminder) -> dict:
    return {"id": r.id, "medicine": r.medicine_name, "dose": r.dose, "times": r.times.split(","),
            "instructions": r.instructions, "start_date": r.start_date.isoformat(),
            "end_date": r.end_date.isoformat() if r.end_date else None,
            "from_prescription": bool(r.prescription_item_id)}


def suggestions(db: Session, c: Citizen, today: date | None = None) -> list[dict]:
    """Medicines from recent prescriptions that have no reminder yet."""
    today = today or today_ist()
    have = {r.prescription_item_id for r in db.query(MedicineReminder.prescription_item_id).filter(
        MedicineReminder.citizen_id == c.id, MedicineReminder.active.is_(True)) if r.prescription_item_id}
    since = datetime.combine(today - timedelta(days=180), datetime.min.time())
    out = []
    for p in (db.query(Prescription).filter(Prescription.citizen_id == c.id, Prescription.prescription_date >= since,
                                          Prescription.import_batch_id.is_(None))
              .order_by(Prescription.prescription_date.desc())):
        start = p.prescription_date.date()
        for it in p.items:
            if it.id in have:
                continue
            length = parse_duration(it.duration)
            end = start + length if length else None
            if end and end < today:
                continue
            times = parse_frequency(it.frequency)
            if times is None:
                continue
            out.append({"prescription_item_id": it.id, "medicine": it.medicine_name, "dose": it.dosage,
                        "frequency": it.frequency, "times": times, "instructions": it.instructions,
                        "end_date": end.isoformat() if end else None,
                        "prescribed_on": start.isoformat()})
    return out


# ------------------------------------------------------------------ notifications
def _notify_once(db: Session, key: str, user_id: str, title: str, message: str, category: str) -> bool:
    if db.get(CareNotice, key):
        return False
    # Two requests can get here at once (Home loads several lists together): only one may send it.
    try:
        with db.begin_nested():
            db.add(CareNotice(key=key))
            db.flush()
    except IntegrityError:
        return False
    db.add(Notification(user_id=user_id, title=title, message=message, category=category))
    return True


def refresh_notices(db: Session, user: User) -> int:
    """Make any vaccine or missed-dose notifications that are now due for this person
    (about themselves and everyone they look after). Cheap; safe to call often."""
    if not user or user.user_type != "citizen":
        return 0
    me = db.query(Citizen).filter(Citizen.user_id == user.id).first()
    if not me:
        return 0
    made = 0
    now = now_ist()
    for c, rel in cared_for(db, me):
        who = "You" if c.id == me.id else c.first_name
        plan = vaccine_plan(db, c, now.date()) or []
        for v in plan:
            if v["status"] == "soon" and v["days"] <= VACCINE_NOTICE_DAYS:
                phase, title = "soon", f"{who}: {v['vaccine']} vaccine due in {v['days']} day{'s' if v['days'] != 1 else ''}"
            elif v["status"] == "due":
                phase, title = "due", f"{who}: {v['vaccine']} vaccine is due now"
            elif v["status"] == "overdue":
                phase, title = "overdue", f"{who}: {v['vaccine']} vaccine is overdue"
            else:
                continue
            made += _notify_once(
                db, f"vax:{user.id}:{c.id}:{v['code']}:{phase}", user.id, title,
                f"Due on {datetime.fromisoformat(v['due_date']).strftime('%d %b %Y')}. Take the vaccination card to "
                "your health centre or hospital, then mark it as given on the Family page.", "vaccine")
        for d in doses_today(db, c, now):
            if d["status"] != "missed":
                continue
            rem = db.get(MedicineReminder, d["reminder_id"])
            slot_at = datetime.combine(now.date(), datetime.strptime(d["slot"], "%H:%M").time())
            if rem.created_date and rem.created_date + timedelta(hours=5, minutes=30) > slot_at:
                continue   # the reminder was set up after this dose time
            made += _notify_once(
                db, f"med:{user.id}:{c.id}:{d['reminder_id']}:{now.date().isoformat()}:{d['slot']}", user.id,
                f"{who}: {d['medicine']} ({d['slot']}) not marked as taken",
                "Check that the dose was taken, then mark it on the Family page.", "medicine")
    from . import refills
    made += refills.notices(db, me, user.id, now.date())
    if made:
        try:
            db.commit()
        except IntegrityError:   # the other request sent the same notices first
            db.rollback()
            return 0
    return made
