"""로컬 사전의 감성 분류 결과와 댓글 100개 처리 시간의 중앙값을 측정한다."""

import asyncio
import json
import statistics
from pathlib import Path
from time import perf_counter

from backend.report import analyze

SAMPLE_COUNT = 100
REPETITIONS = 10


async def main() -> None:
    samples = json.loads(Path(__file__).with_name("evaluation.json").read_text(encoding="utf-8"))
    items = [(text, label) for label, group in samples.items() for text in group]
    report = await analyze([text for text, _ in items])
    predictions = {row["text"]: row["sentiment"] for row in report["rows"]}
    mistakes = [i for i, (text, label) in enumerate(items) if predictions.get(text) != label]
    print(f"로컬 사전 {len(items) - len(mistakes)}/{len(items)}, 오분류 인덱스 {mistakes}")

    durations = []
    for _ in range(REPETITIONS):
        start = perf_counter()
        result = await analyze([f"{i} {items[i % len(items)][0]}" for i in range(SAMPLE_COUNT)])
        assert result["total"] == SAMPLE_COUNT
        durations.append(1000 * (perf_counter() - start))
    print(f"{SAMPLE_COUNT}개 {REPETITIONS}회 중앙값 {statistics.median(durations):.2f} ms")


if __name__ == "__main__":
    asyncio.run(main())
