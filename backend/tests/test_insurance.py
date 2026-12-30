"""Health insurance: policies, cashless tie-ups, claims in the app and by email, settlement on the bill."""
from conftest import _login


def _suraksha(client):
    return _login(client, "suraksha.health@caremybit.in", "Verify@123")


def _reception(client):
    return _login(client, "reception@cityhospital.in", "Doctor@123")


def test_demo_policy_and_where_covered(client, ravi):
    body = client.get("/api/v1/insurance/policies", headers=ravi).json()
    fam = next(p for p in body["policies"] if p["policy_number"] == "SH-2291-7730")
    assert fam["policy_type"] == "family" and fam["cover_left"] == 420000 and fam["on_caremybit"]
    assert {m["first_name"] for m in fam["members"]} == {"Ravi", "Aarav"}
    # Kamla's policy shows while Ravi looks after her (other tests may change who looks after whom).
    looks_after = {p["citizen_id"] for p in body["people"]}
    from app.database import SessionLocal
    from app.models import InsurancePolicy
    db = SessionLocal()
    try:
        kamla = db.query(InsurancePolicy).filter(InsurancePolicy.policy_number == "AI-SR-55120").one()
        assert kamla.insurer_name == "Arogya Insure"
        assert any(p["policy_number"] == "AI-SR-55120" for p in body["policies"]) == (kamla.citizen_id in looks_after)
    finally:
        db.close()
    hospitals = client.get("/api/v1/insurance/hospitals", headers=ravi).json()
    assert hospitals[0]["name"] == "City General Hospital" and hospitals[0]["cashless"] is True
    channels = {c["insurer_name"]: c["channel"] for c in hospitals[0]["cover"]}
    assert channels["Suraksha Health"] == "app" and channels.get("Arogya Insure", "email") == "email"


def test_patient_adds_and_removes_a_policy(client, ravi):
    insurers = client.get("/api/v1/insurance/insurers", headers=ravi).json()
    assert any(i["name"] == "Suraksha Health" for i in insurers)
    assert client.post("/api/v1/insurance/policies", json={"policy_number": "X-1", "sum_insured": 1}, headers=ravi).status_code == 400
    assert client.post("/api/v1/insurance/policies", json={"policy_number": "X-100", "sum_insured": 100000},
                       headers=ravi).status_code == 400  # no insurer
    r = client.post("/api/v1/insurance/policies", json={"insurer_name": "Some Insurer", "policy_number": "SI-100",
                                                         "sum_insured": 200000, "members": ["not-mine"]}, headers=ravi)
    assert r.status_code == 200, r.text
    pol = r.json()
    assert not pol["on_caremybit"] and len(pol["members"]) == 1
    assert client.delete(f"/api/v1/insurance/policies/{pol['id']}", headers=ravi).json()["ok"]


