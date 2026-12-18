"""분류된 댓글을 주제와 재생 시각별로 집계한다."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, get_args

from backend.classify import Sentiment, classify
from backend.preprocess import prepare, timestamps

if TYPE_CHECKING:
    from openai import AsyncOpenAI

SAMPLES = {
    "bts": ("BTS", "Dynamite", "gdZLi9oWNZg"),
    "ateez": ("ATEEZ", "BOUNCY", "U0G5OA6ZH5w"),
    "rescene": ("RESCENE", "LOVE ATTACK", "9XttLI0oH0I"),
}
LABELS: tuple[Sentiment, ...] = get_args(Sentiment)
TOP_LIMIT = 5


class Comment(TypedDict):
    """후속 질문과 패널에서 동일한 번호로 참조하는 댓글."""

    index: int
    sentiment: Sentiment
    topic: str
    meaning: str
    text: str
    times: list[int]


class Moment(TypedDict):
    """한 장면을 언급한 댓글의 집계와 원래 댓글 번호."""

    time: int
    topic: str
    count: int
    counts: dict[str, int]
    refs: list[int]


class Report(TypedDict):
    """CLI와 서버가 함께 사용하는 분석 결과."""

    received: int
    total: int
    counts: dict[str, int]
    rows: list[Comment]
    moments: list[Moment]
    topics: list[tuple[str, int]]
    engine: str


def sample(name: str) -> list[str]:
    """등록한 연습용 댓글 파일만 읽는다."""
    if name not in SAMPLES:
        raise ValueError("예제 이름 확인 필요")
    path = Path(__file__).resolve().parents[1] / "samples" / f"{name}.json"
    comments: list[str] = json.loads(path.read_text(encoding="utf-8"))
    return comments


def counts(rows: list[Comment]) -> dict[str, int]:
    """표본에 없는 감정도 0으로 표시해 패널의 항목 순서를 유지한다."""
    totals = Counter(row["sentiment"] for row in rows)
    return {label: totals[label] for label in LABELS}


def _top_moments(groups: dict[int, list[Comment]]) -> list[Moment]:
    # 언급 횟수가 같으면 영상에서 먼저 나온 장면을 표시한다.
    ranked = sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0]))
    moments: list[Moment] = []
    for seconds, comments in ranked[:TOP_LIMIT]:
        topics = Counter(row["topic"] for row in comments)
        moments.append(
            {
                "time": seconds,
                "topic": topics.most_common(1)[0][0],
                "count": len(comments),
                "counts": counts(comments),
                "refs": [row["index"] for row in comments],
            }
        )
    return moments


async def analyze(comments: list[str], duration: int | None = None, client: AsyncOpenAI | None = None) -> Report:
    """분석 대상만 집계하되 근거 번호는 전처리 직후의 순번을 유지한다."""
    texts = prepare(comments)
    findings = await classify(texts, client)
    rows: list[Comment] = []
    groups: defaultdict[int, list[Comment]] = defaultdict(list)
    topics: Counter[str] = Counter()
    for finding in findings:
        if finding.topic == "제외":
            continue
        text = texts[finding.index]
        row = Comment(
            index=finding.index,
            sentiment=finding.sentiment,
            topic=finding.topic,
            meaning=finding.meaning,
            text=text,
            times=timestamps(text, duration),
        )
        rows.append(row)
        if finding.topic != "기타":
            topics[finding.topic] += 1
        for seconds in row["times"]:
            groups[seconds].append(row)

    return {
        "received": len(comments),
        "total": len(rows),
        "counts": counts(rows),
        "rows": rows,
        "moments": _top_moments(groups),
        "topics": topics.most_common(TOP_LIMIT),
        "engine": "OpenAI" if client is not None else "로컬 사전",
    }
