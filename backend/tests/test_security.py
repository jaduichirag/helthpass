"""Security controls: sessions, passwords, approval gates, search limits, uploads, headers."""
import base64
import io

from app import services
from app.database import SessionLocal
from app.models import Doctor, Hospital, User
from app.security import hash_password
from tests.conftest import _login

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def _tokens(client, identifier, password=None, otp=None):
    r = client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password, "otp": otp})
    assert r.status_code == 200, r.text
    return r.json()


def _bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def _make_staff_user(email, password, user_type="hospital_admin", hospital_status="approved"):
    db = SessionLocal()
    u = db.query(User).filter(User.email == email).first()
    if not u:
        u = User(user_type=user_type, email=email, password_hash=hash_password(password), status="active")
        db.add(u)
        db.flush()
        if user_type == "hospital_admin":
            db.add(Hospital(hospital_name=f"Test {email}", city="Pune", state="MH", status=hospital_status,
                            admin_user_id=u.id))
        db.commit()
    db.close()


# ------------------------------------------------------------------ headers -- #
def test_security_headers_on_api(client):
    r = client.get("/api/v1/health")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "default-src 'none'" in h["content-security-policy"]
    assert "max-age" in h["strict-transport-security"]
    assert h["cache-control"] == "no-store"
    assert h["referrer-policy"] == "no-referrer"


def test_oversized_body_is_refused(client):
    r = client.post("/api/v1/auth/login", content=b"x", headers={"Content-Length": str(20 * 1024 * 1024),
                                                                   "Content-Type": "application/json"})
    assert r.status_code == 413


# ----------------------------------------------------------------- sessions -- #
def test_logout_ends_access_and_refresh_tokens(client):
    t = _tokens(client, "9990000001", otp="123456")
    assert client.get("/api/v1/auth/me", headers=_bearer(t["access_token"])).status_code == 200
    r = client.post("/api/v1/auth/logout", json={"refresh_token": t["refresh_token"]},
                    headers=_bearer(t["access_token"]))
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=_bearer(t["access_token"])).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


def test_refresh_tokens_work_once(client):
    t = _tokens(client, "9990000001", otp="123456")
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]})
    assert r.status_code == 200
    assert r.json()["refresh_token"] != t["refresh_token"]
    # the old one was rotated out
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


def test_sign_out_everywhere(client):
    a = _tokens(client, "9990000001", otp="123456")
    b = _tokens(client, "9990000001", otp="123456")
    assert client.post("/api/v1/auth/logout-all", headers=_bearer(a["access_token"])).status_code == 200
    for t in (a, b):
        assert client.get("/api/v1/auth/me", headers=_bearer(t["access_token"])).status_code == 401
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_login(client, "9990000001", otp="123456")).status_code == 200


def test_tampered_token_is_rejected(client):
    t = _tokens(client, "9990000001", otp="123456")["access_token"]
    head, body, sig = t.split(".")
    payload = base64.urlsafe_b64decode(body + "==").replace(b'"citizen"', b'"admin"')
    forged = ".".join([head, base64.urlsafe_b64encode(payload).decode().rstrip("="), sig])
    assert client.get("/api/v1/auth/me", headers=_bearer(forged)).status_code == 401
    none_alg = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').decode().rstrip("=")
    assert client.get("/api/v1/auth/me", headers=_bearer(f"{none_alg}.{body}.")).status_code == 401


def test_suspension_ends_sessions(client):
    _make_staff_user("suspend.me@test.in", "Suspend-me-123")
    victim = _login(client, "suspend.me@test.in", "Suspend-me-123")
    admin = _login(client, "admin@caremybit.in", "Admin@12345")
    uid = client.get("/api/v1/auth/me", headers=victim).json()["user_id"]
    assert client.post(f"/api/v1/admin/users/{uid}/suspend", headers=admin).status_code == 200
    assert client.get("/api/v1/auth/me", headers=victim).status_code in (401, 403)


