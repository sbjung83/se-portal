"""한국 공휴일 (관공서의 공휴일에 관한 규정 — 대체공휴일·선거일 포함). 야간·휴일 지원 보고서·휴가원이 '휴일' 판단에 쓴다.

HOLIDAYS = 아래 BUILTIN(직접 적은 표) + 주 1회 받아 오는 구글 '대한민국의 휴일' 공개 캘린더의 '공휴일'(기념일 제외).
- 받은 목록은 data/holidays_fetched.json 에 두고(git 제외), 시작할 때·갱신할 때 합친다. 같은 날은 BUILTIN 이름을 쓰고,
  받은 목록에만 있는 날(새 임시공휴일·다음 해 등)을 더한다. 받은 목록에서 빠진 날은 BUILTIN 에 있으면 그대로 남는다.
- 받기 실패면 마지막으로 받은 목록을 그대로 쓴다(app.py 주기 작업 '공휴일 갱신' — journalctl 에 실패·추가된 날).
- BUILTIN 은 받기가 안 될 때의 기본값이다. 결재·수당 문서가 쓰므로 정부 발표(임시공휴일)는 BUILTIN 에도 적는다.
- 2026-04-28 국무회의: 노동절(5/1)·제헌절(7/17)을 2026년부터 공휴일로 (대통령령 제36290호, 2026-05-01 시행)
- 노동절이 주말과 겹칠 때 대체공휴일(2027-05-03)은 BUILTIN 에 넣지 않았다 — 구글 목록에는 있어 합친 목록에 들어감
"""
import json
import os
import re
import urllib.request
from datetime import date, datetime, timedelta

ICS_URL = "https://calendar.google.com/calendar/ical/ko.south_korea%23holiday%40group.v.calendar.google.com/public/basic.ics"
FETCHED_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "holidays_fetched.json")
REFRESH_DAYS = 7          # 성공한 뒤 다시 받을 때까지
RETRY_HOURS = 6           # 실패한 뒤 다시 해 볼 때까지

BUILTIN = {
    # 2025
    "2025-01-01": "신정", "2025-01-27": "임시공휴일", "2025-01-28": "설날 연휴", "2025-01-29": "설날", "2025-01-30": "설날 연휴",
    "2025-03-01": "삼일절", "2025-03-03": "대체공휴일(삼일절)", "2025-05-05": "어린이날·부처님오신날", "2025-05-06": "대체공휴일",
    "2025-06-03": "대통령 선거일", "2025-06-06": "현충일", "2025-08-15": "광복절", "2025-10-03": "개천절",
    "2025-10-05": "추석 연휴", "2025-10-06": "추석", "2025-10-07": "추석 연휴", "2025-10-08": "대체공휴일(추석)",
    "2025-10-09": "한글날", "2025-12-25": "성탄절",
    # 2026
    "2026-01-01": "신정", "2026-02-16": "설날 연휴", "2026-02-17": "설날", "2026-02-18": "설날 연휴",
    "2026-03-01": "삼일절", "2026-03-02": "대체공휴일(삼일절)", "2026-05-01": "노동절", "2026-05-05": "어린이날",
    "2026-05-24": "부처님오신날", "2026-05-25": "대체공휴일(부처님오신날)", "2026-06-03": "전국동시지방선거일",
    "2026-06-06": "현충일", "2026-07-17": "제헌절", "2026-08-15": "광복절", "2026-08-17": "대체공휴일(광복절)",
    "2026-09-24": "추석 연휴", "2026-09-25": "추석", "2026-09-26": "추석 연휴",
    "2026-10-03": "개천절", "2026-10-05": "대체공휴일(개천절)", "2026-10-09": "한글날", "2026-12-25": "성탄절",
    # 2027
    "2027-01-01": "신정", "2027-02-06": "설날 연휴", "2027-02-07": "설날", "2027-02-08": "설날 연휴", "2027-02-09": "대체공휴일(설날)",
    "2027-03-01": "삼일절", "2027-05-01": "노동절", "2027-05-05": "어린이날", "2027-05-13": "부처님오신날",
    "2027-06-06": "현충일", "2027-07-17": "제헌절", "2027-07-19": "대체공휴일(제헌절)",
    "2027-08-15": "광복절", "2027-08-16": "대체공휴일(광복절)",
    "2027-09-14": "추석 연휴", "2027-09-15": "추석", "2027-09-16": "추석 연휴",
    "2027-10-03": "개천절", "2027-10-04": "대체공휴일(개천절)", "2027-10-09": "한글날", "2027-10-11": "대체공휴일(한글날)",
    "2027-12-25": "성탄절", "2027-12-27": "대체공휴일(성탄절)",
}


HOLIDAYS: dict = {}       # BUILTIN + 받은 목록 — 다른 모듈은 꼭 holidays_kr.HOLIDAYS 로 꺼내 쓴다(_merge 가 통째로 바꿔 끼움, from-import 금지)


