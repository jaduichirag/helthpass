"""Hospital operations: staff roles, visiting doctors, the appointment queue,
vitals / admissions / referrals, and hospital visit-note formats."""
from tests.conftest import _login

H = "/api/v1/hospitals"


def _add_staff(client, admin, role, email):
    r = client.post(f"{H}/staff", headers=admin, json={"role": role, "first_name": role.title(), "last_name": "Test",
                                                       "email": email, "department": "OPD"})
    assert r.status_code == 200, r.text
    return r.json(), _login(client, email, r.json()["temporary_password"])


def _new_doctor(client, admin_hdr, email, reg):
    r = client.post(f"{H}/doctors", headers=admin_hdr, json={"first_name": "Visit", "last_name": "Ing",
                                                              "email": email, "registration_number": reg})
    assert r.status_code == 200, r.text
    d = r.json()
    admin = _login(client, "admin@caremybit.in", "Admin@12345")
    assert client.post(f"/api/v1/admin/doctors/{d['id']}/action", headers=admin,
                       json={"action": "approve"}).status_code == 200
    return d, _login(client, email, d["temporary_password"])


def test_receptionist_runs_front_desk_but_sees_no_records(client, city, ravi_id):
    member, rec = _add_staff(client, city, "receptionist", "desk1@cityhospital.in")
    me = client.get(f"{H}/dashboard", headers=rec).json()
    assert me["role"] == "receptionist" and me["staff"]["name"] == "Receptionist Test"
    assert client.get(f"{H}/patients/search?q=Ravi", headers=rec).status_code == 200
    p = client.get(f"{H}/patients/{ravi_id}", headers=rec).json()
    assert p["front_desk"] and p["prescriptions"] == [] and p["visits"] == [] and p["profile"]["first_name"] == "Ravi"
    # no clinical writes, no emergency access, no admin pages
    assert client.post(f"{H}/prescriptions", headers=rec, json={"citizen_id": ravi_id, "items": []}).status_code == 403
    assert client.post("/api/v1/visits", headers=rec, json={"citizen_id": ravi_id, "reason": "x"}).status_code == 403
    assert client.post(f"{H}/vitals", headers=rec, json={"citizen_id": ravi_id, "pulse": 80}).status_code == 403
    assert client.post("/api/v1/care-access/request", headers=rec,
                       json={"citizen_id": ravi_id, "method": "break_glass", "reason": "x"}).status_code == 403
    assert client.get(f"{H}/staff", headers=rec).status_code == 403
    assert client.get(f"/api/v1/documents?citizen_id={ravi_id}", headers=rec).status_code in (403, 422)
    # deactivating signs them out
    assert client.put(f"{H}/staff/{member['id']}/deactivate", headers=city).status_code == 200
    assert client.get(f"{H}/dashboard", headers=rec).status_code == 401


def test_nurse_records_vitals_but_not_prescriptions(client, city, ravi_id, ravi):
    _, nurse = _add_staff(client, city, "nurse", "nurse1@cityhospital.in")
    r = client.post(f"{H}/vitals", headers=nurse, json={"citizen_id": ravi_id, "bp_systolic": 128,
                                                         "bp_diastolic": 84, "pulse": 76, "temperature_f": 98.6})
    assert r.status_code == 200 and r.json()["recorded_by_name"] == "Nurse Nurse Test"
    assert client.post(f"{H}/vitals", headers=nurse, json={"citizen_id": ravi_id}).status_code == 400
    assert client.post(f"{H}/vitals", headers=nurse, json={"citizen_id": ravi_id, "spo2": 140}).status_code == 422
    assert client.post(f"{H}/prescriptions", headers=nurse, json={"citizen_id": ravi_id, "items": []}).status_code == 403
    assert any(v["bp_systolic"] == 128 for v in client.get(f"{H}/patients/{ravi_id}", headers=nurse).json()["vitals"])
    assert any(e["kind"] == "vitals" and "BP 128/84" in e["description"]
               for e in client.get("/api/v1/citizens/timeline", headers=ravi).json())
    acts = client.get(f"{H}/activity", headers=city).json()
    assert any(a["action"] == "record.vitals.created" and a["actor_name"].startswith("Nurse ") for a in acts)


