"""Wards, rooms and beds: free counts, admit into a bed, moves with history, cleaning, privacy."""
from tests.conftest import _login

H = "/api/v1/hospitals"


def _meera(client, city):
    hits = client.get(f"{H}/patients/search", params={"q": "9990000002"}, headers=city).json()
    return hits[0]["citizen_id"]


def _setup(client, city):
    """Fresh wards for each test (remove any left by earlier tests)."""
    doc = _login(client, "dr.sharma@cityhospital.in", "Doctor@123")
    for a in client.get(f"{H}/admissions", headers=doc).json():
        client.put(f"{H}/admissions/{a['id']}/discharge", headers=doc, json={"discharge_summary": "cleanup"})
    for w in client.get(f"{H}/beds/board", headers=city).json()["wards"]:
        assert client.delete(f"{H}/wards/{w['id']}", headers=city).status_code == 200
    return doc


def test_wards_beds_admit_move_discharge(client, city):
    doc = _setup(client, city)
    r = client.post(f"{H}/wards/starter", headers=city)
    assert r.status_code == 200 and r.json()["beds"] == 12 + 8 + 4 + 6
    assert client.post(f"{H}/wards/starter", headers=city).status_code == 409
    b = client.get(f"{H}/beds/board", headers=doc).json()
    assert b["totals"]["total"] == 30 and b["totals"]["available"] == 30
    general = next(w for w in b["wards"] if w["category"] == "general")
    private = next(w for w in b["wards"] if w["category"] == "private")
    semi = next(w for w in b["wards"] if w["category"] == "semi_private")
    assert [x["label"] for x in semi["beds"][:2]] == ["101-A", "101-B"]
    g1, p1 = general["beds"][0]["id"], private["beds"][0]["id"]

    meera = _meera(client, city)
    a = client.post(f"{H}/admissions", headers=doc, json={"citizen_id": meera, "reason": "Pneumonia", "bed_id": g1})
    assert a.status_code == 200, a.text
    aid = a.json()["id"]
    b = client.get(f"{H}/beds/board", headers=doc).json()
    bed = next(x for w in b["wards"] for x in w["beds"] if x["id"] == g1)
    assert bed["status"] == "occupied" and bed["patient"]["name"].startswith("Meera") and bed["patient"]["reason"] == "Pneumonia"
    assert b["totals"]["available"] == 29

    # A move needs a free bed and a reason; the old bed goes to cleaning.
    assert client.post(f"{H}/admissions/{aid}/move", headers=doc, json={"to_bed_id": g1, "reason": "x"}).status_code == 400
    assert client.post(f"{H}/admissions/{aid}/move", headers=doc, json={"to_bed_id": p1}).status_code == 400
    m = client.post(f"{H}/admissions/{aid}/move", headers=doc,
                    json={"to_bed_id": p1, "requested_by": "patient", "reason": "Family asked for a private room"})
    assert m.status_code == 200, m.text
    assert [x["requested_by"] for x in m.json()["moves"]] == ["doctor", "patient"]
    b = client.get(f"{H}/beds/board", headers=doc).json()
    st = {x["id"]: x["status"] for w in b["wards"] for x in w["beds"]}
    assert st[g1] == "cleaning" and st[p1] == "occupied"
    # Nobody can be put in a bed that is being cleaned, or set an occupied bed's status.
    other = client.post(f"{H}/admissions", headers=doc, json={"citizen_id": _ravi(client, city), "reason": "Test", "bed_id": g1})
    assert other.status_code == 409
    assert client.put(f"{H}/beds/{p1}/status", headers=doc, json={"status": "available"}).status_code == 409
    assert client.put(f"{H}/beds/{g1}/status", headers=doc, json={"status": "available"}).status_code == 200

    # The patient hears about it; discharge frees the bed for cleaning.
    notes = client.get("/api/v1/citizens/notifications", headers=_login(client, "9990000002", otp="123456")).json()
    assert any("Private rooms" in (n.get("message") or "") for n in notes)
    client.put(f"{H}/admissions/{aid}/discharge", headers=doc, json={"discharge_summary": "Better"})
    b = client.get(f"{H}/beds/board", headers=doc).json()
    assert {x["id"]: x["status"] for w in b["wards"] for x in w["beds"]}[p1] == "cleaning"
    # Ward with a patient can't be removed; empty one can.
    assert client.delete(f"{H}/wards/{private['id']}", headers=city).status_code == 200


def _ravi(client, city):
    return client.get(f"{H}/patients/search", params={"q": "9990000001"}, headers=city).json()[0]["citizen_id"]


