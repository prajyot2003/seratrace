"""SeraTrace web server. Reports and chats are handled in memory and never saved."""
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from . import chat, checks, reader

MAX_BYTES = 4 * 1024 * 1024
app = FastAPI(title="SeraTrace", docs_url=None, redoc_url=None)


@app.middleware("http")
async def headers(request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    if request.url.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return r


class Row(BaseModel):
    value: float
    low: Optional[float] = None
    high: Optional[float] = None


class Quiz(BaseModel):
    urgent: Literal["yes", "no"] = "no"
    pregnant: Literal["yes", "no", "maybe"] = "no"
    periods: Literal["yes", "stopped", "other"] = "other"
    heavy: Literal["yes", "no"] = "no"
    irregular: Literal["yes", "no"] = "no"
    hair: Literal["yes", "no"] = "no"
    tired: Literal["yes", "no"] = "no"
    protein: Literal["often", "daily", "rarely"] = "daily"
    weight: Optional[float] = Field(None, ge=25, le=250)


Values = dict[Literal["hb", "mcv", "mch", "rdw", "ferritin", "tsh"], Row]


class Input(BaseModel):
    age: int = Field(ge=18, le=110)
    values: Values
    previous: Values = {}
    quiz: Quiz = Quiz()

    @model_validator(mode="after")
    def plausible(self):
        for k, row in [*self.values.items(), *self.previous.items()]:
            low, high = reader.LIMITS[k]
            if not low <= row.value <= high:
                raise ValueError(f"{k} is outside {low} to {high}")
            if row.low is not None and row.high is not None and row.low >= row.high:
                raise ValueError(f"{k} range is reversed")
        return self


@app.get("/api/meta")
def meta():
    m = checks.MODEL or {}
    return {"limits": reader.LIMITS, "units": reader.UNITS, "usual": reader.USUAL,
            "hb_urgent": checks.HB_URGENT, "chat": chat.ready(), "accuracy": m.get("metrics")}


@app.post("/api/report")
def report(file: UploadFile = File(...)):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "big")
    try:
        return reader.read(data)
    except reader.Unreadable as e:
        raise HTTPException(422, str(e))


class Text(BaseModel):
    text: str = Field(max_length=300_000)


@app.post("/api/text")
def text(body: Text):
    """For PDFs over the upload limit: the browser pulls out the text and sends only that."""
    result = reader.parse(body.text)
    if not result["values"]:
        raise HTTPException(422, "empty")
    return result


@app.post("/api/check")
def check(body: Input):
    values = {k: r.model_dump() for k, r in body.values.items()}
    previous = {k: r.model_dump() for k, r in body.previous.items()}
    return {"findings": checks.check(body.age, values, body.quiz.model_dump(), previous),
            "places": {k: checks.place(k, r) for k, r in values.items()}}


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2500)


class ChatReport(Input):
    age: Optional[int] = Field(None, ge=18, le=110)


class Question(BaseModel):
    lang: Literal[tuple(chat.NAMES)] = "en"
    messages: list[Message] = Field(min_length=1, max_length=10)
    report: Optional[ChatReport] = None

    @model_validator(mode="after")
    def hers(self):
        last = self.messages[-1]
        if last.role != "user" or len(last.content) > 600:
            raise ValueError("the last message must be a question of up to 600 characters")
        return self


@app.post("/api/chat")
def ask(body: Question, request: Request):
    if not chat.ready():
        raise HTTPException(503, "down")
    try:
        chat.slow_down(request.headers.get("x-real-ip") or (request.client.host if request.client else ""))
        return chat.answer([m.model_dump() for m in body.messages], body.lang, body.report and body.report.model_dump())
    except chat.Busy:
        raise HTTPException(429, "busy")
    except chat.Down:
        raise HTTPException(503, "down")


app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "static", html=True))
