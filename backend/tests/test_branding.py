"""Hospital logo and branding."""
import base64
import io

from PIL import Image

from conftest import _login

BR = "/api/v1/hospitals/branding"


def _png(w=800, h=400, color=(200, 30, 30, 255)):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.paste(Image.new("RGBA", (w - 100, h - 100), color), (50, 50))   # transparent edge to trim
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def test_admin_uploads_logo_it_is_redrawn_small_and_shown_everywhere(client, city):
    r = client.post(f"{BR}/logo", headers=city, files={"file": ("logo.png", _png(), "image/png")})
    assert r.status_code == 200, r.text
    logo = r.json()["logo"]
    assert logo.startswith("data:image/png;base64,")
    img = Image.open(io.BytesIO(base64.b64decode(logo.split(",", 1)[1])))
    assert max(img.size) <= 256 and img.size[0] > img.size[1], "resized, trimmed, aspect kept"

    r = client.put(BR, headers=city, json={"color": "#0E9FB3", "tagline": "Care with a smile",
                                           "website": "https://www.cityhospital.in/", "print_footer": "Emergency 24x7: 1800 000 111"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["color"] == "#0e9fb3" and b["website"] == "www.cityhospital.in"

    # Staff see it in the menu (setup), on visit notes and receptions; nurses too.
    nurse = _login(client, "nurse.asha@cityhospital.in", "Doctor@123")
    s = client.get("/api/v1/hospitals/setup", headers=nurse).json()["brand"]
    assert s["logo"] == logo and s["tagline"] == "Care with a smile" and s["name"] == "City General Hospital"
    # Only the admin can change it.
    assert client.put(BR, headers=nurse, json={"color": "#000000"}).status_code == 403
    assert client.post(f"{BR}/logo", headers=nurse, files={"file": ("l.png", _png(), "image/png")}).status_code == 403


def test_bad_files_and_values_are_refused(client, city):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert client.post(f"{BR}/logo", headers=city, files={"file": ("x.svg", svg, "image/svg+xml")}).status_code == 400
    fake = b"\x89PNG\r\n\x1a\n" + b"garbage" * 50
    assert client.post(f"{BR}/logo", headers=city, files={"file": ("x.png", fake, "image/png")}).status_code == 400
    big = b"\xff\xd8\xff" + b"0" * (2 * 1024 * 1024 + 10)
    assert client.post(f"{BR}/logo", headers=city, files={"file": ("x.jpg", big, "image/jpeg")}).status_code == 413
    assert client.put(BR, headers=city, json={"color": "red"}).status_code == 400
    assert client.put(BR, headers=city, json={"website": "javascript:alert(1)"}).status_code == 400


def test_receipt_and_tv_carry_the_brand_and_tv_skips_a_logo_it_has(client, city):
    client.post(f"{BR}/logo", headers=city, files={"file": ("logo.png", _png(300, 300), "image/png")})
    key = client.post("/api/v1/hospitals/display-link", headers=city).json()["key"]
    b = client.get(f"/api/v1/display/{key}").json()["brand"]
    assert b["logo"] and b["logo_tag"]
    again = client.get(f"/api/v1/display/{key}", params={"logo": b["logo_tag"]}).json()["brand"]
    assert again["logo"] is None and again["logo_tag"] == b["logo_tag"]


def test_remove_logo(client, city):
    client.post(f"{BR}/logo", headers=city, files={"file": ("logo.png", _png(), "image/png")})
    assert client.delete(f"{BR}/logo", headers=city).json()["logo"] is None