# ---------------------------------------------------------------- passwords -- #
def test_change_password_needs_current_password_and_strength(client):
    _make_staff_user("pw.change@test.in", "Original-pass-1")
    t = _tokens(client, "pw.change@test.in", "Original-pass-1")
    h = _bearer(t["access_token"])
    r = client.post("/api/v1/auth/change-password", json={"new_password": "Brand-new-pass-2"}, headers=h)
    assert r.status_code == 400  # no current password
    r = client.post("/api/v1/auth/change-password",
                    json={"old_password": "wrong-one-99", "new_password": "Brand-new-pass-2"}, headers=h)
    assert r.status_code == 400
    r = client.post("/api/v1/auth/change-password",
                    json={"old_password": "Original-pass-1", "new_password": "onlyletterspass"}, headers=h)
    assert r.status_code == 400  # no digits
    r = client.post("/api/v1/auth/change-password",
                    json={"old_password": "Original-pass-1", "new_password": "Brand-new-pass-2"}, headers=h)
    assert r.status_code == 200
    # every session ends after a password change
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/login", json={"identifier": "pw.change@test.in",
                                                   "password": "Original-pass-1"}).status_code == 401
    _login(client, "pw.change@test.in", "Brand-new-pass-2")


def test_new_doctor_gets_a_random_one_time_password(client, city):
    r = client.post("/api/v1/hospitals/doctors", headers=city, json={
        "first_name": "Temp", "last_name": "Doc", "email": "temp.doc@test.in", "specialization": "ENT"})
    assert r.status_code == 200, r.text
    pw = r.json()["temporary_password"]
    assert pw and pw != "Doctor@123" and len(pw) >= 12
    assert client.post("/api/v1/auth/login", json={"identifier": "temp.doc@test.in",
                                                   "password": "Doctor@123"}).status_code == 401
    _login(client, "temp.doc@test.in", pw)
    # never shown again
    listed = client.get("/api/v1/hospitals/doctors", headers=city).json()
    assert all(not d.get("temporary_password") for d in listed)


def test_weak_hospital_registration_password_is_refused(client):
    r = client.post("/api/v1/hospitals/register", json={
        "hospital_name": "Weak Pw Clinic", "email": "weak@test.in", "admin_password": "aaaaaaaaaaaa"})
    assert r.status_code == 400


# ------------------------------------------------------------ approval gate -- #
def test_unapproved_hospital_cannot_see_patients(client, ravi_id):
    _make_staff_user("pending.hosp@test.in", "Pending-hosp-1", hospital_status="pending")
    h = _login(client, "pending.hosp@test.in", "Pending-hosp-1")
    assert client.get("/api/v1/hospitals/dashboard", headers=h).status_code == 200
    assert client.get("/api/v1/hospitals/patients/search", params={"q": "9990000001"}, headers=h).status_code == 403
    assert client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=h).status_code == 403
    assert client.get(f"/api/v1/visits/patient/{ravi_id}", headers=h).status_code == 403
    assert client.post("/api/v1/care-access/request", json={"citizen_id": ravi_id, "method": "otp"},
                       headers=h).status_code == 403


def test_unverified_doctor_cannot_see_patients(client, city, ravi_id):
    r = client.post("/api/v1/hospitals/doctors", headers=city, json={
        "first_name": "Pending", "email": "pending.doc@test.in", "specialization": "GP"})
    h = _login(client, "pending.doc@test.in", r.json()["temporary_password"])
    assert client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=h).status_code == 403
    db = SessionLocal()
    db.query(Doctor).filter(Doctor.email == "pending.doc@test.in").update({"status": "approved"})
    db.commit()
    db.close()
    assert client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=h).status_code == 200


