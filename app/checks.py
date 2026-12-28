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

LABEL = {
    "hb": ("Haemoglobin", "हीमोग्लोबिन"), "mcv": ("MCV", "MCV"), "mch": ("MCH", "MCH"),
    "rdw": ("RDW-CV", "RDW-CV"), "ferritin": ("Ferritin", "फेरिटिन"), "tsh": ("TSH", "TSH"),
}


def t(en, hi):
    return {"en": en, "hi": hi}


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


PLACE_TEXT = {  # singular and plural, because several values are often in the same place
    "below": (("is below the range", "are below the range"), "सामान्य सीमा से कम"),
    "near_low": (("is in range but near the low edge", "are in range but near the low edge"), "सीमा में, पर निचले किनारे के पास"),
    "near_high": (("is in range but near the high edge", "are in range but near the high edge"), "सीमा में, पर ऊपरी किनारे के पास"),
    "above": (("is above the range", "are above the range"), "सामान्य सीमा से ज़्यादा"),
}


def join(items, word):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def describe(values, keys, wanted):
    """Plain sentences for the values that sit on the side that matters for this check."""
    groups = {}
    for k in keys:
        if k in values and (p := place(k, values[k])) in wanted.get(k, ("below", "near_low")):
            groups.setdefault(p, []).append(k)
    en, hi = [], []
    for p, ks in groups.items():
        shown = [f"({fmt(values[k]['value'])} {UNITS[k]})".replace(" %", "%") for k in ks]
        (one, many), text_hi = PLACE_TEXT[p]
        en.append(join([f"{LABEL[k][0]} {v}" for k, v in zip(ks, shown)], "and") + " " + (one if len(ks) == 1 else many))
        hi.append(join([f"{LABEL[k][1]} {v}" for k, v in zip(ks, shown)], "और") + f" {text_hi} " + ("है" if len(ks) == 1 else "हैं"))
    return en, hi


def why(en, hi):
    return t(". ".join(en) + "." if en else "", "। ".join(hi) + "।" if hi else "")


def finding(id, level, title, reason, ask=None, more=None):
    """level: urgent | ask | clear | skipped"""
    return {"id": id, "level": level, "title": title, "why": reason, "ask": ask, "more": more}


