import asyncio
import json
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from backend import cli, server
from backend.classify import AnalysisError, Batch, Finding, classify
from backend.preprocess import prepare, scrub, timestamps
from backend.questions import Plan, Reply, answer, local_plan
from backend.report import SAMPLES, analyze, counts, sample
from backend.server import ORIGIN, app


def run(task):
    return asyncio.run(task)


def test_redact():
    assert scrub(" @anon fan@example.org 010-1234-5678 https://example.org Hello!") == "Hello!"


def test_dedupe_language():
    assert prepare(["wow", " WOW ", "안녕하세요", "ありがとう", "👍", "0:42"]) == ["wow", "ありがとう"]


def test_times():
    assert timestamps("1:02:03 9:87 2:14 2:14 5:30", 300) == [134]
    assert timestamps("1:02:03") == [3723]


def test_totals():
    result = run(analyze(["0:12 0:13 Great dance!", "0:12 Bad edit", "Hello there"]))
    assert result["total"] == sum(result["counts"].values()) == 3
    assert [t["count"] for t in result["moments"]] == [2, 1]


def test_empty():
    assert run(analyze(["안녕", "😊"]))["total"] == 0


@pytest.mark.parametrize("song", SAMPLES)
def test_songs(song):
    report = run(analyze(sample(song)))
    assert report["total"] < report["received"]
    assert len(report["topics"]) <= 5
    assert all(0 <= x["index"] < 500 for x in report["rows"])
    assert run(answer(report, "99:55 반응은?"))["refs"] == []


def test_korean_timestamps():
    assert local_plan("1분 32초에는?").seconds == 92
    assert local_plan("42초에 뭐래요?").seconds == 42


def test_bounds_and_consent(monkeypatch):
    monkeypatch.setenv("FANPOINT_OFFLINE", "1")
    monkeypatch.delenv("FANPOINT_LIVE", raising=False)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        data = {"sample": "bts", "ai": False}
        assert client.post("/analyze", json=data).status_code == 403
        client.headers.update({"origin": ORIGIN})
        assert client.post("/analyze", json={**data, "ai": True}).status_code == 409
        assert client.post("/analyze", json={**data, "comments": ["hi"] * 501}).status_code == 422
        result = client.post("/analyze", json=data).json()
        query = {"session": result["session"], "question": "0:42 반응은?"}
        assert "5개" in client.post("/ask", json=query).json()["text"]
        client.post("/clear", json={"session": result["session"]})
        assert client.post("/ask", json=query).status_code == 404


def fake(*outputs):
    """순서대로 지정한 구조화 응답을 반환하는 OpenAI 대역."""
    return SimpleNamespace(
        responses=SimpleNamespace(parse=AsyncMock(side_effect=[SimpleNamespace(output_parsed=x) for x in outputs]))
    )


def test_structured_calls():
    client = fake(
        Batch(items=[Finding(index=0, sentiment="긍정", topic="안무", meaning="춤이 멋지다")]),
        Plan(tool="검색", subject="안무", sentiment="전체", seconds=None),
        Reply(text="춤에 호평이 있어요.", refs=[0]),
    )
    report = run(analyze(["great dance"], client=client))
    assert run(answer(report, "춤은?", client=client))["refs"] == [0]
    assert all(call.kwargs["store"] is False for call in client.responses.parse.await_args_list)


def test_bad_refs():
    client = fake(Plan(tool="통계", subject="", sentiment="전체", seconds=None), Reply(text="설명", refs=[10]))
    report = run(analyze(["great song"]))
    with pytest.raises(AnalysisError):
        run(answer(report, "통계", client))


def test_partial_batch_rejected():
    with pytest.raises(AnalysisError):
        run(classify(["hello"], fake(Batch(items=[]))))


def test_live_rejects_samples_and_missing_key(monkeypatch):
    monkeypatch.setenv("FANPOINT_LIVE", "1")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("FANPOINT_OFFLINE", raising=False)
    with TestClient(app, base_url="http://127.0.0.1", headers={"origin": ORIGIN}) as client:
        assert client.get("/health").json() == {"live": True, "ai": False, "model": None}
        body = {"id": "gdZLi9oWNZg", "comments": ["great dance"], "ai": False}
        assert client.post("/analyze", json=body).status_code == 409
        monkeypatch.setenv("OPENAI_API_KEY", "test-only")
        assert client.post("/analyze", json={"sample": "bts", "ai": True}).status_code == 409
        assert client.post("/analyze", json=body).status_code == 409
        assert "test-only" not in client.get("/health").text


