"""Changing a mobile number or email; numbers that move to a new person; desk and support help."""
from datetime import date, datetime, timedelta

from app.database import SessionLocal
from app.models import Citizen, Notification, User

from conftest import _login

A = "/api/v1/account"


def _register(client, mob, aadhaar, first, dob="1990-05-01", **kw):
    r = client.post("/api/v1/auth/register", json={"aadhaar_number": aadhaar, "mobile_number": mob,
                                                   "first_name": first, "last_name": "Test", "dob": dob, **kw})
    assert r.status_code == 200, r.text
    tok = r.json()["detail"].split("registration_token=")[1]
    me = client.post("/api/v1/auth/verify-otp", json={"mobile_number": mob, "otp": "123456", "registration_token": tok})
    assert me.status_code == 200, me.text
    return {"Authorization": f"Bearer {me.json()['access_token']}"}, me.json()["user_id"]


def _age_account(user_id, days):
    db = SessionLocal()
    u = db.get(User, user_id)
    u.last_login = datetime.utcnow() - timedelta(days=days)
    u.created_date = datetime.utcnow() - timedelta(days=days + 10)
    db.commit()
    db.close()


def _user(user_id):
    db = SessionLocal()
    u = db.get(User, user_id)
    db.expunge(u)
    db.close()
    return u


def test_change_my_number_needs_otp_on_the_new_number(client):
    me, uid = _register(client, "9811100001", "911100000001", "Asha")
    assert client.post(f"{A}/mobile", headers=me, json={"mobile_number": "9811100001"}).status_code == 400
    assert client.post(f"{A}/mobile", headers=me, json={"mobile_number": "12345"}).status_code == 422
    r = client.post(f"{A}/mobile", headers=me, json={"mobile_number": "+91 98111 00002"})
    assert r.json()["otp_sent"]
    assert client.post(f"{A}/mobile", headers=me, json={"mobile_number": "9811100002", "otp": "000000"}).status_code == 400
    assert client.post(f"{A}/mobile", headers=me, json={"mobile_number": "9811100002", "otp": "123456"}).json()["saved"]
    assert _user(uid).mobile_number == "9811100002"
    _login(client, "9811100002", otp="123456")  # the new number logs in
    assert client.post("/api/v1/auth/login", json={"identifier": "9811100001", "otp": "123456"}).status_code == 401


def test_a_number_in_active_use_cannot_be_taken(client, ravi):
    me, _ = _register(client, "9811100003", "911100000003", "Bina")
    r = client.post(f"{A}/mobile", headers=me, json={"mobile_number": "9990000001", "take_over": True})
    assert r.status_code == 409 and "hospital reception" in r.json()["detail"]
    assert "code" not in r.json()
    # and registering with it is refused too
    r = client.post("/api/v1/auth/register", json={"aadhaar_number": "911100000099", "mobile_number": "9990000001",
                                                   "first_name": "X"})
    assert r.status_code == 409


def test_recycled_number_moves_to_the_new_person_and_old_records_stay(client):
    old, old_uid = _register(client, "9811100004", "911100000004", "Chetan", dob="1960-01-15")
    _age_account(old_uid, 400)  # Chetan stopped using the number long ago
    # The new SIM holder tries to log in: asked for the date of birth, and theirs doesn't match.
    r = client.post("/api/v1/auth/login", json={"identifier": "9811100004", "otp": "123456"})
    assert r.status_code == 428
    r = client.post("/api/v1/auth/login", json={"identifier": "9811100004", "otp": "123456", "dob": "1999-09-09"})
    assert r.status_code == 401 and "create your own" in r.json()["detail"]
    # So they register their own ID: first asked to confirm it's their new SIM.
    r = client.post("/api/v1/auth/register", json={"aadhaar_number": "911100000005", "mobile_number": "9811100004",
                                                   "first_name": "Divya"})
    assert r.status_code == 409 and r.json()["code"] == "take_over"
    new, new_uid = _register(client, "9811100004", "911100000005", "Divya", take_over=True)
    assert _user(new_uid).mobile_number == "9811100004"
    assert _user(old_uid).mobile_number is None
    db = SessionLocal()
    assert db.query(Notification).filter(Notification.user_id == old_uid, Notification.title.like("%moved%")).count()
    old_cid = db.query(Citizen).filter(Citizen.user_id == old_uid).first().healthpass_id
    db.close()
    # Chetan comes to the hospital desk with his card: reception gives him his new number.
    city = _login(client, "reception@cityhospital.in", "Doctor@123")
    cid = client.get("/api/v1/hospitals/patients/search", params={"q": old_cid}, headers=city).json()[0]["citizen_id"]
    P = f"/api/v1/hospitals/patients/{cid}/mobile"
    assert client.post(P, headers=city, json={"mobile_number": "9811100006"}).status_code == 400, "ID check needed"
    assert client.post(P, headers=city, json={"mobile_number": "9811100006", "id_checked": True}).json()["otp_sent"]
    assert client.post(P, headers=city, json={"mobile_number": "9811100006", "id_checked": True, "otp": "123456"}).json()["saved"]
    _login(client, "9811100006", otp="123456")


