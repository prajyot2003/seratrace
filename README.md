# SeraTrace

A mobile-first website that reads a woman's blood report, checks for hidden low iron and prepares questions for her doctor. It works in English, Hindi, Bengali, Marathi, Telugu and Tamil. Made by TechTeam (Shivangi, Gunita Walia, Prajyot) for CodeSolstice 2026.

Live site: https://seratrace.vercel.app

Demo video: https://youtu.be/z23yvBB_s_c

Slides: [TechTeam.pdf](TechTeam.pdf)

It suggests questions. It does not diagnose. A doctor has not reviewed the rules yet.

## Run it

Install [uv](https://docs.astral.sh/uv/), then:

```
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open http://localhost:8000. To try it on a phone, join the same Wi-Fi and open `http://<your computer's IP>:8000`.

Or with Docker: `docker build -t seratrace . && docker run -p 8000:8000 seratrace`

### Turn on the chat

The chat needs a free Cloudflare Workers AI token. Without one the site works as usual and the chat button stays hidden.

1. In the [Cloudflare dashboard](https://dash.cloudflare.com), open Workers AI, choose **Use REST API**, create a Workers AI API token and copy the Account ID.
2. On your computer, put both in a file called `.env` (git ignores it), then run `uv run --env-file .env uvicorn app.main:app --port 8000`:

```
CLOUDFLARE_ACCOUNT_ID=...
CLOUDFLARE_API_TOKEN=...
```

3. On Vercel, add the same two names under Settings, Environment Variables, and deploy again.

## How it works

1. **Upload**: drag, paste, choose a file or take a photo. `app/reader.py` reads a PDF (pdfplumber) or a photo (PaddleOCR's models through RapidOCR). The file stays in memory and is never saved. A PDF over 4 MB is read in the browser with PDF.js and only its text is sent.
2. **Confirm**: she fixes any number that was misread. Impossible numbers are caught. Haemoglobin (g/dL, g/L, mmol/L), MCH (pg, fmol) and ferritin (ng/mL, µg/L, pmol/L) can be switched to the unit on her report, and weight can be kg or lb. She can add an older report, and a haemoglobin fall of 1 g/dL or more becomes a question.
3. **Quiz**: one question at a time, `static/app.js`.
4. **Checks**: `app/checks.py`. Urgent signs, then haemoglobin below 8, then pregnancy, then everything else.
5. **Results**: each low-iron result shows what pushed the model, and Listen reads the page aloud with a voice on her own device.
6. **Doctor sheet**: one printable page in English and her language.
7. **Send**: copy a short summary, or open WhatsApp with it ready to send. She picks who gets it.

The report results are fixed text in `static/text.js` and `app/checks.py`. Only the chat uses AI to write.

Each sentence is written as an English and Hindi pair. The other languages are in `static/lang/*.json`, with the English sentence as the key. A test fails if a sentence has no translation.

## The chat

`app/chat.py` uses Gemma 4 26B on Cloudflare Workers AI, which is free up to a daily limit. Its guardrails:

- **Relevant questions only.** The model labels each question first. Off-topic questions, attempts to change the rules and unlabelled answers all get a fixed reply.
- **Emergencies.** Words about self-harm get a fixed helpline message and never reach the model. Emergency signs and a haemoglobin below 8 always show a fixed message with a 112 button, even if the model is down.
- **No diagnosis or doses.** An answer that says she has a condition, or gives an amount of medicine, is replaced.
- **Limits.** 600 characters a question, 10 questions a minute and 60 a day for each visitor. The count is kept in each server's memory, so it is approximate.

The word lists catch plain cases, not every phrasing.

**Privacy.** Reports are read by our own server and are not saved. A photo or PDF added to the chat is read the same way, and only its numbers can go further. Chat questions, and results she chooses to add, go to Cloudflare to be answered. Phone numbers, emails and long ID numbers are removed first. Cloudflare [says](https://developers.cloudflare.com/workers-ai/platform/data-usage/) it does not train models on this content.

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
- Native speakers read all the Hindi, Bengali, Marathi, Telugu and Tamil text.
- Try the chat with real questions in every language, including attempts to break its rules.

Fonts: Anek Latin and Anek Devanagari by Ek Type, SIL Open Font License. PDF.js by Mozilla, Apache 2.0.