def iron(age, values, quiz):
    heavy, tired = quiz.get("heavy") == "yes", quiz.get("tired") == "yes"
    said_en = [s for on, s in ((heavy, "heavy periods"), (tired, "tiredness")) if on]
    said_hi = [s for on, s in ((heavy, "ज़्यादा ब्लीडिंग"), (tired, "थकान")) if on]
    told_en = ["You told us about " + " and ".join(said_en)] if said_en else []
    told_hi = ["आपने " + " और ".join(said_hi) + " के बारे में बताया"] if said_hi else []
    ask_ferritin = t("Could this be low iron? Should I get a ferritin test?",
                     "क्या यह आयरन की कमी हो सकती है? क्या मुझे फेरिटिन टेस्ट करवाना चाहिए?")

    if "ferritin" in values:  # a real measurement beats a prediction
        v = values["ferritin"]["value"]
        shown = f"{fmt(v)} {UNITS['ferritin']}"
        if v < FERRITIN_LOW:
            return finding("iron", "ask", t("Your ferritin is low", "आपका फेरिटिन कम है"),
                           why([f"Ferritin shows how much iron your body has stored. Yours is {shown}, and below 30 usually means low stores"] + told_en,
                               [f"फेरिटिन बताता है कि शरीर में कितना आयरन जमा है। आपका {shown} है, और 30 से कम का मतलब अक्सर आयरन की कमी होता है"] + told_hi),
                           t("Why is my iron low, and how should we treat it?",
                             "मेरा आयरन कम क्यों है, और इसका इलाज कैसे करें?"))
        return finding("iron", "clear", t("Your ferritin is not in the low range", "आपका फेरिटिन कम नहीं है"),
                       why([f"Your report already has a ferritin test: {shown}. Ferritin can look higher than it really is during an infection or swelling, so mention it if you were unwell"] + told_en,
                           [f"आपकी रिपोर्ट में फेरिटिन टेस्ट पहले से है: {shown}। इन्फेक्शन या सूजन में फेरिटिन असल से ज़्यादा दिख सकता है, इसलिए अगर आप बीमार थीं तो डॉक्टर को बताएं"] + told_hi))

    missing = [k for k in ("hb", "mcv", "mch", "rdw") if k not in values]
    en, hi = describe(values, ("hb", "mcv", "mch", "rdw"), {"rdw": ("near_high", "above")})
    plainly_low = any(k in values and place(k, values[k]) == "below" for k in ("mcv", "mch"))
    plainly_low = plainly_low or ("hb" in values and values["hb"]["value"] < HB_LOW)

    if used_model(age, values):
        if predict(age, values):
            return finding("iron", "ask", t("Low iron is worth asking about", "आयरन की कमी के बारे में पूछना ठीक रहेगा"),
                           why((en or ["Your five values together look like those of women with low iron"]) + told_en,
                               (hi or ["आपके पाँचों नंबर मिलाकर आयरन की कमी वाली महिलाओं जैसे दिखते हैं"]) + told_hi),
                           ask_ferritin,
                           t("Ferritin was not tested in this report. This is a suggestion, not a diagnosis.",
                             "इस रिपोर्ट में फेरिटिन टेस्ट नहीं हुआ है। यह एक सुझाव है, बीमारी की पहचान नहीं।"))
        limit_en = "Our check misses some women who do have low iron, so this is not an all-clear"
        limit_hi = "हमारी जाँच कुछ ऐसी महिलाओं को पहचान नहीं पाती जिनमें आयरन कम है, इसलिए इसे पूरी तसल्ली न मानें"
        if said_en or plainly_low:
            return finding("iron", "ask", t("Iron is still worth asking about", "फिर भी आयरन के बारे में पूछना ठीक रहेगा"),
                           why(["Your blood count did not match our low-iron pattern"] + en + told_en + [limit_en],
                               ["आपके ब्लड काउंट में हमें आयरन की कमी जैसा पैटर्न नहीं मिला"] + hi + told_hi + [limit_hi]), ask_ferritin)
        return finding("iron", "clear", t("No low-iron pattern found", "आयरन की कमी जैसा पैटर्न नहीं मिला"),
                       why([limit_en, "If you often feel tired or have heavy periods, ask about a ferritin test"],
                           [limit_hi, "अगर अक्सर थकान रहती है या पीरियड्स में ज़्यादा ब्लीडिंग होती है, तो फेरिटिन टेस्ट के बारे में पूछें"]))

    if missing:
        names = ", ".join(LABEL[k][0] for k in missing)
        reason_en = f"Our low-iron check needs all five values, and this report is missing: {names}"
        reason_hi = f"आयरन की जाँच के लिए पाँचों नंबर चाहिए, और इस रिपोर्ट में ये नहीं हैं: {names}"
    elif not MODEL_AGES[0] <= age <= MODEL_AGES[1]:
        reason_en = "Our low-iron check has only been tested for ages 18 to 49, so we did not use it"
        reason_hi = "आयरन की हमारी जाँच सिर्फ़ 18 से 49 साल की महिलाओं पर परखी गई है, इसलिए हमने इसे इस्तेमाल नहीं किया"
    else:
        reason_en, reason_hi = "The low-iron check is not available right now", "आयरन की जाँच अभी उपलब्ध नहीं है"
    if plainly_low or said_en:
        return finding("iron", "ask", t("Low iron is worth asking about", "आयरन की कमी के बारे में पूछना ठीक रहेगा"),
                       why(en + told_en + [reason_en], hi + told_hi + [reason_hi]), ask_ferritin)
    return finding("iron", "skipped", t("Low iron: not checked", "आयरन की कमी: जाँच नहीं हुई"), why([reason_en], [reason_hi]))


