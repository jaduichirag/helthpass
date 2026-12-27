"""Patient photo and the two-sided health card."""
import io
import zipfile

from PIL import Image

from tests.conftest import _login

C = "/api/v1/citizens"


def _jpeg(w=900, h=1200, color=(40, 90, 160)):
    b = io.BytesIO()
    Image.new("RGB", (w, h), color).save(b, "JPEG")
    return b.getvalue()


def test_photo_upload_card_and_privacy(client, ravi, city, ravi_id):
    assert client.get(f"{C}/photo", headers=ravi).json() == {"photo": None}
    # not an image / too small
    assert client.post(f"{C}/photo", headers=ravi, files={"file": ("x.txt", b"hello", "text/plain")}).status_code == 400
    assert client.post(f"{C}/photo", headers=ravi, files={"file": ("s.jpg", _jpeg(60, 60), "image/jpeg")}).status_code == 400
    r = client.post(f"{C}/photo", headers=ravi, files={"file": ("me.jpg", _jpeg(), "image/jpeg")})
    assert r.status_code == 200 and r.json()["photo"].startswith("data:image/jpeg;base64,")
    # stored re-drawn as a 480 x 600 passport-shape JPEG
    import base64
    img = Image.open(io.BytesIO(base64.b64decode(r.json()["photo"].split(",", 1)[1])))
    assert img.size == (480, 600) and not img.info.get("exif")

    # the card: 3 pages (front, back, print sheet) with the photo inside
    pdf = client.get(f"{C}/health-card", headers=ravi)
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    import re
    assert len(re.findall(rb"/Type\s*/Page(?!s)", pdf.content)) == 3
    assert b"/Subtype /Image" in pdf.content

    # the hospital sees the photo next to the name; reception too
    assert client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=city).json()["photo"].startswith("data:image/jpeg")
    desk = _login(client, "reception@cityhospital.in", "Doctor@123")
    assert client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=desk).json()["photo"]

    # included in "My data"
    z = client.get("/api/v1/citizens/me/export", headers=ravi)
    if z.status_code == 200 and z.headers.get("content-type", "").startswith("application/zip"):
        assert "photo.jpg" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()

    # remove
    assert client.delete(f"{C}/photo", headers=ravi).json() == {"photo": None}
    assert client.get(f"/api/v1/hospitals/patients/{ravi_id}", headers=city).json()["photo"] is None
    assert client.get(f"{C}/health-card", headers=ravi).status_code == 200
