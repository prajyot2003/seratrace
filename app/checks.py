"""Decides what to show. Fixed rules and fixed wording: the same input always gives the same result.

Order: urgent signs -> very low haemoglobin -> pregnancy -> the other checks.
Every limit here needs a doctor's review before real use.
"""
import json
import math
from pathlib import Path

from .reader import UNITS, USUAL

MODEL_FILE = Path(__file__).with_name("model.json")
MODEL = json.loads(MODEL_FILE.read_text()) if MODEL_FILE.exists() else None

HB_URGENT = 8.0      # WHO 2024: severe anaemia in non-pregnant women is below 8 g/dL
HB_LOW = 12.0        # WHO 2024: anaemia in non-pregnant women
FERRITIN_LOW = 30.0  # the level the model was trained to predict
MODEL_AGES = (18, 49)
HB_DROP = 1.0        # a fall this big between two reports is more than normal variation
OSTA_ASK = -1.0      # -1 to -4 is medium risk, below -4 is high risk
EDGE = 0.15          # "near the edge" = within 15% of the end of the range

# One file per extra language: {"English sentence": "translation"}. The website uses the same files.
MORE = {f.stem: json.loads(f.read_text("utf-8")) for f in sorted((Path(__file__).parent.parent / "static" / "lang").glob("*.json"))}


def t(en, hi, **v):
    """One sentence in every language. A value in {braces} can itself be a t()."""
    fill = lambda text, lang: text.format(**{k: x[lang] if isinstance(x, dict) else x for k, x in v.items()})
    return {"en": fill(en, "en"), "hi": fill(hi, "hi")} | {lang: fill(words.get(en, en), lang) for lang, words in MORE.items()}


LABEL = {
    "hb": t("Haemoglobin", "हीमोग्लोबिन"), "mcv": t("MCV", "MCV"), "mch": t("MCH", "MCH"),
    "rdw": t("RDW-CV", "RDW-CV"), "ferritin": t("Ferritin", "फेरिटिन"), "tsh": t("TSH", "TSH"),
}


def fmt(x):
    return f"{x:g}"


def place(key, row):
    """below / near_low / inside / near_high / above / unknown, against the lab's own range."""
    low, high = row.get("low"), row.get("high")
    if low is None and high is None:
        low, high = USUAL.get(key, (None, None))
    v = row["value"]
    if low is not None and v < low:
        return "below"
    if high is not None and v > high:
        return "above"
    if low is None or high is None:
        return "unknown" if low is None and high is None else "inside"
    pos = (v - low) / (high - low)
    return "near_low" if pos <= EDGE else "near_high" if pos >= 1 - EDGE else "inside"


def used_model(age, values):
    """The model runs only for the ages it was tested on, with all its values, and no measured ferritin."""
    return bool(MODEL) and MODEL_AGES[0] <= age <= MODEL_AGES[1] and "ferritin" not in values \
        and all(k in values for k in ("hb", "mcv", "mch", "rdw"))


def predict(age, values):
    """Logistic regression, written out: weighted sum, then a yes/no cut-off."""
    x = {"age": age, **{k: values[k]["value"] for k in ("hb", "mcv", "mch", "rdw")}}
    z = MODEL["intercept"] + sum(
        MODEL["coef"][f] * (x[f] - MODEL["mean"][f]) / MODEL["scale"][f] for f in MODEL["features"])
    return 1 / (1 + math.exp(-z)) >= MODEL["threshold"]


def drivers(age, values):
    """How far each value pushed the score, compared with the average woman in the training data.
    MCV and MCH move together, so they are shown as one."""
    x = {"age": age, **{k: values[k]["value"] for k in ("hb", "mcv", "mch", "rdw")}}
    push = {f: MODEL["coef"][f] * (x[f] - MODEL["mean"][f]) / MODEL["scale"][f] for f in MODEL["features"]}
    push = {"rdw": push["rdw"], "hb": push["hb"], "cells": push["mcv"] + push["mch"], "age": push["age"]}
    return [{"id": k, "push": round(v, 2)} for k, v in push.items()]


