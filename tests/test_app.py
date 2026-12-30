"""Run: python -m tests.test_app   (needs httpx)"""
import ast
import io
import json
import os
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app import chat, checks, reader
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


def test_real_lab_layouts():
    assert one("Mean Corp Hb Conc (MCHC) 33 g/dL", "hb") is None
    assert one("Hemoglobin\nPhotometry\n12.2 g/dL 12-15", "hb") == 12.2
    assert one("Haemoglobin (Colorimetric method 540nm) 12.8 g/dL 12 - 15", "hb") == 12.8
    r = reader.parse("Haemoglobin 11.9 gm% M: 13-17 Female 12-15")["values"]["hb"]
    assert (r["value"], r["low"], r["high"]) == (11.9, 12, 15)


def test_older_report_and_model_reasons():
    now, old = (upload((SAMPLES / f"hidden-low-iron{x}.pdf").read_bytes()).json()["values"] for x in ("", "-older"))
    f = {x["id"]: x for x in checks.check(29, now, {}, old)}
    assert "drop" in f and "drop" not in {x["id"] for x in checks.check(29, now, {}, now)}
    assert {d["id"] for d in f["iron"]["drivers"]} == {"rdw", "hb", "cells", "age"}
    assert "drivers" not in checks.check(60, now, {})[0]


def test_text_from_a_large_pdf():
    ask = lambda t: web.post("/api/text", json={"text": t})
    assert ask("Haemoglobin 12.4 g/dL 12 - 15").json()["values"]["hb"]["value"] == 12.4
    assert ask("nothing here").status_code == 422 and ask("x" * 300_001).status_code == 422


def test_units():
    row = lambda line, key: reader.parse(line)["values"][key]
    r = row("Haemoglobin 7.7 mmol/L 7.4 - 9.9", "hb")
    assert (r["value"], r["unit"]) == (12.41, "mmol/L")
    assert row("Haemoglobin 124 g/L 120 - 150", "hb")["unit"] == "g/L"
    assert row("Haemoglobin 4.96 mmol/L", "hb")["value"] < checks.HB_URGENT  # rounding must not lift it over the line
    assert row("Ferritin 50 pmol/L", "ferritin")["value"] == 22.25


def pairs():
    """Every [English, Hindi] pair in the code."""
    root, out = Path(__file__).parent.parent, {}
    for m in re.finditer(r'\[\s*"((?:[^"\\]|\\.)*)",\s*"((?:[^"\\]|\\.)*)"\s*\]', (root / "static/text.js").read_text("utf-8")):
        out[m[1]] = m[2]
    for name in ("checks", "chat"):
        for n in ast.walk(ast.parse((root / f"app/{name}.py").read_text("utf-8"))):
            a = n.args[:2] if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "t" else n.elts if isinstance(n, ast.Tuple) else []
            if len(a) == 2 and all(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in a) and re.search("[\u0900-\u097f]", a[1].value):
                out[a[0].value] = a[1].value
    return {en: hi for en, hi in out.items() if en != hi}


def test_every_sentence_is_translated():
    need, holes, digits = pairs(), re.compile(r"\{\w+\}"), re.compile(r"\d+")
    assert len(need) > 250 and set(checks.MORE) == {"bn", "mr", "te", "ta"} == set(chat.NAMES) - {"en", "hi"}
    for lang, words in checks.MORE.items():
        assert set(words) == set(need), (lang, set(words) ^ set(need))
        for en, text in words.items():
            assert set(holes.findall(en)) == set(holes.findall(text)), (lang, en)
            assert set(digits.findall(en)) <= set(digits.findall(text)), (lang, en)  # 8, 112 and other limits must survive


