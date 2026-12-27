"""The CareMyBit health card: a two-sided, ID-1 size (85.6 x 54 mm) card as a PDF.

Page 1 is the front, page 2 the back, both at the real card size (for card printers,
phones and print shops). Page 3 is an A4 sheet with both sides next to each other on
a fold line, to print at home, cut out, fold and laminate.

Front: photo, name, date of birth, gender, blood group, CareMyBit ID, and the QR that
hospitals scan. Back: what helps in an emergency (blood group, allergies, organ
donor, emergency contact) and a barcode of the ID for desk scanners. Illnesses and the
full address are left off on purpose: anyone who finds a lost card can read it."""
from __future__ import annotations

import io
import math
import os
from datetime import date

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import code128
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

CARD_W, CARD_H = 85.6 * mm, 53.98 * mm
RADIUS = 3.18 * mm
QR_PREFIX = "CAREMYBIT:"

NAVY = HexColor("#0a2540")
DEEP = HexColor("#0d3b8c")
BLUE = HexColor("#2f6fd6")
TEAL = HexColor("#14b8a6")
CYAN = HexColor("#1f9bc4")
INK = HexColor("#0f1f33")
MUTED = HexColor("#5b6b80")
LINE = HexColor("#dfe6ef")
RED = HexColor("#d23c3c")
RED_BG = HexColor("#fdeeee")
GREEN = HexColor("#0f8f6e")

# ------------------------------------------------------------------ fonts
_FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
_fonts_ready = None


def _fonts() -> dict:
    """Inter if bundled (it is), else the built-in Helvetica."""
    global _fonts_ready
    if _fonts_ready is None:
        try:
            for name, file in (("Inter", "Inter-Regular.ttf"), ("Inter-Medium", "Inter-Medium.ttf"),
                               ("Inter-SemiBold", "Inter-SemiBold.ttf"), ("Inter-Bold", "Inter-Bold.ttf")):
                if name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(name, os.path.join(_FONT_DIR, file)))
            _fonts_ready = {"r": "Inter", "m": "Inter-Medium", "s": "Inter-SemiBold", "b": "Inter-Bold"}
        except Exception:
            _fonts_ready = {"r": "Helvetica", "m": "Helvetica", "s": "Helvetica-Bold", "b": "Helvetica-Bold"}
    return _fonts_ready


# ------------------------------------------------------------------ small helpers
def _alpha(col, a):
    return Color(col.red, col.green, col.blue, alpha=a)


def _text(c, x, y, s, font, size, color, space=0.0, anchor="l"):
    w = pdfmetrics.stringWidth(s, font, size) + space * max(len(s) - 1, 0)
    if anchor == "r":
        x -= w
    elif anchor == "c":
        x -= w / 2
    t = c.beginText(x, y)
    t.setFont(font, size)
    t.setCharSpace(space)
    t.setFillColor(color)
    t.textOut(s)
    c.drawText(t)
    return w


def _fit(s, font, size, width, smallest, space=0.0):
    while size > smallest and pdfmetrics.stringWidth(s, font, size) + space * max(len(s) - 1, 0) > width:
        size -= 0.25
    return size


def _wrap(s, font, size, width, lines=2):
    words, out, cur = s.split(), [], ""
    for w in words:
        nxt = f"{cur} {w}".strip()
        if pdfmetrics.stringWidth(nxt, font, size) <= width or not cur:
            cur = nxt
        else:
            out.append(cur)
            cur = w
    if cur:
        out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        last = out[-1]
        while last and pdfmetrics.stringWidth(last + "…", font, size) > width:
            last = last[:-1]
        out[-1] = last.rstrip(" ,") + "…"
    return out


def _rounded_clip(c, x, y, w, h, r):
    p = c.beginPath()
    p.roundRect(x, y, w, h, r)
    c.clipPath(p, stroke=0, fill=0)


