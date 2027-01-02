"""User settings saved in the database, and OTPs that survive a restart."""
from app import services
from app.database import SessionLocal
from app.models import OtpCode


def _citizen(client, mobile="9990000001"):
    r = client.post("/api/v1/auth/login", json={"identifier": mobile, "otp": "123456"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_language_and_ui_settings_are_saved(client):
    h = _citizen(client)
    assert client.put("/api/v1/account/preferences", json={"language": "gu", "ui": {"steps": {"card": True}}}, headers=h).status_code == 200
    # A new login (another device) gets the same settings back.
    again = client.get("/api/v1/account/preferences", headers=_citizen(client)).json()
    assert again == {"language": "gu", "ui": {"steps": {"card": True}}}
    # Settings merge; unknown keys are dropped.
    r = client.put("/api/v1/account/preferences", json={"ui": {"calling_panel": False, "evil": 1}}, headers=h).json()
    assert r["ui"] == {"steps": {"card": True}, "calling_panel": False}


def test_bad_language_and_huge_settings_are_refused(client):
    h = _citizen(client)
    assert client.put("/api/v1/account/preferences", json={"language": "xx"}, headers=h).status_code == 400
    assert client.put("/api/v1/account/preferences", json={"ui": {"steps": {"x" * 5000: True}}}, headers=h).status_code == 400
    assert client.get("/api/v1/account/preferences").status_code == 401


def test_otp_is_stored_hashed_in_the_database(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(type(settings), "demo_otp", property(lambda self: False))
    code = services.otp.send("9122222222")
    with SessionLocal() as db:
        row = db.get(OtpCode, "9122222222")
        assert row is not None and code not in row.code_hash
    assert services.otp.verify("9122222222", code)
    assert not services.otp.verify("9122222222", code)  # used once only


def _mf():
    """The seeded fitness certificate (its number carries the year it was made)."""
    from app.models import Certificate
    with SessionLocal() as db:
        return db.query(Certificate.certificate_number).filter(Certificate.certificate_number.like("MF-%-000001")).scalar()


def test_public_certificate_check_is_masked_but_verifier_sees_all(client):
    pub = client.post("/api/v1/verify/certificate", json={"certificate_number": _mf()}).json()
    assert pub["result"] == "valid" and pub["masked"] is True
    assert pub["certificate_type"] is None and pub["title"] is None and pub["issuing_doctor"] is None
    assert pub["citizen_name"].startswith("R") and "avi" not in pub["citizen_name"]
    tok = client.post("/api/v1/auth/login", json={"identifier": "airport@caremybit.in", "password": "Verify@123"}).json()["access_token"]
    full = client.post("/api/v1/verify/certificate", json={"certificate_number": _mf()},
                       headers={"Authorization": f"Bearer {tok}"}).json()
    assert full["masked"] is False and full["citizen_name"] == "Ravi Patel" and full["certificate_type"]


def test_new_otp_when_an_expired_one_is_still_stored(client):
    """An expired code left in the table used to be deleted mid-request, and asking for a
    new OTP then crashed with a server error."""
    from datetime import datetime, timedelta
    services.otp.send("9990000001")
    with SessionLocal() as db:
        row = db.get(OtpCode, "9990000001")
        row.expires_at = datetime.utcnow() - timedelta(minutes=10)
        db.commit()
    r = client.post("/api/v1/auth/request-otp", json={"identifier": "9990000001"})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert db.get(OtpCode, "9990000001").expires_at > datetime.utcnow()
    # and twice in a row is fine too
    assert client.post("/api/v1/auth/request-otp", json={"identifier": "9990000001"}).status_code == 200