def test_queue_walk_in_tokens_reassign_and_doctor_flow(client, city, ravi_id, ravi):
    docs = client.get(f"{H}/doctors", headers=city).json()
    sharma = next(d for d in docs if d["email"] == "dr.sharma@cityhospital.in")
    _, desk = _add_staff(client, city, "receptionist", "desk2@cityhospital.in")
    a = client.post(f"{H}/appointments", headers=desk, json={"citizen_id": ravi_id, "walk_in": True,
                                                             "reason": "Fever"}).json()
    b = client.post(f"{H}/appointments", headers=desk, json={"citizen_id": ravi_id, "walk_in": True}).json()
    assert a["status"] == "waiting" and b["token_number"] == a["token_number"] + 1
    # booking needs a time, and a doctor who works here
    assert client.post(f"{H}/appointments", headers=desk, json={"citizen_id": ravi_id}).status_code == 400
    metro = _login(client, "metro@test.in", "Metro@12345")
    assert client.post(f"{H}/appointments", headers=metro, json={"citizen_id": ravi_id, "walk_in": True,
                                                                  "doctor_id": sharma["id"]}).status_code == 400
    # reception assigns the doctor by hand; the patient is told
    r = client.patch(f"{H}/appointments/{a['id']}", headers=desk, json={"doctor_id": sharma["id"]})
    assert r.json()["doctor"]["id"] == sharma["id"]
    notes = client.get("/api/v1/citizens/notifications", headers=ravi).json()
    assert any(n["title"] == "Appointment changed" for n in notes)
    # reception can't start a consultation; the doctor can, and it shows in their queue
    assert client.post(f"{H}/appointments/{a['id']}/status", headers=desk, json={"action": "start"}).status_code == 403
    doc = _login(client, "dr.sharma@cityhospital.in", "Doctor@123")
    mine = client.get(f"{H}/appointments?mine=true", headers=doc).json()
    assert a["id"] in [x["id"] for x in mine] and b["id"] not in [x["id"] for x in mine]
    assert client.post(f"{H}/appointments/{a['id']}/status", headers=doc, json={"action": "start"}).json()["status"] == "in_consultation"
    # writing the visit from the appointment completes it, with a follow-up the patient sees
    v = client.post("/api/v1/visits", headers=doc, json={"citizen_id": ravi_id, "reason": "Fever", "appointment_id": a["id"],
                                                         "follow_up_date": "2099-01-15"})
    assert v.status_code == 200
    assert next(x for x in client.get(f"{H}/appointments", headers=desk).json() if x["id"] == a["id"])["status"] == "completed"
    mine = client.get("/api/v1/appointments/mine", headers=ravi).json()
    assert any(f["date"] == "2099-01-15" for f in mine["follow_ups"])
    # manual corrections: cancel and reopen
    assert client.post(f"{H}/appointments/{b['id']}/status", headers=desk, json={"action": "cancel"}).json()["status"] == "cancelled"
    assert client.post(f"{H}/appointments/{b['id']}/status", headers=desk, json={"action": "reopen"}).json()["status"] == "waiting"
    assert client.get(f"{H}/dashboard", headers=desk).json()["queue"]["waiting"] >= 1


def test_patient_can_cancel_a_booking(client, city, ravi_id, ravi):
    a = client.post(f"{H}/appointments", headers=city, json={"citizen_id": ravi_id,
                                                             "scheduled_at": "2099-03-01T05:00:00Z"}).json()
    assert a["status"] == "scheduled"
    assert client.post(f"/api/v1/appointments/mine/{a['id']}/cancel", headers=ravi).status_code == 200
    metro = _login(client, "metro@test.in", "Metro@12345")
    assert client.post(f"{H}/appointments/{a['id']}/status", headers=metro, json={"action": "reopen"}).status_code == 404


