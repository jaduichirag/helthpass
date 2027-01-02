"""The whole activity log, for admin and government: every entry, read day by day, hour by hour,
person by person, sign-in by sign-in and hospital by hospital. Nothing is ever cut off: the
list pages through all of it. Government reads the same views, with patients shown by initials
and CareMyBit ID only."""
from __future__ import annotations

import csv
import io
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CurrentUser, actor_names, require_roles
from ..models import AuditLog, Citizen, Hospital

router = APIRouter(prefix="/api/v1/admin/logs", tags=["logs"])
Readers = require_roles("admin", "government")
SESSION_GAP = timedelta(minutes=30)   # older entries (before sign-in ids) are grouped by this gap
MAX_CSV = 50_000


def iso(dt: datetime) -> str:
    """Stored as UTC; written with a Z so browsers show it in their own time."""
    return dt.replace(tzinfo=None).isoformat() + "Z"


def _local(dt: datetime, tz: int) -> datetime:
    """Stored in UTC; tz is the browser's offset in minutes east of UTC (India: 330)."""
    return dt + timedelta(minutes=tz)


def _utc_range(day: date, tz: int, hour: int | None = None) -> tuple[datetime, datetime]:
    start = datetime.combine(day, datetime.min.time()) - timedelta(minutes=tz)
    if hour is None:
        return start, start + timedelta(days=1)
    start += timedelta(hours=hour)
    return start, start + timedelta(hours=1)


def _old_session(key: str) -> tuple[datetime, datetime] | None:
    m = re.fullmatch(r"t(\d+)-(\d+)", key or "")
    if not m:
        return None
    return datetime.utcfromtimestamp(int(m[1])), datetime.utcfromtimestamp(int(m[2]))


def _filtered(db: Session, *, day: date | None, hour: int | None, start: date | None, end: date | None, tz: int,
              user_id: str | None, hospital_id: str | None, session_id: str | None, role: str | None,
              q: str | None, patient_id: str | None):
    qy = db.query(AuditLog)
    if day:
        a, b = _utc_range(day, tz, hour)
        qy = qy.filter(AuditLog.created_date >= a, AuditLog.created_date < b)
    else:
        if start:
            qy = qy.filter(AuditLog.created_date >= _utc_range(start, tz)[0])
        if end:
            qy = qy.filter(AuditLog.created_date < _utc_range(end, tz)[1])
    if user_id:
        qy = qy.filter(AuditLog.user_id == user_id)
    if hospital_id:
        qy = qy.filter(AuditLog.hospital_id == hospital_id)
    if patient_id:
        qy = qy.filter(AuditLog.target_citizen_id == patient_id)
    if session_id:
        old = _old_session(session_id)
        if old:   # an older sign-in without an id: this person's entries in that time span
            qy = qy.filter(AuditLog.session_id.is_(None), AuditLog.created_date >= old[0],
                           AuditLog.created_date <= old[1])
        else:
            qy = qy.filter(AuditLog.session_id == session_id)
    if role:
        qy = qy.filter(AuditLog.actor_role == role)
    if q:
        qy = qy.filter(AuditLog.action.ilike(f"%{q.strip()}%"))
    return qy


def _filters(day: date | None = None, hour: int | None = Query(None, ge=0, le=23), start: date | None = None,
             end: date | None = None, tz: int = Query(330, ge=-720, le=840), user_id: str | None = None,
             hospital_id: str | None = None, session_id: str | None = None, role: str | None = None,
             q: str | None = None, patient_id: str | None = None) -> dict:
    return dict(day=day, hour=hour, start=start, end=end, tz=tz, user_id=user_id, hospital_id=hospital_id,
                session_id=session_id, role=role, q=q, patient_id=patient_id)


def device(ua: str | None) -> str | None:
    """"Chrome on Android" from a browser's user-agent."""
    if not ua:
        return None
    os_ = next((n for k, n in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"),
                                ("Mac OS", "Mac"), ("CrOS", "ChromeOS"), ("Linux", "Linux")) if k in ua), None)
    br = next((n for k, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"),
                               ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if k in ua), None)
    if not (os_ or br):
        return ua[:40]
    return f"{br or 'Browser'} on {os_}" if os_ else br


