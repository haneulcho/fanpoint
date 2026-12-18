"""실제 댓글용 서버. API 키는 이 프로세스에만 전달한다."""

import os
import sys
import warnings
from getpass import GetPassWarning, getpass


def configure() -> None:
    """키를 명령행에 노출하지 않고 실시간 분석 환경을 준비한다."""
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        if not sys.stdin.isatty():
            raise SystemExit("터미널에서 실행해 주세요. API 키가 필요합니다.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            try:
                key = getpass("OpenAI API 키를 붙여넣고 Enter를 누르세요 (화면에 표시되지 않음) > ").strip()
            except (EOFError, GetPassWarning, KeyboardInterrupt):
                raise SystemExit("비공개 입력이 중단되어 서버를 시작하지 않았습니다.") from None
    if not key or not key.isascii() or any(c.isspace() for c in key):
        raise SystemExit("키를 확인한 뒤 다시 실행해 주세요.")
    os.environ.update(
        OPENAI_API_KEY=key, FANPOINT_OFFLINE="0", FANPOINT_LIVE="1", OPENAI_BASE_URL="https://api.openai.com/v1"
    )
    os.environ.pop("OPENAI_LOG", None)


if __name__ == "__main__":
    configure()
    import uvicorn

    print("FanPoint 실시간 모드입니다. 분석이 끝날 때까지 이 창을 열어 두세요. 종료는 Ctrl+C입니다.")
    uvicorn.run("backend.server:app", host="127.0.0.1", port=8765, access_log=False)