def test_visiting_doctor_invite_accept_switch_and_records_tagged(client, city, metro, ravi_id):
    d, doc = _new_doctor(client, city, "visitor@cityhospital.in", "GMC-VIS-1")
    # wrong registration number is refused
    assert client.post(f"{H}/doctors/visiting", headers=metro,
                       json={"doctor_code": d["doctor_code"], "registration_number": "nope"}).status_code == 404
    inv = client.post(f"{H}/doctors/visiting", headers=metro,
                      json={"doctor_code": d["doctor_code"], "registration_number": "GMC-VIS-1", "schedule": "Mon & Thu"})
    assert inv.status_code == 200 and inv.json()["affiliation_status"] == "invited"
    # cannot switch before accepting
    metro_id = client.get(f"{H}/dashboard", headers=metro).json()["hospital"]["id"]
    assert client.post(f"{H}/my-hospitals/switch", headers=doc, json={"hospital_id": metro_id}).status_code == 403
    mh = client.get(f"{H}/my-hospitals", headers=doc).json()
    assert len(mh["invites"]) == 1
    assert client.post(f"{H}/my-hospitals/{mh['invites'][0]['affiliation_id']}/accept", headers=doc).status_code == 200
    assert client.post(f"{H}/my-hospitals/switch", headers=doc, json={"hospital_id": metro_id}).status_code == 200
    dash = client.get(f"{H}/dashboard", headers=doc).json()
    assert dash["hospital"]["name"] == "Metro Care Hospital" and dash["me"]["visiting"]
    # a record written now belongs to Metro, and Metro's queue can use this doctor
    meera = client.get(f"{H}/patients/search?q=9990000002", headers=city).json()[0]["citizen_id"]
    v = client.post("/api/v1/visits", headers=doc, json={"citizen_id": meera, "reason": "Visiting consult"}).json()
    assert v["hospital_name"] == "Metro Care Hospital" and v["doctor_name"] == "Dr. Visit Ing"
    assert client.post(f"{H}/appointments", headers=metro, json={"citizen_id": ravi_id, "walk_in": True,
                                                                 "doctor_id": d["id"]}).status_code == 200
    assert any(x["kind"] == "visiting" for x in client.get(f"{H}/doctors", headers=metro).json())
    metro_acts = client.get(f"{H}/activity", headers=metro).json()
    assert any(a["action"] == "visit.recorded" for a in metro_acts)
    # Metro ends it: the doctor is back at their home hospital
    client.put(f"{H}/doctors/visiting/{inv.json()['affiliation_id']}/end", headers=metro)
    assert client.get(f"{H}/dashboard", headers=doc).json()["hospital"]["name"] == "City General Hospital"


def test_admission_discharge_and_referral(client, city, metro, ravi_id, ravi):
    doc = _login(client, "dr.sharma@cityhospital.in", "Doctor@123")
    a = client.post(f"{H}/admissions", headers=doc, json={"citizen_id": ravi_id, "reason": "Dengue", "ward": "Ward 3", "bed": "12"})
    assert a.status_code == 200
    assert client.post(f"{H}/admissions", headers=doc, json={"citizen_id": ravi_id, "reason": "again"}).status_code == 409
    assert any(x["id"] == a.json()["id"] for x in client.get(f"{H}/admissions", headers=city).json())
    r = client.put(f"{H}/admissions/{a.json()['id']}/discharge", headers=doc,
                   json={"discharge_summary": "Recovered well", "discharge_condition": "Stable", "follow_up_date": "2099-02-01"})
    assert r.json()["status"] == "discharged"
    kinds = {e["kind"] for e in client.get("/api/v1/citizens/timeline", headers=ravi).json()}
    assert {"admission", "discharge"} <= kinds
    # referral to another CareMyBit hospital shows up there as incoming
    metro_id = client.get(f"{H}/dashboard", headers=metro).json()["hospital"]["id"]
    targets = client.get(f"{H}/referral-targets?q=Metro", headers=doc).json()
    assert targets and targets[0]["id"] == metro_id
    ref = client.post(f"{H}/referrals", headers=doc, json={"citizen_id": ravi_id, "to_hospital_id": metro_id,
                                                           "to_department": "Cardiology", "reason": "Chest pain", "urgency": "urgent"})
    assert ref.status_code == 200 and ref.json()["to_name"] == "Metro Care Hospital"
    incoming = client.get(f"{H}/referrals?direction=in", headers=metro).json()
    assert any(x["id"] == ref.json()["id"] for x in incoming)
    # Metro sees the referral on the patient even without full access
    p = client.get(f"{H}/patients/{ravi_id}", headers=metro).json()
    assert any(x["id"] == ref.json()["id"] for x in p["referrals"])
    assert client.put(f"{H}/referrals/{ref.json()['id']}/seen", headers=metro).json()["status"] == "seen"