PLACE_TEXT = {  # one value, several values
    "below": (("{list} is below the range", "{list} सामान्य सीमा से कम है"),
              ("{list} are below the range", "{list} सामान्य सीमा से कम हैं")),
    "near_low": (("{list} is in range but near the low edge", "{list} सीमा में, पर निचले किनारे के पास है"),
                 ("{list} are in range but near the low edge", "{list} सीमा में, पर निचले किनारे के पास हैं")),
    "near_high": (("{list} is in range but near the high edge", "{list} सीमा में, पर ऊपरी किनारे के पास है"),
                  ("{list} are in range but near the high edge", "{list} सीमा में, पर ऊपरी किनारे के पास हैं")),
    "above": (("{list} is above the range", "{list} सामान्य सीमा से ज़्यादा है"),
              ("{list} are above the range", "{list} सामान्य सीमा से ज़्यादा हैं")),
}
AND = t("and", "और")
STOP = {"hi": "।", "bn": "।"}


def join(items):
    """[t(), t(), t()] -> "a, b and c" in every language"""
    return {lang: items[0][lang] if len(items) == 1 else ", ".join(i[lang] for i in items[:-1]) + f" {word} " + items[-1][lang]
            for lang, word in AND.items()}


def describe(values, keys, wanted):
    """Plain sentences for the values that sit on the side that matters for this check."""
    groups = {}
    for k in keys:
        if k in values and (p := place(k, values[k])) in wanted.get(k, ("below", "near_low")):
            shown = f"({fmt(values[k]['value'])} {UNITS[k]})".replace(" %", "%")
            groups.setdefault(p, []).append({lang: f"{name} {shown}" for lang, name in LABEL[k].items()})
    return [t(*PLACE_TEXT[p][len(items) > 1], list=join(items)) for p, items in groups.items()]


def why(*parts):
    return {lang: " ".join(p[lang] + STOP.get(lang, ".") for p in parts) for lang in AND}


def finding(id, level, title, reason, ask=None, more=None):
    """level: urgent | ask | clear | skipped"""
    return {"id": id, "level": level, "title": title, "why": reason, "ask": ask, "more": more}


