"""Hospital setup: templates, features on/off, and what each staff role may do."""
from tests.conftest import _login
from tests.test_hospital_ops import _add_staff

S = "/api/v1/hospitals/setup"
H = "/api/v1/hospitals"


def test_setup_templates_features_and_permissions(client, metro, ravi_id):
    s = client.get(S, headers=metro).json()
    assert s["template"] == "full" and all(s["features"].values())
    assert {t["key"] for t in s["catalog"]["templates"]} == {"solo", "clinic", "small", "full"}
    assert s["catalog"]["locked"]
    desk_m, desk = _add_staff(client, metro, "receptionist", "desk@metrocare.in")
    nurse_m, nurse = _add_staff(client, metro, "nurse", "nurse@metrocare.in")
    # Only the admin changes the setup.
    assert client.put(S, headers=desk, json={"template": "solo"}).status_code == 403

    # Doctor + reception: no TV or ward; reception may take vitals.
    clinic = next(t for t in s["catalog"]["templates"] if t["key"] == "clinic")
    r = client.put(S, headers=metro, json={"template": "clinic", "features": clinic["features"], "perms": clinic["perms"]})
    assert r.status_code == 200 and r.json()["template"] == "clinic" and not r.json()["features"]["tv"]
    assert "records.vitals" in client.get(S, headers=desk).json()["mine"]
    assert client.post(f"{H}/vitals", headers=desk, json={"citizen_id": ravi_id, "pulse": 80}).status_code == 200
    assert client.get(f"{H}/screens", headers=metro).status_code == 403          # TV off, even for the admin
    assert "turned off" in client.get(f"{H}/display-link", headers=metro).json()["detail"]
    assert client.get(f"{H}/admissions", headers=metro).status_code == 403       # no ward
    assert client.get(f"{H}/billing/fees", headers=desk).status_code == 200

    # Custom: nurses may not touch the queue; billing off for everyone.
    perms = {**clinic["perms"], "nurse": ["records.vitals"]}
    feats = {**clinic["features"], "billing": False}
    r = client.put(S, headers=metro, json={"template": "custom", "features": feats, "perms": perms}).json()
    assert r["template"] == "custom" and "billing.make" not in client.get(S, headers=desk).json()["mine"]
    assert client.post(f"{H}/appointments", headers=nurse, json={"citizen_id": ravi_id, "walk_in": True}).status_code == 403
    assert client.post(f"{H}/billing/bills", headers=desk, json={"citizen_id": ravi_id,
                       "items": [{"description": "x", "unit_price": 1}]}).status_code == 403
    a = client.post(f"{H}/appointments", headers=desk, json={"citizen_id": ravi_id, "walk_in": True}).json()
    assert client.post(f"{H}/appointments/{a['id']}/status", headers=nurse, json={"action": "cancel"}).status_code == 403
    assert client.post(f"{H}/appointments/{a['id']}/status", headers=desk, json={"action": "cancel"}).status_code == 200

    # Locked rules don't move: reception still can't prescribe or see records.
    assert client.post(f"{H}/prescriptions", headers=desk, json={"citizen_id": ravi_id, "items": []}).status_code == 403

    # Back to the full template: everything as before.
    full = next(t for t in s["catalog"]["templates"] if t["key"] == "full")
    client.put(S, headers=metro, json={"template": "full", "features": full["features"], "perms": full["perms"]})
    assert client.get(f"{H}/screens", headers=metro).status_code == 200
    assert client.post(f"{H}/vitals", headers=desk, json={"citizen_id": ravi_id, "pulse": 80}).status_code == 403


def test_solo_doctor_does_reception_and_billing(client, city, ravi_id):
    from tests.test_hospital_ops import _new_doctor
    # A clinic of its own, so City General's setup isn't changed.
    from app.database import SessionLocal
    from app.models import Hospital, User
    from app.security import hash_password
    db = SessionLocal()
    u = User(user_type="hospital_admin", email="solo@test.in", password_hash=hash_password("Solo@12345"), status="active")
    db.add(u); db.flush()
    db.add(Hospital(hospital_code="HSP-TST-0100", hospital_name="Solo Clinic", status="approved", admin_user_id=u.id))
    db.commit(); db.close()
    admin = _login(client, "solo@test.in", "Solo@12345")
    _, doc = _new_doctor(client, admin, "dr.solo@test.in", "SOLO-REG-1")
    assert client.post(f"{H}/billing/fees", headers=doc, json={"name": "Consult", "price": 300}).status_code == 403
    solo = next(t for t in client.get(S, headers=admin).json()["catalog"]["templates"] if t["key"] == "solo")
    client.put(S, headers=admin, json={"template": "solo", "features": solo["features"], "perms": solo["perms"]})
    mine = client.get(S, headers=doc).json()["mine"]
    assert {"billing.make", "billing.refund", "prices.edit", "queue.manage"} <= set(mine)
    fee = client.post(f"{H}/billing/fees", headers=doc, json={"name": "Consult", "category": "consultation", "price": 300}).json()
    a = client.post(f"{H}/appointments", headers=doc, json={"citizen_id": ravi_id, "walk_in": True}).json()
    b = client.post(f"{H}/billing/bills", headers=doc, json={"citizen_id": ravi_id, "appointment_id": a["id"],
                    "items": [{"fee_item_id": fee["id"]}], "payment": {"amount": 300, "method": "upi"}})
    assert b.status_code == 200 and b.json()["status"] == "paid"
    assert client.post(f"{H}/billing/bills/{b.json()['id']}/refund", headers=doc,
                       json={"amount": 100, "reason": "Follow-up rate"}).status_code == 200