def test_reception_sees_beds_not_reasons_and_only_admin_builds_wards(client, city):
    doc = _setup(client, city)
    w = client.post(f"{H}/wards", headers=city, json={"name": "ICU", "category": "icu", "beds": 3, "prefix": "ICU-", "daily_rate": 9000})
    assert w.status_code == 200 and w.json()["beds_added"] == 3
    desk = _login(client, "reception@cityhospital.in", "Doctor@123")
    assert client.post(f"{H}/wards", headers=desk, json={"name": "X", "beds": 1}).status_code == 403
    assert client.post(f"{H}/wards", headers=city, json={"name": "X", "category": "spa"}).status_code == 400
    board = client.get(f"{H}/beds/board", headers=doc).json()
    bed = board["wards"][0]["beds"][0]["id"]
    a = client.post(f"{H}/admissions", headers=doc, json={"citizen_id": _meera(client, city), "reason": "Sepsis"}).json()
    # Admitted without a bed: waiting list; reception gives the bed and never sees the reason.
    rb = client.get(f"{H}/beds/board", headers=desk).json()
    assert rb["waiting"] and "reason" not in rb["waiting"][0]
    assert client.post(f"{H}/admissions/{a['id']}/move", headers=desk, json={"to_bed_id": bed, "requested_by": "hospital"}).status_code == 200
    rb = client.get(f"{H}/beds/board", headers=desk).json()
    p = rb["wards"][0]["beds"][0]["patient"]
    assert p["name"].startswith("Meera") and "reason" not in p
    assert client.delete(f"{H}/wards/{rb['wards'][0]['id']}", headers=city).status_code == 409
    # Another hospital sees none of it.
    metro = _login(client, "metro@test.in", "Metro@12345")
    assert client.get(f"{H}/beds/board", headers=metro).json()["totals"]["total"] == 0
    assert client.post(f"{H}/admissions/{a['id']}/move", headers=metro, json={"to_bed_id": bed}).status_code == 404
    client.put(f"{H}/admissions/{a['id']}/discharge", headers=doc, json={"discharge_summary": "ok"})


def test_ward_edits_never_make_duplicate_beds(client, city):
    _setup(client, city)
    w = client.post(f"{H}/wards", headers=city, json={"name": "General", "category": "general", "beds": 4, "prefix": "G-"}).json()
    # same name twice (double click) is refused
    assert client.post(f"{H}/wards", headers=city, json={"name": "general ", "beds": 4}).status_code == 409
    labels = lambda: sorted(b["label"] for x in client.get(f"{H}/beds/board", headers=city).json()["wards"]  # noqa: E731
                            if x["id"] == w["id"] for b in x["beds"])
    assert labels() == ["G-1", "G-2", "G-3", "G-4"]
    # remove G-2 and G-4, then add 2: numbering carries on (G-5, G-6), no second G-4
    board = client.get(f"{H}/beds/board", headers=city).json()
    ids = {b["label"]: b["id"] for x in board["wards"] for b in x["beds"]}
    assert client.delete(f"{H}/beds/{ids['G-2']}", headers=city).status_code == 200
    assert client.delete(f"{H}/beds/{ids['G-4']}", headers=city).status_code == 200
    # editing without a prefix keeps the ward's own naming
    r = client.put(f"{H}/wards/{w['id']}", headers=city, json={"name": "General", "category": "general", "beds": 2})
    assert r.json()["beds_added"] == 2
    assert labels() == ["G-1", "G-3", "G-5", "G-6"]
    # saving only the name/charge adds nothing
    assert client.put(f"{H}/wards/{w['id']}", headers=city, json={"name": "General Ward", "category": "general", "daily_rate": 900}).json()["beds_added"] == 0
    assert len(labels()) == 4
    # renaming a bed to a name in use is refused
    assert client.put(f"{H}/beds/{ids['G-1']}", headers=city, json={"label": "g-3"}).status_code == 409
    # rooms: existing rooms are skipped, all-existing is refused
    p = client.post(f"{H}/wards", headers=city, json={"name": "Private", "category": "private", "rooms": ["201", "202"]}).json()
    assert client.put(f"{H}/wards/{p['id']}", headers=city, json={"name": "Private", "category": "private", "rooms": ["201"]}).status_code == 409
    r = client.put(f"{H}/wards/{p['id']}", headers=city, json={"name": "Private", "category": "private", "rooms": ["202", "203", "203"]})
    assert r.json()["beds_added"] == 1
    # two wards can't share a name when renamed either
    assert client.put(f"{H}/wards/{p['id']}", headers=city, json={"name": "General Ward", "category": "private"}).status_code == 409
    # a removed ward frees its name
    assert client.delete(f"{H}/wards/{p['id']}", headers=city).status_code == 200
    assert client.post(f"{H}/wards", headers=city, json={"name": "Private", "category": "private", "rooms": ["201"]}).status_code == 200
