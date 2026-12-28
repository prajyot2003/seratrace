# SeraTrace

A mobile-first website that reads a woman's blood report, checks for hidden low iron and prepares questions for her doctor in Hindi and English. Made by TechTeam (Shivangi, Gunita Walia, Prajyot) for CodeSolstice 2026.

Live site: https://seratrace.vercel.app

It suggests questions. It does not diagnose. A doctor has not reviewed the rules yet.

## Run it

Install [uv](https://docs.astral.sh/uv/), then:

```
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open http://localhost:8000. To try it on a phone, join the same Wi-Fi and open `http://<your computer's IP>:8000`.

Or with Docker: `docker build -t seratrace . && docker run -p 8000:8000 seratrace`

## How it works

1. **Upload**: `app/reader.py` reads a PDF (pdfplumber) or a photo (PaddleOCR's models through RapidOCR). The file stays in memory and is never saved. A PDF over 4 MB is read in the browser with PDF.js and only its text is sent.
2. **Confirm**: she fixes any number that was misread. Impossible numbers and g/L units are caught. She can add an older report, and a haemoglobin fall of 1 g/dL or more becomes a question.
3. **Quiz**: one question at a time, `static/app.js`.
4. **Checks**: `app/checks.py`. Urgent signs, then haemoglobin below 8, then pregnancy, then everything else.
5. **Results**: each low-iron result shows what pushed the model, and Listen reads the page aloud with a voice on her own device.
6. **Doctor sheet**: one printable page in both languages.

All wording is fixed text in `static/text.js` and `app/checks.py`. No AI writes anything on the site.

## The low-iron model

Logistic regression on age, haemoglobin, MCV, MCH and RDW-CV. It predicts ferritin below 30 ng/mL.

- Data: NHANES, a public US health survey. Women 18 to 49, not pregnant.
- Trained on 3,490 women (2015-16 and 2017-20). Tested once on 1,298 women from 2021-23.

Main result, the 1,103 test women with a normal haemoglobin (12 g/dL or more):

| | Low iron (297) | Iron fine (806) |
|---|---|---|
| Flagged | 243 (82%) | 421 (52%) |
| Not flagged | 54 (18%) | 385 (48%) |

AUC 0.726. XGBoost scored 0.729 on the same women and haemoglobin alone scored 0.664, so we kept the simpler model.

The cut-off was set to catch about 80% of low-iron women, because asking about one blood test costs little and missing low iron costs more. The price is many false alarms. The survey's sampling weights were not used, and the model has not been tested on Indian women.

Train it again: `uv run --group train python model/train.py`

Make the example reports again: `uv run --group train python model/make_samples.py`

Run the tests: `uv run --group test python -m tests.test_app`

## Before real use

- A doctor reviews every limit and sentence in `app/checks.py`.
- Test the model on Indian women with both a blood count and ferritin.
- A native Hindi speaker reads all the Hindi text.

Fonts: Anek Latin and Anek Devanagari by Ek Type, SIL Open Font License. PDF.js by Mozilla, Apache 2.0.
