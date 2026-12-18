from collections import Counter, defaultdict
from pathlib import Path
import json

from .classify import classify
from .preprocess import prepare, timestamps

SAMPLES = {
    'bts': ('BTS', 'Dynamite', 'gdZLi9oWNZg'),
    'ateez': ('ATEEZ', 'BOUNCY', 'U0G5OA6ZH5w'),
    'rescene': ('RESCENE', 'LOVE ATTACK', '9XttLI0oH0I'),
}
LABELS = ('긍정', '부정', '중립', '복합')


def sample(name):
    if name not in SAMPLES:
        raise ValueError('예제 이름 확인 필요')
    return json.loads((Path(__file__).resolve().parents[1]/'samples'/f'{name}.json').read_text('utf-8'))


def counts(rows):
    totals = Counter(row['sentiment'] for row in rows)
    return {k: totals[k] for k in LABELS}


async def analyze(comments, duration=None, client=None):
    texts = prepare(comments)
    findings = await classify(texts, client)
    rows, moments = [], defaultdict(list)
    topics = Counter()
    for finding in findings:
        if finding.topic == '제외':
            continue
        text = texts[finding.index]
        row = {**finding.model_dump(), 'text': text, 'times': timestamps(text, duration)}
        rows.append(row)
        if finding.topic != '기타':
            topics[finding.topic] += 1
        for t in row['times']:
            moments[t].append(row)
    scenes = []
    for t, group in sorted(moments.items(), key=lambda x: (-len(x[1]), x[0]))[:5]:
        topic = Counter(row['topic'] for row in group).most_common(1)[0][0]
        scenes.append({'time':t, 'topic':topic, 'count':len(group), 'counts':counts(group),
                       'refs':[row['index'] for row in group]})
    return {'received':len(comments), 'total':len(rows), 'counts':counts(rows), 'rows':rows,
            'moments':scenes, 'topics':topics.most_common(5), 'engine':'OpenAI' if client else '로컬 사전'}