def test_live_reports_source_and_runtime(monkeypatch):
    monkeypatch.setenv("FANPOINT_LIVE", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setenv("FANPOINT_OFFLINE", "0")
    proc = AsyncMock(return_value={"engine": "OpenAI", "total": 0, "counts": counts([])})
    monkeypatch.setattr(server, "process", proc)
    with TestClient(app, base_url="http://127.0.0.1", headers={"origin": ORIGIN}) as client:
        response = client.post("/analyze", json={"id": "U0G5OA6ZH5w", "comments": ["great"], "ai": True})
        assert response.status_code == 200
        payload = response.json()
        assert payload["source"] == "youtube" and payload["engine"] == "OpenAI"
        assert payload["title"] == "ATEEZ · BOUNCY"
        assert payload["completed"] and payload["elapsed"] >= 0
        assert proc.await_args.kwargs["ai"] is True


@pytest.mark.parametrize("q", ["0:20에 어떤 반응이 있었어?", "00:20 반응은?", "20초 댓글 보여줘"])
def test_scene_question_uses_same_rows(q):
    report = run(analyze(["Info 00:20 0:21", "Great song 0:22"]))
    client = fake()
    scene = next(m for m in report["moments"] if m["time"] == 20)
    reply = run(answer(report, q, client))
    assert reply["refs"] == scene["refs"] == [0]
    assert "중립 1개" in reply["text"]
    client.responses.parse.assert_not_awaited()


def test_scene_with_topic_keeps_filters_and_time():
    report = run(analyze(["0:20 great song", "0:20 great dancing", "0:21 great dancing"]))
    client = fake(
        Plan(tool="검색", subject="안무", sentiment="전체", seconds=None),
        Reply(text="안무에 대한 칭찬입니다.", refs=[1]),
    )
    assert run(answer(report, "0:20 안무 반응은?", client))["refs"] == [1]
    selected = json.loads(client.responses.parse.await_args_list[-1].kwargs["input"])["자료"]
    assert selected["total"] == 1 and "text" not in selected["evidence"][0]


def test_absent_scene_and_multiple_refs():
    report = run(analyze([f"great song 2:13 {i}" for i in range(5)]))
    assert run(answer(report, "0:20에 어떤 반응이 있었어?", fake()))["refs"] == []
    result = run(answer(report, "2분 13초에 어떤 반응이 있었어?", fake()))
    assert result["refs"] == [0, 1, 2] and "긍정 5개" in result["text"]


def test_batch_boundaries_and_order():
    def finding(index):
        return Finding(index=index, sentiment="긍정", topic="음악", meaning="좋은 반응")

    client = fake(
        Batch(items=[finding(index) for index in reversed(range(25))]),
        Batch(items=[finding(25)]),
    )
    results = run(classify([f"great song {index}" for index in range(26)], client))
    assert [item.index for item in results] == list(range(26))
    batches = [json.loads(call.kwargs["input"]) for call in client.responses.parse.await_args_list]
    assert [len(batch) for batch in batches] == [25, 1]
    assert batches[1][0]["index"] == 25


@pytest.mark.parametrize("second_index,topic", [(0, "음악"), (1, "미등록")])
def test_rejects_duplicate_index_or_unknown_topic(second_index, topic):
    batch = Batch(
        items=[
            Finding(index=0, sentiment="긍정", topic="음악", meaning="노래 칭찬"),
            Finding(index=second_index, sentiment="긍정", topic=topic, meaning="다른 반응"),
        ]
    )
    with pytest.raises(AnalysisError):
        run(classify(["great song", "great voice"], fake(batch)))


def test_excluded_comment_does_not_renumber_evidence():
    client = fake(
        Batch(
            items=[
                Finding(index=0, sentiment="중립", topic="제외", meaning="판단 불가"),
                Finding(index=1, sentiment="긍정", topic="안무", meaning="안무 칭찬"),
            ]
        )
    )
    report = run(analyze(["0:12 Hmm", "0:12 great dance"], client=client))
    assert report["total"] == 1
    assert report["moments"][0]["refs"] == [1]
    assert run(answer(report, "12초 반응은?"))["refs"] == [1]


def test_evidence_limit_keeps_full_count_and_private_text_local():
    report = run(analyze([f"great song {i}" for i in range(15)]))
    client = fake(
        Plan(tool="검색", subject="음악", sentiment="전체", seconds=None), Reply(text="음악 칭찬", refs=[0, 1, 2, 3])
    )
    reply = run(answer(report, "노래 반응은?", client))
    sent = json.loads(client.responses.parse.await_args_list[-1].kwargs["input"])["자료"]
    assert sent["total"] == sent["counts"]["긍정"] == 15
    assert len(sent["evidence"]) == 12
    assert all("text" not in row for row in sent["evidence"])
    assert reply["refs"] == [0, 1, 2]


def test_session_eviction_and_expiry(monkeypatch):
    monkeypatch.setenv("FANPOINT_OFFLINE", "1")
    monkeypatch.delenv("FANPOINT_LIVE", raising=False)
    clock = Mock(return_value=0.0)
    monkeypatch.setattr(server, "monotonic", clock)
    with TestClient(app, base_url="http://127.0.0.1", headers={"origin": ORIGIN}) as client:
        data = {"id": "gdZLi9oWNZg", "comments": ["0:42 great song"], "ai": False}
        tokens = [client.post("/analyze", json=data).json()["session"] for _ in range(9)]

        def lookup(token):
            return client.post("/ask", json={"session": token, "question": "0:42 반응은?"}).status_code

        assert lookup(tokens[0]) == 404
        assert lookup(tokens[-1]) == 200
        clock.return_value = 901.0
        assert lookup(tokens[-1]) == 404


def test_cli_invalid_json_does_not_print_input(tmp_path, monkeypatch, capsys):
    source = tmp_path / "input.json"
    source.write_text("unpublished comment", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["backend.cli", "--offline", "--file", str(source)])
    with pytest.raises(SystemExit) as exc:
        run(cli.run())
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "UTF-8 JSON" in error
    assert "unpublished comment" not in error and "Traceback" not in error
