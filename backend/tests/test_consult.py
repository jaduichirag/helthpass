"""The doctor's one-screen consultation: saved in one request, with an allergy check."""
import pytest

from app.allergy_check import clashes
from conftest import _login


@pytest.fixture
def doctor(client):
    return _login(client, "dr.sharma@cityhospital.in", "Doctor@123")


def test_allergy_groups():
    assert clashes("Co-trimoxazole 960 mg", [("Sulfa drugs", "severe")])[0]["group"] == "sulfa drug"
    assert clashes("Amoxicillin", [("Penicillin", None)])
    assert clashes("Ibuprofen 400", [("NSAIDs", None)])
    assert clashes("Paracetamol", [("Penicillin", None), ("Sulfa", None)]) == []
    assert clashes("", [("Sulfa", None)]) == []


def test_consult_saves_everything_at_once(client, doctor, ravi, ravi_id):
    body = {
        "citizen_id": ravi_id, "complaint": "Dizzy in the mornings", "diagnosis": "Hypertension, poorly controlled",
        "vitals": {"bp_systolic": 150, "bp_diastolic": 92, "pulse": 78},
        "medicines": [{"medicine_name": "Amlodipine", "dosage": "10 mg", "frequency": "1-0-0", "duration": "30 days"}],
        "tests": ["HbA1c", "Kidney function"], "advice": "Less salt", "follow_up_date": "2030-01-10",
    }
    r = client.post("/api/v1/visits/consult", json=body, headers=doctor)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["visit_id"] and out["prescription_number"]

    tl = client.get("/api/v1/citizens/timeline", headers=ravi).json()
    rx = next(e for e in tl if e["kind"] == "prescription" and e["title"].endswith(out["prescription_number"]))
    assert rx["items"][0]["medicine"] == "Amlodipine" and rx["items"][0]["frequency"] == "1-0-0"
    visit = next(e for e in tl if e["kind"] == "visit" and e["ref_id"] == out["visit_id"])
    labels = {d["label"]: d["value"] for d in visit["details"]}
    assert labels["Tests"] == "HbA1c, Kidney function" and "Follow-up" in labels
    assert any(e["kind"] == "vitals" and "150/92" in (e["description"] or "") for e in tl)


def test_consult_needs_something_and_checks_allergies(client, doctor, ravi, ravi_id):
    assert client.post("/api/v1/visits/consult", json={"citizen_id": ravi_id}, headers=doctor).status_code == 400
    client.post("/api/v1/allergies", json={"allergen": "Sulfa drugs", "severity": "severe"}, headers=ravi)
    body = {"citizen_id": ravi_id, "diagnosis": "UTI",
            "medicines": [{"medicine_name": "Co-trimoxazole", "dosage": "960 mg", "frequency": "1-0-1"}]}
    r = client.post("/api/v1/visits/consult", json=body, headers=doctor)
    assert r.status_code == 409
    assert r.json()["detail"]["allergy_clashes"][0]["group"] == "sulfa drug"
    # The doctor saw the warning and still prescribes it.
    assert client.post("/api/v1/visits/consult", json={**body, "allergy_checked": True}, headers=doctor).status_code == 200


def test_patients_and_desk_cannot_finish_a_consult(client, ravi, ravi_id):
    assert client.post("/api/v1/visits/consult", json={"citizen_id": ravi_id, "complaint": "x"}, headers=ravi).status_code == 403