def test_cashless_claim_in_app_from_approval_to_settlement(client, city, ravi, ravi_id):
    desk = _reception(client)
    insurer = _suraksha(client)
    cover = client.get(f"/api/v1/hospitals/insurance/patients/{ravi_id}", headers=desk).json()
    pol = next(p for p in cover["policies"] if p["policy_number"] == "SH-2291-7730")
    assert pol["cashless_here"] and pol["channel"] == "app"
    records = client.get(f"/api/v1/hospitals/insurance/patients/{ravi_id}/records", headers=desk).json()
    assert records

    r = client.post("/api/v1/hospitals/insurance/claims", json={
        "citizen_id": ravi_id, "policy_id": pol["id"], "diagnosis": "Appendicitis", "estimate": 60000,
        "attachments": [records[0]["ref_id"], "someone-elses-record"]}, headers=desk)
    assert r.status_code == 200, r.text
    claim = r.json()
    assert claim["status"] == "consent" and claim["attachments"] == [records[0]["ref_id"]]
    cid = claim["id"]
    # Not sent before the patient allows it, and the insurer can't see it yet.
    assert client.post(f"/api/v1/hospitals/insurance/claims/{cid}/send", json={}, headers=desk).status_code == 409
    assert client.get(f"/api/v1/insurer/claims/{cid}", headers=insurer).status_code == 404

    mine = client.get(f"/api/v1/insurance/claims/{cid}", headers=ravi).json()
    assert mine["can_allow"] and len(mine["records"]) == 1
    assert client.post(f"/api/v1/insurance/claims/{cid}/consent", json={"allow": True}, headers=ravi).status_code == 200

    sent = client.post(f"/api/v1/hospitals/insurance/claims/{cid}/send", json={}, headers=desk).json()
    assert sent["status"] == "preauth" and sent["deadline_at"] and sent["email"] is None

    queue = client.get("/api/v1/insurer/claims", headers=insurer).json()
    assert any(c["id"] == cid for c in queue["waiting"])
    # Too much, then a question, then approval.
    assert client.post(f"/api/v1/insurer/claims/{cid}/decide", json={"action": "approve", "amount": 999999},
                       headers=insurer).status_code == 400
    assert client.post(f"/api/v1/insurer/claims/{cid}/decide", json={"action": "query"}, headers=insurer).status_code == 400
    q = client.post(f"/api/v1/insurer/claims/{cid}/decide", json={"action": "query", "note": "Ultrasound report"},
                    headers=insurer).json()
    assert q["status"] == "query" and q["waiting_on"] == "hospital"
    back = client.post(f"/api/v1/hospitals/insurance/claims/{cid}/answer", json={"note": "Attached"}, headers=desk).json()
    assert back["status"] == "preauth"
    ok = client.post(f"/api/v1/insurer/claims/{cid}/decide", json={"action": "approve", "amount": 55000},
                     headers=insurer).json()
    assert ok["status"] == "approved" and ok["approved"] == 55000

    # Final bill: ₹58,000; the insurer pays ₹55,000 onto it; Ravi pays the rest.
    bill = client.post("/api/v1/hospitals/billing/bills", json={
        "citizen_id": ravi_id, "items": [{"description": "Appendix surgery package", "quantity": 1, "unit_price": 58000}]},
        headers=desk)
    assert bill.status_code == 200, bill.text
    bill = bill.json()
    fin = client.post(f"/api/v1/hospitals/insurance/claims/{cid}/send", json={"bill_id": bill["id"]}, headers=desk).json()
    assert fin["status"] == "final" and fin["final"] == 58000
    done = client.post(f"/api/v1/insurer/claims/{cid}/decide", json={"action": "approve", "amount": 55000},
                       headers=insurer).json()
    assert done["status"] == "settled" and done["patient_pays"] == 3000
    b = client.get(f"/api/v1/hospitals/billing/bills/{bill['id']}", headers=desk).json()
    assert b["paid"] == 55000 and b["balance"] == 3000 and b["status"] == "partly_paid"
    assert any(p["method"] == "insurance" for p in b["payments"])
    left = next(p for p in client.get("/api/v1/insurance/policies", headers=ravi).json()["policies"]
                if p["id"] == pol["id"])["cover_left"]
    assert left == 420000 - 55000
    notes = client.get("/api/v1/citizens/notifications", headers=ravi).json()
    assert any("paid" in n["title"] for n in notes)


def test_claim_by_email_and_reply_link(client, city, ravi, ravi_id):
    desk = _reception(client)
    # Kamla's Arogya policy isn't Ravi's own, so use a new Arogya policy for Ravi.
    pol = client.post(f"/api/v1/hospitals/insurance/patients/{ravi_id}/policies", json={
        "insurer_name": "arogya  insure", "policy_number": "AI-77", "sum_insured": 100000}, headers=desk).json()
    cover = client.get(f"/api/v1/hospitals/insurance/patients/{ravi_id}", headers=desk).json()
    row = next(p for p in cover["policies"] if p["id"] == pol["id"])
    assert row["cashless_here"] and row["channel"] == "email" and row["claims_email"] == "claims@arogya-insure.example"
    c = client.post("/api/v1/hospitals/insurance/claims", json={
        "citizen_id": ravi_id, "policy_id": pol["id"], "diagnosis": "Dengue", "estimate": 20000,
        "signed_at_desk": True}, headers=desk).json()
    assert c["consent_at"] and "desk" in c["consent_by"]
    sent = client.post(f"/api/v1/hospitals/insurance/claims/{c['id']}/send", json={}, headers=desk).json()
    assert sent["email"]["to"] == "claims@arogya-insure.example" and sent["email"]["sent"] is False
    link = sent["email"]["demo_link"]
    token = link.rsplit("/", 1)[1]
    seen = client.get(f"/api/v1/claim-reply/{token}").json()
    assert seen["diagnosis"] == "Dengue" and "citizen_id" not in seen["patient"]
    assert client.get("/api/v1/claim-reply/wrong-token").status_code == 404
    ok = client.post(f"/api/v1/claim-reply/{token}", json={"action": "approve", "amount": 18000}).json()
    assert ok["status"] == "approved"
    # The desk can type in an answer that came by phone.
    bill = client.post("/api/v1/hospitals/billing/bills", json={
        "citizen_id": ravi_id, "items": [{"description": "Ward stay", "quantity": 1, "unit_price": 19000}]},
        headers=desk).json()
    client.post(f"/api/v1/hospitals/insurance/claims/{c['id']}/send", json={"bill_id": bill["id"]}, headers=desk)
    rec = client.post(f"/api/v1/hospitals/insurance/claims/{c['id']}/record-decision",
                      json={"action": "approve", "amount": 18000, "note": "By phone"}, headers=desk).json()
    assert rec["status"] == "settled" and "typed in" in rec["history"][0]["actor_name"]
    # Closed claims' links stop deciding.
    assert client.post(f"/api/v1/claim-reply/{token}", json={"action": "approve", "amount": 1}).status_code in (404, 409)


