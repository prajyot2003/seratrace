"""Turns a lab report (PDF or photo) into a few numbers. Nothing is written to disk."""
import io
import re
import threading

import pdfplumber
import pypdfium2
from PIL import Image, ImageOps

MAX_PAGES = 25
MAX_OCR_PAGES = 3
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse decompression bombs

# Values outside these limits are almost certainly a misread or a wrong unit.
LIMITS = {
    "hb": (3, 20), "mcv": (45, 140), "mch": (10, 50), "rdw": (8, 40),
    "ferritin": (0.5, 5000), "tsh": (0.001, 150),
}
UNITS = {"hb": "g/dL", "mcv": "fL", "mch": "pg", "rdw": "%", "ferritin": "ng/mL", "tsh": "µIU/mL"}
# Shown only when the report prints no range, and labelled as "usual range".
USUAL = {"hb": (12, 15), "mcv": (80, 100), "mch": (27, 32), "rdw": (11.5, 14.5)}

# Checked in order. None = a different test whose name looks similar, so skip the line.
NAMES = [
    (None, r"hba1c|glycated|glycosylated|a1c"),
    (None, r"rdw\W{0,3}sd|distribution width\W{0,3}(?:\(?rdw\)?)?\W{0,3}sd"),
    (None, r"\bmchc\b|m\.c\.h\.c|mean\b.*\bconc"),
    ("mch", r"\bmch\b|m\.c\.h\.?|mean (?:corp\w*|cell)\.? h(?:a?emoglobin|b)\b"),
    ("mcv", r"\bmcv\b|m\.c\.v\.?|mean (?:corp\w*|cell)\.? vol(?:ume)?"),
    (None, r"^\W*mean\b"),
    ("rdw", r"\brdw\b(?:\W{0,3}cv\b)?|r\.d\.w\.?|red (?:blood )?cell distribution width"),
    ("hb", r"ha?emoglobin|\bhb\b|\bhgb\b"),
    ("ferritin", r"ferritin"),
    ("tsh", r"\btsh\b|thyroid[\s-]+stimulating hormone"),
]
NUM = r"\d+(?:\.\d+)?"
# "21 - 54 years" is an age group, not a normal range.
RANGE = re.compile(rf"(?<![\d.])({NUM})\s*(?:-|–|—|~|to)\s*({NUM})(?![\d.])(?!\s*(?:years?|yrs?|y|weeks?|months?|days?)\b)", re.I)
AGE_GROUP = re.compile(rf"{NUM}\s*(?:-|–|—|~|to)\s*{NUM}\s*(?:years?|yrs?|y|weeks?|months?|days?)\b", re.I)
UPPER = re.compile(rf"(?:<=?|≤|up\s?to)\s*({NUM})", re.I)


class Unreadable(Exception):
    """code is shown to the user through a fixed message on the website."""


def _name(line):
    for key, pattern in NAMES:
        m = re.search(pattern, line, re.I)
        # A result row starts with the test name; sentences that mention it later do not.
        if m and m.start() <= 16:
            return key, m, True
    return None, None, False


def _womens_range(rest, after):
    """Labs often print "Male: 13 - 17  Female: 12 - 15", sometimes on two lines. Keep only the women's part."""
    head = re.split(r"\b(?:fe)?males?\b|\b(?:wo)?m[ae]n\b|\b[mf]\s*:", rest, maxsplit=1, flags=re.I)[0]
    if head == rest:
        return rest
    for text in (rest, *after):
        if m := re.search(rf"\b(?:females?\b|wom[ae]n\b|f\s*:)\D{{0,12}}({RANGE.pattern})", text, re.I):
            return f"{head} {m[1]}"
    return head


