"""Hospital logo and branding, shown on receipts, visit notes, the waiting-room TV,
the staff menu and the patient's receipts.

A logo upload is re-drawn with Pillow into a PNG of at most 256 px: that removes
hidden content (metadata, scripts in odd formats), keeps it small enough to send
inside the page data (data: URL, already allowed by the site's security rules),
and means no public file address is needed. SVG is not accepted."""
import base64
import io
import re

from fastapi import HTTPException, status

from .models import Hospital

MAX_UPLOAD = 2 * 1024 * 1024
MAX_SIDE = 256
DEFAULT_COLOR = "#2f6fd6"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def logo_from_upload(content: bytes) -> str:
    if not content:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose an image file")
    if len(content) > MAX_UPLOAD:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The logo must be under 2 MB")
    head = content[:16]
    ok = head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff") or \
        (head[:4] == b"RIFF" and content[8:12] == b"WEBP")
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Use a PNG, JPG or WebP image")
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 40_000_000   # refuse decompression bombs
    try:
        img = Image.open(io.BytesIO(content))
        img = ImageOps.exif_transpose(img)
        img.load()
    except Exception:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That image can't be read. Try another file.")
    img = img.convert("RGBA")
    bbox = img.getbbox()               # trim empty transparent edges
    if bbox:
        img = img.crop(bbox)
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return base64.b64encode(out.getvalue()).decode()


def clean_color(c: str | None) -> str | None:
    if not c:
        return None
    if not _HEX.match(c.strip()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick a colour like #2f6fd6")
    return c.strip().lower()


def clean_text(v: str | None, n: int) -> str | None:
    v = " ".join((v or "").split())
    return v[:n] or None


def clean_site(v: str | None) -> str | None:
    v = clean_text(v, 120)
    if not v:
        return None
    v = re.sub(r"^https?://", "", v, flags=re.I).rstrip("/")
    if not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}(/[\w./-]*)?$", v, re.I):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a website like cityhospital.in")
    return v


def logo_tag(h: Hospital) -> str | None:
    import hashlib
    return hashlib.sha256(h.logo_png.encode()).hexdigest()[:12] if h.logo_png else None


def brand(h: Hospital | None, known_logo: str | None = None) -> dict | None:
    """known_logo: the logo tag a screen already holds; then the image itself is left out."""
    if not h:
        return None
    tag = logo_tag(h)
    return {
        "logo": f"data:image/png;base64,{h.logo_png}" if h.logo_png and known_logo != tag else None,
        "logo_tag": tag,
        "color": h.brand_color or DEFAULT_COLOR,
        "tagline": h.tagline,
        "website": h.website,
        "print_footer": h.print_footer,
    }
