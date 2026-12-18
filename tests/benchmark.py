"""python -m tests.benchmark  기본은 외부 호출이 없는 사전 모드다."""
import asyncio
import json
import statistics
from pathlib import Path
from time import perf_counter
from backend.report import analyze


async def main():
    samples=json.loads(Path(__file__).with_name('evaluation.json').read_text('utf-8'))
    items=[(text,label) for label, group in samples.items() for text in group]
    report=await analyze([x[0] for x in items])
    mistakes=[i for i,(text,label) in enumerate(items)
              if next((r['sentiment'] for r in report['rows'] if r['text']==text),None)!=label]
    print(f'로컬 사전 {len(items)-len(mistakes)}/{len(items)}, 오분류 인덱스 {mistakes}')
    durations=[]
    for _ in range(10):
        start=perf_counter()
        result=await analyze([f"{i} {items[i%len(items)][0]}" for i in range(100)])
        assert result['total']==100
        durations.append(1000*(perf_counter()-start))
    print(f'100개 10회 중앙값 {statistics.median(durations):.2f} ms')


if __name__=='__main__':
    asyncio.run(main())
