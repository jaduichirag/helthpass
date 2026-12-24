"""Billing at reception: price list, bills, part payments, refunds, cancelling, day totals,
who may do what, the patient's own bills, and bills kept when a patient deletes their account."""
from tests.conftest import _login
from tests.test_hospital_ops import _add_staff

B = "/api/v1/hospitals/billing"


def test_price_list_bill_pay_and_day_totals(client, city, ravi, ravi_id):
    desk_member, desk = _add_staff(client, city, "receptionist", "billing.desk@cityhospital.in")
    fees = client.get(f"{B}/fees", headers=desk).json()
    if not fees:
        fees = client.post(f"{B}/fees/starter", headers=city).json()
    consult = next(f for f in fees if f["category"] == "consultation")
    cbc = next(f for f in fees if f["category"] == "lab")
    # Only the admin edits the price list.
    assert client.post(f"{B}/fees", headers=desk, json={"name": "X", "price": 1}).status_code == 403
    r = client.post(f"{B}/fees", headers=city, json={"name": "Nebulisation", "category": "procedure", "price": 150})
    assert r.status_code == 200 and r.json()["price"] == 150

    before = client.get(f"{B}/summary", headers=desk).json()
    # A bill from the price list plus a free-text line, with a discount and part payment.
    r = client.post(f"{B}/bills", headers=desk, json={
        "citizen_id": ravi_id,
        "items": [{"fee_item_id": consult["id"]}, {"fee_item_id": cbc["id"], "quantity": 2},
                  {"description": "Syringe", "unit_price": 12.5}],
        "discount": 50, "discount_reason": "Senior citizen",
        "payment": {"amount": 100, "method": "upi", "reference": "UPI123"}})
    assert r.status_code == 200, r.text
    b = r.json()
    total = consult["price"] + cbc["price"] * 2 + 12.5 - 50
    assert b["total"] == total and b["paid"] == 100 and b["status"] == "partly_paid"
    assert b["bill_number"].startswith("BILL-") and len(b["items"]) == 3
    # Discount needs a reason; paying more than the balance is refused.
    assert client.post(f"{B}/bills", headers=desk, json={"citizen_id": ravi_id, "items": [{"fee_item_id": consult["id"]}],
                                                         "discount": 10}).status_code == 400
    assert client.post(f"{B}/bills/{b['id']}/payments", headers=desk,
                       json={"amount": total, "method": "cash"}).status_code == 400
    r = client.post(f"{B}/bills/{b['id']}/payments", headers=desk, json={"amount": total - 100, "method": "cash"})
    assert r.status_code == 200 and r.json()["status"] == "paid" and r.json()["balance"] == 0
    # Paid bills can't be cancelled; refunds are for the admin only.
    assert client.post(f"{B}/bills/{b['id']}/cancel", headers=desk, json={"reason": "mistake"}).status_code == 400
    assert client.post(f"{B}/bills/{b['id']}/refund", headers=desk, json={"amount": 10, "reason": "overcharged"}).status_code == 403
    r = client.post(f"{B}/bills/{b['id']}/refund", headers=city, json={"amount": 20, "method": "cash", "reason": "Syringe not used"})
    assert r.status_code == 200 and r.json()["status"] == "partly_paid" and r.json()["paid"] == total - 20

    # A patient without an account, cancelled by mistake.
    r = client.post(f"{B}/bills", headers=desk, json={"patient_name": "Walk-in Lab Customer", "patient_ref": "9876500000",
                                                      "items": [{"fee_item_id": cbc["id"]}]})
    assert r.status_code == 200 and r.json()["patient"]["citizen_id"] is None
    other = r.json()
    assert client.post(f"{B}/bills/{other['id']}/cancel", headers=desk, json={"reason": "Wrong patient"}).json()["status"] == "cancelled"
    assert client.post(f"{B}/bills/{other['id']}/payments", headers=desk, json={"amount": 1}).status_code == 400

    s = client.get(f"{B}/summary", headers=desk).json()
    assert s["bills"] == before["bills"] + 1 and s["cancelled"] == before["cancelled"] + 1
    assert round(s["received"] - before["received"], 2) == total and round(s["refunded"] - before["refunded"], 2) == 20
    upi = next(m for m in s["by_method"] if m["method"] == "upi")
    assert upi["received"] >= 100
    assert any(x["name"] == "Receptionist Test" for x in s["by_staff"])
    assert any(x["id"] == b["id"] for x in client.get(f"{B}/bills", headers=desk).json())
    assert any(x["id"] == b["id"] for x in client.get(f"{B}/bills", headers=desk, params={"q": b["bill_number"]}).json())

    # Receipt for staff; the patient sees their bill and a notification.
    rc = client.get(f"{B}/bills/{b['id']}/print", headers=desk).json()
    assert rc["hospital"]["name"] and len(rc["payments"]) == 3
    mine = client.get("/api/v1/billing/mine", headers=ravi).json()
    assert any(x["id"] == b["id"] and x["hospital"] for x in mine)
    assert client.get(f"/api/v1/billing/mine/{b['id']}", headers=ravi).status_code == 200
    assert client.get(f"/api/v1/billing/mine/{other['id']}", headers=ravi).status_code == 404
    notes = client.get("/api/v1/citizens/notifications", headers=ravi).json()
    assert any("Payment received" == n["title"] for n in (notes if isinstance(notes, list) else notes.get("items", [])))