def _patients(db: Session, ids: set, masked: bool) -> dict:
    out = {}
    for cid in ids:
        c = db.get(Citizen, cid)
        if not c:
            continue
        if masked:
            out[cid] = f"{(c.first_name or '?')[:1]}.{(c.last_name or '')[:1] + '.' if c.last_name else ''} · {c.healthpass_id or ''}".strip(" ·")
        else:
            out[cid] = f"{c.first_name} {c.last_name or ''}".strip()
    return out


def _hospitals(db: Session, ids: set) -> dict:
    return {h.id: h.hospital_name for h in db.query(Hospital).filter(Hospital.id.in_(ids))} if ids else {}


def _rows(db: Session, logs: list[AuditLog], masked: bool) -> list[dict]:
    names = actor_names(db, logs)
    pts = _patients(db, {l.target_citizen_id for l in logs if l.target_citizen_id}, masked)
    hs = _hospitals(db, {l.hospital_id for l in logs if l.hospital_id})
    return [{"id": l.id, "at": iso(l.created_date), "user_id": l.user_id, "actor": names.get(l.user_id),
             "role": l.actor_role, "action": l.action, "patient_id": l.target_citizen_id,
             "patient": pts.get(l.target_citizen_id), "hospital_id": l.hospital_id, "hospital": hs.get(l.hospital_id),
             "ip": l.ip_address, "device": device(l.device_info), "session_id": l.session_id} for l in logs]


@router.get("")
def entries(f: dict = Depends(_filters), offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
            current: CurrentUser = Depends(Readers), db: Session = Depends(get_db)):
    """Every matching entry, newest first, a page at a time, with the total."""
    qy = _filtered(db, **f)
    total = qy.count()
    logs = qy.order_by(AuditLog.created_date.desc(), AuditLog.id).offset(offset).limit(limit).all()
    return {"total": total, "offset": offset, "items": _rows(db, logs, current.role == "government"),
            "masked": current.role == "government"}


@router.get("/days")
def days(f: dict = Depends(_filters), current: CurrentUser = Depends(Readers), db: Session = Depends(get_db)):
    """Entries per day (the browser's days). Default: the last 35 days."""
    tz = f["tz"]
    if not f["start"] and not f["end"] and not f["day"]:
        f["start"] = (datetime.utcnow() + timedelta(minutes=tz)).date() - timedelta(days=34)
    qy = _filtered(db, **{**f, "day": None, "hour": None}).with_entities(AuditLog.created_date)
    c = Counter(_local(dt.replace(tzinfo=None), tz).date().isoformat() for (dt,) in qy)
    return [{"day": d, "count": n} for d, n in sorted(c.items(), reverse=True)]