def iron(age, values, quiz):
    said = [s for k, s in (("heavy", t("heavy periods", "ज़्यादा ब्लीडिंग")), ("tired", t("tiredness", "थकान"))) if quiz.get(k) == "yes"]
    told = [t("You told us about {list}", "आपने {list} के बारे में बताया", list=join(said))] if said else []
    ask_ferritin = t("Could this be low iron? Should I get a ferritin test?",
                     "क्या यह आयरन की कमी हो सकती है? क्या मुझे फेरिटिन टेस्ट करवाना चाहिए?")

    if "ferritin" in values:  # a real measurement beats a prediction
        v = values["ferritin"]["value"]
        shown = f"{fmt(v)} {UNITS['ferritin']}"
        if v < FERRITIN_LOW:
            return finding("iron", "ask", t("Your ferritin is low", "आपका फेरिटिन कम है"),
                           why(t("Ferritin shows how much iron your body has stored. Yours is {v}, and below 30 usually means low stores",
                                 "फेरिटिन बताता है कि शरीर में कितना आयरन जमा है। आपका {v} है, और 30 से कम का मतलब अक्सर आयरन की कमी होता है", v=shown), *told),
                           t("Why is my iron low, and how should we treat it?",
                             "मेरा आयरन कम क्यों है, और इसका इलाज कैसे करें?"))
        return finding("iron", "clear", t("Your ferritin is not in the low range", "आपका फेरिटिन कम नहीं है"),
                       why(t("Your report already has a ferritin test: {v}. Ferritin can look higher than it really is during an infection or swelling, so mention it if you were unwell",
                             "आपकी रिपोर्ट में फेरिटिन टेस्ट पहले से है: {v}। इन्फेक्शन या सूजन में फेरिटिन असल से ज़्यादा दिख सकता है, इसलिए अगर आप बीमार थीं तो डॉक्टर को बताएं", v=shown), *told))

    missing = [k for k in ("hb", "mcv", "mch", "rdw") if k not in values]
    seen = describe(values, ("hb", "mcv", "mch", "rdw"), {"rdw": ("near_high", "above")})
    plainly_low = any(k in values and place(k, values[k]) == "below" for k in ("mcv", "mch"))
    plainly_low = plainly_low or ("hb" in values and values["hb"]["value"] < HB_LOW)

    if used_model(age, values):
        if predict(age, values):
            return finding("iron", "ask", t("Low iron is worth asking about", "आयरन की कमी के बारे में पूछना ठीक रहेगा"),
                           why(*(seen or [t("Your five values together look like those of women with low iron",
                                            "आपके पाँचों नंबर मिलाकर आयरन की कमी वाली महिलाओं जैसे दिखते हैं")]), *told),
                           ask_ferritin,
                           t("Ferritin was not tested in this report. This is a suggestion, not a diagnosis.",
                             "इस रिपोर्ट में फेरिटिन टेस्ट नहीं हुआ है। यह एक सुझाव है, बीमारी की पहचान नहीं।"))
        limit = t("Our check misses some women who do have low iron, so this is not an all-clear",
                  "हमारी जाँच कुछ ऐसी महिलाओं को पहचान नहीं पाती जिनमें आयरन कम है, इसलिए इसे पूरी तसल्ली न मानें")
        if said or plainly_low:
            return finding("iron", "ask", t("Iron is still worth asking about", "फिर भी आयरन के बारे में पूछना ठीक रहेगा"),
                           why(t("Your blood count did not match our low-iron pattern", "आपके ब्लड काउंट में हमें आयरन की कमी जैसा पैटर्न नहीं मिला"),
                               *seen, *told, limit), ask_ferritin)
        return finding("iron", "clear", t("No low-iron pattern found", "आयरन की कमी जैसा पैटर्न नहीं मिला"),
                       why(limit, t("If you often feel tired or have heavy periods, ask about a ferritin test",
                                    "अगर अक्सर थकान रहती है या पीरियड्स में ज़्यादा ब्लीडिंग होती है, तो फेरिटिन टेस्ट के बारे में पूछें")))

    if missing:
        reason = t("Our low-iron check needs all five values, and this report is missing: {names}",
                   "आयरन की जाँच के लिए पाँचों नंबर चाहिए, और इस रिपोर्ट में ये नहीं हैं: {names}", names=", ".join(LABEL[k]["en"] for k in missing))
    elif not MODEL_AGES[0] <= age <= MODEL_AGES[1]:
        reason = t("Our low-iron check has only been tested for ages 18 to 49, so we did not use it",
                   "आयरन की हमारी जाँच सिर्फ़ 18 से 49 साल की महिलाओं पर परखी गई है, इसलिए हमने इसे इस्तेमाल नहीं किया")
    else:
        reason = t("The low-iron check is not available right now", "आयरन की जाँच अभी उपलब्ध नहीं है")
    if plainly_low or said:
        return finding("iron", "ask", t("Low iron is worth asking about", "आयरन की कमी के बारे में पूछना ठीक रहेगा"),
                       why(*seen, *told, reason), ask_ferritin)
    return finding("iron", "skipped", t("Low iron: not checked", "आयरन की कमी: जाँच नहीं हुई"), why(reason))


