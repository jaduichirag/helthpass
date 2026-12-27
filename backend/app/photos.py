"""Patient photos for the health card.

An upload is opened with Pillow, turned the right way up, cropped to a passport
shape (4:5, centred a little above the middle where faces usually are) and saved
again as a JPEG. Re-drawing it removes location data and anything hidden in the
file, and keeps it small enough to store in the database."""
import io

from fastapi import HTTPException, status

MAX_UPLOAD = 8 * 1024 * 1024
SIZE = (480, 600)


def photo_from_upload(content: bytes) -> bytes:
    if not content:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a photo")
    if len(content) > MAX_UPLOAD:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The photo must be under 8 MB")
    head = content[:16]
    ok = head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff") or \
        (head[:4] == b"RIFF" and content[8:12] == b"WEBP")
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Use a JPG, PNG or WebP photo")
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 60_000_000   # refuse decompression bombs
    try:
        img = Image.open(io.BytesIO(content))
        img = ImageOps.exif_transpose(img)
        img.load()
    except Exception:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That photo can't be read. Try another one.")
    if min(img.size) < 120:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That photo is too small. Use one at least 300 pixels wide.")
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    img = img.convert("RGB")
    img = ImageOps.fit(img, SIZE, Image.LANCZOS, centering=(0.5, 0.4))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=86, optimize=True, progressive=True)
    return out.getvalue()
