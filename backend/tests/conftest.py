"""Test setup: a throwaway SQLite database + local file storage, demo data seeded."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="healthpass-test-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{_tmp}/test.db",
    "FILE_STORAGE_DIR": f"{_tmp}/storage",
    "ENV": "development",
    "SEED_DEMO_DATA": "true",
    "DEMO_OTP": "true",
    "SUPABASE_URL": "",
    "SUPABASE_SERVICE_KEY": "",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

import seed  # noqa: E402
from app import ratelimit  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Hospital, User  # noqa: E402
from app.security import hash_password  # noqa: E402

seed.run()

# A second approved hospital, so we can test what one hospital sees of another's records.
_db = SessionLocal()
if not _db.query(User).filter(User.email == "metro@test.in").first():
    u = User(user_type="hospital_admin", email="metro@test.in", password_hash=hash_password("Metro@12345"),
             status="active")
    _db.add(u)
    _db.flush()
    _db.add(Hospital(hospital_code="HSP-TST-0099", hospital_name="Metro Care Hospital", city="Mumbai",
                     state="Maharashtra", status="approved", admin_user_id=u.id))
    _db.commit()
_db.close()


@pytest.fixture(autouse=True)
def _no_rate_limits():
    ratelimit.reset()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, identifier, password=None, otp=None):
    r = client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password, "otp": otp})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def city(client):
    return _login(client, "city.hospital@healthpass.in", "Hospital@123")


@pytest.fixture
def metro(client):
    return _login(client, "metro@test.in", "Metro@12345")


@pytest.fixture
def ravi(client):
    return _login(client, "9990000001", otp="123456")


@pytest.fixture
def ravi_id(client, city):
    r = client.get("/api/v1/hospitals/patients/search", params={"q": "HP-IND-GJ-2026-00000001"}, headers=city)
    hits = r.json()
    if not hits:  # healthpass ids include the current year
        hits = client.get("/api/v1/hospitals/patients/search", params={"q": "9990000001"}, headers=city).json()
    return hits[0]["citizen_id"]