def check(age, values, quiz, previous=None):
    hb = values.get("hb", {}).get("value")
    shown_hb = f"{fmt(hb)} g/dL" if hb is not None else ""

    if quiz.get("urgent") == "yes":
        return [finding("urgent", "urgent", t("Get medical help now", "अभी डॉक्टर की मदद लें"),
                        t("Chest pain, fainting, trouble breathing at rest or very heavy bleeding should be seen straight away. Call 112 or go to the nearest hospital. Do not wait for a report.",
                          "सीने में दर्द, बेहोशी, आराम करते समय साँस की तकलीफ़ या बहुत ज़्यादा ब्लीडिंग में तुरंत इलाज ज़रूरी है। 112 पर कॉल करें या पास के अस्पताल जाएं। रिपोर्ट का इंतज़ार न करें।"))]
    if hb is not None and hb < HB_URGENT:
        return [finding("urgent", "urgent", t("Contact a doctor today", "आज ही डॉक्टर से मिलें"),
                        t("Your haemoglobin is {v}. Below 8 is very low and needs a doctor today, even if you feel all right. If you have chest pain, fainting or trouble breathing, call 112 now. We stopped the other checks because this comes first.",
                          "आपका हीमोग्लोबिन {v} है। 8 से कम बहुत कम माना जाता है और आज ही डॉक्टर को दिखाना ज़रूरी है, चाहे आप ठीक महसूस कर रही हों। सीने में दर्द, बेहोशी या साँस की तकलीफ़ हो तो अभी 112 पर कॉल करें। यह सबसे ज़रूरी है, इसलिए हमने बाकी जाँचें रोक दीं।", v=shown_hb),
                        t("My haemoglobin is very low. What is causing it, and what treatment do I need today?",
                          "मेरा हीमोग्लोबिन बहुत कम है। इसकी वजह क्या है, और आज मुझे क्या इलाज चाहिए?"))]
    if quiz.get("pregnant") in ("yes", "maybe"):
        sure = quiz["pregnant"] == "yes"
        return [finding("pregnancy", "ask",
                        t("Take this report to your doctor", "यह रिपोर्ट अपने डॉक्टर को दिखाएं"),
                        t("Pregnancy changes the healthy range for haemoglobin, iron and thyroid. Our checks were not made for pregnancy, so we did not run them.",
                          "गर्भावस्था में हीमोग्लोबिन, आयरन और थायरॉइड की सही सीमा बदल जाती है। हमारी जाँचें गर्भावस्था के लिए नहीं बनी हैं, इसलिए हमने उन्हें नहीं चलाया।") if sure else
                        t("You may be pregnant, and pregnancy changes the healthy range for haemoglobin, iron and thyroid. Our checks were not made for pregnancy, so we did not run them.",
                          "हो सकता है आप गर्भवती हों। गर्भावस्था में हीमोग्लोबिन, आयरन और थायरॉइड की सही सीमा बदल जाती है। हमारी जाँचें गर्भावस्था के लिए नहीं बनी हैं, इसलिए हमने उन्हें नहीं चलाया।"),
                        t("Are my haemoglobin, iron and thyroid right for this stage of pregnancy?",
                          "क्या गर्भावस्था के इस समय के हिसाब से मेरा हीमोग्लोबिन, आयरन और थायरॉइड ठीक है?") if sure else
                        t("Should I take a pregnancy test? Are my haemoglobin and iron all right?",
                          "क्या मुझे प्रेगनेंसी टेस्ट करना चाहिए? क्या मेरा हीमोग्लोबिन और आयरन ठीक है?"))]

    out = []
    if hb is not None and hb < HB_LOW:
        out.append(finding("anaemia", "ask", t("Your haemoglobin is low", "आपका हीमोग्लोबिन कम है"),
                           t("It is {v}. For women who are not pregnant, below 12 is called anaemia. Low iron is a common cause, but not the only one.",
                             "यह {v} है। जो महिलाएं गर्भवती नहीं हैं, उनमें 12 से कम को एनीमिया (खून की कमी) कहते हैं। आयरन की कमी इसकी आम वजह है, पर अकेली वजह नहीं।", v=shown_hb),
                           t("What is causing my anaemia, and which tests do I need?",
                             "मुझे एनीमिया क्यों है, और कौन से टेस्ट ज़रूरी हैं?")))
    before = (previous or {}).get("hb", {}).get("value")
    if hb is not None and before is not None and round(before - hb, 2) >= HB_DROP:
        out.append(finding("drop", "ask", t("Your haemoglobin has dropped", "आपका हीमोग्लोबिन घटा है"),
                           t("It was {old} g/dL in your older report and is {v} now. A fall of 1 or more is bigger than the usual ups and downs, so it is worth mentioning even if the new number is in range.",
                             "पुरानी रिपोर्ट में यह {old} g/dL था और अब {v} है। 1 या उससे ज़्यादा की गिरावट सामान्य उतार-चढ़ाव से बड़ी होती है, इसलिए नया नंबर सीमा में हो तब भी डॉक्टर को बताएं।", old=fmt(before), v=shown_hb),
                           t("My haemoglobin fell from {old} to {v}. What could be causing it?",
                             "मेरा हीमोग्लोबिन {old} से घटकर {v} हो गया है। इसकी वजह क्या हो सकती है?", old=fmt(before), v=fmt(hb))))
    if any(k in values for k in ("hb", "mcv", "mch", "rdw", "ferritin")):
        f = iron(age, values, quiz)
        if used_model(age, values):
            f["drivers"] = drivers(age, values)
        out.append(f)
    if any(k in values and place(k, values[k]) == "below" for k in ("mcv", "mch")):
        out.append(finding("trait", "ask", t("Small red cells can also run in families", "छोटी लाल रक्त कोशिकाएं परिवार से भी आ सकती हैं"),
                           t("Low MCV or MCH is often low iron, but it can also be an inherited trait such as thalassaemia. A doctor can tell them apart.",
                             "MCV या MCH कम होने की वजह अक्सर आयरन की कमी होती है, पर यह थैलेसीमिया जैसा पारिवारिक गुण भी हो सकता है। डॉक्टर इनमें फ़र्क बता सकते हैं।"),
                           t("Should I be tested for thalassaemia trait?", "क्या मुझे थैलेसीमिया ट्रेट का टेस्ट करवाना चाहिए?")))
    if "tsh" in values:
        out.append(thyroid(values["tsh"]))
    if quiz.get("periods") == "stopped" and quiz.get("weight"):
        out.append(bones(age, quiz["weight"]))
    if quiz.get("irregular") == "yes":
        skin = quiz.get("hair") == "yes"
        out.append(finding("pcos", "ask", t("Irregular periods are worth a visit", "अनियमित पीरियड्स के बारे में डॉक्टर से बात करें"),
                           t("You told us your periods are irregular, and about extra hair or acne. Together these can point to PCOS. A blood count cannot show it, so your doctor may suggest other tests.",
                             "आपने बताया कि आपके पीरियड्स अनियमित हैं, और अनचाहे बाल या मुंहासे भी हैं। ये साथ में PCOS का संकेत हो सकते हैं। ब्लड काउंट से इसका पता नहीं चलता, इसलिए डॉक्टर दूसरे टेस्ट बता सकते हैं।") if skin else
                           t("You told us your periods are irregular. There are many causes, and PCOS is one. A blood count cannot show it, so your doctor may suggest other tests.",
                             "आपने बताया कि आपके पीरियड्स अनियमित हैं। इसकी कई वजहें हो सकती हैं, PCOS उनमें से एक है। ब्लड काउंट से इसका पता नहीं चलता, इसलिए डॉक्टर दूसरे टेस्ट बता सकते हैं।"),
                           t("Why are my periods irregular? Should I be checked for PCOS?",
                             "मेरे पीरियड्स अनियमित क्यों हैं? क्या मुझे PCOS की जाँच करवानी चाहिए?")))
    if quiz.get("protein") == "rarely":
        out.append(finding("protein", "ask", t("Your food may be low in protein", "आपके खाने में प्रोटीन कम हो सकता है"),
                           t("You told us you eat dal, milk, curd, paneer, eggs, fish or meat less than once a day.",
                             "आपने बताया कि आप दाल, दूध, दही, पनीर, अंडा, मछली या मांस दिन में एक बार से भी कम खाती हैं।"),
                           t("Am I getting enough protein? What could I add to my meals?",
                             "क्या मुझे पूरा प्रोटीन मिल रहा है? मैं अपने खाने में क्या जोड़ सकती हूँ?")))
    order = {"ask": 0, "clear": 1, "skipped": 2}
    return sorted(out, key=lambda f: order[f["level"]])


