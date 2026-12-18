"""댓글 본문 이외의 메타데이터를 받지 않는다."""
import re
import unicodedata

EMAIL = re.compile(r'[\w.+-]+@[\w.-]+\.\w+')
LINK = re.compile(r'(?:https?://|www\.)\S+', re.I)
PHONE = re.compile(r'(?<!\w)\+?\d(?:[ .()\-]*\d){8,14}(?!\w)')
HANDLE = re.compile(r'@[\w.-]+')
TIME = re.compile(r'(?<![\d:])(?:(\d{1,2}):)?(\d{1,3}):([0-5]\d)(?![\d:])')


def scrub(text):
    text = unicodedata.normalize('NFKC', text)
    text = ''.join(c for c in text if unicodedata.category(c) != 'Cf')
    for pattern in (LINK, EMAIL, PHONE, HANDLE):
        text = pattern.sub(' ', text)
    return ' '.join(text.split())[:700]


def non_korean(text):
    letters = [c for c in text if c.isalpha()]
    korean = sum('가' <= c <= '힣' or 'ᄀ' <= c <= 'ᇿ' or 'ㄱ' <= c <= 'ㅣ' for c in letters)
    return len(letters) >= 2 and korean * 2 < len(letters)


def prepare(comments):
    unique = {}
    for raw in comments[:500]:
        text = scrub(raw)
        if non_korean(text):
            unique.setdefault(text.casefold(), text)
    return list(unique.values())


def timestamps(text, duration=None):
    times = set()
    for h, m, s in TIME.findall(text):
        if h and int(m) >= 60:
            continue
        moment = int(h or 0)*3600 + int(m)*60 + int(s)
        if moment < (duration if duration is not None else 86400):
            times.add(moment)
    return sorted(times)
