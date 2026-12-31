"""Bringing in a hospital's old records: check (saves nothing), import, safety rules, undo."""
import io
import json
from datetime import date

from app import imports
from app.database import SessionLocal
from app.models import Citizen, Notification, User
from tests.conftest import _login

BASE = "/api/v1/hospitals/imports"


def _csv(*rows):
    out = io.StringIO()
    import csv
    w = csv.writer(out)
    for r in rows:
        w.writerow(r)
    return out.getvalue().encode()


def _send(client, hdr, path, kind, content, mapping=None, filename="old.csv", order="dmy"):
    data = {"kind": kind, "date_order": order}
    if mapping is not None:
        data["mapping"] = json.dumps(mapping)
    return client.post(BASE + path, data=data, files={"file": (filename, content, "text/csv")}, headers=hdr)


def _auto(client, hdr, kind, content, filename="old.csv"):
    r = _send(client, hdr, "/inspect", kind, content, filename=filename)
    assert r.status_code == 200, r.text
    return r.json()["mapping"]


def _notes(user_mobile):
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.mobile_number == user_mobile).first()
        return db.query(Notification).filter(Notification.user_id == u.id).count()
    finally:
        db.close()


PATIENTS = _csv(
    ["UHID", "Patient Name", "Mobile No", "DOB", "Sex", "Blood Group"],
    [imports.EXAMPLE, imports.EXAMPLE, "9000000000", "", "", ""],
    ["P-1", "Mr. Ravi Patel", "+91 99900 00001", "", "M", ""],          # already on CareMyBit
    ["P-2", "Sunita Rao", "7001100001", "05/04/1971", "F", "B positive"],  # new
    ["P-3", "Arjun Mehta", "12345", "", "M", ""],                        # bad mobile
    ["P-4", "Someone Else", "9990000001", "", "M", ""],                  # Ravi's number, another name
    ["P-5", "Kiran Shah", "7001100002", "31/02/1980", "F", ""],          # not a date
)


def test_patients_file_check_then_import_then_again(client, city):
    m = _auto(client, city, "patients", PATIENTS)
    assert m["patient_number"] == "UHID" and m["name"] == "Patient Name" and m["mobile"] == "Mobile No"
    assert m["dob"] == "DOB" and m["gender"] == "Sex" and m["blood_group"] == "Blood Group"

    chk = _send(client, city, "/check", "patients", PATIENTS, m).json()
    assert (chk["rows"], chk["new_patients"], chk["matched"], chk["skipped"]) == (6, 1, 1, 4)
    reasons = " | ".join(p["reason"] for p in chk["problems"])
    assert "Example row" in reasons and "not a 10-digit mobile" in reasons
    assert "belongs to Ravi Patel" in reasons and "is not a date" in reasons
    db = SessionLocal()
    assert not db.query(User).filter(User.mobile_number == "7001100001").first()   # a check saves nothing
    db.close()

    done = _send(client, city, "", "patients", PATIENTS, m).json()
    assert done["new_patients"] == 1 and done["id"]
    db = SessionLocal()
    sunita = db.query(Citizen).join(User, User.id == Citizen.user_id).filter(User.mobile_number == "7001100001").one()
    assert (sunita.first_name, sunita.last_name, sunita.dob, sunita.gender, sunita.blood_group) == \
        ("Sunita", "Rao", date(1971, 4, 5), "Female", "B+")
    db.close()

    again = _send(client, city, "", "patients", PATIENTS, m).json()
    assert again["new_patients"] == 0 and again["added"] == 0 and again["duplicates"] == 2

    hist = client.get(BASE, headers=city).json()
    assert hist[0]["kind"] == "patients" and hist[1]["new_patients"] == 1
    csv_text = client.get(f"{BASE}/{done['id']}/problems.csv", headers=city).text
    assert "Why it was skipped" in csv_text and "Arjun Mehta" in csv_text