def thyroid(row):
    p = place("tsh", row)
    v = f"{fmt(row['value'])} µIU/mL"
    ask = t("My TSH is outside the lab's range. Do I need a repeat test or a free T4 test?",
            "मेरा TSH लैब की सीमा से बाहर है। क्या मुझे दोबारा टेस्ट या फ्री T4 टेस्ट करवाना चाहिए?")
    if p not in ("above", "below") and (row.get("low") is None or row.get("high") is None):
        return finding("thyroid", "skipped", t("Thyroid: not checked", "थायरॉइड: जाँच नहीं हुई"),
                       t("Your TSH is {v}, but we need the lab's own range to compare it. You can go back and add it.",
                         "आपका TSH {v} है, पर तुलना के लिए लैब की अपनी सीमा चाहिए। आप वापस जाकर उसे जोड़ सकती हैं।", v=v))
    if p == "above":
        return finding("thyroid", "ask", t("Your TSH is above the lab's range", "आपका TSH लैब की सीमा से ज़्यादा है"),
                       t("It is {v}. A high TSH can mean the thyroid is working slowly.", "यह {v} है। TSH ज़्यादा होने का मतलब हो सकता है कि थायरॉइड धीमा काम कर रहा है।", v=v), ask)
    if p == "below":
        return finding("thyroid", "ask", t("Your TSH is below the lab's range", "आपका TSH लैब की सीमा से कम है"),
                       t("It is {v}. A low TSH can mean the thyroid is working too fast.", "यह {v} है। TSH कम होने का मतलब हो सकता है कि थायरॉइड ज़्यादा तेज़ काम कर रहा है।", v=v), ask)
    return finding("thyroid", "clear", t("Your TSH is inside the lab's range", "आपका TSH लैब की सीमा के अंदर है"),
                   t("It is {v}.", "यह {v} है।", v=v))