def check(age, values, quiz, previous=None):
    hb = values.get("hb", {}).get("value")
    shown_hb = f"{fmt(hb)} g/dL" if hb is not None else ""

    if quiz.get("urgent") == "yes":
        return [finding("urgent", "urgent", t("Get medical help now", "अभी डॉक्टर की मदद लें"),
                        t("Chest pain, fainting, trouble breathing at rest or very heavy bleeding should be seen straight away. Call 112 or go to the nearest hospital. Do not wait for a report.",
                          "सीने में दर्द, बेहोशी, आराम करते समय साँस की तकलीफ़ या बहुत ज़्यादा ब्लीडिंग में तुरंत इलाज ज़रूरी है। 112 पर कॉल करें या पास के अस्पताल जाएं। रिपोर्ट का इंतज़ार न करें।"))]
    if hb is not None and hb < HB_URGENT:
        return [finding("urgent", "urgent", t("Contact a doctor today", "आज ही डॉक्टर से मिलें"),
                        t(f"Your haemoglobin is {shown_hb}. Below 8 is very low and needs a doctor today, even if you feel all right. If you have chest pain, fainting or trouble breathing, call 112 now. We stopped the other checks because this comes first.",
                          f"आपका हीमोग्लोबिन {shown_hb} है। 8 से कम बहुत कम माना जाता है और आज ही डॉक्टर को दिखाना ज़रूरी है, चाहे आप ठीक महसूस कर रही हों। सीने में दर्द, बेहोशी या साँस की तकलीफ़ हो तो अभी 112 पर कॉल करें। यह सबसे ज़रूरी है, इसलिए हमने बाकी जाँचें रोक दीं।"),
                        t("My haemoglobin is very low. What is causing it, and what treatment do I need today?",
                          "मेरा हीमोग्लोबिन बहुत कम है। इसकी वजह क्या है, और आज मुझे क्या इलाज चाहिए?"))]
    if quiz.get("pregnant") in ("yes", "maybe"):
        sure = quiz["pregnant"] == "yes"
        return [finding("pregnancy", "ask",
                        t("Take this report to your doctor", "यह रिपोर्ट अपने डॉक्टर को दिखाएं"),
                        t(("Pregnancy changes" if sure else "You may be pregnant, and pregnancy changes") + " the healthy range for haemoglobin, iron and thyroid. Our checks were not made for pregnancy, so we did not run them.",
                          ("" if sure else "हो सकता है आप गर्भवती हों। ") + "गर्भावस्था में हीमोग्लोबिन, आयरन और थायरॉइड की सही सीमा बदल जाती है। हमारी जाँचें गर्भावस्था के लिए नहीं बनी हैं, इसलिए हमने उन्हें नहीं चलाया।"),
                        t("Are my haemoglobin, iron and thyroid right for this stage of pregnancy?" if sure
                          else "Should I take a pregnancy test? Are my haemoglobin and iron all right?",
                          "क्या गर्भावस्था के इस समय के हिसाब से मेरा हीमोग्लोबिन, आयरन और थायरॉइड ठीक है?" if sure
                          else "क्या मुझे प्रेगनेंसी टेस्ट करना चाहिए? क्या मेरा हीमोग्लोबिन और आयरन ठीक है?"))]

    out = []
    if hb is not None and hb < HB_LOW:
        out.append(finding("anaemia", "ask", t("Your haemoglobin is low", "आपका हीमोग्लोबिन कम है"),
                           t(f"It is {shown_hb}. For women who are not pregnant, below 12 is called anaemia. Low iron is a common cause, but not the only one.",
                             f"यह {shown_hb} है। जो महिलाएं गर्भवती नहीं हैं, उनमें 12 से कम को एनीमिया (खून की कमी) कहते हैं। आयरन की कमी इसकी आम वजह है, पर अकेली वजह नहीं।"),
                           t("What is causing my anaemia, and which tests do I need?",
                             "मुझे एनीमिया क्यों है, और कौन से टेस्ट ज़रूरी हैं?")))
    before = (previous or {}).get("hb", {}).get("value")
    if hb is not None and before is not None and round(before - hb, 2) >= HB_DROP:
        out.append(finding("drop", "ask", t("Your haemoglobin has dropped", "आपका हीमोग्लोबिन घटा है"),
                           t(f"It was {fmt(before)} g/dL in your older report and is {shown_hb} now. A fall of 1 or more is bigger than the usual ups and downs, so it is worth mentioning even if the new number is in range.",
                             f"पुरानी रिपोर्ट में यह {fmt(before)} g/dL था और अब {shown_hb} है। 1 या उससे ज़्यादा की गिरावट सामान्य उतार-चढ़ाव से बड़ी होती है, इसलिए नया नंबर सीमा में हो तब भी डॉक्टर को बताएं।"),
                           t(f"My haemoglobin fell from {fmt(before)} to {fmt(hb)}. What could be causing it?",
                             f"मेरा हीमोग्लोबिन {fmt(before)} से घटकर {fmt(hb)} हो गया है। इसकी वजह क्या हो सकती है?")))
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
                           t("You told us your periods are irregular" + (", and about extra hair or acne. Together these can point to PCOS" if skin else ". There are many causes, and PCOS is one")
                             + ". A blood count cannot show it, so your doctor may suggest other tests.",
                             "आपने बताया कि आपके पीरियड्स अनियमित हैं" + (", और अनचाहे बाल या मुंहासे भी हैं। ये साथ में PCOS का संकेत हो सकते हैं" if skin else "। इसकी कई वजहें हो सकती हैं, PCOS उनमें से एक है")
                             + "। ब्लड काउंट से इसका पता नहीं चलता, इसलिए डॉक्टर दूसरे टेस्ट बता सकते हैं।"),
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
                       t(f"Your TSH is {v}, but we need the lab's own range to compare it. You can go back and add it.",
                         f"आपका TSH {v} है, पर तुलना के लिए लैब की अपनी सीमा चाहिए। आप वापस जाकर उसे जोड़ सकती हैं।"))
    if p == "above":
        return finding("thyroid", "ask", t("Your TSH is above the lab's range", "आपका TSH लैब की सीमा से ज़्यादा है"),
                       t(f"It is {v}. A high TSH can mean the thyroid is working slowly.", f"यह {v} है। TSH ज़्यादा होने का मतलब हो सकता है कि थायरॉइड धीमा काम कर रहा है।"), ask)
    if p == "below":
        return finding("thyroid", "ask", t("Your TSH is below the lab's range", "आपका TSH लैब की सीमा से कम है"),
                       t(f"It is {v}. A low TSH can mean the thyroid is working too fast.", f"यह {v} है। TSH कम होने का मतलब हो सकता है कि थायरॉइड ज़्यादा तेज़ काम कर रहा है।"), ask)
    return finding("thyroid", "clear", t("Your TSH is inside the lab's range", "आपका TSH लैब की सीमा के अंदर है"),
                   t(f"It is {v}.", f"यह {v} है।"))


