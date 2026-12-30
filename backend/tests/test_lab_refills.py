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