def test_hospital_visit_note_formats_and_print(client, city, metro, ravi_id, ravi):
    starters = client.post(f"{H}/note-templates/starters", headers=city).json()
    assert len(starters) >= 3 and starters[0]["is_default"]
    doc = _login(client, "dr.sharma@cityhospital.in", "Doctor@123")
    # doctors can use formats but not edit them
    assert client.post(f"{H}/note-templates", headers=doc, json={"name": "x", "fields": [{"label": "a"}]}).status_code == 403
    t = client.post(f"{H}/note-templates", headers=city, json={
        "name": "Ortho OPD", "department": "Orthopaedics", "is_default": True,
        "fields": [{"label": "Complaint", "type": "text", "required": True},
                   {"label": "Pain score", "type": "number", "unit": "/10"},
                   {"label": "Side", "type": "select", "options": ["Left", "Right"]}]}).json()
    fmts = client.get(f"{H}/note-templates", headers=doc).json()
    assert fmts[0]["id"] == t["id"] and sum(f["is_default"] for f in fmts) == 1
    v = client.post("/api/v1/visits", headers=doc, json={
        "citizen_id": ravi_id, "template_id": t["id"],
        "note": [{"label": "Complaint", "value": "Knee pain"}, {"label": "Pain score", "value": "6"},
                 {"label": "Side", "value": ""}]}).json()
    assert v["reason"] == "Knee pain" and v["template_name"] == "Ortho OPD"
    assert [n["label"] for n in v["note"]] == ["Complaint", "Pain score"]  # blanks dropped
    # another hospital's format can't be used
    assert client.post("/api/v1/visits", headers=metro, json={"citizen_id": ravi_id, "template_id": t["id"],
                                                              "reason": "x"}).status_code == 400
    # editing the format later doesn't change the note already written
    client.put(f"{H}/note-templates/{t['id']}", headers=city, json={"name": "Ortho v2", "fields": [{"label": "Other"}]})
    pr = client.get(f"/api/v1/visits/{v['id']}/print", headers=doc).json()
    assert pr["hospital"]["name"] == "City General Hospital" and pr["visit"]["format"] == "Ortho OPD"
    assert pr["visit"]["note"][0]["value"] == "Knee pain" and pr["doctor"]["name"].startswith("Dr. ")
    # the patient can print their own; another hospital can't without consent
    assert client.get(f"/api/v1/visits/{v['id']}/print", headers=ravi).status_code == 200
    assert client.get(f"/api/v1/visits/{v['id']}/print", headers=metro).status_code == 403
    tl = client.get("/api/v1/citizens/timeline", headers=ravi).json()
    assert any(e["kind"] == "visit" and e["details"] and e["details"][0]["value"] == "Knee pain" for e in tl)


def test_waiting_room_screen_shows_tokens_not_names(client, city, ravi_id):
    docs = client.get(f"{H}/doctors", headers=city).json()
    sharma = next(d for d in docs if d["email"] == "dr.sharma@cityhospital.in")
    _, desk = _add_staff(client, city, "receptionist", "desk9@cityhospital.in")
    # only the admin creates the link; staff and strangers can't
    assert client.post(f"{H}/display-link", headers=desk).status_code == 403
    assert client.get("/api/v1/display/" + "x" * 32).status_code == 404
    link = client.post(f"{H}/display-link", headers=city).json()
    assert link["enabled"] and link["path"] == f"/display/{link['key']}"
    a = client.post(f"{H}/appointments", headers=desk, json={"citizen_id": ravi_id, "walk_in": True,
                                                             "doctor_id": sharma["id"], "reason": "Chest pain"}).json()
    b = client.post(f"{H}/appointments", headers=desk, json={"citizen_id": ravi_id, "walk_in": True,
                                                             "doctor_id": sharma["id"]}).json()
    r = client.get(f"/api/v1/display/{link['key']}")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.text
    assert "Ravi" not in body and "Patel" not in body and "Chest pain" not in body and "CMB-IND" not in body
    g = next(x for x in r.json()["doctors"] if x["doctor_id"] == sharma["id"])
    assert {a["token_number"], b["token_number"]} <= set(g["waiting"]) and g["now_serving"] is None
    # the doctor starts: the token is called on screen
    doc = _login(client, "dr.sharma@cityhospital.in", "Doctor@123")
    client.post(f"{H}/appointments/{a['id']}/status", headers=doc, json={"action": "start"})
    d = client.get(f"/api/v1/display/{link['key']}").json()
    g = next(x for x in d["doctors"] if x["doctor_id"] == sharma["id"])
    assert g["now_serving"] == a["token_number"] and a["token_number"] not in g["waiting"]
    assert d["calls"][0]["token"] == a["token_number"] and d["calls"][0]["doctor"] == "Dr. Anil Sharma"
    # a new link replaces the old one; turning it off stops the screen
    link2 = client.post(f"{H}/display-link", headers=city).json()
    assert client.get(f"/api/v1/display/{link['key']}").status_code == 404
    assert client.get(f"/api/v1/display/{link2['key']}").status_code == 200
    assert client.delete(f"{H}/display-link", headers=city).json() == {"enabled": False}
    assert client.get(f"/api/v1/display/{link2['key']}").status_code == 404
    assert client.get(f"{H}/display-link", headers=city).json() == {"enabled": False}


