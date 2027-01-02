"""The whole activity log for admin and government: paging, days, hours, people, sign-ins, hospitals."""
from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.models import AuditLog
from tests.conftest import _login

L = "/api/v1/admin/logs"


def test_every_entry_pages_and_views(client, city):
    admin = _login(client, "admin@caremybit.in", "Admin@12345")
    # A sign-in id is kept on what happens in that sign-in.
    h = _login(client, "city.hospital@caremybit.in", "Hospital@123")
    client.get("/api/v1/hospitals/dashboard", headers=h)
    with SessionLocal() as db:
        last = db.query(AuditLog).filter(AuditLog.action == "auth.login").order_by(AuditLog.created_date.desc()).first()
        assert last.session_id
        sid, uid = last.session_id, last.user_id
        # Many old entries without an id, to show nothing stops at 300.
        t0 = (datetime.now(timezone.utc) - timedelta(days=3)).replace(hour=3, minute=0, second=0, microsecond=0)
        db.add_all([AuditLog(user_id=uid, actor_role="hospital_admin", action="patient.viewed",
                             ip_address="10.0.0.9", device_info="Mozilla/5.0 (Linux; Android 14) Chrome/120",
                             created_date=t0 + timedelta(minutes=i)) for i in range(320)])
        db.commit()

    page = client.get(L, params={"user_id": uid, "limit": 100}, headers=admin).json()
    assert page["total"] >= 321 and len(page["items"]) == 100
    rest = client.get(L, params={"user_id": uid, "limit": 500, "offset": 100}, headers=admin).json()
    assert len(rest["items"]) >= 221

    day = (t0 + timedelta(minutes=330)).date().isoformat()   # that day in India
    days = {d["day"]: d["count"] for d in client.get(f"{L}/days", headers=admin).json()}
    assert days.get(day, 0) >= 300
    hours = client.get(f"{L}/hours", params={"day": day}, headers=admin).json()
    assert len(hours) == 24 and sum(x["count"] for x in hours) >= 300
    busy = max(hours, key=lambda x: x["count"])["hour"]
    one_hour = client.get(L, params={"day": day, "hour": busy, "user_id": uid}, headers=admin).json()
    assert 0 < one_hour["total"] <= 60

    people = client.get(f"{L}/people", params={"search": "city general"}, headers=admin).json()
    assert any(p["user_id"] == uid for p in people)
    sess = client.get(f"{L}/sessions", params={"user_id": uid}, headers=admin).json()
    exact = next(s for s in sess if s["session_id"] == sid)
    assert exact["exact"] and exact["signed_in"]
    old = next(s for s in sess if not s["exact"] and s["count"] == 320)
    assert old["device"] == "Chrome on Android"
    in_old = client.get(L, params={"user_id": uid, "session_id": old["session_id"], "limit": 1}, headers=admin).json()
    assert in_old["total"] == 320
    in_sid = client.get(L, params={"session_id": sid}, headers=admin).json()
    assert {i["action"] for i in in_sid["items"]} >= {"auth.login"}

    hs = client.get(f"{L}/hospitals", headers=admin).json()
    assert any(x["name"].startswith("City General") for x in hs)
    csv_text = client.get(f"{L}.csv", params={"user_id": uid}, headers=admin).text
    assert csv_text.count("\n") >= 322 and "Chrome on Android" in csv_text

    with SessionLocal() as db:
        db.query(AuditLog).filter(AuditLog.ip_address == "10.0.0.9").delete()
        db.commit()


def test_government_reads_with_patients_masked_and_others_cannot(client, city, ravi, ravi_id):
    client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=city)
    gov = _login(client, "gov@caremybit.in", "Gov@12345")
    page = client.get(L, params={"patient_id": ravi_id, "limit": 20}, headers=gov).json()
    assert page["masked"] and page["items"]
    assert all("Ravi" not in (i["patient"] or "") and "CMB" in (i["patient"] or "") for i in page["items"])
    admin = _login(client, "admin@caremybit.in", "Admin@12345")
    full = client.get(L, params={"patient_id": ravi_id, "limit": 20}, headers=admin).json()
    assert any((i["patient"] or "").startswith("Ravi") for i in full["items"])
    assert client.get(L, headers=city).status_code == 403
    assert client.get(L, headers=ravi).status_code == 403