def test_old_records_by_patient_number_are_quiet_marked_and_safe(client, city, ravi):
    _send(client, city, "", "patients", PATIENTS, _auto(client, city, "patients", PATIENTS))
    before = _notes("9990000001")
    today = date.today().strftime("%d/%m/%Y")

    visits = _csv(["UHID", "Visit Date", "Chief Complaint", "Doctor", "Remarks"],
                  ["P-1", "14/02/2019", "Knee pain (old system)", "Dr. Old", "X-ray advised"],
                  ["P-9", "14/02/2019", "Fever", "", ""])
    r = _send(client, city, "", "visits", visits, _auto(client, city, "visits", visits)).json()
    assert (r["added"], r["skipped"]) == (1, 1)
    assert "old patient number P-9" in r["problems"][0]["reason"]

    meds = _csv(["UHID", "Date", "Medicine", "Dosage", "Frequency", "Duration"],
                ["P-1", today, "Oldmedicine 10 mg", "1 tab", "Once daily", "continue"],
                ["P-1", today, "Othermed 5 mg", "1 tab", "Twice daily", "90 days"])
    r = _send(client, city, "", "medicines", meds, _auto(client, city, "medicines", meds)).json()
    assert r["added"] == 2

    labs = _csv(["UHID", "Report Date", "Report", "Test", "Result", "Unit", "Normal Range"],
                ["P-1", today, "Old lab panel", "Fasting blood sugar", "140", "mg/dL", "70-99"],
                ["P-1", today, "Old lab panel", "HbA1c", "7.4", "%", "4-5.6"])
    r = _send(client, city, "", "labs", labs, _auto(client, city, "labs", labs)).json()
    assert r["added"] == 2

    allergy = _csv(["Mobile", "Name", "Allergy", "Severity"], ["9990000001", "Ravi", "Latex gloves (old record)", "Moderate"])
    assert _send(client, city, "", "allergies", allergy, _auto(client, city, "allergies", allergy)).json()["added"] == 1

    # No notifications for any of it.
    assert _notes("9990000001") == before

    tl = client.get("/api/v1/citizens/timeline", headers=ravi).json()
    old = [e for e in tl if e.get("imported")]
    kinds = {e["kind"] for e in old}
    assert {"visit", "prescription", "report"} <= kinds
    visit = next(e for e in old if e["kind"] == "visit")
    assert visit["date"].startswith("2019-02-14")

    # Old medicines never start a refill reminder; an old lab report isn't "new" on Home.
    refills = client.get("/api/v1/citizens/refills", headers=ravi).json()
    assert not any("Oldmedicine" in json.dumps(x) for x in refills)
    recent = client.get("/api/v1/citizens/lab-reports/recent", headers=ravi).json()
    assert not any(x["type"] == "Old lab panel" for x in recent)
    report = next(e for e in old if e["kind"] == "report")
    assert {x["test"] for x in report["results"]} >= {"Fasting blood sugar", "HbA1c"}

    # The hospital sees them marked too.
    rid = client.get("/api/v1/hospitals/patients/search", params={"q": "9990000001"}, headers=city).json()[0]["citizen_id"]
    prof = client.get(f"/api/v1/hospitals/patients/{rid}", headers=city).json()
    mine = client.get("/api/v1/allergies", headers=ravi).json()
    assert any(a["import_batch_id"] for a in mine if a["allergen"] == "Latex gloves (old record)")
    assert any(v["imported"] for v in prof["visits"])


