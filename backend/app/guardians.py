"""Looking after family members who have no phone (children, elders).

Rules
- Under 14: only the guardian uses the account. OTPs go to the guardian.
- 14 to 17: the guardian may add the child's own mobile. The child can then log
  in and see their records, and OTPs go to the child. The guardian still looks
  after everything, and the child cannot leave.
- 18 and over with their own phone: the account is fully theirs. The guardian
  can no longer open it. The person chooses to stay connected (as an ordinary
  family connection, sharing what they choose) or to leave.
- 18 and over without a phone (an elder, or an adult who never had one): the
  guardian keeps looking after them until they add their own phone.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from .models import Citizen, Guardianship, User

OWN_PHONE_AGE = 14
ADULT_AGE = 18
MAX_DEPENDENTS = 10


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def age(dob: date | None) -> int | None:
    if not dob:
        return None
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def has_phone(db: Session, citizen: Citizen) -> bool:
    user = db.get(User, citizen.user_id)
    return bool(user and user.mobile_number)


def is_adult(citizen: Citizen) -> bool:
    a = age(citizen.dob)
    # No date of birth on file: treat as an adult, so nobody is held under
    # someone else's control by mistake.
    return a is None or a >= ADULT_AGE


def can_manage(db: Session, g: Guardianship | None) -> bool:
    """Whether the guardian may still open and manage the ward's account."""
    if not g or g.status != "active":
        return False
    ward = db.get(Citizen, g.ward_citizen_id)
    if not ward:
        return False
    return not (is_adult(ward) and has_phone(db, ward))


def needs_choice(db: Session, g: Guardianship) -> bool:
    """The ward is grown up with their own phone and has not chosen stay or leave yet."""
    if g.status != "active":
        return False
    ward = db.get(Citizen, g.ward_citizen_id)
    return bool(ward and is_adult(ward) and has_phone(db, ward))


def stage(db: Session, g: Guardianship) -> str:
    ward = db.get(Citizen, g.ward_citizen_id)
    if g.status != "active":
        return "ended"
    if needs_choice(db, g):
        return "grown_up"          # waiting for the person to choose stay or leave
    if has_phone(db, ward):
        return "own_phone"         # 14-17 with their own login, still looked after
    return "looked_after"


def active_for_ward(db: Session, ward_citizen_id: str) -> list[Guardianship]:
    return (db.query(Guardianship)
            .filter(Guardianship.ward_citizen_id == ward_citizen_id, Guardianship.status == "active")
            .order_by(Guardianship.created_date).all())


def managing(db: Session, guardian_user_id: str, ward_user_id: str) -> Guardianship | None:
    """The active guardianship that lets `guardian_user_id` act for `ward_user_id`."""
    guardian = db.query(Citizen).filter(Citizen.user_id == guardian_user_id).first()
    ward = db.query(Citizen).filter(Citizen.user_id == ward_user_id).first()
    if not guardian or not ward:
        return None
    g = (db.query(Guardianship)
         .filter(Guardianship.guardian_citizen_id == guardian.id, Guardianship.ward_citizen_id == ward.id,
                 Guardianship.status == "active").first())
    return g if can_manage(db, g) else None


def contact_mobile(db: Session, citizen: Citizen) -> str | None:
    """Where an OTP for this person goes: their own phone, else the guardian's."""
    user = db.get(User, citizen.user_id)
    if user and user.mobile_number:
        return user.mobile_number
    for g in active_for_ward(db, citizen.id):
        guardian = db.get(Citizen, g.guardian_citizen_id)
        gu = db.get(User, guardian.user_id) if guardian else None
        if gu and gu.mobile_number and gu.status != "suspended":
            return gu.mobile_number
    return None


def mask(mobile: str | None) -> str | None:
    if not mobile:
        return None
    return mobile[:2] + "·" * max(0, len(mobile) - 4) + mobile[-2:]


def end(g: Guardianship, reason: str) -> None:
    g.status = "ended"
    g.ended_reason = reason
    g.ended_date = now()


# What the ward is to the guardian ("Son") -> what the guardian is to the ward.
_INVERSE = {
    "Son": "Parent", "Daughter": "Parent", "Father": "Child", "Mother": "Child",
    "Grandfather": "Grandchild", "Grandmother": "Grandchild", "Husband": "Wife", "Wife": "Husband",
    "Brother": "Sibling", "Sister": "Sibling", "Guardian": "Ward",
}
_GENDERED = {
    ("Parent", "Male"): "Father", ("Parent", "Female"): "Mother",
    ("Child", "Male"): "Son", ("Child", "Female"): "Daughter",
    ("Grandchild", "Male"): "Grandson", ("Grandchild", "Female"): "Granddaughter",
    ("Sibling", "Male"): "Brother", ("Sibling", "Female"): "Sister",
}


def inverse(relationship: str, gender_of_other: str | None) -> str:
    """How person B relates to A, given what A is to B."""
    base = _INVERSE.get(relationship, "Family member")
    return _GENDERED.get((base, gender_of_other or ""), base)