def test_scans_bulk_upload_view_and_consent(client, city, ravi_id, ravi):
    import struct
    from app.demo_scan import ct_series
    I = "/api/v1/imaging"
    files = ct_series(5)
    files[3] = ct_series(1, compress=True)[0]  # a compressed slice from another series
    _, desk = _add_staff(client, city, "receptionist", "desk11@cityhospital.in")
    _, nurse = _add_staff(client, city, "nurse", "nurse11@cityhospital.in")
    assert client.post(f"{I}/studies", headers=desk, json={"citizen_id": ravi_id}).status_code == 403
    s = client.post(f"{I}/studies", headers=nurse, json={"citizen_id": ravi_id, "notes": "Rule out pneumonia"}).json()
    assert s["status"] == "uploading"
    up = lambda batch: client.post(f"{I}/studies/{s['id']}/files", headers=nurse,  # noqa: E731
                                   files=[("files", (f"IM{i}", b, "application/dicom")) for i, b in batch])
    r = up([(0, files[0]), (1, files[1]), (9, b"not a dicom file at all" * 10)]).json()
    assert r["added"] == 2 and r["skipped"][0]["reason"] == "Not a DICOM file"
    assert r["study"]["dicom_names"] == ["PATEL RAVI"]
    # a retried batch only adds what is new
    r = up([(1, files[1]), (2, files[2]), (3, files[3]), (4, files[4])]).json()
    assert r["added"] == 3 and r["already_received"] == 1
    # the patient doesn't see it before it is finished
    assert s["id"] not in [e["ref_id"] for e in client.get("/api/v1/citizens/timeline", headers=ravi).json()]
    done = client.post(f"{I}/studies/{s['id']}/complete", headers=nurse).json()
    assert done["status"] == "ready" and done["instance_count"] == 5 and done["series_count"] == 2
    assert done["title"] == "CT Chest" and done["kind"] == "CT scan" and done["study_date"] == "2026-12-24"
    tl = [e for e in client.get("/api/v1/citizens/timeline", headers=ravi).json() if e["ref_id"] == s["id"]]
    assert tl and tl[0]["kind"] == "scan" and tl[0]["title"] == "CT Chest" and "CT scan · 5 images in 2 series" in tl[0]["description"]
    # the patient opens it, decodes a slice (Hounsfield units, int16), including the compressed one
    d = client.get(f"{I}/studies/{s['id']}", headers=ravi).json()
    assert d["patient"]["name"].startswith("Ravi") and sum(x["images"] for x in d["series"]) == 5
    for series in d["series"]:
        px = client.get(f"{I}/instances/{series['instances'][0]['id']}/pixels", headers=ravi)
        assert px.status_code == 200 and px.content[:4] == b"CMBI"
        n = struct.unpack("<I", px.content[4:8])[0]
        import json as _j
        meta = _j.loads(px.content[8:8 + n])
        assert meta["dtype"] == "int16" and meta["rows"] == 128 and meta["wc"] == 40 and meta["min"] < -900
        assert len(px.content) == 8 + n + 128 * 128 * 2
    # reception never sees scans; another hospital only with the patient's consent
    assert client.get(f"{I}/studies/{s['id']}", headers=desk).status_code == 403
    metro = _login(client, "metro@test.in", "Metro@12345")
    assert client.get(f"{I}/studies/{s['id']}", headers=metro).status_code == 403
    assert s["id"] not in [x["id"] for x in client.get(f"{I}/studies?citizen_id={ravi_id}", headers=metro).json()]
    assert client.get(f"{I}/instances/{d['series'][0]['instances'][0]['id']}/pixels", headers=metro).status_code == 403
    prof = client.get(f"{H}/patients/{ravi_id}", headers=city).json()
    assert s["id"] in [x["id"] for x in prof["scans"]]
    assert client.get(f"{H}/patients/{ravi_id}", headers=desk).json()["scans"] == []
    # finished scans can't be changed; an abandoned upload can be cancelled
    assert client.post(f"{I}/studies/{s['id']}/files", headers=nurse,
                       files=[("files", ("x", files[0], "application/dicom"))]).status_code == 409
    s2 = client.post(f"{I}/studies", headers=nurse, json={"citizen_id": ravi_id}).json()
    assert client.post(f"{I}/studies/{s2['id']}/complete", headers=nurse).status_code == 400
    assert client.delete(f"{I}/studies/{s2['id']}", headers=nurse).status_code == 200
    acts = client.get(f"{H}/activity", headers=city).json()
    assert any(a["action"] == "record.imaging.created" for a in acts)


