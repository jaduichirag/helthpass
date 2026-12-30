"""A hospital stay on the patient's Home: the bill so far while admitted, then the discharge card."""


def test_bill_while_admitted_then_discharge_card(client, city, ravi, ravi_id):
    adm = client.post("/api/v1/hospitals/admissions", json={"citizen_id": ravi_id, "reason": "Dengue fever",
                                                              "ward": "General Ward", "bed": "7"}, headers=city)
    assert adm.status_code == 200, adm.text
    aid = adm.json()["id"]
    try:
        row = next(x for x in client.get("/api/v1/citizens/admitted", headers=ravi).json() if x["id"] == aid)
        before = (row["bill"] or {}).get("total", 0)  # bills made earlier today by other tests
        bill = client.post("/api/v1/hospitals/billing/bills", json={"citizen_id": ravi_id, "items": [
            {"description": "General ward (per day)", "quantity": 2, "unit_price": 1500},
            {"description": "Blood tests", "unit_price": 1200}]}, headers=city)
        assert bill.status_code == 200, bill.text
        row = next(x for x in client.get("/api/v1/citizens/admitted", headers=ravi).json() if x["id"] == aid)
        assert row["bill"]["total"] - before == 4200 and row["bill"]["bills"] >= 1

        rx = client.post("/api/v1/hospitals/prescriptions", json={"citizen_id": ravi_id, "diagnosis": "Dengue", "items": [
            {"medicine_name": "Paracetamol 650", "dosage": "1 tablet", "frequency": "3 times a day", "duration": "5 days"}]},
            headers=city)
        assert rx.status_code == 200, rx.text
        d = client.put(f"/api/v1/hospitals/admissions/{aid}/discharge", json={
            "discharge_condition": "Improved", "discharge_summary": "Platelets back to normal.",
            "discharge_advice": "Drink plenty of fluids.", "warning_signs": "Bleeding gums\nSevere stomach pain",
            "follow_up_date": "2099-01-05"}, headers=city)
        assert d.status_code == 200, d.text
        assert not [x for x in client.get("/api/v1/citizens/admitted", headers=ravi).json() if x["id"] == aid]
        card = next(x for x in client.get("/api/v1/citizens/discharged", headers=ravi).json() if x["id"] == aid)
        assert card["relation"] == "You" and card["condition"] == "Improved"
        assert card["warning_signs"].startswith("Bleeding gums") and card["follow_up_in_days"] > 0
        assert card["medicines"][0]["name"] == "Paracetamol 650"
        assert card["bill"]["total"] - before == 4200
    finally:
        from app.database import SessionLocal
        from app.models import Admission
        db = SessionLocal()
        db.query(Admission).filter(Admission.id == aid).delete()
        db.commit(); db.close()