def test_billing_rules_between_hospitals_and_roles(client, city, metro, ravi_id):
    fees = client.get(f"{B}/fees", headers=city).json() or client.post(f"{B}/fees/starter", headers=city).json()
    b = client.post(f"{B}/bills", headers=city, json={"citizen_id": ravi_id, "items": [{"fee_item_id": fees[0]["id"]}]}).json()
    # Another hospital can't see or use this hospital's bills or prices.
    assert client.get(f"{B}/bills/{b['id']}", headers=metro).status_code == 404
    assert client.post(f"{B}/bills", headers=metro, json={"citizen_id": ravi_id,
                                                          "items": [{"fee_item_id": fees[0]["id"]}]}).status_code == 400
    # Nurses don't bill.
    _, nurse = _add_staff(client, city, "nurse", "billing.nurse@cityhospital.in")
    assert client.post(f"{B}/bills", headers=nurse, json={"citizen_id": ravi_id, "items": [{"description": "x", "unit_price": 1}]}).status_code == 403
    # A line needs a price; the same request sent twice makes one bill.
    assert client.post(f"{B}/bills", headers=city, json={"citizen_id": ravi_id, "items": [{"description": "Thing"}]}).status_code == 400
    h = {**city, "Idempotency-Key": "bill-test-key-000001"}
    one = client.post(f"{B}/bills", headers=h, json={"citizen_id": ravi_id, "items": [{"description": "Thing", "unit_price": 5}]})
    two = client.post(f"{B}/bills", headers=h, json={"citizen_id": ravi_id, "items": [{"description": "Thing", "unit_price": 5}]})
    assert one.json()["id"] == two.json()["id"]


def test_queue_shows_bill_and_bills_survive_account_deletion(client, city):
    # A fresh patient, a walk-in, billed from the queue.
    mob = "9990000777"
    reg = client.post("/api/v1/auth/register", json={"aadhaar_number": "998877665577", "mobile_number": mob,
                                                     "first_name": "Billy", "last_name": "Gone"}).json()
    tok = reg["detail"].split("registration_token=")[1]
    client.post("/api/v1/auth/verify-otp", json={"mobile_number": mob, "otp": "123456", "registration_token": tok})
    cid = client.get("/api/v1/hospitals/patients/search", params={"q": mob}, headers=city).json()[0]["citizen_id"]
    a = client.post("/api/v1/hospitals/appointments", headers=city, json={"citizen_id": cid, "walk_in": True}).json()
    b = client.post(f"{B}/bills", headers=city, json={"citizen_id": cid, "appointment_id": a["id"],
                                                      "items": [{"description": "Consultation", "unit_price": 400}],
                                                      "payment": {"amount": 400, "method": "cash"}}).json()
    q = client.get("/api/v1/hospitals/appointments", headers=city).json()
    assert next(x for x in q if x["id"] == a["id"])["bill"]["status"] == "paid"
    from app.database import SessionLocal
    from app.models import Bill, User, Citizen
    from app import privacy
    db = SessionLocal()
    try:
        c = db.get(Citizen, cid)
        privacy.erase(db, db.get(User, c.user_id))
        kept = db.get(Bill, b["id"])
        assert kept is not None and kept.citizen_id is None and kept.patient_name == "Billy Gone"
    finally:
        db.close()
    assert client.get(f"{B}/bills/{b['id']}", headers=city).json()["status"] == "paid"