def test_offline_changes_are_replay_safe_and_keep_their_time(client, city, ravi_id):
    from datetime import datetime, timedelta, timezone
    _, nurse = _add_staff(client, city, "nurse", "nurse12@cityhospital.in")
    _, nurse2 = _add_staff(client, city, "nurse", "nurse13@cityhospital.in")
    when = (datetime.now(timezone.utc) - timedelta(minutes=40)).replace(microsecond=0)
    hdr = {**nurse, "Idempotency-Key": "offline-test-key-0001", "X-Offline-At": when.isoformat()}
    body = {"citizen_id": ravi_id, "pulse": 88}
    r1 = client.post(f"{H}/vitals", headers=hdr, json=body)
    r2 = client.post(f"{H}/vitals", headers=hdr, json=body)  # sent again after a lost reply
    assert r1.status_code == r2.status_code == 200 and r1.json()["id"] == r2.json()["id"]
    assert r2.headers.get("idempotent-replay") == "true"
    assert r1.json()["recorded_at"].startswith(when.replace(tzinfo=None).isoformat()[:16])
    prof = client.get(f"{H}/patients/{ravi_id}", headers=city).json()
    assert sum(1 for v in prof["vitals"] if v["id"] == r1.json()["id"]) == 1
    # someone else can't reuse the key; a different request with it is refused
    assert client.post(f"{H}/vitals", headers={**nurse2, "Idempotency-Key": "offline-test-key-0001"}, json=body).status_code == 409
    assert client.post(f"{H}/vitals", headers={**nurse, "Idempotency-Key": "short"}, json=body).status_code == 400
    # failures are not remembered: fixing the request and retrying with the same key works
    k = {**nurse, "Idempotency-Key": "offline-test-key-0002"}
    assert client.post(f"{H}/vitals", headers=k, json={"citizen_id": ravi_id}).status_code == 400
    assert client.post(f"{H}/vitals", headers=k, json=body).status_code == 200
    # an unbelievable time (a week ago, or in the future) falls back to now
    old = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    r = client.post(f"{H}/vitals", headers={**nurse, "X-Offline-At": old}, json=body).json()
    assert r["recorded_at"][:10] == datetime.now(timezone.utc).date().isoformat()
    # a walk-in made offline is queued at the time it happened
    w = client.post(f"{H}/appointments", headers={**city, "X-Offline-At": when.isoformat(),
                                                    "Idempotency-Key": "offline-test-walkin-01"},
                    json={"citizen_id": ravi_id, "walk_in": True, "reason": "Fever"}).json()
    again = client.post(f"{H}/appointments", headers={**city, "Idempotency-Key": "offline-test-walkin-01",
                                                       "X-Offline-At": when.isoformat()},
                        json={"citizen_id": ravi_id, "walk_in": True, "reason": "Fever"}).json()
    assert w["id"] == again["id"] and w["token_number"] == again["token_number"]