def _heart(c, x, y, size, fill, cross):
    """The CareMyBit mark (heart with a cross), drawn in a size x size box with (x, y) bottom-left."""
    s = size / 64.0
    P = lambda px, py: (x + px * s, y + (64 - py) * s)  # noqa: E731  (the mark is drawn in a 64-grid, y down)
    p = c.beginPath()
    p.moveTo(*P(32, 54))
    p.curveTo(*P(32, 54), *P(10, 41), *P(10, 25))
    p.curveTo(*P(10, 18.5), *P(15, 13.5), *P(21, 13.5))
    p.curveTo(*P(27, 13.5), *P(31, 16.5), *P(32, 21))
    p.curveTo(*P(33, 16.5), *P(37, 13.5), *P(43, 13.5))
    p.curveTo(*P(49, 13.5), *P(54, 18.5), *P(54, 25))
    p.curveTo(*P(54, 41), *P(32, 54), *P(32, 54))
    p.close()
    c.setFillColor(fill)
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(cross)
    c.roundRect(*P(28.5, 42), 7 * s, 22 * s, 3.5 * s, stroke=0, fill=1)
    c.roundRect(*P(21, 34.5), 22 * s, 7 * s, 3.5 * s, stroke=0, fill=1)


def _wordmark(c, x, y, size, care, my):
    f = _fonts()
    w = _text(c, x, y, "Care", f["b"], size, care)
    w += _text(c, x + w, y, "My", f["m"], size, my)
    w += _text(c, x + w, y, "Bit", f["b"], size, care)
    return w


def _qr(c, value, x, y, size, color):
    q = QrCodeWidget(value, barLevel="M", barBorder=0)
    q.barFillColor = color
    b = q.getBounds()
    bw, bh = b[2] - b[0], b[3] - b[1]
    d = Drawing(size, size, transform=[size / bw, 0, 0, size / bh, 0, 0])
    d.add(q)
    renderPDF.draw(d, c, x, y)


def _guilloche(c, w, h, color):
    """Fine security-print waves across the card."""
    c.setStrokeColor(color)
    c.setLineWidth(0.25)
    for k in range(9):
        p = c.beginPath()
        amp, phase, base = 2.2 * mm + k * 0.35 * mm, k * 0.7, h * 0.18 + k * 1.15 * mm
        for i in range(0, 121):
            t = i / 120
            px = t * w
            py = base + amp * math.sin(t * math.pi * 3.2 + phase) + 0.9 * mm * math.sin(t * math.pi * 11 + phase * 2)
            (p.moveTo if i == 0 else p.lineTo)(px, py)
        c.drawPath(p, stroke=1, fill=0)


def _gradient_bg(c, w, h):
    c.linearGradient(0, h, w, 0, (NAVY, DEEP, HexColor("#1660c9"), HexColor("#0e8f9c")),
                     positions=(0, 0.38, 0.72, 1), extend=True)


def _age(dob):
    if not dob:
        return None
    t = date.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


def _day(d):
    return d.strftime("%d %b %Y") if d else "—"


def _initials(first, last):
    return ((first or "?")[:1] + ((last or "")[:1])).upper()


def _group_id(hid: str) -> str:
    return hid or "—"


