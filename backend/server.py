"""로컬 전용. 확장 프로그램 고유 출처만 허용한다."""
import asyncio
from contextlib import asynccontextmanager, suppress
import base64
import hashlib
import json
import os
import secrets
from pathlib import Path
from time import monotonic
from datetime import datetime, timezone
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .classify import AnalysisError, model, use_ai
from .report import SAMPLES, analyze, sample

key = json.loads((Path(__file__).resolve().parents[1]/'extension/manifest.json').read_text())['key']
extension_id = ''.join(chr(97+int(c, 16)) for c in hashlib.sha256(base64.b64decode(key)).hexdigest()[:32])
ORIGIN = 'chrome-extension://' + extension_id
async def collect_expired():
    while True:
        await asyncio.sleep(30)
        expire()


@asynccontextmanager
async def lifespan(application):
    task = asyncio.create_task(collect_expired())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        sessions.clear()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1'])
sessions = {}
lock = asyncio.Lock()


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sample: Literal['bts','ateez','rescene'] | None = None
    id: str | None = Field(default=None, pattern=r'^[\w-]{11}$')
    duration: int | None = Field(default=None, ge=0, le=86400)
    comments: list[str] = Field(default_factory=list, max_length=500)
    ai: bool


class Query(BaseModel):
    session: str = Field(max_length=64)


def expire():
    for token, (start, _) in list(sessions.items()):
        if monotonic() - start > 900:
            del sessions[token]


@app.middleware('http')
async def restrict(request: Request, call_next):
    if request.method != 'GET':
        if (request.headers.get('origin') != ORIGIN or
                request.headers.get('content-type','').split(';')[0] != 'application/json'):
            return JSONResponse({'detail':'허용되지 않은 요청입니다.'}, status_code=403)
        length = request.headers.get('content-length','')
        if not length.isdecimal() or int(length) > 1600000:
            return JSONResponse({'detail':'본문 크기를 확인해 주세요.'}, status_code=413)
    expire()
    return await call_next(request)


@app.exception_handler(AnalysisError)
async def failure(request, exc):
    return JSONResponse({'detail':str(exc)}, status_code=502)


@app.get('/health')
async def health():
    return {'ai': use_ai(), 'model': model() if use_ai() else None, 'live': os.getenv('FANPOINT_LIVE') == '1'}


async def process(fn, *args, ai):
    if lock.locked():
        raise HTTPException(429, '다른 분석이 진행 중입니다.')
    async with lock:
        if not ai:
            return await fn(*args)
        from openai import AsyncOpenAI
        try:
            async with AsyncOpenAI(timeout=35, max_retries=1) as client:
                return await asyncio.wait_for(fn(*args, client=client), timeout=90)
        except TimeoutError:
            raise HTTPException(504, '분석 시간이 길어졌습니다. 댓글 수를 줄여 다시 시도하세요.') from None


@app.post('/analyze')
async def run(data: Input):
    if os.getenv('FANPOINT_LIVE') == '1' and (not use_ai() or data.sample):
        raise HTTPException(409,'실시간 모드에서는 현재 영상과 OpenAI만 사용합니다.')
    if use_ai() != data.ai:
        raise HTTPException(409,'분석 설정이 바뀌었습니다. 다시 시작하세요.')
    if data.sample:
        artist, song, video_id = SAMPLES[data.sample]
        title = f'{artist} · {song}'
        comments = sample(data.sample)
    else:
        if not data.id or not data.comments or any(len(t)>700 for t in data.comments):
            raise HTTPException(400,'영상과 댓글을 확인하세요.')
        video_id, comments = data.id, data.comments
        title = next((f'{artist} · {song}' for artist, song, vid in SAMPLES.values()
                      if vid == video_id), '지금 보고 있는 영상')
    start = monotonic()
    result = await process(analyze, comments, data.duration, ai=data.ai)
    result.update(source='sample' if data.sample else 'youtube',
                  model=model() if data.ai else None, elapsed=round(monotonic()-start, 3),
                  completed=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    token = secrets.token_urlsafe(24)
    if result['total']:
        if len(sessions) >= 8:
            sessions.pop(next(iter(sessions)))
        sessions[token] = monotonic(), result
    return {**result, 'id':video_id, 'title':title, 'session':token}


@app.post('/clear')
async def clear(query: Query):
    sessions.pop(query.session, None)
    return {'ok':True}


class Question(Query):
    question: str = Field(min_length=1, max_length=240)


@app.post('/ask')
async def ask(query: Question):
    from .questions import answer
    if query.session not in sessions:
        raise HTTPException(404,'분석이 만료되었습니다. 다시 분석하세요.')
    report = sessions[query.session][1]
    return await process(answer, report, query.question, ai=report['engine']=='OpenAI')


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=8765, access_log=False)