# ------------------------------------------------------------------ search -- #
def test_patient_search_cannot_list_the_registry(client, city):
    assert client.get("/api/v1/hospitals/patients/search", params={"q": "a"}, headers=city).status_code == 400
    assert client.get("/api/v1/hospitals/patients/search", params={"q": "999"}, headers=city).json() == []
    assert client.get("/api/v1/hospitals/patients/search", params={"q": "000"}, headers=city).json() == []
    hits = client.get("/api/v1/hospitals/patients/search", params={"q": "9990000001"}, headers=city).json()
    assert len(hits) == 1
    assert client.get("/api/v1/hospitals/patients/search", params={"q": "Rav"}, headers=city).json()


def test_request_otp_does_not_reveal_accounts(client):
    a = client.post("/api/v1/auth/request-otp", json={"identifier": "9990000001"})
    b = client.post("/api/v1/auth/request-otp", json={"identifier": "9000000000"})
    assert a.status_code == b.status_code == 200
    assert a.json()["message"] == b.json()["message"]


def test_otp_is_burned_after_five_wrong_guesses(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(type(settings), "demo_otp", property(lambda self: False))
    code = services.otp.send("9111111111")
    for _ in range(5):
        assert not services.otp.verify("9111111111", "000000" if code != "000000" else "111111")
    assert not services.otp.verify("9111111111", code)


def test_login_is_rate_limited(client):
    codes = [client.post("/api/v1/auth/login", json={"identifier": "nobody@test.in", "password": "x" * 10}).status_code
             for _ in range(12)]
    assert 429 in codes


# ------------------------------------------------------------------ uploads -- #
def test_upload_rejects_html_and_disguised_files(client, city, ravi_id):
    def up(name, data, ctype):
        return client.post("/api/v1/documents", headers=city, data={"citizen_id": ravi_id},
                           files={"file": (name, io.BytesIO(data), ctype)})

    assert up("x.html", b"<html><script>alert(1)</script></html>", "text/html").status_code == 400
    assert up("report.pdf", b"<script>alert(1)</script>", "application/pdf").status_code == 400
    assert up("img.svg", b"<svg onload=alert(1)>", "image/svg+xml").status_code == 400
    assert up("big.pdf", PDF + b"0" * (10 * 1024 * 1024), "application/pdf").status_code == 400
    r = up("../../etc/report.pdf", PDF, "text/html")
    assert r.status_code == 200, r.text
    assert r.json()["content_type"] == "application/pdf"
    assert "/" not in r.json()["filename"]


def test_security_overview_lists_sign_ins(client):
    h = _login(client, "9990000001", otp="123456")
    body = client.get("/api/v1/auth/security", headers=h).json()
    assert body["sign_in_method"] == "otp"
    assert any(e["action"] == "auth.login" for e in body["events"])


def test_patient_search_accepts_a_scanned_health_card(client, city):
    hp = client.get("/api/v1/hospitals/patients/search", params={"q": "9990000001"}, headers=city).json()[0]["healthpass_id"]
    assert hp.startswith("CMB-")
    old = "HP-" + hp[4:]   # cards printed before the rename
    for q in (f"CAREMYBIT:{hp}", f"caremybit: {hp.lower()}", f"HEALTHPASS:{old}", old):
        hits = client.get("/api/v1/hospitals/patients/search", params={"q": q}, headers=city).json()
        assert [h["healthpass_id"] for h in hits] == [hp]
    assert client.get("/api/v1/hospitals/patients/search", params={"q": "HEALTHPASS:"}, headers=city).status_code == 400


def test_new_cards_say_caremybit_and_old_ids_still_log_in(client, ravi):
    qr = client.get("/api/v1/citizens/qr", headers=ravi).json()
    assert qr["payload"].startswith("CAREMYBIT:CMB-")
    hid = qr["payload"].split(":", 1)[1]
    r = client.post("/api/v1/auth/login", json={"identifier": "HP-" + hid[4:], "otp": "123456"})
    assert r.status_code == 200 and r.json()["healthpass_id"] == hid