# ------------------------------------------------------------------ front
def _front(c, d):
    f = _fonts()
    c.saveState()
    _rounded_clip(c, 0, 0, CARD_W, CARD_H, RADIUS)
    _gradient_bg(c, CARD_W, CARD_H)
    _guilloche(c, CARD_W, CARD_H, _alpha(white, 0.07))
    # big soft mark behind the QR
    _heart(c, CARD_W - 47 * mm, -14 * mm, 62 * mm, _alpha(white, 0.06), _alpha(white, 0.0))
    # light sheen in the top corner
    c.setFillColor(_alpha(white, 0.05))
    c.circle(CARD_W * 0.18, CARD_H * 1.05, 30 * mm, stroke=0, fill=1)

    # header
    top = CARD_H - 4.2 * mm
    c.setFillColor(white)
    c.roundRect(4.6 * mm, top - 6.4 * mm, 6.4 * mm, 6.4 * mm, 1.6 * mm, stroke=0, fill=1)
    _heart(c, 4.9 * mm, top - 6.1 * mm, 5.8 * mm, BLUE, white)
    _wordmark(c, 12.6 * mm, top - 3.25 * mm, 8.6, white, HexColor("#9be7dc"))
    _text(c, 12.7 * mm, top - 6.05 * mm, "DIGITAL HEALTH ID", f["s"], 4.3, _alpha(white, 0.72), space=0.55)
    _text(c, CARD_W - 4.6 * mm, top - 2.9 * mm, "HEALTH CARD", f["b"], 5.6, white, space=0.8, anchor="r")
    _text(c, CARD_W - 4.6 * mm, top - 5.6 * mm, "Valid at every CareMyBit hospital", f["r"], 4.2,
          _alpha(white, 0.7), anchor="r")

    # photo
    px, py, pw, ph = 4.6 * mm, 13.2 * mm, 20.6 * mm, 25.75 * mm
    c.setFillColor(_alpha(white, 0.95))
    c.roundRect(px - 0.55 * mm, py - 0.55 * mm, pw + 1.1 * mm, ph + 1.1 * mm, 2.2 * mm, stroke=0, fill=1)
    c.saveState()
    _rounded_clip(c, px, py, pw, ph, 1.7 * mm)
    if d["photo"]:
        try:
            c.drawImage(ImageReader(io.BytesIO(d["photo"])), px, py, pw, ph, mask="auto")
        except Exception:
            d["photo"] = None
    if not d["photo"]:
        c.linearGradient(px, py + ph, px + pw, py, (HexColor("#e7effb"), HexColor("#cfe0f7")), extend=True)
        _text(c, px + pw / 2, py + ph / 2 - 3.2 * mm, d["initials"], f["b"], 20, HexColor("#2a5db0"), anchor="c")
        _text(c, px + pw / 2, py + 2.2 * mm, "Add a photo in the app", f["r"], 3.6, HexColor("#5b77a6"), anchor="c")
    c.restoreState()

    # name and details
    tx, tw = 28.4 * mm, 30.2 * mm
    _text(c, tx, 36.9 * mm, "NAME", f["s"], 4.2, _alpha(white, 0.62), space=0.5)
    size = _fit(d["name"], f["b"], 10.2, tw, 8.2)
    lines = _wrap(d["name"], f["b"], size, tw, 2)
    while lines[-1].endswith("…") and size > 6.6:     # long names: smaller, rather than cut short
        size -= 0.25
        lines = _wrap(d["name"], f["b"], size, tw, 2)
    ny = 33.0 * mm
    for i, ln in enumerate(lines):
        _text(c, tx, ny - i * (size + 1.2), ln, f["b"], size, white)
    ny -= (len(lines) - 1) * (size + 1.2)

    row = ny - 6.6 * mm
    cols = [("DATE OF BIRTH", d["dob"], 20.2 * mm), ("GENDER", d["gender"], 10.0 * mm)]
    cx = tx
    for label, val, width in cols:
        _text(c, cx, row + 2.75 * mm, label, f["s"], 3.9, _alpha(white, 0.62), space=0.4)
        _text(c, cx, row, val, f["s"], _fit(val, f["s"], 6.2, width - 1.2 * mm, 4.8), white)
        cx += width
    # blood group pill
    by = row - 7.0 * mm
    _text(c, tx, by + 3.15 * mm, "BLOOD", f["s"], 3.9, _alpha(white, 0.62), space=0.4)
    bg = d["blood"] or "—"
    bw = pdfmetrics.stringWidth(bg, f["b"], 7.4) + 4.6 * mm
    c.setFillColor(white)
    c.roundRect(tx, by - 1.35 * mm, bw, 4.1 * mm, 2.05 * mm, stroke=0, fill=1)
    c.setFillColor(RED)
    c.circle(tx + 1.75 * mm, by + 0.7 * mm, 0.75 * mm, stroke=0, fill=1)
    _text(c, tx + 3.0 * mm, by - 0.1 * mm, bg, f["b"], 7.4, RED)
    if d["donor"]:
        dx = tx + bw + 1.6 * mm
        lw = pdfmetrics.stringWidth("ORGAN DONOR", f["b"], 4.2) + 0.35 * 10 + 3.4 * mm + 1.2
        c.setFillColor(_alpha(white, 0.16))
        c.roundRect(dx, by - 1.35 * mm, lw, 4.1 * mm, 2.05 * mm, stroke=0, fill=1)
        _text(c, dx + 1.7 * mm, by + 0.05 * mm, "ORGAN DONOR", f["b"], 4.2, white, space=0.35)

    # QR on a white tile
    qs, qx, qy = 19.2 * mm, CARD_W - 4.6 * mm - 21.4 * mm, 15.2 * mm
    c.setFillColor(white)
    c.roundRect(qx, qy, 21.4 * mm, 21.4 * mm, 2.0 * mm, stroke=0, fill=1)
    _qr(c, d["qr"], qx + 1.1 * mm, qy + 1.1 * mm, qs, NAVY)
    _text(c, qx + 10.7 * mm, qy - 2.65 * mm, "SCAN AT THE HOSPITAL DESK", f["s"], 3.5, _alpha(white, 0.75),
          space=0.3, anchor="c")

    # ID line
    _text(c, 4.6 * mm, 8.65 * mm, "CAREMYBIT ID", f["s"], 4.0, _alpha(white, 0.62), space=0.5)
    idsize = _fit(d["hid"], f["s"], 10.0, CARD_W - 9.2 * mm - 19 * mm, 6.5, space=0.45)
    _text(c, 4.6 * mm, 4.35 * mm, d["hid"], f["s"], idsize, white, space=0.45)
    _text(c, CARD_W - 4.6 * mm, 6.75 * mm, "ISSUED", f["s"], 3.6, _alpha(white, 0.62), space=0.4, anchor="r")
    _text(c, CARD_W - 4.6 * mm, 4.35 * mm, d["issued"], f["m"], 5.0, white, anchor="r")
    c.restoreState()
    # crisp edge
    c.setStrokeColor(_alpha(NAVY, 0.25))
    c.setLineWidth(0.3)
    c.roundRect(0, 0, CARD_W, CARD_H, RADIUS, stroke=1, fill=0)


