"""Lab report explainer and medicine refill reminders."""
from datetime import timedelta

from app import labguide, refills


def test_labguide_reads_results():
    hb = labguide.explain("Haemoglobin", "10.2", "g/dL", None, None, "female")
    assert hb["status"] == "low" and hb["range_from"] == "usual" and "anaemia" in hb["meaning"].lower()
    s = labguide.explain("Fasting Blood Sugar", "104", "mg/dL", None, None, None)
    assert s["status"] == "slightly_high" and "prediabetes" in s["meaning"]
    lab = labguide.explain("TSH", "3.1", "µIU/mL", 0.5, 5.0, None)
    assert lab["status"] == "normal" and lab["range_from"] == "lab"
    odd = labguide.explain("Some rare marker", "12", "U", None, None, None)
    assert odd["status"] == "unknown" and not odd["known"]
    hdl = labguide.explain("HDL Cholesterol", "62", "mg/dL", None, None, "male")
    assert hdl["status"] == "normal" and hdl["high"] is None


def test_course_lengths():
    assert refills.course("30 days") == (30, False)
    assert refills.course("1 month") == (30, False)
    assert refills.course("x 2 wks") == (14, False)
    assert refills.course("Continue")[1] is True
    assert refills.course("5 days") == (5, False)


def test_report_with_results_is_explained(client, city, ravi, ravi_id):
    r = client.post("/api/v1/hospitals/reports", json={"citizen_id": ravi_id, "report_type": "Lipid profile", "results": [
        {"test": "Total Cholesterol", "value": "232", "unit": "mg/dL"},
        {"test": "HDL Cholesterol", "value": "48", "unit": "mg/dL"},
        {"test": "Triglycerides", "value": "120", "unit": "mg/dL", "low": 0, "high": 150}]}, headers=city)
    assert r.status_code == 200, r.text
    tl = client.get("/api/v1/citizens/timeline", headers=ravi).json()
    e = next(x for x in tl if x["kind"] == "report" and x["ref_id"] == r.json()["id"])
    assert e["description"] == "1 of 3 results outside the usual range"
    assert [x["status"] for x in e["results"]] == ["high", "normal", "normal"]
    assert e["results"][0]["meaning"]
    assert client.get("/api/v1/hospitals/lab-tests", headers=city).status_code == 200


def test_refill_reminder_then_refilled_then_stopped(client, city, ravi, ravi_id):
    rx = client.post("/api/v1/hospitals/prescriptions", json={"citizen_id": ravi_id, "diagnosis": "High BP", "items": [
        {"medicine_name": "Amlodipine 5 mg", "dosage": "1 tablet", "frequency": "Once a day", "duration": "30 days"},
        {"medicine_name": "Cetirizine 10 mg", "dosage": "1 tablet", "frequency": "At night", "duration": "5 days"}]},
        headers=city)
    assert rx.status_code == 200, rx.text
    from app.database import SessionLocal
    from app.models import Citizen, Notification, Prescription
    db = SessionLocal()
    p = db.get(Prescription, rx.json()["id"])
    p.prescription_date = p.prescription_date - timedelta(days=28)   # given 28 days ago: 2 days left
    db.commit()
    try:
        rows = client.get("/api/v1/citizens/refills", headers=ravi).json()
        amlo = next(x for x in rows if x["medicine"] == "Amlodipine 5 mg")
        assert amlo["days_left"] == 2 and amlo["relation"] == "You"
        assert not [x for x in rows if x["medicine"].startswith("Cetirizine")]   # short course: no refill
        me = db.query(Citizen).filter(Citizen.id == ravi_id).first()
        from app import familycare
        familycare.refresh_notices(db, me.user)
        familycare.refresh_notices(db, me.user)
        assert db.query(Notification).filter(Notification.user_id == me.user_id,
                                             Notification.title.like("%Amlodipine 5 mg: 2 days left%")).count() == 1
        ok = client.post(f"/api/v1/citizens/refills/{amlo['item_id']}", json={"action": "refilled"}, headers=ravi)
        assert ok.status_code == 200 and ok.json()["until"]
        assert not [x for x in client.get("/api/v1/citizens/refills", headers=ravi).json() if x["item_id"] == amlo["item_id"]]
        ok = client.post(f"/api/v1/citizens/refills/{amlo['item_id']}", json={"action": "stopped"}, headers=ravi)
        assert ok.json()["stopped"] is True
        assert client.post("/api/v1/citizens/refills/nope", json={"action": "stopped"}, headers=ravi).status_code == 404
    finally:
        db.close()


def test_notices_from_two_requests_at_once_do_not_fail(ravi_id):
    """Home loads several lists at once; each makes due notices. The second one must not error."""
    from app import familycare
    from app.database import SessionLocal
    from app.models import CareNotice, Citizen
    a, b = SessionLocal(), SessionLocal()
    try:
        me = a.get(Citizen, ravi_id)
        key = "test-race:" + ravi_id
        b.add(CareNotice(key=key)); b.commit()          # the other request got there first
        a.query(CareNotice).filter(CareNotice.key == key).count()
        assert familycare._notify_once(a, key + "x", me.user_id, "t", "m", "medicine") is True
        a.commit()
        # same key again, as if the check ran before the other request's insert was visible
        a.expire_all()
        orig = a.get
        a.get = lambda model, k: None if model is CareNotice else orig(model, k)
        assert familycare._notify_once(a, key, me.user_id, "t", "m", "medicine") is False
        a.commit()
    finally:
        a.close(); b.close()


def test_lab_trends_across_reports(client, city, ravi, ravi_id):
    from app import labtrends
    pts = [{"value": v, "shown": str(v), "date": d, "low": 4.0, "high": 5.6, "status": "x"} for v, d in
           ((6.6, "2026-01-01"), (6.2, "2026-05-01"), (5.9, "2026-09-01"))]
    assert labtrends.trend(pts)["direction"] == "toward" and labtrends.trend(pts)["change"] == "down"
    assert labtrends.trend(pts[:1]) is None
    back = [dict(pts[0]), dict(pts[0], value=5.2, shown="5.2")]
    assert labtrends.trend(back)["direction"] == "back"
    worse = [dict(pts[2]), dict(pts[0])]
    assert labtrends.trend(worse)["direction"] == "away"

    ids = []
    for v in ("25", "12"):   # same test under two names
        r = client.post("/api/v1/hospitals/reports", json={"citizen_id": ravi_id, "report_type": "Trend check", "results": [
            {"test": "Serum Ferritin" if v == "25" else "Ferritin", "value": v, "unit": "ng/mL", "low": 30, "high": 400}]}, headers=city)
        ids.append(r.json()["id"])
    d = client.get("/api/v1/citizens/lab-trends", headers=ravi).json()
    fe = next(x for x in d["tests"] if x["key"] == "ferritin")
    assert fe["latest"] == "12" and fe["trend"]["direction"] == "away" and len(fe["points"]) >= 2
    tl = client.get("/api/v1/citizens/timeline", headers=ravi).json()
    e = next(x for x in tl if x["kind"] == "report" and x["ref_id"] == ids[1])
    assert e["results"][0]["history"][-1]["value"] == 12.0 and e["results"][0]["trend"]
    assert client.get("/api/v1/citizens/lab-trends?person=nobody", headers=ravi).status_code == 404