def test_tv_pairing_with_codes(client, city, metro, ravi_id):
    T, S = "/api/v1/tv", f"{H}/screens"
    docs = client.get(f"{H}/doctors", headers=city).json()
    sharma = next(d for d in docs if d["email"] == "dr.sharma@cityhospital.in")
    _, desk = _add_staff(client, city, "receptionist", "desk14@cityhospital.in")
    # the TV asks for a code and waits
    p = client.post(f"{T}/pair").json()
    assert len(p["code"]) == 6 and p["code"].isdigit() and p["expires_in"] == 600
    poll = {"poll_token": p["poll_token"]}
    assert client.post(f"{T}/pair/status", json=poll).json() == {"status": "waiting"}
    assert client.get(f"{T}/board").status_code == 401
    # only the hospital admin adds TVs; a wrong code is refused
    assert client.post(f"{S}/pair", headers=desk, json={"code": p["code"], "name": "x"}).status_code == 403
    wrong = "000000" if p["code"] != "000000" else "111111"
    assert client.post(f"{S}/pair", headers=city, json={"code": wrong, "name": "x"}).status_code == 404
    tv = client.post(f"{S}/pair", headers=city, json={"code": p["code"][:3] + " " + p["code"][3:],
                                                     "name": "OPD waiting hall", "doctor_id": sharma["id"], "lang": "hi"}).json()
    assert tv["name"] == "OPD waiting hall" and tv["doctor_name"] == "Dr. Anil Sharma" and tv["lang"] == "hi"
    # the code is used up: nobody else can take it
    assert client.post(f"{S}/pair", headers=metro, json={"code": p["code"], "name": "y"}).status_code == 404
    # the TV gets its key once
    got = client.post(f"{T}/pair/status", json=poll).json()
    assert got["status"] == "paired" and got["name"] == "OPD waiting hall" and len(got["key"]) >= 40
    assert client.post(f"{T}/pair/status", json=poll).status_code == 410
    K = {"X-Screen-Key": got["key"]}
    a = client.post(f"{H}/appointments", headers=desk, json={"citizen_id": ravi_id, "walk_in": True,
                                                             "doctor_id": sharma["id"], "reason": "Cough"}).json()
    client.post(f"{H}/appointments", headers=desk, json={"citizen_id": ravi_id, "walk_in": True, "reason": "Other"})
    b = client.get(f"{T}/board", headers=K)
    assert b.status_code == 200 and b.headers["cache-control"] == "no-store"
    assert "Ravi" not in b.text and "Cough" not in b.text
    j = b.json()
    assert j["screen"] == {"name": "OPD waiting hall", "lang": "hi", "langs": ["hi"], "lang_seconds": 10}
    assert [d["doctor_id"] for d in j["doctors"]] == [sharma["id"]] and a["token_number"] in j["doctors"][0]["waiting"]
    # listed as online; other hospitals don't see it
    lst = client.get(S, headers=city).json()
    row = next(s for s in lst["screens"] if s["id"] == tv["id"])
    assert row["online"] and row["paired"] and lst["total"] >= 1
    assert all(s["id"] != tv["id"] for s in client.get(S, headers=metro).json()["screens"])
    assert client.put(f"{S}/{tv['id']}", headers=metro, json={"name": "z"}).status_code == 404
    # change what it shows: all doctors, English
    upd = client.put(f"{S}/{tv['id']}", headers=city, json={"doctor_id": None, "lang": "en", "name": "Hall A"}).json()
    assert upd["doctor_id"] is None and upd["lang"] == "en" and upd["name"] == "Hall A"
    j = client.get(f"{T}/board", headers=K).json()
    assert j["screen"]["lang"] == "en" and len(j["doctors"]) >= 2
    assert client.put(f"{S}/{tv['id']}", headers=city, json={"lang": "fr"}).status_code == 400
    # several languages, shown in turn: English, Hindi and Gujarati, 15 s each
    upd = client.put(f"{S}/{tv['id']}", headers=city, json={"langs": ["en", "hi", "gu", "hi"], "lang_seconds": 15}).json()
    assert upd["langs"] == ["en", "hi", "gu"] and upd["lang"] == "en" and upd["lang_seconds"] == 15
    j = client.get(f"{T}/board", headers=K).json()
    assert j["screen"]["langs"] == ["en", "hi", "gu"] and j["screen"]["lang_seconds"] == 15
    assert client.put(f"{S}/{tv['id']}", headers=city, json={"langs": []}).status_code == 400
    assert client.put(f"{S}/{tv['id']}", headers=city, json={"langs": ["en", "fr"]}).status_code == 400
    assert client.put(f"{S}/{tv['id']}", headers=city, json={"lang_seconds": 7}).status_code == 400
    # removing it stops that TV at once
    assert client.delete(f"{S}/{tv['id']}", headers=city).status_code == 200
    assert client.get(f"{T}/board", headers=K).status_code == 401
    assert all(s["id"] != tv["id"] for s in client.get(S, headers=city).json()["screens"])
    acts = client.get(f"{H}/activity", headers=city).json()
    assert any(x["action"] == "display.tv_paired" for x in acts) and any(x["action"] == "display.tv_removed" for x in acts)


