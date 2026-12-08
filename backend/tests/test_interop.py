"""Hospital-to-hospital access (consent) and the FHIR R4 integration API."""
import base64

FHIR = "/fhir/r4"


def _revoke_all(client, ravi):
    for g in client.get("/api/v1/care-access/mine", headers=ravi).json():
        if g["status"] in ("active", "pending"):
            client.post(f"/api/v1/care-access/{g['id']}/revoke", headers=ravi)


# ----------------------------------------------------------- portal consent -- #
def test_other_hospital_sees_only_identity_without_consent(client, metro, ravi, ravi_id):
    _revoke_all(client, ravi)
    r = client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=metro)
    assert r.status_code == 200
    body = r.json()
    assert body["profile"]["first_name"] == "Ravi"
    assert body["access"]["full_access"] is False
    assert body["access"]["hidden_records"] > 0
    assert body["diseases"] == [] and body["prescriptions"] == [] and body["documents"] == []
    # visits and documents endpoints apply the same rule
    assert client.get(f"/api/v1/visits/patient/{ravi_id}", headers=metro).json() == []
    assert client.get("/api/v1/documents", params={"citizen_id": ravi_id}, headers=metro).json() == []


def test_own_hospital_always_sees_its_records(client, city, ravi, ravi_id):
    _revoke_all(client, ravi)
    body = client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=city).json()
    assert body["diseases"], "City General wrote these records, so it sees them"
    assert all(d["own_record"] and d["hospital_name"] == "City General Hospital" for d in body["diseases"])


def test_desk_otp_flow_grants_then_revoke_removes(client, metro, ravi, ravi_id):
    _revoke_all(client, ravi)
    r = client.post("/api/v1/care-access/request", json={"citizen_id": ravi_id, "method": "otp", "days": 7},
                    headers=metro)
    assert r.status_code == 200, r.text
    grant = r.json()
    assert grant["status"] == "pending"
    assert client.post(f"/api/v1/care-access/{grant['id']}/verify-otp", json={"otp": "000000"},
                       headers=metro).status_code == 400
    r = client.post(f"/api/v1/care-access/{grant['id']}/verify-otp", json={"otp": "123456"}, headers=metro)
    assert r.json()["status"] == "active"

    body = client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=metro).json()
    assert body["access"]["full_access"] is True
    assert any(d["hospital_name"] == "City General Hospital" and not d["own_record"] for d in body["diseases"])
    assert client.get(f"/api/v1/visits/patient/{ravi_id}", headers=metro).json()

    mine = client.get("/api/v1/care-access/mine", headers=ravi).json()
    assert any(g["id"] == grant["id"] and g["hospital_name"] == "Metro Care Hospital" for g in mine)
    assert client.post(f"/api/v1/care-access/{grant['id']}/revoke", headers=ravi).json()["status"] == "revoked"
    assert client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=metro).json()["access"]["full_access"] is False


def test_app_approval_and_rejection(client, metro, ravi, ravi_id):
    _revoke_all(client, ravi)
    g = client.post("/api/v1/care-access/request", json={"citizen_id": ravi_id, "method": "app",
                                                         "reason": "Follow-up"}, headers=metro).json()
    assert g["status"] == "pending"
    notes = client.get("/api/v1/citizens/notifications", headers=ravi)
    assert any("Metro Care" in (n.get("message") or "") for n in notes.json())
    # a hospital cannot approve on the patient's behalf
    assert client.post(f"/api/v1/care-access/{g['id']}/approve", headers=metro).status_code == 403
    assert client.post(f"/api/v1/care-access/{g['id']}/approve", headers=ravi).json()["status"] == "active"
    assert client.post(f"/api/v1/care-access/{g['id']}/approve", headers=ravi).status_code == 409

    g2 = client.post("/api/v1/care-access/request", json={"citizen_id": ravi_id, "method": "app"},
                     headers=metro).json()
    assert client.post(f"/api/v1/care-access/{g2['id']}/reject", headers=ravi).json()["status"] == "rejected"
    _revoke_all(client, ravi)


def test_break_glass_needs_reason_and_is_short(client, metro, ravi, ravi_id):
    _revoke_all(client, ravi)
    r = client.post("/api/v1/care-access/request", json={"citizen_id": ravi_id, "method": "break_glass"},
                    headers=metro)
    assert r.status_code == 400
    r = client.post("/api/v1/care-access/request",
                    json={"citizen_id": ravi_id, "method": "break_glass", "reason": "Unconscious after accident"},
                    headers=metro)
    g = r.json()
    assert g["status"] == "active" and g["method"] == "break_glass"
    _revoke_all(client, ravi)


def test_document_download_needs_consent(client, metro, city, ravi, ravi_id):
    _revoke_all(client, ravi)
    docs = client.get("/api/v1/documents", params={"citizen_id": ravi_id}, headers=city).json()
    assert docs
    r = client.get(f"/api/v1/documents/{docs[0]['id']}/download", headers=metro)
    assert r.status_code == 403


