"""Reports patients add themselves: self-reported, or sent to a hospital to confirm."""
from app.database import SessionLocal
from app.models import Document, Hospital
from tests.conftest import _login

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
MY = "/api/v1/my-reports"
AP = "/api/v1/hospitals/approvals"


def _add(client, h, title, day="2019-04-10", **extra):
    data = {"title": title, "report_date": day, "category": "Lab report", **extra}
    return client.post(MY, data=data, files={"file": ("old.pdf", PDF, "application/pdf")}, headers=h)


def _city_id():
    with SessionLocal() as db:
        return db.query(Hospital.id).filter(Hospital.hospital_name.like("City General%")).scalar()


def _timeline_doc(client, ravi, title):
    tl = client.get("/api/v1/citizens/timeline", headers=ravi).json()
    return next(e for e in tl if e["kind"] == "document" and title in e["title"])


def test_self_reported_without_a_hospital(client, ravi):
    r = _add(client, ravi, "Old sugar test (self)", hospital_name="Small clinic in my village")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "self" and r.json()["hospital_name"] == "Small clinic in my village"
    e = _timeline_doc(client, ravi, "Old sugar test (self)")
    assert e["patient_status"] == "self" and e["date"].startswith("2019-04-10")
    assert _add(client, ravi, "Future", day="2099-01-01").status_code == 400
    assert client.delete(f"{MY}/{r.json()['id']}", headers=ravi).json() == {"ok": True}


def test_sent_to_a_hospital_then_approved(client, ravi, city, ravi_id):
    found = client.get(f"{MY}/hospitals", params={"q": "City Gen"}, headers=ravi).json()
    assert found and found[0]["id"] == _city_id()
    doc = _add(client, ravi, "Thyroid 2018 (approve me)", day="2018-06-01", hospital_id=_city_id()).json()
    assert doc["status"] == "pending" and doc["hospital_name"].startswith("City General")

    # Waiting at City, not at Metro; the reviewer can open the file.
    assert client.get(f"{AP}/count", headers=city).json()["waiting"] >= 1
    waiting = client.get(AP, headers=city).json()
    item = next(x for x in waiting if x["id"] == doc["id"])
    assert item["patient"].startswith("Ravi") and item["date"] == "2018-06-01"
    assert client.get(f"{AP}/{doc['id']}/file", headers=city).content.startswith(b"%PDF")
    metro = _login(client, "metro@test.in", "Metro@12345")
    assert all(x["id"] != doc["id"] for x in client.get(AP, headers=metro).json())
    assert client.post(f"{AP}/{doc['id']}/approve", headers=metro).status_code == 404
    # A receptionist may not approve (not allowed by default).
    rec = _login(client, "reception@cityhospital.in", "Doctor@123")
    assert client.post(f"{AP}/{doc['id']}/approve", headers=rec).status_code == 403

    r = client.post(f"{AP}/{doc['id']}/approve", headers=city)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert client.post(f"{AP}/{doc['id']}/approve", headers=city).status_code == 409
    e = _timeline_doc(client, ravi, "Thyroid 2018")
    assert e["patient_status"] == "approved" and e["hospital"].startswith("City General")
    # Now the hospital's own record, and the patient can't delete it.
    docs = client.get("/api/v1/documents", params={"citizen_id": ravi_id}, headers=city).json()
    assert any(d["id"] == doc["id"] and d["patient_status"] == "approved" for d in docs)
    assert client.delete(f"{MY}/{doc['id']}", headers=ravi).status_code == 409
    notes = client.get("/api/v1/citizens/notifications", headers=ravi).json()
    notes = notes if isinstance(notes, list) else notes.get("items", [])
    assert any("confirmed your report" in n["title"] for n in notes)
    with SessionLocal() as db:
        d = db.get(Document, doc["id"])
        db.delete(d)
        db.commit()


def test_rejected_needs_a_reason_and_patient_keeps_it(client, ravi, city):
    a = _add(client, ravi, "Not from City A", hospital_id=_city_id()).json()
    b = _add(client, ravi, "Bulk B", hospital_id=_city_id()).json()
    c = _add(client, ravi, "Bulk C", hospital_id=_city_id()).json()
    assert client.post(f"{AP}/{a['id']}/reject", json={"reason": " "}, headers=city).status_code == 400
    r = client.post(f"{AP}/{a['id']}/reject", json={"reason": "Not our patient"}, headers=city)
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    e = _timeline_doc(client, ravi, "Not from City A")
    assert e["patient_status"] == "rejected" and e["review_reason"] == "Not our patient"
    mine = {x["id"]: x for x in client.get(MY, headers=ravi).json()}
    assert mine[a["id"]]["reason"] == "Not our patient"

    assert client.post(f"{AP}/approve-many", json={"ids": [b["id"], c["id"], a["id"]]}, headers=city).json() == {"approved": 2}
    done = client.get(AP, params={"show": "done"}, headers=city).json()
    assert {a["id"], b["id"], c["id"]} <= {x["id"] for x in done}
    for x in (a, b, c):
        with SessionLocal() as db:
            db.delete(db.get(Document, x["id"]))
            db.commit()


def test_hint_counts_any_record_from_the_hospital_near_the_date(client, ravi, city, ravi_id):
    """A report dated next to a prescription the hospital wrote shows that day as a hint."""
    from datetime import datetime
    from app.models import Prescription
    with SessionLocal() as db:
        rx = Prescription(citizen_id=ravi_id, hospital_id=_city_id(), prescription_number="RX-TEST-HINT-1",
                          prescription_date=datetime(2015, 3, 12, 10))
        db.add(rx)
        db.commit()
        rx_id = rx.id
    try:
        doc = _add(client, ravi, "Near a prescription", day="2015-03-01", hospital_id=_city_id()).json()
        item = next(x for x in client.get(AP, headers=city).json() if x["id"] == doc["id"])
        assert item["visits_near"] == ["2015-03-12"]
        far = _add(client, ravi, "Far from anything", day="2011-01-01", hospital_id=_city_id()).json()
        item = next(x for x in client.get(AP, headers=city).json() if x["id"] == far["id"])
        assert item["visits_near"] == []
    finally:
        with SessionLocal() as db:
            db.query(Document).filter(Document.title.in_(("Near a prescription", "Far from anything"))).delete()
            db.delete(db.get(Prescription, rx_id))
            db.commit()