def bones(age, weight):
    score = 0.2 * (weight - age)
    if score > OSTA_ASK:
        return finding("bones", "clear", t("Bone score: low risk", "हड्डियों का स्कोर: कम जोखिम"),
                       t("This uses only your age and weight (the OSTA score). A past fracture or steroid tablets can raise the risk, so mention those to your doctor.",
                         "यह सिर्फ़ उम्र और वज़न (OSTA स्कोर) पर आधारित है। पुराना फ्रैक्चर या स्टेरॉयड की गोलियां जोखिम बढ़ा सकती हैं, इसलिए डॉक्टर को ज़रूर बताएं।"))
    high = score < -4
    return finding("bones", "ask", t("Bone strength is worth asking about", "हड्डियों की मज़बूती के बारे में पूछना ठीक रहेगा"),
                   t(f"Your age and weight give an OSTA bone score of {score:.1f}, which is {'high' if high else 'medium'} risk after menopause.",
                     f"आपकी उम्र और वज़न से OSTA स्कोर {score:.1f} आता है, जो मेनोपॉज़ के बाद {'ज़्यादा' if high else 'मध्यम'} जोखिम माना जाता है।"),
                   t("Should I have a bone density (DEXA) scan?", "क्या मुझे हड्डियों की जाँच (DEXA स्कैन) करवानी चाहिए?"))
