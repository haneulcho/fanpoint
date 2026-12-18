import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import pytest

from backend.classify import AnalysisError, Batch, Finding, classify
from backend.preprocess import prepare, scrub, timestamps
from backend.questions import Plan, Reply, answer
from backend.report import analyze, sample, SAMPLES
from backend.server import ORIGIN, app, sessions


def run(task):
    return asyncio.run(task)


def test_redact():
    assert scrub(' @anon fan@example.org 010-1234-5678 https://example.org Hello!') == 'Hello!'


def test_dedupe_language():
    assert prepare(['wow',' WOW ','안녕하세요', 'ありがとう','👍','0:42']) == ['wow','ありがとう']


def test_times():
    assert timestamps('1:02:03 9:87 2:14 2:14 5:30', 300) == [134]
    assert timestamps('1:02:03') == [3723]


def test_totals():
    result=run(analyze(['0:12 0:13 Great dance!','0:12 Bad edit','Hello there']))
    assert result['total']==sum(result['counts'].values())==3
    assert [t['count'] for t in result['moments']]==[2,1]


def test_empty():
    assert run(analyze(['안녕','😊']))['total']==0


@pytest.mark.parametrize('song',SAMPLES)
def test_songs(song):
    report=run(analyze(sample(song)))
    assert report['total'] < report['received']
    assert len(report['topics']) <= 5
    assert all(0 <= x['index'] < 500 for x in report['rows'])
    assert run(answer(report,'99:55 반응은?'))['refs']==[]
    from backend.questions import local_plan
    assert local_plan('1분 32초에는?').seconds == 92
    assert local_plan('42초에 뭐래요?').seconds == 42


def test_bounds_and_consent(monkeypatch):
    monkeypatch.setenv('FANPOINT_OFFLINE','1')
    with TestClient(app,base_url='http://127.0.0.1') as c:
        data={'sample':'bts','ai':False}
        assert c.post('/analyze',json=data).status_code==403
        c.headers.update({'origin':ORIGIN})
        assert c.post('/analyze',json={**data,'ai':True}).status_code==409
        assert c.post('/analyze',json={**data,'comments':['hi']*501}).status_code==422
        result=c.post('/analyze',json=data).json()
        query={'session':result['session'],'question':'0:42 반응은?'}
        assert '5개' in c.post('/ask',json=query).json()['text']
        c.post('/clear',json={'session':result['session']})
        assert c.post('/ask',json=query).status_code==404


def fake(*outputs):
    return SimpleNamespace(responses=SimpleNamespace(parse=AsyncMock(
        side_effect=[SimpleNamespace(output_parsed=x) for x in outputs])))


def test_structured_calls():
    client=fake(Batch(items=[Finding(index=0,sentiment='긍정',topic='안무',meaning='춤이 멋지다')]),
        Plan(tool='검색',subject='안무',sentiment='전체',seconds=None),Reply(text='춤에 호평이 있어요.',refs=[0]))
    report=run(analyze(['great dance'],client=client))
    assert run(answer(report,'춤은?',client=client))['refs']==[0]
    assert all(call.kwargs['store'] is False for call in client.responses.parse.await_args_list)


def test_bad_refs():
    client=fake(Plan(tool='통계',subject='',sentiment='전체',seconds=None),Reply(text='설명',refs=[10]))
    with pytest.raises(AnalysisError):
        run(answer(run(analyze(['great song'])), '통계', client))


def test_partial_batch_rejected():
    with pytest.raises(AnalysisError):
        run(classify(['hello'],fake(Batch(items=[]))))


def test_live_rejects_samples_and_missing_key(monkeypatch):
    monkeypatch.setenv('FANPOINT_LIVE','1')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.delenv('FANPOINT_OFFLINE', raising=False)
    with TestClient(app,base_url='http://127.0.0.1',headers={'origin':ORIGIN}) as c:
        assert c.get('/health').json()=={'live':True,'ai':False,'model':None}
        body={'id':'gdZLi9oWNZg','comments':['great dance'], 'ai':False}
        assert c.post('/analyze',json=body).status_code==409
        monkeypatch.setenv('OPENAI_API_KEY','test-only')
        assert c.post('/analyze',json={'sample':'bts','ai':True}).status_code==409
        assert c.post('/analyze',json=body).status_code==409
        assert 'test-only' not in c.get('/health').text


def test_live_reports_source_and_runtime(monkeypatch):
    from backend import server
    from backend.report import counts
    monkeypatch.setenv('FANPOINT_LIVE','1')
    monkeypatch.setenv('OPENAI_API_KEY','test-only')
    monkeypatch.setenv('FANPOINT_OFFLINE','0')
    proc=AsyncMock(return_value={'engine':'OpenAI','total':0,'counts':counts([])})
    monkeypatch.setattr(server,'process',proc)
    with TestClient(app,base_url='http://127.0.0.1',headers={'origin':ORIGIN}) as c:
        response=c.post('/analyze',json={'id':'U0G5OA6ZH5w','comments':['great'], 'ai':True})
        assert response.status_code==200
        payload=response.json()
        assert payload['source']=='youtube' and payload['engine']=='OpenAI'
        assert payload['title']=='ATEEZ · BOUNCY'
        assert payload['completed'] and payload['elapsed']>=0
        assert proc.await_args.kwargs['ai'] is True


@pytest.mark.parametrize('q', ['0:20에 어떤 반응이 있었어?', '00:20 반응은?', '20초 댓글 보여줘'])
def test_scene_question_uses_same_rows(q):
    report = run(analyze(['Info 00:20 0:21', 'Great song 0:22']))
    client = fake()
    scene = next(m for m in report['moments'] if m['time'] == 20)
    reply = run(answer(report, q, client))
    assert reply['refs'] == scene['refs'] == [0]
    assert '중립 1개' in reply['text']
    client.responses.parse.assert_not_awaited()


def test_scene_with_topic_keeps_filters_and_time():
    report = run(analyze(['0:20 great song', '0:20 great dancing', '0:21 great dancing']))
    client = fake(Plan(tool='검색', subject='안무', sentiment='전체', seconds=None),
                  Reply(text='안무에 대한 칭찬입니다.', refs=[1]))
    assert run(answer(report, '0:20 안무 반응은?', client))['refs'] == [1]
    selected = json.loads(client.responses.parse.await_args_list[-1].kwargs['input'])['자료']
    assert selected['total'] == 1 and 'text' not in selected['evidence'][0]


def test_absent_scene_and_multiple_refs():
    report = run(analyze([f'great song 2:13 {i}' for i in range(5)]))
    assert run(answer(report, '0:20에 어떤 반응이 있었어?', fake()))['refs'] == []
    result = run(answer(report, '2분 13초에 어떤 반응이 있었어?', fake()))
    assert result['refs'] == [0,1,2] and '긍정 5개' in result['text']
