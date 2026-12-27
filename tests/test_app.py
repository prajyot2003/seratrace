"""Run: python -m tests.test_app   (needs httpx)"""
from pathlib import Path

from fastapi.testclient import TestClient

from app import checks, reader
from app.main import app

SAMPLES = Path(__file__).parent.parent / "static" / "samples"
web = TestClient(app)


def upload(data):
    return web.post("/api/report", files={"file": ("r", data)})


def sample(slug, **quiz):
    d = upload((SAMPLES / f"{slug}.pdf").read_bytes()).json()
    r = web.post("/api/check", json={"age": d["age"], "values": d["values"], "quiz": quiz}).json()
    return {f["id"]: f["level"] for f in r["findings"]}


def one(line, key):
    return reader.parse(line)["values"].get(key, {}).get("value")


def test_reader():
    assert one("Haemoglobin 124 g/L 120 - 150", "hb") == 12.4
    assert one("Hemoglobin 12.0 - 15.0 g/dL 13.1", "hb") == 13.1
    assert one("HbA1c 5.6 %", "hb") is None
    assert one("Mean Corpuscular Haemoglobin 26.1 pg", "hb") is None
    assert one("Mean Corpuscular Hb Conc (MCHC) 33.2 g/dL", "mch") is None
    assert one("RDW-SD 44 fL", "rdw") is None
    assert one("S. TSH 3rd Generation 2.31 uIU/mL 0.35-4.94", "tsh") == 2.31


def test_samples():
    assert sample("hidden-low-iron", heavy="yes", tired="yes")["iron"] == "ask"
    assert sample("very-low-hb") == {"urgent": "urgent"}
    r = sample("after-menopause", periods="stopped", weight=52)
    assert r["thyroid"] == "ask" and r["bones"] == "ask" and r["iron"] == "skipped"


def test_safety_order():
    assert sample("hidden-low-iron", urgent="yes", pregnant="yes") == {"urgent": "urgent"}
    assert sample("hidden-low-iron", pregnant="maybe") == {"pregnancy": "ask"}
    # very low haemoglobin is still urgent in pregnancy
    assert sample("very-low-hb", pregnant="yes") == {"urgent": "urgent"}


def test_measured_ferritin_beats_the_model():
    good = {"hb": {"value": 12.2}, "mcv": {"value": 81}, "mch": {"value": 27}, "rdw": {"value": 15}, "ferritin": {"value": 90}}
    assert checks.iron(30, good, {})["level"] == "clear"
    assert checks.iron(30, good | {"ferritin": {"value": 12}}, {})["level"] == "ask"


def test_bad_input():
    assert upload(b"hello").json()["detail"] == "type"
    assert upload(b"%PDF-1.4 nonsense").status_code == 422
    assert upload(b"%PDF" + b"0" * 5_000_000).status_code == 413
    post = lambda **k: web.post("/api/check", json={"age": 30, "values": {"hb": {"value": 12}}} | k).status_code
    assert post() == 200 and post(age=12) == 422 and post(values={"hb": {"value": 124}}) == 422


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