def test_not_cashless_and_privacy_rules(client, metro, ravi, ravi_id):
    pols = client.get("/api/v1/insurance/policies", headers=ravi).json()["policies"]
    fam = next(p for p in pols if p["policy_number"] == "SH-2291-7730")
    # Metro has no tie-up with Suraksha: cashless is refused.
    r = client.post("/api/v1/hospitals/insurance/claims", json={
        "citizen_id": ravi_id, "policy_id": fam["id"], "diagnosis": "Fever", "estimate": 5000}, headers=metro)
    assert r.status_code == 400 and "isn't cashless" in r.json()["detail"]
    # Another hospital's claims and the insurer screen are off limits.
    any_claim = client.get("/api/v1/insurance/claims", headers=ravi).json()[0]
    assert client.get(f"/api/v1/hospitals/insurance/claims/{any_claim['id']}", headers=metro).status_code == 404
    assert client.get("/api/v1/insurer/claims", headers=ravi).status_code == 403
    airport = _login(client, "airport@caremybit.in", "Verify@123")
    assert client.get("/api/v1/insurer/claims", headers=airport).status_code == 403


def test_patient_can_say_no(client, ravi, ravi_id):
    desk = _reception(client)
    pol = next(p for p in client.get("/api/v1/insurance/policies", headers=ravi).json()["policies"]
               if p["policy_number"] == "SH-2291-7730")
    c = client.post("/api/v1/hospitals/insurance/claims", json={
        "citizen_id": ravi_id, "policy_id": pol["id"], "diagnosis": "Check-up", "estimate": 1000}, headers=desk).json()
    r = client.post(f"/api/v1/insurance/claims/{c['id']}/consent", json={"allow": False}, headers=ravi).json()
    assert r["status"] == "cancelled"
    assert client.post(f"/api/v1/hospitals/insurance/claims/{c['id']}/send", json={}, headers=desk).status_code == 409


def test_insurer_manages_cashless_hospitals(client):
    insurer = _suraksha(client)
    h = client.get("/api/v1/insurer/hospitals", headers=insurer).json()
    assert any(t["hospital_name"] == "City General Hospital" for t in h["tieups"])
    metro = next(x for x in h["hospitals"] if x["name"] == "Metro Care Hospital")
    t = client.post("/api/v1/insurer/hospitals", json={"hospital_id": metro["id"]}, headers=insurer).json()
    assert t["channel"] == "app"
    assert client.delete(f"/api/v1/insurer/hospitals/{t['id']}", headers=insurer).json()["ok"]