def test_excel_file_and_undo(client, city):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Patient Name", "Mobile", "Date of birth"])
    ws.append(["Meena Kumari", 7001100011, date(1990, 1, 2)])
    ws.append(["Raj Kumar", "7001100012", "1985-06-30"])
    buf = io.BytesIO()
    wb.save(buf)
    content = buf.getvalue()
    m = _auto(client, city, "patients", content, filename="old.xlsx")
    done = _send(client, city, "", "patients", content, m, filename="old.xlsx").json()
    assert done["new_patients"] == 2

    vax = _csv(["Mobile", "Name", "Vaccine", "Date given", "Dose"], ["7001100011", "Meena", "Tetanus", "03/03/2015", "1"])
    v = _send(client, city, "", "vaccines", vax, _auto(client, city, "vaccines", vax)).json()
    assert v["added"] == 1

    # Undo the patients file: Meena has vaccine records from another file, so she stays; Raj goes.
    u = client.post(f"{BASE}/{done['id']}/undo", headers=city).json()
    assert (u["patients_removed"], u["patients_kept"]) == (1, 1)
    assert client.post(f"{BASE}/{done['id']}/undo", headers=city).status_code == 409
    db = SessionLocal()
    assert not db.query(User).filter(User.mobile_number == "7001100012").first()
    assert db.query(User).filter(User.mobile_number == "7001100011").first()
    db.close()

    # Undo the vaccines file: the record goes.
    u = client.post(f"{BASE}/{v['id']}/undo", headers=city).json()
    assert u["removed"] == 1


def test_undo_then_new_numbers_do_not_clash(client, city, ravi_id):
    labs = _csv(["Mobile", "Name", "Date", "Report", "Test", "Result"],
                ["9990000001", "Ravi", "01/01/2020", "Clash panel", "Haemoglobin", "13"],
                ["9990000001", "Ravi", "02/01/2020", "Clash panel", "Haemoglobin", "13.5"])
    r = _send(client, city, "", "labs", labs, _auto(client, city, "labs", labs)).json()
    assert r["added"] == 2
    client.post(f"{BASE}/{r['id']}/undo", headers=city)
    for _ in range(3):
        x = client.post("/api/v1/hospitals/reports", json={"citizen_id": ravi_id, "report_type": "After undo"},
                        headers=city)
        assert x.status_code == 200, x.text


def test_only_the_hospital_admin_and_only_their_own_imports(client, city, metro):
    doc = _login(client, "dr.sharma@cityhospital.in", "Doctor@123")
    assert client.get(BASE, headers=doc).status_code == 403
    vax = _csv(["Mobile", "Name", "Vaccine", "Date"], ["9990000001", "Ravi", "Typhoid", "05/05/2018"])
    r = _send(client, city, "", "vaccines", vax, _auto(client, city, "vaccines", vax)).json()
    assert client.post(f"{BASE}/{r['id']}/undo", headers=metro).status_code == 404
    assert not any(b["id"] == r["id"] for b in client.get(BASE, headers=metro).json())


def test_files_it_refuses(client, city):
    assert _send(client, city, "/inspect", "patients", b"x", filename="old.xls").status_code == 400
    assert _send(client, city, "/inspect", "patients", b"", filename="old.csv").status_code == 400
    r = _send(client, city, "/check", "visits", _csv(["Mobile", "Date"], ["9990000001", "01/01/2020"]),
              {"mobile": "Mobile", "date": "Date"})
    assert r.status_code == 400 and "Reason for visit" in r.json()["detail"]
    assert client.get(f"{BASE}/template/labs", headers=city).text.lstrip("\ufeff").startswith("Old patient number")


def test_reading_old_dates_and_ranges():
    assert imports.parse_date("05/04/1971") == date(1971, 4, 5)
    assert imports.parse_date("05/04/1971", "mdy") == date(1971, 5, 4)
    assert imports.parse_date("1971-04-05") == date(1971, 4, 5)
    assert imports.parse_date("5 Apr 1971") == date(1971, 4, 5)
    assert imports.parse_date("05-Apr-1971 10:30 AM") == date(1971, 4, 5)
    assert imports.parse_date("44927") == date(2023, 1, 1)
    for bad in ("31/02/2020", "hello", "01/01/2999"):
        try:
            imports.parse_date(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    assert imports.parse_range("70 - 99 mg/dL") == (70, 99)
    assert imports.parse_range("<200") == (None, 200)
    assert imports.parse_range("> 40") == (40, None)
    assert imports.clean_mobile("+91-98765 43210") == "9876543210"
    assert imports.clean_mobile("098765 43210") == "9876543210"
    assert imports.same_person("Smt. Kamla", "Patel", "Kamla", "Patel")
    assert not imports.same_person("Kamla", None, "Ravi", "Patel")