def bones(age, weight):
    score = 0.2 * (weight - age)
    if score > OSTA_ASK:
        return finding("bones", "clear", t("Bone score: low risk", "हड्डियों का स्कोर: कम जोखिम"),
                       t("This uses only your age and weight (the OSTA score). A past fracture or steroid tablets can raise the risk, so mention those to your doctor.",
                         "यह सिर्फ़ उम्र और वज़न (OSTA स्कोर) पर आधारित है। पुराना फ्रैक्चर या स्टेरॉयड की गोलियां जोखिम बढ़ा सकती हैं, इसलिए डॉक्टर को ज़रूर बताएं।"))
    return finding("bones", "ask", t("Bone strength is worth asking about", "हड्डियों की मज़बूती के बारे में पूछना ठीक रहेगा"),
                   t("Your age and weight give an OSTA bone score of {v}, which is high risk after menopause.",
                     "आपकी उम्र और वज़न से OSTA स्कोर {v} आता है, जो मेनोपॉज़ के बाद ज़्यादा जोखिम माना जाता है।", v=f"{score:.1f}") if score < -4 else
                   t("Your age and weight give an OSTA bone score of {v}, which is medium risk after menopause.",
                     "आपकी उम्र और वज़न से OSTA स्कोर {v} आता है, जो मेनोपॉज़ के बाद मध्यम जोखिम माना जाता है।", v=f"{score:.1f}"),
                   t("Should I have a bone density (DEXA) scan?", "क्या मुझे हड्डियों की जाँच (DEXA स्कैन) करवानी चाहिए?"))