def test_home_shows_who_is_admitted_and_their_bed(client):
    r = client.post("/api/v1/auth/login", json={"identifier": "9990000001", "otp": "123456"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    from app.database import SessionLocal
    from app.models import Admission, Citizen, Hospital
    db = SessionLocal()
    ravi = db.query(Citizen).filter(Citizen.first_name == "Ravi").first()
    hosp = db.query(Hospital).first()
    a = Admission(citizen_id=ravi.id, hospital_id=hosp.id, ward="General Ward", bed="12", reason="Test stay")
    db.add(a); db.commit()
    rows = client.get("/api/v1/citizens/admitted", headers=h).json()
    mine = [x for x in rows if x["id"] == a.id]
    assert mine and mine[0]["bed"] == "12" and mine[0]["ward"] == "General Ward" and mine[0]["relation"] == "You"
    a.status = "discharged"; db.commit()
    assert not [x for x in client.get("/api/v1/citizens/admitted", headers=h).json() if x["id"] == a.id]
    db.close()


def test_claim_shows_every_step_of_the_calculation(client, city, ravi, ravi_id):
    """Bill → not covered → room-rent limit → insurer's cut → deductible → co-pay → what each side pays."""
    desk, insurer = _reception(client), _suraksha(client)
    org = next(i for i in client.get("/api/v1/insurance/insurers", headers=ravi).json() if i["name"] == "Suraksha Health")
    pol = client.post("/api/v1/insurance/policies", json={
        "insurer_org_id": org["id"], "policy_number": "SH-MATH-1", "sum_insured": 100000,
        "room_rent_limit": 3000, "copay_percent": 10, "deductible": 1000}, headers=ravi)
    assert pol.status_code == 200, pol.text
    pol = pol.json()
    assert pol["room_rent_limit"] == 3000 and pol["copay_percent"] == 10 and pol["deductible"] == 1000
    try:
        cid = client.post("/api/v1/hospitals/insurance/claims", json={
            "citizen_id": ravi_id, "policy_id": pol["id"], "diagnosis": "Hernia repair", "estimate": 50000}, headers=desk).json()["id"]
        client.post(f"/api/v1/insurance/claims/{cid}/consent", json={"allow": True}, headers=ravi)
        client.post(f"/api/v1/hospitals/insurance/claims/{cid}/send", json={}, headers=desk)
        pre = client.get(f"/api/v1/insurer/claims/{cid}", headers=insurer).json()["breakdown"]
        # From the estimate: no bill lines yet; deductible ₹1,000, then 10% co-pay.
        assert pre["basis"] == "estimate" and pre["total"] == 50000 and pre["insurer_pays"] == 44100
        client.post(f"/api/v1/insurer/claims/{cid}/decide", json={"action": "approve", "amount": 44100}, headers=insurer)

        bill = client.post("/api/v1/hospitals/billing/bills", json={"citizen_id": ravi_id, "items": [
            {"description": "Hernia surgery package", "unit_price": 40000},
            {"description": "Private room (per day)", "quantity": 2, "unit_price": 4000},
            {"description": "Gloves and masks", "unit_price": 500},
            {"description": "Registration charge", "unit_price": 200}]}, headers=desk).json()
        client.post(f"/api/v1/hospitals/insurance/claims/{cid}/send", json={"bill_id": bill["id"]}, headers=desk)
        b = client.get(f"/api/v1/insurer/claims/{cid}", headers=insurer).json()["breakdown"]
        assert b["basis"] == "bill" and b["total"] == 48700 and len(b["items"]) == 4
        steps = {s["key"]: s["amount"] for s in b["steps"]}
        assert steps == {"not_covered": 700, "room": 2000, "deductible": 1000, "copay": 4500}
        assert b["math"]["before_cuts"] == 46000 and b["insurer_pays"] == 40500 and b["patient_pays"] == 8200

        # The insurer cuts ₹1,000 with a reason and pays what's left after the policy's rules.
        done = client.post(f"/api/v1/insurer/claims/{cid}/decide", json={
            "action": "approve", "amount": 39600,
            "cuts": [{"label": "Mesh implant", "amount": 1000, "reason": "Above the agreed package rate"}]}, headers=insurer).json()
        assert done["status"] == "settled"
        for who, url in ((ravi, f"/api/v1/insurance/claims/{cid}"), (desk, f"/api/v1/hospitals/insurance/claims/{cid}")):
            s = client.get(url, headers=who).json()["breakdown"]
            assert s["insurer_pays"] == 39600 and s["patient_pays"] == 9100 and s["label"] == "Insurer paid"
            assert {x["key"] for x in s["steps"]} == {"not_covered", "room", "cut", "deductible", "copay"}
            assert any(x["label"] == "Mesh implant" and x["detail"] == "Above the agreed package rate" for x in s["steps"])
    finally:
        client.delete(f"/api/v1/insurance/policies/{pol['id']}", headers=ravi)
