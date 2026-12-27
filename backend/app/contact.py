"""Changing a mobile number or email, and numbers that move to a new person.

Indian mobile operators give a number that has been switched off for a while to a
new customer. So one number can be on an old CareMyBit account and in a new person's
hand. The rules:

* One number belongs to one account. A change always needs an OTP sent to the new number.
* If the number is on another account that hasn't been used for RECENT_DAYS, the new
  holder can take it after the OTP: the old account keeps its ID, card and records but
  loses phone login. Its owner gets back in with an email code, or at a hospital desk
  or through support with their CareMyBit card.
* If that other account was used recently, only a hospital desk (after checking photo ID)
  or support can move the number.
* An account not used for STALE_DAYS asks for the date of birth at login, so a new
  holder of a recycled number cannot open the old owner's records.
"""
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import services
from .deps import write_audit
from .models import Citizen, Notification, User

RECENT_DAYS = 90
STALE_DAYS = 180


class TakeOverNeeded(HTTPException):
    """The number is on an old, unused account: ask the person to confirm it is their new SIM."""
    code = "take_over"

    def __init__(self, msg: str):
        super().__init__(status.HTTP_409_CONFLICT, msg)


def clean_mobile(m: str) -> str:
    digits = "".join(ch for ch in (m or "") if ch.isdigit())
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if len(digits) != 10 or digits[0] not in "6789":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a 10-digit Indian mobile number")
    return digits


def clean_optional_mobile(m: str | None) -> str | None:
    """For fields where a number is optional (staff, emergency contacts): blank means none."""
    if m is None or not str(m).strip():
        return None
    return clean_mobile(m)


def clean_email(e: str) -> str:
    e = (e or "").strip().lower()
    if len(e) > 254 or "@" not in e or "." not in e.split("@")[-1] or " " in e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a valid email address")
    return e


def _naive(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=None) if d and d.tzinfo else d


def last_active(u: User) -> datetime:
    return _naive(u.last_login) or _naive(u.created_date) or datetime(2000, 1, 1)


def _days_idle(u: User) -> float:
    return (datetime.now(timezone.utc).replace(tzinfo=None) - last_active(u)).total_seconds() / 86400


def used_recently(u: User) -> bool:
    return _days_idle(u) < RECENT_DAYS


def is_stale(u: User) -> bool:
    return _days_idle(u) >= STALE_DAYS


def holder_of(db: Session, mobile: str, not_user_id: str | None = None) -> User | None:
    q = db.query(User).filter(User.mobile_number == mobile)
    if not_user_id:
        q = q.filter(User.id != not_user_id)
    return q.first()


def check_number(db: Session, mobile: str, user_id: str | None, take_over: bool, desk: bool = False) -> User | None:
    """Returns the other account that holds the number (to release once the OTP is right),
    or None. Raises when the number cannot be used."""
    other = holder_of(db, mobile, user_id)
    if not other:
        return None
    if used_recently(other) and not desk:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "This number is already used by another CareMyBit account. If it is now your "
                            "number, a CareMyBit hospital reception or our support team can move it to you "
                            "after checking your ID.")
    if not take_over:
        raise TakeOverNeeded(
            "This number is on another CareMyBit account. If you got this number recently (a new SIM), "
            "confirm it and we will move the number to you. The other person keeps their ID and records.")
    return other


def release(db: Session, other: User, request: Request | None, by_user_id: str, how: str) -> None:
    """Take the number off the old account. Its records stay; its owner is told how to get back in."""
    other.mobile_number = None
    msg = ("Your mobile number was moved to a new CareMyBit account, because someone who now has that "
           "number confirmed it with an OTP. Your CareMyBit ID, card and records are safe. To add your new "
           "number: log in with your CareMyBit ID and a code sent to your email, or visit any CareMyBit "
           "hospital reception with your card and photo ID.")
    db.add(Notification(user_id=other.id, title="Your mobile number was moved", message=msg, category="security"))
    if other.email:
        services.email.send(other.email, "Your CareMyBit mobile number was moved", msg)
    write_audit(db, user_id=by_user_id, role=None, action=f"contact.number_released.{how}", request=request,
                target_citizen_id=_citizen_id(db, other.id))


def _citizen_id(db: Session, user_id: str) -> str | None:
    c = db.query(Citizen.id).filter(Citizen.user_id == user_id).first()
    return c[0] if c else None


def email_taken(db: Session, email: str, not_user_id: str) -> bool:
    return db.query(User).filter(func.lower(User.email) == email, User.id != not_user_id).first() is not None


def tell_old_number(db: Session, user: User, old: str | None, new: str) -> None:
    msg = f"Your CareMyBit mobile number was changed to one ending {new[-2:]}. If this wasn't you, contact a CareMyBit hospital or support."
    db.add(Notification(user_id=user.id, title="Mobile number changed", message=msg, category="security"))
    if old:
        print(f"[MOCK SMS] to ...{old[-4:]}: number changed notice")
    if user.email:
        services.email.send(user.email, "Your CareMyBit mobile number was changed", msg)
