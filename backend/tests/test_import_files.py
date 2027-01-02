"""Old reports and files (many PDFs at once), and telling patients once after an import."""
import json
from datetime import date

from app.database import SessionLocal
from app.models import Document, Notification, User
from tests.conftest import _login
from tests.test_imports import BASE, _auto, _csv, _send

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _check(client, hdr, items, by="patient_number"):
    return client.post(BASE + "/documents/check", data={"items": json.dumps(items), "by": by}, headers=hdr)


def _add(client, hdr, items, files, by="patient_number", batch_id=None):
    data = {"items": json.dumps(items), "by": by}
    if batch_id:
        data["batch_id"] = batch_id
    return client.post(BASE + "/documents", data=data,
                       files=[("files", (n, c, "application/pdf")) for n, c in files], headers=hdr)


def _count(user_mobile, title_part):
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.mobile_number == user_mobile).first()
        return db.query(Notification).filter(Notification.user_id == u.id,
                                             Notification.title.contains(title_part)).count()
    finally:
        db.close()


def test_old_files_check_bring_in_label_and_undo(client, city, ravi):
    # A patient with an old number, so files named "F-77_..." find her.
    pts = _csv(["UHID", "Patient Name", "Mobile No"], ["F-77", "Lata Joshi", "7003300771"])
    assert _send(client, city, "", "patients", pts, _auto(client, city, "patients", pts)).json()["new_patients"] == 1

    items = [
        {"name": "F-77_12-03-2021_Blood test.pdf", "who": "F-77", "date": "12-03-2021", "title": "Blood test",
         "category": "Lab report", "size": len(PDF)},
        {"name": "F-77_05-11-2022_Discharge.pdf", "who": "F-77", "date": "05-11-2022", "title": "Discharge", "category": "Discharge summary",
         "size": len(PDF)},
        {"name": "Z-1_01-01-2020_x.pdf", "who": "Z-1", "date": "01-01-2020", "title": "x", "size": len(PDF)},
        {"name": "nobody.pdf", "who": "", "date": "", "title": "x", "size": len(PDF)},
        {"name": "F-77_32-13-2021_bad date.pdf", "who": "F-77", "date": "32-13-2021", "title": "bad", "size": len(PDF)},
        {"name": "F-77_no date.pdf", "who": "F-77", "date": "", "title": "no date", "size": len(PDF)},
    ]
    chk = _check(client, city, items).json()
    assert (chk["files"], chk["ready"], chk["patients"], chk["skipped"]) == (6, 2, 1, 4)
    assert "Add the date" in chk["results"][5]["reason"]
    res = chk["results"]
    assert res[0]["patient"].startswith("Lata J") and res[0]["date"] == "2021-03-12"
    assert "No patient has the old patient number Z-1" in res[2]["reason"]
    assert "doesn't say who the patient is" in res[3]["reason"]
    assert not res[4]["ok"]

    # Two calls, one upload. A file that isn't a PDF or picture is refused.
    r1 = _add(client, city, items[:2], [(items[0]["name"], PDF), (items[1]["name"], PDF)]).json()
    assert r1["added"] == 2 and r1["id"]
    r2 = _add(client, city, [items[2], {**items[0], "name": "notes.exe"}],
              [("Z-1_01-01-2020_x.pdf", PDF), ("notes.exe", b"MZ\x90\x00binary")], batch_id=r1["id"]).json()
    assert r2["id"] == r1["id"] and r2["added"] == 0 and r2["skipped"] == 2
    assert r2["batch"]["rows"] == 4 and r2["batch"]["added"] == 2 and r2["batch"]["kind_label"] == "Old reports and files"

    # Kept quietly, with the old date, marked as old.
    db = SessionLocal()
    docs = db.query(Document).filter(Document.import_batch_id == r1["id"]).all()
    assert {d.category for d in docs} == {"Lab report", "Discharge summary"}
    assert any(d.created_date.date() == date(2021, 3, 12) for d in docs)
    db.close()
    assert _count("7003300771", "old records") == 0

    # The same file again is "already brought in".
    again = _check(client, city, items[:1]).json()
    assert again["ready"] == 0 and "Already brought in" in again["results"][0]["reason"]

    # Another hospital can't add to this upload, and the problems file lists the skipped ones.
    metro = _login(client, "metro@test.in", "Metro@12345")
    assert _add(client, metro, items[:1], [(items[0]["name"], PDF)], batch_id=r1["id"]).status_code == 400
    csv_text = client.get(f"{BASE}/{r1['id']}/problems.csv", headers=city).text
    assert "notes.exe" in csv_text and "Z-1_01-01-2020_x.pdf" in csv_text

    # Undo takes the files away.
    assert client.post(f"{BASE}/{r1['id']}/undo", headers=city).json()["removed"] == 2
    db = SessionLocal()
    assert db.query(Document).filter(Document.import_batch_id == r1["id"]).count() == 0
    db.close()


def test_files_by_mobile_show_in_the_patient_timeline(client, city, ravi):
    item = {"name": "9990000001_05-06-2019_ECG.pdf", "who": "9990000001", "name_hint": "Ravi", "date": "05-06-2019",
            "title": "ECG", "category": "Scan report", "size": len(PDF)}
    assert _check(client, city, [item], by="mobile").json()["ready"] == 1
    bid = _add(client, city, [item], [(item["name"], PDF)], by="mobile").json()["id"]
    tl = client.get("/api/v1/citizens/timeline", headers=ravi).json()
    doc = [e for e in tl if e["kind"] == "document" and "ECG" in e["title"]]
    assert doc and doc[0]["imported"] and doc[0]["date"].startswith("2019-06-05")
    client.post(f"{BASE}/{bid}/undo", headers=city)


def test_tell_patients_once(client, city, ravi):
    visits = _csv(["Mobile", "Name", "Visit Date", "Reason"], ["9990000001", "Ravi", "01/02/2020", "Old fever"],
                  ["9990000001", "Ravi", "03/02/2020", "Old fever follow-up"])
    done = _send(client, city, "", "visits", visits, _auto(client, city, "visits", visits)).json()
    bid = done["id"]
    before = _count("9990000001", "old records")

    pre = client.get(f"{BASE}/{bid}/notify", headers=city).json()
    assert pre["patients"] == 1 and "2 visits" in pre["sample"] and not pre["notified_date"]

    # Only the hospital admin, only their own imports.
    nurse = _login(client, "nurse.asha@cityhospital.in", "Doctor@123")
    assert client.post(f"{BASE}/{bid}/notify", headers=nurse).status_code == 403
    metro = _login(client, "metro@test.in", "Metro@12345")
    assert client.post(f"{BASE}/{bid}/notify", headers=metro).status_code == 404

    r = client.post(f"{BASE}/{bid}/notify", headers=city)
    assert r.status_code == 200 and r.json()["patients"] == 1
    assert r.json()["batch"]["notified_count"] == 1
    assert _count("9990000001", "old records") == before + 1
    note = client.get("/api/v1/citizens/notifications", headers=ravi).json()
    note = note if isinstance(note, list) else note.get("items", [])
    assert any("2 visits" in (n.get("message") or "") for n in note)

    # Once only; and not after an undo.
    assert client.post(f"{BASE}/{bid}/notify", headers=city).status_code == 409
    client.post(f"{BASE}/{bid}/undo", headers=city)
    again = _send(client, city, "", "visits", visits, _auto(client, city, "visits", visits)).json()
    client.post(f"{BASE}/{again['id']}/undo", headers=city)
    assert client.post(f"{BASE}/{again['id']}/notify", headers=city).status_code == 409
