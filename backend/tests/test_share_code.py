"""Patient-made share codes: the hospital types or scans the code and gets the access the patient chose."""
from test_interop import _revoke_all


def _code(client, ravi, **body):
    r = client.post("/api/v1/care-access/share-code", json=body, headers=ravi)
    assert r.status_code == 200, r.text
    return r.json()


def test_full_share_code_gives_full_access_once(client, metro, ravi, ravi_id):
    _revoke_all(client, ravi)
    made = _code(client, ravi, scope="full", hours=24)
    assert len(made["code"]) == 6 and made["qr"] == f"CMBSHARE:{made['code']}" and made["status"] == "waiting"

    assert client.post("/api/v1/care-access/redeem", json={"code": "12345"}, headers=metro).status_code == 400
    r = client.post("/api/v1/care-access/redeem", json={"code": made["qr"]}, headers=metro)
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["status"] == "active" and g["scope"] == "full" and g["method"] == "code" and g["citizen_id"] == ravi_id
    assert g["duration_hours"] == 24

    body = client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=metro).json()
    assert body["access"]["full_access"] is True and body["access"]["scope"] == "full"

    # Used once; the patient sees who opened it.
    assert client.post("/api/v1/care-access/redeem", json={"code": made["code"]}, headers=metro).status_code == 400
    st = client.get(f"/api/v1/care-access/share-code/{made['id']}", headers=ravi).json()
    assert st["status"] == "used" and st["grant"]["hospital_name"] == "Metro Care Hospital"
    notes = client.get("/api/v1/citizens/notifications", headers=ravi).json()
    assert any(n["title"] == "Your share code was used" for n in notes)

    assert client.post(f"/api/v1/care-access/{g['id']}/revoke", headers=ravi).json()["status"] == "revoked"
    assert client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=metro).json()["access"]["full_access"] is False


def test_emergency_code_shows_allergies_and_conditions_only(client, metro, ravi, ravi_id):
    _revoke_all(client, ravi)
    made = _code(client, ravi, scope="emergency", hours=24 * 7)
    g = client.post("/api/v1/care-access/redeem", json={"code": made["code"]}, headers=metro).json()
    assert g["scope"] == "emergency"
    body = client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=metro).json()
    assert body["access"]["full_access"] is False and body["access"]["scope"] == "emergency"
    assert body["diseases"], "conditions from other hospitals are part of emergency details"
    # Only what Metro wrote itself; nothing from other hospitals.
    assert all(r["own_record"] for r in body["prescriptions"] + body["documents"])
    client.post(f"/api/v1/care-access/{g['id']}/revoke", headers=ravi)


def test_new_code_replaces_old_and_cancel_works(client, metro, ravi):
    _revoke_all(client, ravi)
    first = _code(client, ravi, scope="full", hours=24)
    second = _code(client, ravi, scope="full", hours=24 * 30)
    assert client.get(f"/api/v1/care-access/share-code/{first['id']}", headers=ravi).json()["status"] == "cancelled"
    assert client.delete(f"/api/v1/care-access/share-code/{second['id']}", headers=ravi).json()["status"] == "cancelled"
    if first["code"] != second["code"]:
        assert client.post("/api/v1/care-access/redeem", json={"code": first["code"]}, headers=metro).status_code == 400
    assert client.post("/api/v1/care-access/redeem", json={"code": second["code"]}, headers=metro).status_code == 400


def test_share_code_choices_are_checked(client, ravi, metro):
    assert client.post("/api/v1/care-access/share-code", json={"scope": "all", "hours": 24}, headers=ravi).status_code == 400
    assert client.post("/api/v1/care-access/share-code", json={"scope": "full", "hours": 5}, headers=ravi).status_code == 400
    # Only patients make codes; only hospital staff use them.
    assert client.post("/api/v1/care-access/share-code", json={"scope": "full", "hours": 24}, headers=metro).status_code in (401, 403)
    assert client.post("/api/v1/care-access/redeem", json={"code": "123456"}, headers=ravi).status_code in (401, 403)


def test_some_records_code_shares_only_the_picked_records(client, metro, ravi, ravi_id):
    _revoke_all(client, ravi)
    # Nothing picked, or only ids that are not this patient's: refused.
    assert client.post("/api/v1/care-access/share-code", json={"scope": "some", "hours": 24, "items": []},
                       headers=ravi).status_code == 400
    assert client.post("/api/v1/care-access/share-code", json={"scope": "some", "hours": 24, "items": ["not-a-record"]},
                       headers=ravi).status_code == 400

    before = client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=metro).json()
    others = [e for e in client.get("/api/v1/citizens/timeline", headers=ravi).json()
              if e["kind"] in ("prescription", "visit", "document", "report") and e["hospital"] != "Metro Care Hospital"]
    assert len(others) >= 2, "the demo patient has records from another hospital"
    picked, left_out = others[0], others[1:]

    made = _code(client, ravi, scope="some", hours=24, items=[picked["ref_id"], "not-a-record"])
    assert made["items_count"] == 1
    g = client.post("/api/v1/care-access/redeem", json={"code": made["code"]}, headers=metro).json()
    assert g["scope"] == "some" and g["items_count"] == 1

    body = client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=metro).json()
    assert body["access"]["full_access"] is False and body["access"]["scope"] == "some"
    seen = {r["id"] for k in ("prescriptions", "visits", "documents", "reports") for r in body[k]}
    assert picked["ref_id"] in seen
    assert not any(e["ref_id"] in seen for e in left_out if e["ref_id"] != picked["ref_id"])
    assert body["access"]["hidden_records"] == before["access"]["hidden_records"] - 1
    assert body["allergies"], "allergies always go with shared records"

    client.post(f"/api/v1/care-access/{g['id']}/revoke", headers=ravi)
    after = client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=metro).json()
    assert picked["ref_id"] not in {r["id"] for k in ("prescriptions", "visits", "documents", "reports") for r in after[k]}
