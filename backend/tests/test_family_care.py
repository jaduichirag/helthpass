"""Family care: demo family, vaccination plan and reminders, family summary, medicine reminders."""
from datetime import date, datetime, timedelta

from app import familycare as fc
from app.database import SessionLocal
from app.models import Citizen, MedicineReminder, Notification, User

F = "/api/v1/family/care"


def _login(client, mobile):
    r = client.post("/api/v1/auth/login", json={"identifier": mobile, "otp": "123456"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _people(client, h):
    return {p["first_name"]: p for p in client.get(f"{F}/medicines", headers=h).json()["people"]}


def test_demo_family_is_there(client):
    h = _login(client, "9990000001")
    deps = {d["name"]: d for d in client.get("/api/v1/family/dependents", headers=h).json()}
    assert {"Aarav Patel", "Kamla Patel"} <= set(deps)
    assert deps["Aarav Patel"]["age"] == 9 and deps["Kamla Patel"]["age"] in (71, 72)


def test_vaccine_plan_for_the_demo_child(client):
    h = _login(client, "9990000001")
    kids = client.get(f"{F}/vaccines", headers=h).json()["children"]
    assert "Kamla" not in [k["first_name"] for k in kids] and "Ravi" not in [k["first_name"] for k in kids]  # adults: no schedule
    kids = [k for k in kids if k["first_name"] == "Aarav"]
    plan = {v["code"]: v for v in kids[0]["plan"]}
    assert plan["bcg"]["status"] == "done" and plan["dptb2"]["status"] == "done"
    assert plan["td10"]["status"] == "soon" and plan["td10"]["days"] == 6
    assert plan["je1"]["status"] == "optional" and "fipv3" not in plan   # born before 2023
    # a week before: the parent is told, once
    titles = [n["title"] for n in client.get("/api/v1/citizens/notifications", headers=h).json()]
    assert any("Aarav: Td (10 years) vaccine due in 6 days" == t for t in titles)
    client.get("/api/v1/citizens/notifications", headers=h)
    titles = [n["title"] for n in client.get("/api/v1/citizens/notifications", headers=h).json()]
    assert sum(1 for t in titles if t.startswith("Aarav: Td (10 years)")) == 1
    # mark it given: done, no more reminders, can't mark twice
    aarav = kids[0]["citizen_id"]
    assert client.post(f"{F}/vaccines", headers=h, json={"citizen_id": aarav, "code": "td10"}).status_code == 200
    plan = {v["code"]: v for v in next(k for k in client.get(f"{F}/vaccines", headers=h).json()["children"]
                                       if k["first_name"] == "Aarav")["plan"]}
    assert plan["td10"]["status"] == "done"
    assert client.post(f"{F}/vaccines", headers=h, json={"citizen_id": aarav, "code": "td10"}).status_code == 409
    # someone else can't touch Aarav
    m = _login(client, "9990000002")
    assert client.post(f"{F}/vaccines", headers=m, json={"citizen_id": aarav, "code": "td16"}).status_code == 404


def test_vaccine_status_rules():
    with SessionLocal() as db:
        baby = Citizen(id="t-baby", user_id="x", healthpass_id="T-1", first_name="Baby",
                       dob=date.today() - timedelta(weeks=7))
        plan = {v["code"]: v["status"] for v in fc.vaccine_plan(db, baby)}
        assert plan["bcg"] == "missed" or plan["bcg"] == "overdue"
        assert plan["penta1"] == "due" and plan["penta2"] == "soon" and plan["mr1"] == "later"
        assert "fipv3" in plan
        old = Citizen(id="t-old", user_id="y", healthpass_id="T-2", first_name="Old", dob=date(1990, 1, 1))
        assert fc.vaccine_plan(db, old) is None


def test_family_summary(client):
    h = _login(client, "9990000001")
    people = {p["first_name"]: p for p in client.get(f"{F}/summary", headers=h).json()["people"]}
    assert people["Ravi"]["relation"] == "You"
    k = people["Kamla"]
    assert k["blood_group"] == "B+" and k["allergies"][0]["allergen"] == "Sulfa drugs"
    assert "Type 2 diabetes" in k["conditions"] and {m["medicine"] for m in k["medicines"]} >= {"Metformin", "Amlodipine", "Atorvastatin"}
    assert k["emergency_contacts"][0]["mobile"] == "9990000001"
    # Meera shares only emergency details with Ravi: no medicines
    meera = people.get("Meera")
    if meera:
        assert meera["scope"] == "emergency" and meera["medicines"] is None
    # Meera does not see Ravi's children (she doesn't look after them)
    m = _login(client, "9990000002")
    names = {p["first_name"] for p in client.get(f"{F}/summary", headers=m).json()["people"]}
    assert "Kamla" not in names and "Aarav" not in names


def test_medicine_reminders_for_an_elder(client):
    h = _login(client, "9990000001")
    k = _people(client, h)["Kamla"]
    assert {r["medicine"] for r in k["reminders"]} == {"Metformin", "Amlodipine"}
    assert [s["medicine"] for s in k["suggestions"]] == ["Atorvastatin"] and k["suggestions"][0]["times"] == ["21:00"]
    assert {(d["medicine"], d["slot"]) for d in k["today"]} == {("Metformin", "08:00"), ("Metformin", "21:00"), ("Amlodipine", "08:00")}
    # add the suggested one
    s = k["suggestions"][0]
    r = client.post(f"{F}/medicines", headers=h, json={"citizen_id": k["citizen_id"], "medicine_name": s["medicine"],
                    "dose": s["dose"], "times": s["times"], "prescription_item_id": s["prescription_item_id"]})
    assert r.status_code == 200
    assert client.post(f"{F}/medicines", headers=h, json={"citizen_id": k["citizen_id"], "medicine_name": "Atorvastatin",
                       "times": ["21:00"]}).status_code == 409
    assert client.post(f"{F}/medicines", headers=h, json={"citizen_id": k["citizen_id"], "medicine_name": "X",
                       "times": ["25:00"]}).status_code == 400
    k = _people(client, h)["Kamla"]
    assert k["suggestions"] == [] and len(k["reminders"]) == 3
    # mark a dose taken, then undo
    met = next(x for x in k["reminders"] if x["medicine"] == "Metformin")
    out = client.post(f"{F}/medicines/{met['id']}/dose", headers=h, json={"slot": "08:00", "status": "taken"}).json()
    assert next(d for d in out["today"] if d["medicine"] == "Metformin" and d["slot"] == "08:00")["status"] == "taken"
    assert client.post(f"{F}/medicines/{met['id']}/dose", headers=h, json={"slot": "09:00", "status": "taken"}).status_code == 400
    out = client.post(f"{F}/medicines/{met['id']}/dose", headers=h, json={"slot": "08:00", "status": "undo"}).json()
    assert next(d for d in out["today"] if d["medicine"] == "Metformin" and d["slot"] == "08:00")["status"] != "taken"
    # edit times, then stop
    r = client.put(f"{F}/medicines/{met['id']}", headers=h, json={"medicine_name": "Metformin", "dose": "500 mg",
                   "times": ["9:30", "21:00"]})
    assert r.json()["times"] == ["09:30", "21:00"]
    m = _login(client, "9990000002")
    assert client.delete(f"{F}/medicines/{met['id']}", headers=m).status_code == 404   # not Meera's to change
    assert client.delete(f"{F}/medicines/{met['id']}", headers=h).status_code == 200
    assert "Metformin" not in {x["medicine"] for x in _people(client, h)["Kamla"]["reminders"]}


def test_missed_dose_tells_the_carer_once():
    with SessionLocal() as db:
        ravi = db.query(Citizen).join(User, User.id == Citizen.user_id).filter(User.mobile_number == "9990000001").first()
        kamla = next(c for c, _ in fc.cared_for(db, ravi) if c.first_name == "Kamla")
        r = MedicineReminder(citizen_id=kamla.id, medicine_name="Test pill", times="00:00",
                             start_date=fc.today_ist() - timedelta(days=1),
                             created_date=datetime.utcnow() - timedelta(days=2))
        db.add(r); db.commit()
        user = db.get(User, ravi.user_id)
        if fc.now_ist() - datetime.combine(fc.today_ist(), datetime.min.time()) > fc.MISSED_AFTER:
            fc.refresh_notices(db, user)
            fc.refresh_notices(db, user)
            n = db.query(Notification).filter(Notification.user_id == user.id,
                                              Notification.title == "Kamla: Test pill (00:00) not marked as taken").count()
            assert n == 1
        r.active = False
        db.commit()


def test_dose_times_from_prescriptions():
    assert fc.parse_frequency("1-0-1") == ["08:00", "21:00"]
    assert fc.parse_frequency("BD") == ["08:00", "20:00"]
    assert fc.parse_frequency("TDS") == ["08:00", "14:00", "20:00"]
    assert fc.parse_frequency("At night") == ["21:00"]
    assert fc.parse_frequency("SOS") is None
    assert fc.parse_duration("5 days") == timedelta(days=5) and fc.parse_duration("Ongoing") is None
