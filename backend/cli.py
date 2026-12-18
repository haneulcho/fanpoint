"""python -m backend.cli --sample bts --offline"""
import argparse
import asyncio
import json
from pathlib import Path
from .classify import use_ai, AnalysisError
from .report import SAMPLES, analyze, sample


async def run():
    parser = argparse.ArgumentParser(description="FanPoint 댓글 분석")
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument('--sample', choices=SAMPLES)
    sources.add_argument('--file', type=Path, help='본문 문자열로만 구성한 JSON 배열')
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--question', help='분석한 댓글에 질문')
    args = parser.parse_args()
    data = sample(args.sample) if args.sample else json.loads(args.file.read_text('utf-8'))
    if not isinstance(data, list) or not 1 <= len(data) <= 500 or not all(isinstance(x,str) for x in data):
        parser.error('댓글은 1~500개의 문자열 배열이어야 합니다.')
    client = None
    if use_ai() and not args.offline:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(timeout=35, max_retries=1)
    try:
        report = await analyze(data, client=client)
        if args.question:
            from .questions import answer
            report['answer'] = await answer(report, args.question, client)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except AnalysisError as exc:
        parser.error(str(exc))
    finally:
        if client:
            await client.close()


if __name__ == '__main__':
    asyncio.run(run())
