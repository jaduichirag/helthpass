"""Mobile numbers are 10-digit Indian numbers everywhere they are entered."""
import pytest

from app.contact import clean_mobile, clean_optional_mobile


@pytest.mark.parametrize("raw,ok", [
    ("9876543210", "9876543210"), ("+91 98765 43210", "9876543210"), ("91-9876543210", "9876543210"),
    ("98765 43210", "9876543210"),
])
def test_clean_accepts_common_forms(raw, ok):
    assert clean_mobile(raw) == ok


@pytest.mark.parametrize("raw", ["98765432101", "987654321", "1234567890", "5876543210", "abc", "98765432100000"])
def test_clean_refuses_wrong_numbers(raw):
    with pytest.raises(Exception):
        clean_mobile(raw)


def test_optional_blank_is_none():
    assert clean_optional_mobile("") is None and clean_optional_mobile(None) is None and clean_optional_mobile("  ") is None


def test_every_form_refuses_long_numbers(client, city, ravi):
    long = "98765432101"
    # citizen sign-up
    r = client.post("/api/v1/auth/register", json={"aadhaar_number": "999988887777", "mobile_number": long, "first_name": "Long"})
    assert r.status_code in (400, 422)
    # hospital desk registration
    r = client.post("/api/v1/hospitals/patients/register", headers=city,
                    json={"aadhaar_number": "999988887771", "mobile_number": long, "first_name": "Long"})
    assert r.status_code == 400 and "10-digit" in r.json()["detail"]
    # desk registration with a number that is already someone's account
    r = client.post("/api/v1/hospitals/patients/register", headers=city,
                    json={"aadhaar_number": "999988887772", "mobile_number": "9990000002", "first_name": "Dup"})
    assert r.status_code == 409
    # emergency contact
    assert client.post("/api/v1/citizens/emergency-contacts", headers=ravi,
                       json={"name": "X", "mobile_number": long}).status_code == 400
    r = client.post("/api/v1/citizens/emergency-contacts", headers=ravi, json={"name": "Y", "mobile_number": "+91 98111 22233"})
    assert r.status_code == 200 and r.json()["mobile_number"] == "9811122233"
    # staff and doctors
    assert client.post("/api/v1/hospitals/staff", headers=city, json={"role": "nurse", "first_name": "N",
                       "email": "n.long@cityhospital.in", "mobile": long}).status_code == 400
    assert client.post("/api/v1/hospitals/doctors", headers=city, json={"first_name": "D",
                       "email": "d.long@cityhospital.in", "mobile": long}).status_code == 400
