"""Lab trends: each test's values across a person's reports, and which way they are moving."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import labguide
from .models import Citizen, Hospital, LabResult, Report


def _unit(u: str | None) -> str:
    return (u or "").lower().replace("µ", "u").replace(" ", "")


def _off(v: float, lo: float | None, hi: float | None) -> float:
    """How far a value is outside its range, as a share of the range's edge (0 inside it)."""
    if hi is not None and v > hi:
        return (v - hi) / (abs(hi) or 1)
    if lo is not None and v < lo:
        return (lo - v) / (abs(lo) or 1)
    return 0.0


def points(db: Session, c: Citizen) -> dict[str, list[dict]]:
    """Every numeric result of this person, by test, oldest first."""
    rows = (db.query(LabResult, Report).join(Report, Report.id == LabResult.report_id)
            .filter(LabResult.citizen_id == c.id).order_by(Report.report_date, LabResult.sort).all())
    names = {}
    out: dict[str, list[dict]] = {}
    for x, r in rows:
        e = labguide.explain(x.test_name, x.value, x.unit, x.ref_low, x.ref_high, c.gender)
        v = labguide.number(x.value)
        if v is None:
            continue
        if r.hospital_id not in names:
            h = db.get(Hospital, r.hospital_id) if r.hospital_id else None
            names[r.hospital_id] = h.hospital_name if h else None
        out.setdefault(e["key"], []).append({
            "report_id": r.id, "date": r.report_date.date().isoformat(), "test": x.test_name, "value": v, "shown": x.value,
            "unit": e["unit"], "low": e["low"], "high": e["high"], "status": e["status"], "hospital": names[r.hospital_id]})
    # Keep only values in the same unit as the latest one: a value in mmol/L can't sit on a mg/dL chart.
    for k, pts in out.items():
        u = _unit(pts[-1]["unit"])
        out[k] = [p for p in pts if not u or not _unit(p["unit"]) or _unit(p["unit"]) == u]
    return out


def trend(pts: list[dict]) -> dict | None:
    """Which way a test is moving, from its first value to its latest, judged against the latest range."""
    if len(pts) < 2:
        return None
    first, last = pts[0], pts[-1]
    lo, hi = last["low"], last["high"]
    out = {"from": first["shown"], "from_date": first["date"], "to": last["shown"], "count": len(pts)}
    change = (last["value"] - first["value"]) / (abs(first["value"]) or 1)
    out["change"] = "up" if change > 0.03 else "down" if change < -0.03 else "same"
    if lo is None and hi is None:
        out["direction"] = out["change"] if out["change"] != "same" else "same"
        return out
    d0, d1 = _off(first["value"], lo, hi), _off(last["value"], lo, hi)
    if d1 == 0 and d0 > 0:
        out["direction"] = "back"
    elif d1 == 0 and all(_off(p["value"], lo, hi) == 0 for p in pts):
        out["direction"] = "steady"
    elif d1 < d0 * 0.9:
        out["direction"] = "toward"
    elif d1 > d0 * 1.1 and d1 > 0:
        out["direction"] = "away"
    else:
        out["direction"] = "same"
    return out


def attach(series: dict[str, list[dict]], report_id: str, results: list[dict]) -> list[dict]:
    """Add each result's earlier values (up to this report) and its trend, for the report view."""
    for e in results:
        pts = series.get(e["key"]) or []
        upto = []
        for p in pts:
            upto.append(p)
            if p["report_id"] == report_id:
                break
        else:
            upto = []
        e["history"] = [{"date": p["date"], "value": p["value"]} for p in upto[-8:]] if len(upto) > 1 else None
        e["trend"] = trend(upto[-8:]) if len(upto) > 1 else None
    return results


def overview(db: Session, c: Citizen) -> list[dict]:
    """Every test with at least two values, most worrying first."""
    out = []
    for k, pts in points(db, c).items():
        if len(pts) < 2:
            continue
        last = pts[-1]
        out.append({"key": k, "test": last["test"], "unit": last["unit"], "low": last["low"], "high": last["high"],
                    "status": last["status"], "latest": last["shown"], "latest_date": last["date"],
                    "what": labguide.explain(last["test"], last["shown"], last["unit"], last["low"], last["high"], c.gender)["what"],
                    "trend": trend(pts), "points": pts[-12:]})
    rank = {"high": 0, "low": 0, "slightly_high": 1, "slightly_low": 1, "normal": 2, "unknown": 3}
    out.sort(key=lambda x: (rank.get(x["status"], 3), -len(x["points"]), x["test"]))
    return out