# ------------------------------------------------------------------ back
def _back(c, d):
    f = _fonts()
    c.saveState()
    _rounded_clip(c, 0, 0, CARD_W, CARD_H, RADIUS)
    c.linearGradient(0, CARD_H, CARD_W, 0, (HexColor("#ffffff"), HexColor("#f1f6fd")), extend=True)
    _guilloche(c, CARD_W, CARD_H * 0.9, _alpha(BLUE, 0.06))

    # top band
    band = 8.4 * mm
    c.saveState()
    p = c.beginPath()
    p.rect(0, CARD_H - band, CARD_W, band)
    c.clipPath(p, stroke=0, fill=0)
    _gradient_bg(c, CARD_W, CARD_H)
    c.restoreState()
    c.setFillColor(RED)
    c.circle(6.6 * mm, CARD_H - band / 2, 2.15 * mm, stroke=0, fill=1)
    c.setFillColor(white)
    c.rect(6.6 * mm - 0.42 * mm, CARD_H - band / 2 - 1.3 * mm, 0.84 * mm, 2.6 * mm, stroke=0, fill=1)
    c.rect(6.6 * mm - 1.3 * mm, CARD_H - band / 2 - 0.42 * mm, 2.6 * mm, 0.84 * mm, stroke=0, fill=1)
    _text(c, 10.2 * mm, CARD_H - band / 2 - 1.0 * mm, "IN AN EMERGENCY", f["b"], 6.2, white, space=0.7)
    _text(c, CARD_W - 4.6 * mm, CARD_H - band / 2 - 0.9 * mm, d["hid"], f["m"], 4.6, _alpha(white, 0.85),
          space=0.3, anchor="r")

    # blood group tile
    tx, ty, tw, th = 4.6 * mm, 21.0 * mm, 17.6 * mm, 20.2 * mm
    c.setFillColor(RED_BG)
    c.roundRect(tx, ty, tw, th, 2.0 * mm, stroke=0, fill=1)
    _text(c, tx + tw / 2, ty + th - 4.0 * mm, "BLOOD GROUP", f["s"], 3.9, RED, space=0.4, anchor="c")
    bg = d["blood"] or "—"
    _text(c, tx + tw / 2, ty + 5.2 * mm, bg, f["b"], _fit(bg, f["b"], 19, tw - 3 * mm, 10), RED, anchor="c")
    # organ donor
    oy = ty - 5.9 * mm
    c.setFillColor(HexColor("#e6f6f0") if d["donor"] else HexColor("#eef2f7"))
    c.roundRect(tx, oy, tw, 4.4 * mm, 2.2 * mm, stroke=0, fill=1)
    _text(c, tx + tw / 2, oy + 1.45 * mm, "Organ donor: " + ("Yes" if d["donor"] else "No"), f["s"], 4.6,
          GREEN if d["donor"] else MUTED, anchor="c")

    # right column
    rx, rw = 26.6 * mm, CARD_W - 26.6 * mm - 4.6 * mm
    y = CARD_H - band - 4.6 * mm

    def field(label, value, size=6.6, font=None, lines=2, color=INK):
        nonlocal y
        _text(c, rx, y, label, f["s"], 3.9, MUTED, space=0.45)
        y -= size + 1.6
        for ln in _wrap(value, font or f["s"], size, rw, lines):
            _text(c, rx, y, ln, font or f["s"], size, color)
            y -= size + 1.3
        y -= 1.5 * mm

    allergies = ", ".join(d["allergies"]) if d["allergies"] else "None recorded"
    field("ALLERGIES", allergies, color=RED if d["allergies"] else INK)
    if d["contact_name"]:
        _text(c, rx, y, "EMERGENCY CONTACT", f["s"], 3.9, MUTED, space=0.45)
        y -= 6.6 + 1.6
        who = d["contact_name"] + (f"  ·  {d['contact_rel']}" if d["contact_rel"] else "")
        for ln in _wrap(who, f["s"], 6.6, rw, 1):
            _text(c, rx, y, ln, f["s"], 6.6, INK)
        y -= 8.4 + 1.2
        if d["contact_phone"]:
            _text(c, rx, y, d["contact_phone"], f["b"], 8.4, BLUE, space=0.3)
        y -= 1.8 * mm + 3.2
    else:
        field("EMERGENCY CONTACT", "Not added yet", color=MUTED)
    if d["place"]:
        field("LIVES IN", d["place"], size=6.0, lines=1)

    # how to use it, across the right column
    note = ("Found this card? Call the emergency contact or take it to the nearest hospital. "
            "Hospitals scan the QR on the front; records open only with the patient's consent.")
    ny = 17.6 * mm
    for ln in _wrap(note, f["r"], 4.1, rw, 3):
        _text(c, rx, ny, ln, f["r"], 4.1, MUTED)
        ny -= 5.0
    # barcode for desk scanners, brand on the right
    c.setStrokeColor(LINE)
    c.setLineWidth(0.4)
    c.line(4.6 * mm, 11.4 * mm, CARD_W - 4.6 * mm, 11.4 * mm)
    bar = code128.Code128(d["hid"], barHeight=4.6 * mm, barWidth=0.165 * mm, humanReadable=False, quiet=False)
    c.setFillColor(INK)
    bar.drawOn(c, 4.6 * mm, 4.9 * mm)
    _text(c, 4.6 * mm, 2.7 * mm, d["hid"], f["m"], 4.0, MUTED, space=0.35)
    _wordmark(c, CARD_W - 4.6 * mm - pdfmetrics.stringWidth("CareMyBit", f["b"], 7.0) - 0.3 * mm, 6.4 * mm, 7.0, NAVY, TEAL)
    _text(c, CARD_W - 4.6 * mm, 3.0 * mm, "caremybit.in", f["s"], 4.6, BLUE, anchor="r")
    c.restoreState()
    c.setStrokeColor(LINE)
    c.setLineWidth(0.4)
    c.roundRect(0, 0, CARD_W, CARD_H, RADIUS, stroke=1, fill=0)