# ------------------------------------------------------------------ API keys -- #
def _new_key(client, headers, scopes=("read", "write")):
    r = client.post("/api/v1/hospitals/api-keys", json={"name": "Test HIS", "scopes": list(scopes)},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_api_key_lifecycle(client, metro):
    k = _new_key(client, metro)
    assert k["key"].startswith("hp_live_")
    listed = client.get("/api/v1/hospitals/api-keys", headers=metro).json()
    assert all("key" not in x for x in listed)
    h = {"Authorization": f"Bearer {k['key']}"}
    assert client.get(f"{FHIR}/Consent", headers=h).status_code == 200
    client.delete(f"/api/v1/hospitals/api-keys/{k['id']}", headers=metro)
    r = client.get(f"{FHIR}/Consent", headers=h)
    assert r.status_code == 401
    assert r.json()["resourceType"] == "OperationOutcome"
    assert r.headers["content-type"].startswith("application/fhir+json")


def test_only_hospital_admin_manages_keys(client, ravi):
    assert client.get("/api/v1/hospitals/api-keys", headers=ravi).status_code == 403


# --------------------------------------------------------------------- FHIR -- #
def test_metadata_is_public(client):
    r = client.get(f"{FHIR}/metadata")
    assert r.status_code == 200 and r.json()["fhirVersion"] == "4.0.1"


def test_fhir_end_to_end(client, metro, city, ravi, ravi_id):
    _revoke_all(client, ravi)
    h = {"Authorization": f"Bearer {_new_key(client, metro)['key']}"}

    # 1. find the patient by HealthPass ID
    hp_id = client.get(f"{FHIR}/Patient/{ravi_id}", headers=h).json()["identifier"][0]["value"]
    found = client.get(f"{FHIR}/Patient", params={"identifier": hp_id}, headers=h).json()
    assert found["total"] == 1 and found["entry"][0]["resource"]["id"] == ravi_id

    # 2. without consent: only identity, tagged own-records-only
    every = client.get(f"{FHIR}/Patient/{ravi_id}/$everything", headers=h).json()
    assert [e["resource"]["resourceType"] for e in every["entry"]] == ["Patient"]
    assert every["meta"]["tag"][0]["code"] == "own-records-only"

    # 3. send records in one transaction (new encounter + 2 meds in one prescription + a document)
    pdf = base64.b64encode(b"%PDF-1.4 test discharge").decode()
    tx = {"resourceType": "Bundle", "type": "transaction", "entry": [
        {"fullUrl": "urn:uuid:enc1", "request": {"method": "POST", "url": "Encounter"},
         "resource": {"resourceType": "Encounter", "status": "finished", "class": {"code": "EMER"},
                      "subject": {"reference": f"Patient/{ravi_id}"},
                      "reasonCode": [{"text": "Chest pain"}], "period": {"start": "2026-11-01T10:00:00Z"}}},
        *[{"request": {"method": "POST", "url": "MedicationRequest"},
           "resource": {"resourceType": "MedicationRequest", "status": "active", "intent": "order",
                        "subject": {"reference": f"Patient/{ravi_id}"},
                        "groupIdentifier": {"value": "HIS-RX-77"},
                        "medicationCodeableConcept": {"text": med},
                        "dosageInstruction": [{"text": "1 tablet", "timing": {"code": {"text": "twice daily"}}}]}}
          for med in ("Aspirin 75mg", "Atorvastatin 20mg")],
        {"request": {"method": "POST", "url": "DocumentReference"},
         "resource": {"resourceType": "DocumentReference", "status": "current", "type": {"text": "Discharge Summary"},
                      "subject": {"reference": f"Patient/{ravi_id}"},
                      "content": [{"attachment": {"contentType": "application/pdf", "title": "discharge.pdf",
                                                  "data": pdf}}]}},
    ]}
    r = client.post(FHIR, json=tx, headers=h)
    assert r.status_code == 200, r.text
    resp = r.json()
    assert resp["type"] == "transaction-response" and len(resp["entry"]) == 4
    meds = [e["resource"] for e in resp["entry"] if e["resource"]["resourceType"] == "MedicationRequest"]
    assert meds[0]["groupIdentifier"]["value"] == meds[1]["groupIdentifier"]["value"]
    assert meds[0]["groupIdentifier"]["value"].startswith("RX-")
    assert meds[0]["extension"][0]["valueReference"]["display"] == "Metro Care Hospital"
    doc_ref = resp["entry"][3]["resource"]
    binary = client.get(doc_ref["content"][0]["attachment"]["url"].replace("http://testserver", ""), headers=h)
    assert binary.status_code == 200 and binary.content.startswith(b"%PDF")

    # 4. Metro sees its own new records; City General doesn't see Metro's without consent
    every = client.get(f"{FHIR}/Patient/{ravi_id}/$everything", headers=h).json()
    assert {e["resource"]["resourceType"] for e in every["entry"]} >= {"Encounter", "MedicationRequest"}
    city_view = client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=city).json()
    assert not any(p["hospital_name"] == "Metro Care Hospital" for p in city_view["prescriptions"])

    # ... and the patient sees everything, with where it came from
    hist = client.get("/api/v1/citizens/timeline", headers=ravi)
    assert hist.status_code == 200
    assert any(e.get("hospital") == "Metro Care Hospital" for e in hist.json())

    # 5. consent through the API (desk OTP) unlocks City General's records
    consent = client.post(f"{FHIR}/Patient/{ravi_id}/$request-access", headers=h,
                          json={"resourceType": "Parameters", "parameter": [
                              {"name": "method", "valueCode": "otp"}, {"name": "days", "valueInteger": 1}]})
    assert consent.status_code == 201 and consent.json()["status"] == "proposed"
    cid = consent.json()["id"]
    r = client.post(f"{FHIR}/Consent/{cid}/$verify-otp", headers=h,
                    json={"resourceType": "Parameters", "parameter": [{"name": "otp", "valueString": "123456"}]})
    assert r.json()["status"] == "active"
    every = client.get(f"{FHIR}/Patient/{ravi_id}/$everything", headers=h).json()
    assert every["meta"]["tag"][0]["code"] == "full"
    recorded_by = {e["resource"].get("extension", [{}])[0].get("valueReference", {}).get("display")
                   for e in every["entry"] if e["resource"]["resourceType"] == "Condition"}
    assert "City General Hospital" in recorded_by
    _revoke_all(client, ravi)


