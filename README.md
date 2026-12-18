# FanPoint

유튜브에서 같은 장면을 언급한 외국어 댓글을 모아 한국어로 읽는 Chrome 확장 프로그램입니다. 영상 옆 패널에서 시간을 누르면 그 장면으로 돌아갑니다. “2분 13초에는 어떤 반응이 있었어?”처럼 물으면 분석한 댓글에서 답의 근거도 찾습니다.

[설치 없이 체험하기](https://fanpoint.haneul.dev/#experience) · [4분 30초 시연 영상](https://fanpoint.haneul.dev/#demo) · [확장 프로그램 다운로드](https://fanpoint.haneul.dev/#install)

웹 체험에서는 뮤직비디오 세 편을 분석한 결과를 살펴볼 수 있습니다. 다른 영상을 분석하려면 아래 방법으로 내 컴퓨터에서 서버와 확장 프로그램을 실행하세요.

## 빠른 시작

데스크톱 Chrome 116 이상과 Python 3.12가 필요합니다. 실제 댓글 분석에는 본인의 OpenAI API 키와 모델 사용 권한이 필요하며 사용료가 발생할 수 있습니다.

```sh
git clone https://github.com/haneulcho/fanpoint.git
cd fanpoint
```

**macOS 또는 Linux**

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m backend.live
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m backend.live
```

터미널에서 안내가 나오면 API 키를 입력하세요. 화면에 입력값이 표시되지 않습니다. 이미 `OPENAI_API_KEY` 환경 변수를 설정했다면 그 값을 사용합니다. 서버 주소는 `127.0.0.1:8765`입니다. 사용 중에는 터미널을 열어 두고 종료할 때 Ctrl+C를 누르세요.

1. Chrome에서 `chrome://extensions`를 열고 개발자 모드를 켭니다.
2. **압축해제된 확장 프로그램을 로드합니다**를 누르고 이 저장소의 [extension](extension) 폴더를 선택합니다.
3. 분석이 허용된 YouTube 영상에서 댓글을 불러온 뒤 FanPoint를 열고 **분석하기**를 누릅니다. 전송 내용을 확인하고 동의하면 분석이 시작됩니다.
4. **팬들이 주목한 장면**에서 요약을 읽고 시간 표시를 눌러 영상을 재생합니다. 특정 주제나 장면이 궁금하면 **댓글에 물어보기**에 질문을 입력하세요.

[설치 안내와 문제 해결](landing/INSTALL.md)에서 자세한 절차를 볼 수 있습니다. 홈페이지의 설치용 ZIP은 실시간 분석 전용입니다. 아래 연습 모드는 이 저장소에서 실행하세요.

## API 키 없이 실행하기

위의 가상환경 생성과 패키지 설치까지 마친 후 가상환경을 활성화하세요. macOS와 Linux에서는 `source .venv/bin/activate`, PowerShell에서는 `.\.venv\Scripts\Activate.ps1`을 실행합니다.

```sh
python -m backend.cli --offline --sample bts --question "0:42 반응은?"
python -m backend.cli --offline --sample ateez --question "카메라가 아쉬운 댓글은?"
python -m backend.cli --offline --sample rescene --question "1:32 보컬 반응은?"
```

이 명령은 [직접 만든 연습용 댓글](samples)을 로컬 사전으로 분석합니다. 외부 API를 호출하지 않습니다. 패널도 연습하려면 실시간 서버를 먼저 종료하고 `FANPOINT_OFFLINE` 환경 변수를 `1`로 설정한 뒤 `python -m backend.server`를 실행하세요.

## 분석 과정

| 단계 | 동작 | 구현 |
| --- | --- | --- |
| 댓글 읽기 | 사용자가 누른 탭에서 이미 불러온 댓글 본문을 최대 500개 읽습니다. | [Chrome 확장](extension/read.js) |
| 전처리 | 이메일, 전화번호, 링크, 계정 표시를 지우고 중복 문장과 한글 위주의 글을 제외합니다. | [전처리](backend/preprocess.py) |
| 분류 | OpenAI Responses API로 감정과 주제, 한국어 요약을 구하고 응답의 댓글 번호를 검증합니다. | [분류](backend/classify.py) |
| 집계 | 주제 상위 5개와 같은 재생 시각을 언급한 댓글을 집계합니다. | [분석 결과](backend/report.py) |
| 질문 | 질문에 맞는 통계 또는 근거 댓글을 찾습니다. 시각만 지정한 질문은 해당 장면을 바로 조회합니다. | [질의응답](backend/questions.py) |

[FastAPI 서버](backend/server.py)는 로컬에서 실행됩니다. 기본 모델은 `gpt-5.4-nano`이며 `OPENAI_MODEL`로 바꿀 수 있습니다. 확장 프로그램의 `manifest.json`에 있는 `key`는 확장 ID를 고정하는 공개키입니다.

## 실제 분석 기록

2026년 12월 18일, 공식 뮤직비디오 세 편에서 읽은 296개 중 219개를 분석했습니다. 긍정 비율은 각 영상에서 분석을 마친 댓글 수를 기준으로 계산했습니다.

| 영상 | 읽은 수 | 분석한 수 | 긍정 비율 | 분석 시간 |
| --- | ---: | ---: | ---: | ---: |
| BTS · Dynamite | 96 | 96 | 71.9% | 10.1초 |
| ATEEZ · BOUNCY | 100 | 92 | 80.4% | 7.6초 |
| RESCENE · LOVE ATTACK | 100 | 31 | 80.6% | 6.3초 |

[측정 방법과 한계](checks/youtube-live.md) · [집계 데이터](checks/youtube-live.json)

결과는 그때 불러온 댓글에 한정됩니다. 작성자의 국적은 추정하지 않습니다. 공개 댓글의 감성 분류 정확도는 별도로 측정하지 않았습니다.

## 데이터 처리

- 작성자 이름과 프로필은 수집 대상에서 제외합니다. 실제 분석에 쓴 댓글 원문은 저장소에 포함하지 않았습니다.
- 실시간 분석에서는 전처리한 댓글과 모델 처리가 필요한 질문·근거가 OpenAI로 전송됩니다. 본문에 개인정보가 남을 수 있으므로 공개 및 이용이 허용된 자료만 분석하세요. [YouTube 이용약관](https://www.youtube.com/static?gl=KR&template=terms)도 확인하세요.
- 분석 결과는 로컬 서버 메모리에 일시 보관합니다. 패널에서 **분석 지우기**를 누르거나 서버를 종료해 지울 수 있습니다. 세션은 15분 후 만료됩니다.
- API 키는 터미널이나 환경 변수로만 전달하세요. 키와 개인 데이터가 있는 파일을 커밋하거나 이슈에 첨부하지 마세요.

## 테스트

활성화한 Python 가상환경에서 실행합니다.

```sh
python -m pip install pytest httpx ruff mypy
python -m pytest -q
python -m tests.benchmark
python -m ruff check backend tests
python -m ruff format --check backend tests
python -m mypy backend
```

Ruff로 코드 형식과 import 순서를 점검하고, mypy로 Python 3.12 서버와 CLI의 타입을 검사합니다. 검사 기준은 [pyproject.toml](pyproject.toml)에 있습니다.

벤치마크는 직접 분류한 40개 문장과 연습용 입력 100개를 사용해 로컬 사전을 평가합니다. Chrome 통합 테스트는 별도로 Node.js와 Playwright의 Chromium을 설치한 뒤 연습 모드 서버를 실행하고 `node tests/browser.cjs`로 확인합니다.
