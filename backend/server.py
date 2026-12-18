"""이 컴퓨터에서 실행하며 FanPoint 확장 프로그램의 요청만 처리한다."""

import asyncio
import base64
import hashlib
import json
import os
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.classify import AnalysisError, analysis_client, model, use_ai
from backend.preprocess import MAX_COMMENT_LENGTH, MAX_COMMENTS, MAX_VIDEO_SECONDS
from backend.questions import Answer, answer
from backend.report import SAMPLES, Report, analyze, sample

MAX_BODY_BYTES = 1_600_000
MAX_SESSIONS = 8
SESSION_TTL_SECONDS = 15 * 60
CLEANUP_INTERVAL_SECONDS = 30
ANALYSIS_TIMEOUT_SECONDS = 90


def _extension_origin() -> str:
    manifest = Path(__file__).resolve().parents[1] / "extension" / "manifest.json"
    public_key = json.loads(manifest.read_text(encoding="utf-8"))["key"]
    # Chrome은 공개키 해시의 앞 16바이트를 a~p 범위의 문자 32개로 바꾼다.
    digest = hashlib.sha256(base64.b64decode(public_key)).hexdigest()[:32]
    extension_id = digest.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
    return f"chrome-extension://{extension_id}"


ORIGIN = _extension_origin()
sessions: dict[str, tuple[float, Report]] = {}
lock = asyncio.Lock()


class Input(BaseModel):
    """확장 프로그램에서 확인한 분석 대상과 AI 사용 여부."""

    model_config = ConfigDict(extra="forbid")
    sample: Literal["bts", "ateez", "rescene"] | None = None
    id: str | None = Field(default=None, pattern=r"^[\w-]{11}$")
    duration: int | None = Field(default=None, ge=0, le=MAX_VIDEO_SECONDS)
    comments: list[str] = Field(default_factory=list, max_length=MAX_COMMENTS)
    ai: bool


class Query(BaseModel):
    """분석이 끝난 후 패널에 전달한 세션 식별자."""

    session: str = Field(max_length=64)


class Question(Query):
    """분석한 댓글에 대한 후속 질문."""

    question: str = Field(min_length=1, max_length=240)


def expire() -> None:
    """보관 기한이 지난 분석을 메모리에서 지운다."""
    now = monotonic()
    for token, (start, _) in list(sessions.items()):
        if now - start > SESSION_TTL_SECONDS:
            del sessions[token]


def _save_session(report: Report) -> str:
    token = secrets.token_urlsafe(24)
    if report["total"]:
        if len(sessions) >= MAX_SESSIONS:
            sessions.pop(next(iter(sessions)))
        sessions[token] = monotonic(), report
    return token


async def collect_expired() -> None:
    """패널을 닫아 요청이 끊긴 뒤에도 만료된 분석을 정리한다."""
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
        expire()


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """서버와 함께 정리 작업을 시작하고 종료 시 모든 세션을 지운다."""
    task = asyncio.create_task(collect_expired())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        sessions.clear()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])


@app.middleware("http")
async def restrict(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """본문을 읽기 전에 확장 출처와 전송 형식, 요청 크기를 검사한다."""
    if request.method != "GET":
        media_type = request.headers.get("content-type", "").partition(";")[0]
        if request.headers.get("origin") != ORIGIN or media_type != "application/json":
            return JSONResponse({"detail": "허용되지 않은 요청입니다."}, status_code=403)
        length = request.headers.get("content-length", "")
        if not length.isdecimal() or int(length) > MAX_BODY_BYTES:
            return JSONResponse({"detail": "본문 크기를 확인해 주세요."}, status_code=413)
    expire()
    return await call_next(request)


@app.exception_handler(AnalysisError)
async def failure(request: Request, exc: AnalysisError) -> JSONResponse:
    """댓글 원문이나 공급자 오류를 제외한 안내 문구를 반환한다."""
    return JSONResponse({"detail": str(exc)}, status_code=502)


def _live_mode() -> bool:
    return os.getenv("FANPOINT_LIVE") == "1"


@app.get("/health")
async def health() -> dict[str, bool | str | None]:
    """패널이 표시할 실행 모드와 모델을 알려 준다."""
    ai = use_ai()
    return {"ai": ai, "model": model() if ai else None, "live": _live_mode()}


async def process[T](fn: Callable[..., Awaitable[T]], *args: object, ai: bool) -> T:
    """분석과 후속 질문을 한 번에 하나씩 실행한다."""
    if lock.locked():
        raise HTTPException(429, "다른 분석이 진행 중입니다.")
    async with lock:
        if not ai:
            return await fn(*args)
        try:
            async with analysis_client(ai) as client:
                return await asyncio.wait_for(fn(*args, client=client), timeout=ANALYSIS_TIMEOUT_SECONDS)
        except TimeoutError:
            raise HTTPException(504, "분석 시간이 길어졌습니다. 댓글 수를 줄여 다시 시도하세요.") from None


def _validate_mode(data: Input) -> None:
    enabled = use_ai()
    if _live_mode() and (not enabled or data.sample):
        raise HTTPException(409, "실시간 모드에서는 현재 영상과 OpenAI만 사용합니다.")
    if enabled != data.ai:
        raise HTTPException(409, "분석 설정이 바뀌었습니다. 다시 시작하세요.")


def _video_input(data: Input) -> tuple[str, str, list[str]]:
    if data.sample:
        artist, song, video_id = SAMPLES[data.sample]
        return video_id, f"{artist} · {song}", sample(data.sample)

    if not data.id or not data.comments or any(len(text) > MAX_COMMENT_LENGTH for text in data.comments):
        raise HTTPException(400, "영상과 댓글을 확인하세요.")
    title = next(
        (f"{artist} · {song}" for artist, song, video_id in SAMPLES.values() if video_id == data.id),
        "지금 보고 있는 영상",
    )
    return data.id, title, data.comments


@app.post("/analyze")
async def run(data: Input) -> dict[str, object]:
    """선택한 영상의 댓글을 분석하고 후속 질문용 세션을 발급한다."""
    _validate_mode(data)
    video_id, title, comments = _video_input(data)
    start = monotonic()
    report = await process(analyze, comments, data.duration, ai=data.ai)
    return {
        **report,
        "source": "sample" if data.sample else "youtube",
        "model": model() if data.ai else None,
        "elapsed": round(monotonic() - start, 3),
        "completed": datetime.now(UTC).isoformat(timespec="seconds"),
        "id": video_id,
        "title": title,
        "session": _save_session(report),
    }


@app.post("/clear")
async def clear(query: Query) -> dict[str, bool]:
    """지정한 세션의 분석 결과만 지운다."""
    sessions.pop(query.session, None)
    return {"ok": True}


@app.post("/ask")
async def ask(query: Question) -> Answer:
    """분석을 수행한 모드와 표본을 사용해 질문에 답한다."""
    session = sessions.get(query.session)
    if session is None:
        raise HTTPException(404, "분석이 만료되었습니다. 다시 분석하세요.")
    _, report = session
    return await process(answer, report, query.question, ai=report["engine"] == "OpenAI")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)
