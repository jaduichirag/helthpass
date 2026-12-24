"""Data behind the readable logs and the staff dashboard."""
from tests.conftest import _login


def test_access_log_names_who_looked(client, city, ravi, ravi_id):
    client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=city)
    rows = client.get("/api/v1/citizens/access-logs", headers=ravi).json()
    assert any(r["actor_name"] == "City General Hospital" and r["action"].startswith("patient.profile.viewed")
               for r in rows)


def test_hospital_activity_is_work_not_sign_ins(client, city, ravi_id):
    client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=city)
    rows = client.get("/api/v1/hospitals/activity", headers=city).json()
    assert rows and not any(r["action"].startswith("auth.") for r in rows)
    assert any(r["actor_name"] == "City General Hospital" for r in rows)


def test_admin_audit_has_actor_and_patient_names(client, city, ravi_id):
    client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=city)
    admin = _login(client, "admin@healthpass.in", "Admin@12345")
    rows = client.get("/api/v1/admin/audit", headers=admin).json()
    assert any(r["actor_name"] == "City General Hospital" and r["target_name"] == "Ravi Patel" for r in rows)


def test_dashboard_for_admin_and_doctor(client, city, ravi_id):
    client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=city)
    d = client.get("/api/v1/hospitals/dashboard", headers=city).json()
    assert d["role"] == "hospital_admin" and d["me"] is None
    assert any(p["name"] == "Ravi Patel" for p in d["recent_patients"])
    doc = _login(client, "dr.sharma@cityhospital.in", "Doctor@123")
    d = client.get("/api/v1/hospitals/dashboard", headers=doc).json()
    assert d["me"]["name"].startswith("Dr. ") and d["me"]["status"] == "approved"
    assert isinstance(d["today"], list) and "records_added_30d" in d


def test_pending_hospital_can_set_up_but_not_see_patients(client, ravi_id):
    sun = _login(client, "sunrise.clinic@healthpass.in", "Hospital@123")
    assert client.get("/api/v1/hospitals/departments", headers=sun).status_code == 200
    assert client.post("/api/v1/hospitals/departments", headers=sun, json={"department_name": "OPD"}).status_code == 200
    assert client.get("/api/v1/hospitals/doctors", headers=sun).status_code == 200
    assert client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=sun).status_code == 403
    assert client.get("/api/v1/hospitals/patients/search?q=Ravi", headers=sun).status_code == 403


def test_hospital_admin_can_reset_doctor_password(client, city):
    docs = client.get("/api/v1/hospitals/doctors", headers=city).json()
    sharma = next(d for d in docs if d["email"] == "dr.sharma@cityhospital.in")
    old = _login(client, "dr.sharma@cityhospital.in", "Doctor@123")
    r = client.post(f"/api/v1/hospitals/doctors/{sharma['id']}/reset-password", headers=city)
    assert r.status_code == 200
    temp = r.json()["temporary_password"]
    # old session is signed out, new one-time password works
    assert client.get("/api/v1/hospitals/dashboard", headers=old).status_code == 401
    assert _login(client, "dr.sharma@cityhospital.in", temp)
    # another hospital cannot reset it
    sun = _login(client, "sunrise.clinic@healthpass.in", "Hospital@123")
    assert client.post(f"/api/v1/hospitals/doctors/{sharma['id']}/reset-password", headers=sun).status_code in (403, 404)