@router.get("/hours")
def hours(f: dict = Depends(_filters), current: CurrentUser = Depends(Readers), db: Session = Depends(get_db)):
    """Entries per hour of one day: always 24 rows."""
    if not f["day"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a day")
    qy = _filtered(db, **{**f, "hour": None}).with_entities(AuditLog.created_date)
    c = Counter(_local(dt.replace(tzinfo=None), f["tz"]).hour for (dt,) in qy)
    return [{"hour": h, "count": c.get(h, 0)} for h in range(24)]


@router.get("/people")
def people(f: dict = Depends(_filters), search: str | None = None, current: CurrentUser = Depends(Readers),
           db: Session = Depends(get_db)):
    """Who did things, most active first, with a count and their last entry."""
    qy = (_filtered(db, **{**f, "user_id": None}).filter(AuditLog.user_id.isnot(None))
          .with_entities(AuditLog.user_id, func.max(AuditLog.actor_role), func.count(AuditLog.id),
                         func.max(AuditLog.created_date))
          .group_by(AuditLog.user_id).order_by(func.count(AuditLog.id).desc()).limit(2000).all())
    from types import SimpleNamespace
    names = actor_names(db, [SimpleNamespace(user_id=u) for u, *_ in qy])
    s = (search or "").strip().lower()
    out = [{"user_id": u, "name": names.get(u) or "Unknown", "role": r, "count": n, "last": iso(last)}
           for u, r, n, last in qy]
    if s:
        out = [p for p in out if s in p["name"].lower() or s in (p["role"] or "")]
    if current.role == "government":
        # Patients are people too: government sees them by initials, like everywhere else.
        for p in out:
            if p["role"] == "citizen":
                c = db.query(Citizen).filter(Citizen.user_id == p["user_id"]).first()
                if c:
                    p["name"] = _patients(db, {c.id}, True)[c.id]
    return out[:200]


@router.get("/sessions")
def sessions(f: dict = Depends(_filters), current: CurrentUser = Depends(Readers), db: Session = Depends(get_db)):
    """One person's sign-ins: when, from which device, how many actions. Entries from before sign-in ids
    are grouped by device and a 30-minute gap."""
    if not f["user_id"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a person")
    logs = (_filtered(db, **{**f, "session_id": None}).order_by(AuditLog.created_date)
            .with_entities(AuditLog.session_id, AuditLog.created_date, AuditLog.ip_address, AuditLog.device_info,
                           AuditLog.action).limit(20000).all())
    groups: dict = defaultdict(list)
    open_old: dict = {}
    for sid, at, ip, ua, action in logs:
        if sid:
            groups[sid].append((at.replace(tzinfo=None), ip, ua, action))
            continue
        k = (ip, ua)
        at = at.replace(tzinfo=None)
        cur = open_old.get(k)
        if cur and at - groups[cur][-1][0] <= SESSION_GAP and action != "auth.login":
            groups[cur].append((at, ip, ua, action))
        else:
            cur = f"old:{at.isoformat()}:{ip}:{ua}"
            open_old[k] = cur
            groups[cur].append((at, ip, ua, action))
    out = []
    for key, items in groups.items():
        first, last = items[0][0], items[-1][0]
        from calendar import timegm
        sid = key if not key.startswith("old:") else f"t{timegm(first.timetuple())}-{timegm(last.timetuple()) + 1}"
        out.append({"session_id": sid, "start": first.isoformat() + "Z", "end": iso(last),
                    "count": len(items), "ip": items[0][1], "device": device(items[0][2]),
                    "signed_in": any(a == "auth.login" for *_, a in items),
                    "signed_out": any(a == "auth.logout" for *_, a in items), "exact": not key.startswith("old:")})
    out.sort(key=lambda s: s["start"], reverse=True)
    return out[:300]


@router.get("/hospitals")
def hospitals(f: dict = Depends(_filters), current: CurrentUser = Depends(Readers), db: Session = Depends(get_db)):
    """Entries per hospital (what its staff did), with how many staff were active."""
    qy = (_filtered(db, **{**f, "hospital_id": None}).filter(AuditLog.hospital_id.isnot(None))
          .with_entities(AuditLog.hospital_id, func.count(AuditLog.id), func.count(func.distinct(AuditLog.user_id)),
                         func.max(AuditLog.created_date))
          .group_by(AuditLog.hospital_id).order_by(func.count(AuditLog.id).desc()).all())
    hs = _hospitals(db, {h for h, *_ in qy})
    return [{"hospital_id": h, "name": hs.get(h) or "Unknown hospital", "count": n, "staff": s,
             "last": iso(last)} for h, n, s, last in qy]


@router.get(".csv")
def export(f: dict = Depends(_filters), current: CurrentUser = Depends(Readers), db: Session = Depends(get_db)):
    """The matching entries as a spreadsheet (up to 50,000 rows a file)."""
    logs = _filtered(db, **f).order_by(AuditLog.created_date.desc()).limit(MAX_CSV).all()
    rows = _rows(db, logs, current.role == "government")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Time (UTC)", "Person", "Role", "Action", "Patient", "Hospital", "Device", "IP", "Sign-in"])
    for r in rows:
        w.writerow([r["at"], r["actor"] or "", r["role"] or "", r["action"], r["patient"] or "", r["hospital"] or "",
                    r["device"] or "", r["ip"] or "", r["session_id"] or ""])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="caremybit-activity.csv"'})
