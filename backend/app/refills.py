"""Medicine refill reminders: from each regular medicine's prescription date and duration,
when it runs out, so the patient (or the family member who looks after them) can buy more in time.

Short courses (an antibiotic for 5 days) are finished, not refilled, so only medicines given
for two weeks or more, or "continue" / "long term", get a reminder.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from . import familycare
from .models import Citizen, MedicineRefill, Prescription, PrescriptionItem

REMIND_DAYS = 5          # show this many days before it runs out
NOTIFY_DAYS = 3          # send a notification this many days before
GONE_DAYS = 10           # keep showing this long after it ran out (then the patient has clearly moved on)
LONG_COURSE = 14         # days; shorter courses are finished, not refilled
ONGOING_SUPPLY = 30      # "continue" with no length: assume a month's strip
ONGOING = ("continue", "ongoing", "long term", "long-term", "lifelong", "life long", "regular", "daily for life", "till further")

_UNITS = {"day": 1, "days": 1, "d": 1, "week": 7, "weeks": 7, "wk": 7, "wks": 7, "w": 7,
          "month": 30, "months": 30, "mon": 30, "mo": 30, "m": 30, "year": 365, "years": 365, "yr": 365}


def course(duration: str | None) -> tuple[int | None, bool]:
    """(days of supply, ongoing?) from a duration as doctors write it: "5 days", "1 month", "x 2 wks", "continue"."""
    d = (duration or "").lower().strip()
    if not d:
        return None, False
    ongoing = any(w in d for w in ONGOING)
    m = re.search(r"(\d+(?:\.\d+)?)\s*([a-z]+)", d)
    days = None
    if m and m.group(2) in _UNITS:
        days = int(float(m.group(1)) * _UNITS[m.group(2)])
    elif re.fullmatch(r"\d+", d):
        days = int(d)
    return days, ongoing


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def due(db: Session, me: Citizen, today: date | None = None) -> list[dict]:
    """Regular medicines (mine and my family's) that run out within a few days, or ran out recently."""
    today = today or familycare.today_ist()
    out = []
    for c, rel in familycare.cared_for(db, me):
        seen = set()
        rows = (db.query(PrescriptionItem, Prescription).join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
                .filter(Prescription.citizen_id == c.id, Prescription.prescription_date >= today - timedelta(days=400),
                        Prescription.import_batch_id.is_(None))  # old records never start a refill reminder
                .order_by(Prescription.prescription_date.desc()).all())
        for item, rx in rows:
            k = _key(item.medicine_name)
            if not k or k in seen:
                continue
            seen.add(k)  # the newest prescription of each medicine decides
            days, ongoing = course(item.duration)
            if not ongoing and (days is None or days < LONG_COURSE):
                continue
            supply = days or ONGOING_SUPPLY
            start = rx.prescription_date.date()
            mark = db.query(MedicineRefill).filter(MedicineRefill.prescription_item_id == item.id).first()
            if mark and mark.stopped:
                continue
            ends = _supply_end(db, item, rx, mark)
            left = (ends - today).days
            if left > REMIND_DAYS or left < -GONE_DAYS:
                continue
            out.append({"item_id": item.id, "citizen_id": c.id, "name": c.first_name, "relation": rel,
                        "medicine": item.medicine_name, "dosage": item.dosage, "frequency": item.frequency,
                        "duration": item.duration, "supply_days": supply, "runs_out": ends.isoformat(), "days_left": left,
                        "prescribed_on": start.isoformat(), "prescription_id": rx.id})
    out.sort(key=lambda x: x["days_left"])
    return out


def notices(db: Session, me: Citizen, user_id: str, today: date | None = None) -> int:
    """One notification per medicine and run-out date, a few days before. Safe to call often."""
    made = 0
    groups: dict[str, list[dict]] = {}
    for x in due(db, me, today):
        if x["days_left"] <= NOTIFY_DAYS:
            groups.setdefault(f"{x['citizen_id']}:{x['prescription_id']}:{x['runs_out']}", []).append(x)
    for key, meds in groups.items():
        x, many = meds[0], len(meds) > 1
        who = "Your" if x["relation"] == "You" else f"{x['name']}'s"
        n = x["days_left"]
        when = "ran out" if n < 0 else "last day today" if n == 0 else "1 day left" if n == 1 else f"{n} days left"
        what = ", ".join(m["medicine"] for m in meds) if many else x["medicine"]
        made += familycare._notify_once(
            db, f"refill:{user_id}:{key}", user_id, f"{who} {what}: {when}",
            "Buy more before it runs out, or mark it on Home if the doctor stopped it.", "medicine")
    return made


def _supply_end(db: Session, item: PrescriptionItem, rx: Prescription, mark: MedicineRefill | None) -> date:
    if mark and mark.until:
        return mark.until
    days, _ = course(item.duration)
    start = rx.prescription_date.date() if hasattr(rx.prescription_date, "date") else rx.prescription_date
    return start + timedelta(days=days or ONGOING_SUPPLY)


def answer(db: Session, me: Citizen, item_id: str, action: str, days: int | None) -> dict | None:
    """"refilled": bought more, so the next reminder comes when the new supply ends. "stopped": no more reminders."""
    item = db.get(PrescriptionItem, item_id)
    rx = db.get(Prescription, item.prescription_id) if item else None
    if not rx or not familycare.can_care(db, me, rx.citizen_id):
        return None
    mark = db.query(MedicineRefill).filter(MedicineRefill.prescription_item_id == item_id).first()
    if not mark:
        mark = MedicineRefill(citizen_id=rx.citizen_id, prescription_item_id=item_id)
        db.add(mark)
    if action == "stopped":
        mark.stopped = True
    else:
        supply = days or course(item.duration)[0] or ONGOING_SUPPLY
        mark.until = max(_supply_end(db, item, rx, mark), familycare.today_ist()) + timedelta(days=supply)
        mark.stopped = False
    mark.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return {"item_id": item_id, "stopped": mark.stopped, "until": mark.until.isoformat() if mark.until else None}