def test_fhir_single_create_and_validation(client, metro, ravi_id):
    h = {"Authorization": f"Bearer {_new_key(client, metro)['key']}"}
    r = client.post(f"{FHIR}/Condition", headers=h, json={
        "resourceType": "Condition", "subject": {"reference": f"Patient/{ravi_id}"},
        "code": {"text": "Hypertension"}, "onsetDateTime": "2026-10-10"})
    assert r.status_code == 201 and r.headers["location"].endswith(r.json()["id"])
    bad = client.post(f"{FHIR}/Condition", headers=h, json={"resourceType": "Condition",
                                                            "subject": {"reference": f"Patient/{ravi_id}"}})
    assert bad.status_code == 400 and bad.json()["resourceType"] == "OperationOutcome"
    assert client.get(f"{FHIR}/Observation?patient={ravi_id}", headers=h).status_code == 404


def test_transaction_is_all_or_nothing(client, metro, ravi_id):
    h = {"Authorization": f"Bearer {_new_key(client, metro)['key']}"}
    before = client.get(f"{FHIR}/Immunization", params={"patient": ravi_id}, headers=h).json()["total"]
    tx = {"resourceType": "Bundle", "type": "transaction", "entry": [
        {"request": {"method": "POST"}, "resource": {"resourceType": "Immunization", "status": "completed",
                                                     "patient": {"reference": f"Patient/{ravi_id}"},
                                                     "vaccineCode": {"text": "Tdap"}}},
        {"request": {"method": "POST"}, "resource": {"resourceType": "Condition",
                                                     "subject": {"reference": f"Patient/{ravi_id}"}}},  # invalid
    ]}
    r = client.post(FHIR, json=tx, headers=h)
    assert r.status_code == 400 and "rolled back" in r.json()["issue"][0]["diagnostics"]
    after = client.get(f"{FHIR}/Immunization", params={"patient": ravi_id}, headers=h).json()["total"]
    assert after == before


def test_new_patient_via_fhir_and_read_only_key(client, metro):
    k = _new_key(client, metro, scopes=("read",))
    ro = {"Authorization": f"Bearer {k['key']}"}
    patient = {"resourceType": "Patient",
               "identifier": [{"system": "https://healthpass.in/fhir/sid/aadhaar", "value": "555566667777"}],
               "name": [{"family": "Kumar", "given": ["Asha"]}], "gender": "female", "birthDate": "1990-01-02",
               "telecom": [{"system": "phone", "value": "+91 98200 12345"}]}
    assert client.post(f"{FHIR}/Patient", json=patient, headers=ro).status_code == 403
    rw = {"Authorization": f"Bearer {_new_key(client, metro)['key']}"}
    r = client.post(f"{FHIR}/Patient", json=patient, headers=rw)
    assert r.status_code == 201
    assert r.json()["identifier"][0]["value"].startswith("HP-")
    again = client.post(f"{FHIR}/Patient", json=patient, headers=rw)
    assert again.status_code == 200 and again.json()["id"] == r.json()["id"]
    found = client.get(f"{FHIR}/Patient", params={"phone": "9820012345"}, headers=ro).json()
    assert found["total"] == 1
