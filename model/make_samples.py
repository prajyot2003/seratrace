"""Makes the example reports. The lab and the people are invented."""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent.parent / "static" / "samples"
CBC = [("Haemoglobin (Hb)", "g/dL", "12.0 - 15.0"), ("RBC Count", "mill/cumm", "3.80 - 4.80"),
       ("Packed Cell Volume (PCV)", "%", "36.0 - 46.0"), ("Mean Corpuscular Volume (MCV)", "fL", "80.0 - 100.0"),
       ("Mean Corpuscular Hb (MCH)", "pg", "27.0 - 32.0"), ("Mean Corpuscular Hb Conc (MCHC)", "g/dL", "31.5 - 34.5"),
       ("RDW-CV", "%", "11.5 - 14.5"), ("RDW-SD", "fL", "39.0 - 46.0"), ("Total Leucocyte Count", "cells/cumm", "4000 - 10000"),
       ("Platelet Count", "lakh/cumm", "1.50 - 4.10")]
TSH = [("TSH (Ultrasensitive)", "µIU/mL", "0.40 - 4.20")]
REPORTS = {
    # Slide 5: every value in range, yet close to the edges.
    "hidden-low-iron": ("Example A", 29, CBC, [12.4, 4.56, 37.4, 82.0, 27.2, 33.2, 14.3, 42.1, 6800, 2.61]),
    "hidden-low-iron-older": ("Example A", 28, CBC, [13.5, 4.52, 40.0, 88.5, 29.9, 33.8, 13.0, 41.8, 7100, 2.48]),
    "very-low-hb": ("Example B", 36, CBC, [7.4, 3.72, 25.3, 68.0, 19.9, 29.2, 18.9, 47.2, 7200, 3.92]),
    "after-menopause": ("Example C", 61, CBC + TSH, [12.9, 4.35, 39.2, 90.1, 29.7, 32.9, 13.1, 43.0, 6100, 2.35, 7.80]),
}


def draw(path, name, age, rows, values, date="20/12/2026"):
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle("Example blood report")
    w, h = A4
    c.setFont("Helvetica-Bold", 17); c.drawString(48, h - 62, "EXAMPLE DIAGNOSTICS")
    c.setFont("Helvetica", 9); c.drawString(48, h - 77, "Invented lab and patient, for the SeraTrace demo only")
    c.line(48, h - 88, w - 48, h - 88)
    c.setFont("Helvetica", 10)
    c.drawString(48, h - 108, f"Patient: {name}"); c.drawString(300, h - 108, f"Age / Sex: {age} Years / Female")
    c.drawString(48, h - 124, "Sample: EDTA whole blood"); c.drawString(300, h - 124, f"Reported: {date}")
    y = h - 160
    c.setFillColor(colors.HexColor("#e6e6e6")); c.rect(48, y - 6, w - 96, 20, stroke=0, fill=1); c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    for x, s in ((54, "Test"), (270, "Result"), (350, "Unit"), (440, "Reference range")):
        c.drawString(x, y, s)
    for (test, unit, ref), v in zip(rows, values):
        y -= 24
        low, high = (float(x) for x in ref.split(" - "))
        c.setFont("Helvetica", 10); c.drawString(54, y, test)
        c.setFont("Helvetica-Bold" if not low <= v <= high else "Helvetica", 10); c.drawString(270, y, f"{v:g}" if v > 999 else f"{v:.2f}" if test[:3] in ("RBC", "Pla", "TSH") else f"{v:.1f}")
        c.setFont("Helvetica", 10); c.drawString(350, y, unit); c.drawString(440, y, ref)
        c.setStrokeColor(colors.HexColor("#dddddd")); c.line(48, y - 8, w - 48, y - 8); c.setStrokeColor(colors.black)
    c.setFont("Helvetica", 9); c.drawString(48, y - 40, "End of report")
    c.save()


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for slug, args in REPORTS.items():
        draw(OUT / f"{slug}.pdf", *args, date="14/11/2025" if slug.endswith("older") else "20/12/2026")
