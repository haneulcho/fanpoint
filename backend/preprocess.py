"""댓글 본문 이외의 메타데이터를 받지 않는다."""

import re
import unicodedata

MAX_COMMENTS = 500
MAX_COMMENT_LENGTH = 700
MAX_VIDEO_SECONDS = 24 * 60 * 60

EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.\w+")
LINK = re.compile(r"(?:https?://|www\.)\S+", re.I)
PHONE = re.compile(r"(?<!\w)\+?\d(?:[ .()\-]*\d){8,14}(?!\w)")
HANDLE = re.compile(r"@[\w.-]+")
TIME = re.compile(r"(?<![\d:])(?:(\d{1,2}):)?(\d{1,3}):([0-5]\d)(?![\d:])")


def scrub(text: str) -> str:
    """보이지 않는 문자와 연락처를 제거한 뒤 공백과 길이를 정리한다."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    for pattern in (LINK, EMAIL, PHONE, HANDLE):
        text = pattern.sub(" ", text)
    return " ".join(text.split())[:MAX_COMMENT_LENGTH]


def non_korean(text: str) -> bool:
    """글자가 두 개 이상이고 그중 한글이 절반 미만인지 확인한다."""
    letters = [c for c in text if c.isalpha()]
    korean = sum("가" <= c <= "힣" or "ᄀ" <= c <= "ᇿ" or "ㄱ" <= c <= "ㅣ" for c in letters)
    return len(letters) >= 2 and korean * 2 < len(letters)


def prepare(comments: list[str]) -> list[str]:
    """분석할 본문만 남기되 중복된 글은 처음 본 표기를 유지한다."""
    unique: dict[str, str] = {}
    for raw in comments[:MAX_COMMENTS]:
        text = scrub(raw)
        if non_korean(text):
            unique.setdefault(text.casefold(), text)
    return list(unique.values())


def timestamps(text: str, duration: int | None = None) -> list[int]:
    """영상 범위 안의 재생 시각을 초 단위로 바꾸고 중복을 제거한다."""
    limit = duration if duration is not None else MAX_VIDEO_SECONDS
    times = set()
    for hours, minutes, seconds in TIME.findall(text):
        if hours and int(minutes) >= 60:
            continue
        moment = int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)
        if moment < limit:
            times.add(moment)
    return sorted(times)