def test_stale_account_with_right_dob_logs_in(client):
    _, uid = _register(client, "9811100007", "911100000007", "Esha", dob="1985-03-03")
    _age_account(uid, 300)
    r = client.post("/api/v1/auth/login", json={"identifier": "9811100007", "otp": "123456", "dob": "1985-03-03"})
    assert r.status_code == 200
    # after that login it is no longer stale
    assert client.post("/api/v1/auth/login", json={"identifier": "9811100007", "otp": "123456"}).status_code == 200


def test_email_change_and_email_code_login_when_phone_is_lost(client):
    me, uid = _register(client, "9811100008", "911100000008", "Farhan")
    assert client.post(f"{A}/email", headers=me, json={"email": "not-an-email"}).status_code == 400
    assert client.post(f"{A}/email", headers=me, json={"email": "airport@healthpass.in"}).status_code == 409
    assert client.post(f"{A}/email", headers=me, json={"email": "Farhan@Example.in"}).json()["code_sent"]
    assert client.post(f"{A}/email", headers=me, json={"email": "farhan@example.in", "otp": "123456"}).json()["saved"]
    assert client.get(f"{A}/contact", headers=me).json()["email_login"] is True
    # The phone is lost: log in with the CareMyBit ID and a code sent to email.
    hid = client.get("/api/v1/citizens/profile", headers=me).json()["healthpass_id"]
    assert client.post("/api/v1/auth/request-otp", json={"identifier": hid, "channel": "email"}).status_code == 200
    r = client.post("/api/v1/auth/login", json={"identifier": hid, "otp": "123456", "channel": "email"})
    assert r.status_code == 200


def test_staff_need_their_password_to_change_login_email(client):
    nurse = _login(client, "nurse.asha@cityhospital.in", "Doctor@123")
    assert client.post(f"{A}/email", headers=nurse, json={"email": "asha.n@gmail.com"}).status_code == 403
    assert client.post(f"{A}/email", headers=nurse, json={"email": "", "password": "Doctor@123"}).status_code == 400
    r = client.post(f"{A}/email", headers=nurse, json={"email": "asha.n@gmail.com", "password": "Doctor@123"})
    assert r.json()["code_sent"]
    client.post(f"{A}/email", headers=nurse, json={"email": "asha.n@gmail.com", "password": "Doctor@123", "otp": "123456"})
    _login(client, "asha.n@gmail.com", "Doctor@123")
    # put it back for other tests
    client.post(f"{A}/email", headers=nurse, json={"email": "nurse.asha@cityhospital.in", "password": "Doctor@123", "otp": "123456"})


def test_support_can_move_a_number_with_the_card(client):
    _, uid = _register(client, "9811100009", "911100000009", "Gita")
    admin = _login(client, "admin@healthpass.in", "Admin@12345")
    db = SessionLocal()
    hid = db.query(Citizen).filter(Citizen.user_id == uid).first().healthpass_id
    db.close()
    found = client.get("/api/v1/admin/support/patient", params={"q": f"HEALTHPASS:{hid}"}, headers=admin).json()
    assert found["name"] == "Gita Test" and found["mobile"].endswith("09")
    # Someone is using 9811100003 (Bina, active). Support has checked the ID: may still move it, after confirming.
    P = f"/api/v1/admin/support/patient/{found['citizen_id']}/mobile"
    r = client.post(P, headers=admin, json={"mobile_number": "9811100003", "id_checked": True})
    assert r.status_code == 409 and r.json()["code"] == "take_over"
    r = client.post(P, headers=admin, json={"mobile_number": "9811100010", "id_checked": True, "otp": "123456"})
    assert r.json()["saved"]
    # Patients cannot use the support tools.
    me = _login(client, "9811100010", otp="123456")
    assert client.get("/api/v1/admin/support/patient", params={"q": hid}, headers=me).status_code == 403


def test_family_member_acting_cannot_change_login_details(client, ravi):
    kid = client.post("/api/v1/family/dependents", headers=ravi, json={
        "first_name": "Tia", "dob": (date.today() - timedelta(days=365 * 6)).isoformat(), "relationship": "Daughter"}).json()
    t = client.post(f"/api/v1/family/dependents/{kid['id']}/open", headers=ravi).json()
    H = {"Authorization": f"Bearer {t['access_token']}"}
    assert client.post(f"{A}/mobile", headers=H, json={"mobile_number": "9811100011"}).status_code == 403
    assert client.post(f"{A}/email", headers=H, json={"email": "tia@example.in"}).status_code == 403