# ------------------------------------------------------------------ print sheet
def _crop_marks(c, x, y, w, h):
    c.setStrokeColor(HexColor("#9aa7b6"))
    c.setLineWidth(0.35)
    L, g = 5 * mm, 1.6 * mm
    for cx, cy, sx, sy in ((x, y, -1, -1), (x + w, y, 1, -1), (x, y + h, -1, 1), (x + w, y + h, 1, 1)):
        c.line(cx + sx * g, cy, cx + sx * (g + L), cy)
        c.line(cx, cy + sy * g, cx, cy + sy * (g + L))


def _sheet(c, d):
    f = _fonts()
    W, H = A4
    _wordmark(c, 20 * mm, H - 24 * mm, 16, NAVY, TEAL)
    _text(c, 20 * mm, H - 32 * mm, "Your health card", f["b"], 20, INK)
    _text(c, 20 * mm, H - 39 * mm, f"{d['name']}  ·  {d['hid']}", f["r"], 10.5, MUTED)

    gap = 0  # the two sides share the fold line
    total = CARD_W * 2 + gap
    x0, y0 = (W - total) / 2, H - 58 * mm - CARD_H
    c.saveState(); c.translate(x0, y0); _front(c, d); c.restoreState()
    c.saveState(); c.translate(x0 + CARD_W + gap, y0); _back(c, d); c.restoreState()
    _crop_marks(c, x0, y0, total, CARD_H)
    c.setDash(2.2, 2.2)
    c.setStrokeColor(HexColor("#7d8a99"))
    c.setLineWidth(0.5)
    c.line(x0 + CARD_W, y0 - 7 * mm, x0 + CARD_W, y0 - 2 * mm)
    c.line(x0 + CARD_W, y0 + CARD_H + 2 * mm, x0 + CARD_W, y0 + CARD_H + 7 * mm)
    c.setDash()
    _text(c, x0 + CARD_W, y0 + CARD_H + 8.6 * mm, "FOLD", f["s"], 6.5, MUTED, space=1, anchor="c")
    _text(c, x0 + CARD_W / 2, y0 - 6 * mm, "FRONT", f["s"], 6.5, MUTED, space=1, anchor="c")
    _text(c, x0 + CARD_W * 1.5, y0 - 6 * mm, "BACK", f["s"], 6.5, MUTED, space=1, anchor="c")

    steps = [
        ("Print at actual size", "In the print window choose “Actual size” or 100%, not “Fit to page”. Thick paper or card stock works best."),
        ("Cut along the corner marks", "Cut out the whole strip with both sides, 171 × 54 mm."),
        ("Fold on the dashed line", "Fold so the printed sides face out, glue the blank sides together, and press flat."),
        ("Laminate it", "Any print shop can laminate it, or print it on a PVC card printer from pages 1 and 2."),
    ]
    y = y0 - 22 * mm
    _text(c, 20 * mm, y, "Make your card in four steps", f["b"], 12, INK)
    y -= 9 * mm
    for i, (head, body) in enumerate(steps, 1):
        c.setFillColor(BLUE)
        c.circle(23 * mm, y + 1.2 * mm, 3.2 * mm, stroke=0, fill=1)
        _text(c, 23 * mm, y - 0.1 * mm, str(i), f["b"], 9, white, anchor="c")
        _text(c, 30 * mm, y + 0.4 * mm, head, f["s"], 10, INK)
        yy = y - 5.2 * mm
        for ln in _wrap(body, f["r"], 9, W - 50 * mm, 2):
            _text(c, 30 * mm, yy, ln, f["r"], 9, MUTED)
            yy -= 4.4 * mm
        y = yy - 4 * mm

    c.setFillColor(HexColor("#f3f7fd"))
    c.roundRect(20 * mm, 24 * mm, W - 40 * mm, 30 * mm, 3 * mm, stroke=0, fill=1)
    _text(c, 26 * mm, 46 * mm, "Lost your card?", f["b"], 10.5, INK)
    msg = ("Nobody can open your medical records with it: hospitals need your permission in the app or an OTP "
           "on your phone. Download a new card any time from your CareMyBit dashboard. Update your photo, "
           "allergies or emergency contact in the app, then download the card again.")
    yy = 40.5 * mm
    for ln in _wrap(msg, f["r"], 9, W - 52 * mm, 4):
        _text(c, 26 * mm, yy, ln, f["r"], 9, MUTED)
        yy -= 4.4 * mm
    _text(c, 20 * mm, 14 * mm, f"Made on {d['issued']} by CareMyBit · caremybit.in", f["r"], 8, MUTED)