def test_patient_download_and_delete_account(client, city):
    import io, json, zipfile
    from datetime import timedelta
    from app import privacy
    from app.database import SessionLocal
    from app.models import AuditLog, Citizen, Document, User, VitalSigns
    M, mob = "/api/v1/citizens/me", "9990004321"
    reg = client.post("/api/v1/auth/register", json={"aadhaar_number": "998877665544", "mobile_number": mob,
                                                     "first_name": "Kiran", "last_name": "Rao"}).json()
    tok = reg["detail"].split("registration_token=")[1]
    me = client.post("/api/v1/auth/verify-otp", json={"mobile_number": mob, "otp": "123456", "registration_token": tok}).json()
    P = {"Authorization": f"Bearer {me['access_token']}"}
    cid = client.get(f"{H}/patients/search", params={"q": mob}, headers=city).json()[0]["citizen_id"]
    client.post(f"{H}/vitals", headers=city, json={"citizen_id": cid, "pulse": 77, "notes": "Kiran vitals"})
    pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    assert client.post("/api/v1/documents", headers=city, data={"citizen_id": cid, "title": "Blood test"},
                       files={"file": ("blood.pdf", pdf, "application/pdf")}).status_code == 200
    # download: everything, readable and machine-readable, with the file
    r = client.get(f"{M}/export", headers=P)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert {"my-data.json", "summary.html", "README.txt"} <= set(names)
    data = json.loads(z.read("my-data.json"))
    assert data["profile"]["first_name"] == "Kiran" and data["profile"]["aadhaar"].endswith("5544")
    assert "aadhaar_encrypted" not in r.text and "password_hash" not in z.read("my-data.json").decode()
    assert data["vitals"][0]["pulse"] == 77 and data["vitals"][0]["hospital"] == "City General Hospital"
    f = data["documents"][0]["file_in_download"]
    assert z.read(f) == pdf and "Kiran" in z.read("summary.html").decode()
    assert client.get(f"{M}/export", headers=city).status_code == 403
    # the hospital chooses how long records are kept; the longest among the patient's hospitals applies
    assert client.put(f"{H}/record-retention", headers=city, json={"period": "2y"}).status_code == 400
    assert client.put(f"{H}/record-retention", headers=city, json={"period": "1y"}).json()["label"] == "1 year"
    s = client.get(f"{M}/deletion", headers=P).json()
    assert not s["scheduled"] and s["period"] == "1 year" and s["period_set_by"] == ["City General Hospital"]
    # deleting needs a fresh OTP
    assert client.post(f"{M}/deletion/otp", headers=P).json()["message"].endswith("4321")
    assert client.post(f"{M}/deletion", headers=P, json={"otp": "000000"}).status_code == 400
    s = client.post(f"{M}/deletion", headers=P, json={"otp": "123456"}).json()
    assert s["scheduled"] and s["delete_on"][:10] > s["requested_at"][:10]
    assert client.get(f"{M}/deletion", headers=P).status_code == 401  # other sessions ended
    assert client.get(f"{H}/patients/search", params={"q": mob}, headers=city).json() == []
    P = _login(client, mob, otp='123456')
    # the patient can change their mind
    assert client.delete(f"{M}/deletion", headers=P).json()["scheduled"] is False
    assert len(client.get(f"{H}/patients/search", params={"q": mob}, headers=city).json()) == 1
    s = client.post(f"{M}/deletion", headers=P, json={"otp": "123456"}).json()
    P = _login(client, mob, otp='123456')
    # "never": the records are kept even long after the request
    client.put(f"{H}/record-retention", headers=city, json={"period": "never"})
    s = client.get(f"{M}/deletion", headers=P).json()
    assert s["keep_forever"] and s["delete_on"] is None
    with SessionLocal() as db:
        u = db.query(User).filter(User.mobile_number == mob).one()
        u.deletion_requested_at -= timedelta(days=4000)
        db.commit()
        assert privacy.purge_due(db) == 0
    # back to 30 days: the waiting period is long over, so it is erased
    client.put(f"{H}/record-retention", headers=city, json={"period": "30d"})
    with SessionLocal() as db:
        assert privacy.purge_due(db) == 1
        assert db.get(Citizen, cid) is None
        assert db.query(VitalSigns).filter(VitalSigns.citizen_id == cid).count() == 0
        assert db.query(Document).filter(Document.citizen_id == cid).count() == 0
        u = db.query(User).filter(User.id == me["user_id"]).one()
        assert u.status == "deleted" and u.mobile_number is None
        assert db.query(AuditLog).filter(AuditLog.target_citizen_id == cid).count() > 0  # security log stays
    assert client.post("/api/v1/auth/login", json={"identifier": mob, "otp": "123456"}).status_code == 401
    assert client.get(f"{M}/deletion", headers=P).status_code == 401