def _row(key, rest):
    rest = AGE_GROUP.sub(" ", rest)
    rest = re.sub(r"\b(?:\d(?:st|nd|rd|th)|\d+\s*nm)\b", " ", rest, flags=re.I)
    rest = re.sub(r"(?<=\d),(?=\d{3}\b)", "", rest)
    rest = re.sub(r"(?<=\d),(?=\d)", ".", rest)
    low = high = None
    body = rest
    if m := RANGE.search(rest):
        low, high = float(m[1]), float(m[2])
        body = rest[: m.start()] + " " + rest[m.end():]
    elif (m := UPPER.search(rest)) and re.search(NUM, rest[: m.start()]):
        high = float(m[1])
        body = rest[: m.start()]
    m = re.search(rf"(?<![A-Za-z\d.]){NUM}", body)
    if not m:
        return None
    value = float(m[0])
    scale, unit = 1, UNITS[key]
    if key == "hb":
        if re.search(r"mmol", rest, re.I):
            scale, unit = 1.6114, "mmol/L"
        elif value >= 60 and "%" not in rest:  # reported in g/L: 124 instead of 12.4
            scale, unit = 0.1, "g/L"
        elif re.search(r"%", rest) and not re.search(r"\bg(?:ms?|rams?)?\s*%", rest, re.I):
            return None  # a share of haemoglobin types, not the amount
    if key == "rdw" and re.search(r"\bfl\b", rest, re.I):
        return None  # RDW-SD
    if key == "mch" and re.search(r"\bfmol\b", rest, re.I):
        scale, unit = 16.114, "fmol"
    if key == "ferritin" and re.search(r"pmol", rest, re.I):
        scale, unit = 1 / 2.247, "pmol/L"
    if scale != 1:
        value, low, high = (x and round(x * scale, 2) for x in (value, low, high))
    if not LIMITS[key][0] <= value <= LIMITS[key][1]:
        return None
    if low is not None and high is not None and low >= high:
        low = high = None
    return {"value": round(value, 3), "low": low, "high": high, "unit": unit}  # unit: as printed; the numbers are already converted


def parse(text):
    lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]
    lines = [l for l in lines if l]
    found = {}
    for i, line in enumerate(lines):
        key, m, _ = _name(line)
        if not key or key in found:
            continue
        rest = _womens_range(line[m.end():], lines[i + 1:i + 3])
        row = _row(key, rest)
        for extra in lines[i + 1:i + 3]:  # the number may be printed a line or two below the name
            if row or re.search(NUM, rest) or _name(extra)[2]:
                break
            rest += " " + extra
            row = _row(key, rest)
        if row:
            found[key] = row
    age = None
    if m := (re.search(r"\bage\b[^\d\n]{0,25}(\d{1,3})\b", text, re.I)
             or re.search(r"\b(\d{1,3})\s*(?:years?|yrs?|y)\b\.?\s*[/,|-]?\s*(?:female|f\b)", text, re.I)):
        age = int(m[1]) if 0 < int(m[1]) < 111 else None
    male = bool(re.search(r"\b(?:sex|gender)\b[^\n]{0,20}\bmale\b|\b\d{1,3}\s*(?:years?|yrs?|y)\b\W{1,3}(?:male|m)\b", text, re.I))
    return {"values": found, "age": age, "male": male}


_ocr = None
_lock = threading.Lock()


def _ocr_text(img, turn=True):
    """PaddleOCR's models, run through the light ONNX build (RapidOCR)."""
    global _ocr
    import numpy as np
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((2000, 2000))
    with _lock:
        if _ocr is None:
            from rapidocr import RapidOCR
            _ocr = RapidOCR(params={"Global.log_level": "error"})
        out = _ocr(np.asarray(img)[:, :, ::-1])
    if out.boxes is None:
        return ""
    tall = sum(abs(b[2][1] - b[0][1]) > abs(b[2][0] - b[0][0]) for b in out.boxes)
    if turn and tall > len(out.boxes) / 2:  # a sideways photo: read it turned each way
        for angle in (90, 270):
            text = _ocr_text(img.rotate(angle, expand=True), turn=False)
            if parse(text)["values"]:
                return text
    words = []
    for box, txt in zip(out.boxes, out.txts):
        ys, xs = [p[1] for p in box], [p[0] for p in box]
        words.append((sum(ys) / 4, min(xs), max(ys) - min(ys), txt))
    words.sort()
    rows = []  # rebuild table rows: words whose centres are at about the same height
    for y, x, h, t in words:
        if rows and abs(rows[-1][0][0] - y) < 0.6 * h:
            rows[-1].append((y, x, t))
        else:
            rows.append([(y, x, t)])
    return "\n".join(" ".join(w[2] for w in sorted(r, key=lambda w: w[1])) for r in rows)


def read(data: bytes):
    if data[:1024].lstrip().startswith(b"%PDF"):
        try:
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                text = "\n".join(p.extract_text() or "" for p in pdf.pages[:MAX_PAGES])
        except Exception as e:
            locked = "password" in repr(e).lower()
            raise Unreadable("locked" if locked else "broken") from None
        if len(text.strip()) < 40:  # a scan inside a PDF
            doc = pypdfium2.PdfDocument(data)
            pages = range(min(len(doc), MAX_OCR_PAGES))
            text = "\n".join(_ocr_text(doc[i].render(scale=2).to_pil()) for i in pages)
    else:
        try:
            img = Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"])
            img.load()
        except Exception:
            raise Unreadable("type") from None
        text = _ocr_text(img)
    result = parse(text)
    if not result["values"]:
        raise Unreadable("empty")
    return result