# ------------------------------------------------------------------ entry point
def health_card_pdf(citizen, address=None, emergency=None, allergies=None, photo: bytes | None = None,
                    issued: date | None = None) -> bytes:
    name = f"{citizen.first_name} {citizen.last_name or ''}".strip()
    place = ", ".join(x for x in [getattr(address, "city", None), getattr(address, "state", None)] if x) if address else ""
    dob = citizen.dob
    age = _age(dob)
    d = {
        "name": name or "—",
        "initials": _initials(citizen.first_name, citizen.last_name),
        "hid": _group_id(citizen.healthpass_id),
        "qr": f"{QR_PREFIX}{citizen.healthpass_id}",
        "dob": (_day(dob) + (f" ({age})" if age is not None else "")) if dob else "—",
        "gender": citizen.gender or "—",
        "blood": citizen.blood_group,
        "donor": bool(citizen.organ_donor),
        "allergies": [a for a in (allergies or []) if a][:4],
        "contact_name": getattr(emergency, "name", None),
        "contact_rel": getattr(emergency, "relationship_type", None),
        "contact_phone": getattr(emergency, "mobile_number", None),
        "place": place,
        "photo": photo,
        "issued": _day(issued or date.today()),
    }
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(CARD_W, CARD_H), pageCompression=1)
    c.setTitle(f"CareMyBit health card · {name}")
    c.setAuthor("CareMyBit")
    c.setSubject("Health card")
    _front(c, d)
    c.showPage()
    _back(c, d)
    c.showPage()
    c.setPageSize(A4)
    _sheet(c, d)
    c.showPage()
    c.save()
    return buf.getvalue()
