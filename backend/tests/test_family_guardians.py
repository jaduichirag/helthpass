"""Children and elders without a phone, looked after by a family member."""
from datetime import date

from app.database import SessionLocal
from app.models import Citizen, Guardianship, User

from conftest import _login


def _years_ago(n: int, extra_days: int = 0) -> str:
    t = date.today()
    try:
        d = t.replace(year=t.year - n)
    except ValueError:  # 29 Feb
        d = t.replace(year=t.year - n, day=28)
    return date.fromordinal(d.toordinal() - extra_days).isoformat()


def _add(client, ravi, first, years, rel="Son", **kw):
    r = client.post("/api/v1/family/dependents", headers=ravi, json={
        "first_name": first, "last_name": "Patel", "dob": _years_ago(years, 10), "gender": "Male",
        "relationship": rel, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _as(token_response):
    return {"Authorization": f"Bearer {token_response['access_token']}"}


def _set_dob(citizen_id, years):
    db = SessionLocal()
    c = db.get(Citizen, citizen_id)
    c.dob = date.fromisoformat(_years_ago(years, 10))
    db.commit()
    db.close()


def _cleanup(ravi_id):
    db = SessionLocal()
    for g in db.query(Guardianship).filter(Guardianship.guardian_citizen_id == ravi_id):
        g.status = "ended"
    db.commit()
    db.close()


def test_child_without_phone_gets_an_id_and_the_parent_opens_it(client, ravi, ravi_id):
    kid = _add(client, ravi, "Aarav", 8, share_history=True)
    assert kid["stage"] == "looked_after" and kid["can_open"] and kid["healthpass_id"].startswith("CMB-")
    assert not kid["can_add_phone"], "under 14: no own login yet"

    # Nobody can log in to the child's account directly: it has no phone.
    r = client.post("/api/v1/auth/login", json={"identifier": kid["healthpass_id"], "otp": "123456"})
    assert r.status_code == 401

    # The parent opens it and uses the normal patient pages as the child.
    t = client.post(f"/api/v1/family/dependents/{kid['id']}/open", headers=ravi)
    assert t.status_code == 200, t.text
    child = _as(t.json())
    me = client.get("/api/v1/citizens/profile", headers=child)
    assert me.status_code == 200 and me.json()["first_name"] == "Aarav"
    # Steps only the holder may take are refused while a parent is acting.
    assert client.post("/api/v1/citizens/me/deletion/otp", headers=child).status_code == 403
    assert client.post("/api/v1/auth/logout-all", headers=child).status_code == 403
    # The child's session cannot open other children (no nesting).
    assert client.post(f"/api/v1/family/dependents/{kid['id']}/open", headers=child).status_code in (403, 404)
    # The refreshed session keeps acting for the parent.
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": t.json()["refresh_token"]})
    assert r.status_code == 200
    assert client.post("/api/v1/auth/logout-all", headers=_as(r.json())).status_code == 403

    # The child is not listed twice: under dependents, not connected family.
    assert all(m["name"] != "Aarav Patel" for m in client.get("/api/v1/family", headers=ravi).json())
    _cleanup(ravi_id)


def test_desk_finds_child_by_parent_number_and_otp_goes_to_parent(client, city, ravi, ravi_id):
    kid = _add(client, ravi, "Diya", 5, rel="Daughter")
    hits = client.get("/api/v1/hospitals/patients/search", params={"q": "9990000001"}, headers=city).json()
    diya = next(h for h in hits if h["healthpass_id"] == kid["healthpass_id"])
    assert diya["looked_after_by"].startswith("Ravi")
    prof = client.get(f"/api/v1/hospitals/patients/{diya['citizen_id']}", headers=city).json()
    assert prof["family"]["looked_after_by"][0]["relationship"] == "Father"
    assert prof["family"]["otp_goes_to"].endswith("01") and not prof["family"]["own_phone"]
    # Desk OTP consent works even though the child has no phone (it goes to the parent).
    r = client.post("/api/v1/care-access/request", json={"citizen_id": diya["citizen_id"], "method": "otp"},
                    headers=city)
    assert r.status_code == 200, r.text
    _cleanup(ravi_id)


def test_teen_gets_own_phone_but_parent_still_looks_after(client, ravi, ravi_id):
    teen = _add(client, ravi, "Kabir", 15)
    assert teen["can_add_phone"]
    p = f"/api/v1/family/dependents/{teen['id']}/phone"
    assert client.post(p, json={"mobile_number": "9990000001"}, headers=ravi).status_code == 409, "number in use"
    assert client.post(p, json={"mobile_number": "98765 43000"}, headers=ravi).json()["otp_sent"]
    assert client.post(p, json={"mobile_number": "9876543000", "otp": "000000"}, headers=ravi).status_code == 400
    r = client.post(p, json={"mobile_number": "9876543000", "otp": "123456"}, headers=ravi)
    assert r.status_code == 200 and r.json()["stage"] == "own_phone" and r.json()["can_open"]

    kabir = _login(client, "9876543000", otp="123456")
    gs = client.get("/api/v1/family/guardians", headers=kabir).json()
    assert gs[0]["relationship"] == "Father" and not gs[0]["needs_choice"]
    # Under 18 he cannot leave.
    assert client.post(f"/api/v1/family/guardians/{gs[0]['id']}/decision", json={"stay": False},
                       headers=kabir).status_code == 403
    # The parent can still open it.
    assert client.post(f"/api/v1/family/dependents/{teen['id']}/open", headers=ravi).status_code == 200
    _cleanup(ravi_id)


def test_at_18_the_account_is_theirs_and_they_choose(client, ravi, ravi_id):
    teen = _add(client, ravi, "Vihaan", 16)
    p = f"/api/v1/family/dependents/{teen['id']}/phone"
    client.post(p, json={"mobile_number": "9876543001"}, headers=ravi)
    client.post(p, json={"mobile_number": "9876543001", "otp": "123456"}, headers=ravi)
    parent_session = _as(client.post(f"/api/v1/family/dependents/{teen['id']}/open", headers=ravi).json())
    assert client.get("/api/v1/citizens/profile", headers=parent_session).status_code == 200

    _set_dob(teen["citizen_id"], 18)  # he turns 18
    # The parent's open session stops working straight away, and cannot be reopened.
    assert client.get("/api/v1/citizens/profile", headers=parent_session).status_code == 401
    assert client.post(f"/api/v1/family/dependents/{teen['id']}/open", headers=ravi).status_code == 403

    vihaan = _login(client, "9876543001", otp="123456")
    g = client.get("/api/v1/family/guardians", headers=vihaan).json()[0]
    assert g["needs_choice"]
    r = client.post(f"/api/v1/family/guardians/{g['id']}/decision",
                    json={"stay": True, "shared_scope": "emergency", "share_history": True}, headers=vihaan)
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/family/guardians", headers=vihaan).json() == []
    # Ravi now sees him as connected family, with only what Vihaan chose to share.
    shared = client.get("/api/v1/family/shared-with-me", headers=ravi).json()
    assert any(s["owner_name"] == "Vihaan Patel" and s["shared_scope"] == "emergency" for s in shared)
    _cleanup(ravi_id)


def test_grown_up_can_leave_and_everything_is_unlinked(client, ravi, ravi_id):
    teen = _add(client, ravi, "Ishaan", 17)
    p = f"/api/v1/family/dependents/{teen['id']}/phone"
    client.post(p, json={"mobile_number": "9876543002"}, headers=ravi)
    client.post(p, json={"mobile_number": "9876543002", "otp": "123456"}, headers=ravi)
    _set_dob(teen["citizen_id"], 19)
    ishaan = _login(client, "9876543002", otp="123456")
    g = client.get("/api/v1/family/guardians", headers=ishaan).json()[0]
    assert client.post(f"/api/v1/family/guardians/{g['id']}/decision", json={"stay": False},
                       headers=ishaan).status_code == 200
    assert all(d["citizen_id"] != teen["citizen_id"] for d in client.get("/api/v1/family/dependents", headers=ravi).json())
    assert all(s["owner_name"] != "Ishaan Patel" for s in client.get("/api/v1/family/shared-with-me", headers=ravi).json())


def test_elder_without_phone_stays_looked_after(client, ravi, ravi_id):
    nani = _add(client, ravi, "Kamla", 74, rel="Mother")
    assert nani["stage"] == "looked_after" and nani["can_open"] and nani["can_add_phone"]
    _cleanup(ravi_id)


def test_family_history_only_with_consent_and_only_condition_names(client, city, metro, ravi, ravi_id):
    kid = _add(client, ravi, "Myra", 9, rel="Daughter", share_history=True)
    hist_kid = client.post("/api/v1/family/dependents", headers=ravi, json={})  # bad body is refused
    assert hist_kid.status_code == 422
    # The child's own hospital page at Metro: no consent for full history -> no family history.
    prof = client.get(f"/api/v1/hospitals/patients/{kid['citizen_id']}", headers=metro).json()
    assert prof["family"]["history"] is None
    # With full access, the doctor sees Ravi's condition names, labelled "Father (Ravi)".
    g = client.post("/api/v1/care-access/request", json={"citizen_id": kid["citizen_id"], "method": "otp"},
                    headers=metro).json()
    client.post(f"/api/v1/care-access/{g['id']}/verify-otp", json={"otp": "123456"}, headers=metro)
    hist = client.get(f"/api/v1/hospitals/patients/{kid['citizen_id']}", headers=metro).json()["family"]["history"]
    assert hist and all(h["relative"] == "Father (Ravi)" and h["source"] == "record" for h in hist)
    assert set(hist[0]) == {"relative", "condition", "source", "note"}
    # Ravi turns sharing off: it disappears.
    client.put(f"/api/v1/family/dependents/{kid['id']}/share-history", json={"share_history": False}, headers=ravi)
    hist = client.get(f"/api/v1/hospitals/patients/{kid['citizen_id']}", headers=metro).json()["family"]["history"]
    assert hist == []
    _cleanup(ravi_id)


def test_cannot_add_someone_who_already_has_an_id(client, ravi, ravi_id):
    db = SessionLocal()
    db.close()
    r = client.post("/api/v1/family/dependents", headers=ravi, json={
        "first_name": "X", "dob": _years_ago(30), "relationship": "Brother", "aadhaar_number": "999999999999"})
    # 999999999999 is not in the seed; a fresh Aadhaar is accepted once, the second time it is refused.
    assert r.status_code == 200, r.text
    r2 = client.post("/api/v1/family/dependents", headers=ravi, json={
        "first_name": "X", "dob": _years_ago(30), "relationship": "Brother", "aadhaar_number": "999999999999"})
    assert r2.status_code == 409
    _cleanup(ravi_id)
