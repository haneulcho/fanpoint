"""터미널에서 댓글 파일이나 연습용 표본을 분석한다."""

import argparse
import asyncio
import json
from pathlib import Path

from backend.classify import AnalysisError, analysis_client, use_ai
from backend.preprocess import MAX_COMMENTS
from backend.questions import answer
from backend.report import SAMPLES, analyze, sample


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="FanPoint 댓글 분석")
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument("--sample", choices=SAMPLES)
    sources.add_argument("--file", type=Path, help="본문 문자열로만 구성한 JSON 배열")
    parser.add_argument("--offline", action="store_true", help="외부 API를 호출하지 않고 로컬 사전 사용")
    parser.add_argument("--question", help="분석한 댓글에 질문")
    return parser


async def run() -> None:
    """분석과 후속 질문에 같은 클라이언트를 사용하고 결과를 JSON으로 출력한다."""
    parser = _parser()
    args = parser.parse_args()
    try:
        data = sample(args.sample) if args.sample else json.loads(args.file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        parser.error("UTF-8 JSON 파일 경로와 내용을 확인하세요.")
    if not isinstance(data, list) or not 1 <= len(data) <= MAX_COMMENTS or not all(isinstance(x, str) for x in data):
        parser.error(f"댓글은 1~{MAX_COMMENTS}개의 문자열 배열이어야 합니다.")

    try:
        async with analysis_client(use_ai() and not args.offline) as client:
            report = await analyze(data, client=client)
            result: dict[str, object] = dict(report)
            if args.question:
                result["answer"] = await answer(report, args.question, client)
    except AnalysisError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(run())