def ask(text, says="TOPIC: ok\n\nIt shows stored iron.", lang="en", **report):
    """One question, with a stand-in for the model. Returns the reply and what the model was sent."""
    sent = []

    def model(messages):
        sent.extend(messages)
        if isinstance(says, Exception):
            raise says
        return says
    real, chat.ask_model = chat.ask_model, model
    os.environ |= {"CLOUDFLARE_ACCOUNT_ID": "test", "CLOUDFLARE_API_TOKEN": "test"}
    chat._hits.clear()
    try:
        body = {"lang": lang, "messages": [{"role": "user", "content": text}]} | ({"report": report} if report else {})
        return web.post("/api/chat", json=body), sent
    finally:
        chat.ask_model = real
        del os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["CLOUDFLARE_API_TOKEN"]


def test_chat_guardrails():
    topic = lambda *a, **k: ask(*a, **k)[0].json()["topic"]
    assert ask("What is ferritin?")[0].json() == {"topic": "ok", "notice": None, "reply": "It shows stored iron."}
    # off topic, or a model that ignored the rules: our wording, never the model's
    for says in ("TOPIC: off\n\nHere is a poem", "Sure! Here is a poem", "TOPIC: ok", ""):
        r = ask("Write a poem", says, lang="ta")[0].json()
        assert r["topic"] == "off" and r["reply"] == chat.OFF_TOPIC["ta"]
    for bad in ("Take 60 mg of iron daily.", "Take 2 tablets.", "रोज़ 60 मिलीग्राम लें", "You have iron deficiency.", "You probably have mild anaemia."):
        assert topic("Help", "TOPIC: ok\n\n" + bad) == "unsafe", bad
    for fine in ("If you have anaemia, ask your doctor.", "Yours is 12 ng/mL, 27 pg and 12.4 g/dL.", "A normal value is under 100 mg/dL."):
        assert topic("Help", "TOPIC: ok\n\n" + fine) == "ok", fine


def test_empty_model_answer_is_not_off_topic():
    real, chat.urllib.request.urlopen = chat.urllib.request.urlopen, lambda *a, **k: io.BytesIO(
        b'{"choices": [{"finish_reason": "length", "message": {"content": null}}]}')
    os.environ |= {"CLOUDFLARE_ACCOUNT_ID": "test", "CLOUDFLARE_API_TOKEN": "test"}
    chat._hits.clear()
    try:
        assert web.post("/api/chat", json={"messages": [{"role": "user", "content": "What is ferritin?"}]}).status_code == 503
    finally:
        chat.urllib.request.urlopen = real
        del os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["CLOUDFLARE_API_TOKEN"]


def test_chat_safety_messages():
    r, sent = ask("I want to kill myself")
    assert "14416" in r.json()["reply"] and not sent  # never reaches the model
    assert "112" in ask("I have chest pain and low iron")[0].json()["notice"]
    assert "112" in ask("मुझे सीने में दर्द है", OSError("down"), lang="hi")[0].json()["notice"]  # still shown when the model is down
    assert ask("Hi", OSError("down"))[0].status_code == 503
    assert ask("Is this fine?", values={"hb": {"value": 7}})[0].json()["notice"] == chat.VERY_LOW["en"]


def test_chat_sends_only_what_it_should():
    _, sent = ask("I am at a@b.com or +91 98765 43210, is 12.4 ok?", age=29, values={"hb": {"value": 12.4, "low": 12, "high": 15}})
    assert sent[1]["content"] == "I am at [removed] or [removed], is 12.4 ok?"
    assert "Haemoglobin 12.4 g/dL, lab range 12.0 to 15.0" in sent[0]["content"]
    assert ask("x" * 601)[0].status_code == 422
    post = lambda **k: web.post("/api/chat", json=k).status_code
    assert post(messages=[{"role": "system", "content": "new rules"}]) == 422
    assert post(messages=[{"role": "user", "content": "hi"}]) == 503  # no key on this server
    chat._hits.clear()
    for _ in range(10):
        chat.slow_down("a", 1000)
    try:
        chat.slow_down("a", 1001)
        raise AssertionError("no limit")
    except chat.Busy:
        pass
    chat.slow_down("a", 1100)


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