# 구글 이름 → 포털 이름 (BUILTIN 과 같은 말로)
_RENAME = {"새해첫날": "신정", "크리스마스": "성탄절", "지방선거일": "전국동시지방선거일"}


def parse_ics(text: str) -> dict:
    """구글 휴일 캘린더 ICS → {'YYYY-MM-DD': 이름} — 설명이 '공휴일'인 것만(기념일·이브 등 제외)."""
    text = text.replace("\r\n", "\n").replace("\n ", "")          # 접힌 줄 펴기
    out = {}
    for ev in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        d = re.search(r"\nDTSTART;VALUE=DATE:(\d{4})(\d{2})(\d{2})", ev)
        s = re.search(r"\nSUMMARY:(.*)", ev)
        desc = re.search(r"\nDESCRIPTION:(.*)", ev)
        if not (d and s and desc) or not desc.group(1).startswith("공휴일"):
            continue
        name = s.group(1).strip().replace("\\,", ",")
        m = re.fullmatch(r"쉬는 날\s*(.+)", name)
        name = f"대체공휴일({_RENAME.get(m.group(1), m.group(1))})" if m else _RENAME.get(name, name)
        out[f"{d.group(1)}-{d.group(2)}-{d.group(3)}"] = name
    return out


def _read_state() -> dict:
    try:
        with open(FETCHED_PATH, encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def _merge(fetched: dict):
    # 새 dict 를 다 만든 뒤 한 번에 바꿔 끼운다 — 제자리에서 비우고 채우면 주기 작업(스레드)이 바꾸는 사이
    # 요청이 빈 목록을 보거나(공휴일을 평일로 판단) 도는 중 크기가 바뀌어 RuntimeError 가 날 수 있었음
    global HOLIDAYS
    new = dict(fetched or {})
    new.update(BUILTIN)                         # 같은 날은 직접 적은 이름
    HOLIDAYS = dict(sorted(new.items()))        # 날짜 순 (목록을 그대로 보여 주는 곳이 있음)


def load():
    """저장해 둔 받은 목록을 합친다 (모듈을 불러올 때 한 번)."""
    _merge(_read_state().get("holidays") or {})


def refresh_due(now: datetime = None) -> bool:
    """받을 때인지: 마지막 성공이 REFRESH_DAYS 전이고 마지막 시도가 RETRY_HOURS 전."""
    now = now or datetime.now()
    st = _read_state()

    def ago(key):
        try:
            return now - datetime.strptime(st.get(key) or "", "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return timedelta(days=999)
    return ago("fetched_at") >= timedelta(days=REFRESH_DAYS) and ago("tried_at") >= timedelta(hours=RETRY_HOURS)


def _fetch_text() -> str:
    req = urllib.request.Request(ICS_URL, headers={"User-Agent": "se-portal"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(5_000_000).decode("utf-8")


def refresh(fetch=None, now: datetime = None) -> dict:
    """구글 휴일 캘린더를 받아 저장·합치기 → {'added': [...], 'removed': [...]} (지난번 받은 목록과 비교).
    실패하면 시도 시각만 남기고 예외를 그대로 올린다(주기 작업 로그). 받은 공휴일이 너무 적으면 잘못 받은 것으로 보고 버린다."""
    now = now or datetime.now()
    st = _read_state()
    old = st.get("holidays") or {}
    st["tried_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
    try:
        new = parse_ics((fetch or _fetch_text)())
        if len(new) < 30:
            raise ValueError(f"받은 공휴일이 {len(new)}개뿐이라 버림 (캘린더 형식이 바뀌었을 수 있음)")
    except Exception:
        _write_state(st)
        raise
    st.update(holidays=new, fetched_at=st["tried_at"])
    _write_state(st)
    _merge(new)
    return {"added": sorted(f"{k} {v}" for k, v in new.items() if old.get(k) != v),
            "removed": sorted(f"{k} {v}" for k, v in old.items() if k not in new)}


def _write_state(st: dict):
    tmp = FETCHED_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, FETCHED_PATH)


def holiday_name(day: str) -> str:
    """'YYYY-MM-DD' → 공휴일 이름, 아니면 ''."""
    return HOLIDAYS.get((day or "")[:10], "")


def day_kind(day: str) -> str:
    """공휴일 이름 / '토요일' / '일요일' / '' (평일)."""
    name = holiday_name(day)
    if name:
        return name
    try:
        wd = date.fromisoformat((day or "")[:10]).weekday()
    except ValueError:
        return ""
    return {5: "토요일", 6: "일요일"}.get(wd, "")


def month_holidays(month: str) -> dict:
    """'YYYY-MM' → {날짜: 이름} (그 달 공휴일)."""
    return {d: n for d, n in HOLIDAYS.items() if d.startswith(month)}


load()
