"""주간보고서 — 점검/기술지원/장애처리를 취합해 사용자 제공 엑셀 양식(data/report_templates/weekly_report.xlsx)에 채운다.

양식 구조 (시트 1장):
  B1          "YYYY년 MM월 DD일 ~ YYYY년 MM월 DD일 주간보고서"
  3행         머리글
  4~12행      데이터 (사이트+일자 1행). 부족하면 행을 추가하고 아래 블록을 밀어낸다.
  13~14행     B 특이사항 라벨 / C13:H14 특이사항 / I13:O14 확정사항(다음 주 등록 점검·기술지원·장애처리)
  15행        합계 (F~L 열 SUM, O = F~L 합)
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, date, timedelta
from copy import copy
from urllib.parse import quote
import io, os, json, uuid, re

from database import get_db, Engineer, Schedule, WorkPlan, Incident, CalendarEvent, WeeklySubmission, WeeklyRemark, WeeklyRowEdit
from routers.technotes import support_only

router = APIRouter(prefix="/api/engineers/{eng_id}/reports", tags=["reports"])

BASE_DIR      = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_PATH = os.path.join(BASE_DIR, "data", "report_templates", "weekly_report.xlsx")

DATA_START   = 4       # 데이터 첫 행
PARTS_FONT   = 12      # 교체파트(E) 글자 크기 (양식 기본 15)
TPL_ROWS     = 9       # 양식의 데이터 행 수 (4~12)
COUNT_COLS   = ["F", "G", "H", "I", "J", "K", "L"]
# 집계 열: 정기점검 F / 장애지원 G / 기술지원 요청건 H / 납품 I / 유선원격지원 J / 이전 K / 기타 L (실사도 L — 양식에 열이 없어 지원요약 앞에 [실사])
SUPPORT_COL  = {"기술지원": "H", "납품": "I", "유선원격": "J", "이전": "K", "실사": "L", "기타": "L"}
PERCALL_MARK = " (퍼콜)"      # 퍼콜 건은 지원요약 끝에
WD = "월화수목금토일"


def _week(start: Optional[str]):
    """start(YYYY-MM-DD)가 속한 주의 월요일~일요일. 없으면 이번 주."""
    try:
        d = datetime.strptime(start, "%Y-%m-%d").date() if start else date.today()
    except ValueError:
        raise HTTPException(400, detail="날짜 형식이 올바르지 않습니다 (YYYY-MM-DD)")
    mon = d - timedelta(days=d.weekday())
    return mon, mon + timedelta(days=6)


def _weekend(day: str) -> bool:
    try:
        return date.fromisoformat((day or "")[:10]).weekday() >= 5
    except ValueError:
        return False


def _in(day: str, a: date, b: date):
    return a.isoformat() <= (day or "")[:10] <= b.isoformat()


def _days_in(day: str, end: str, a: date, b: date) -> int:
    """여러 날 일정 중 a~b 주에 든 날 수 (하루짜리는 그 주면 1). 주간보고서 건수 = 일한 날 수."""
    try:
        s = date.fromisoformat((day or "")[:10])
        e = date.fromisoformat(end[:10]) if (end or "")[:10] > (day or "")[:10] else s
    except ValueError:
        return 0
    s, e = max(s, a), min(e, b)
    return (e - s).days + 1 if e >= s else 0


def _workers(*vals):
    out = []
    for v in vals:
        for w in (v or "").replace("/", ",").split(","):
            w = w.strip()
            if w and w not in out:
                out.append(w)
    return out


def _one_line(text: str, n: int = 60):
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[:n - 1] + "…"


IMPORT_NOTE = "구글 캘린더에서 가져옴"

def _summary(title: str, text: str, from_calendar: bool) -> list:
    """점검의 지원요약 줄 목록. 구글 캘린더에서 가져온 건은 캘린더 설명(점검 메모)을 줄 단위로,
    설명이 없거나 포털에서 직접 등록한 건은 제목(캘린더 [점검] 기본 제목 = '정기점검')을 넣는다."""
    t = (text or "").strip()
    if from_calendar and t and t != IMPORT_NOTE:
        lines = [l.strip().lstrip("-•·").strip() for l in t.splitlines()]
        lines = [l for l in lines if l]
        if lines:
            return lines
    return [title]


# ── 엑셀 칸 글자 폭·줄 수 어림 (맑은 고딕, 96dpi 픽셀) ──
# 열 너비 1 = 기본 글꼴(맑은 고딕 11pt) 숫자 폭 8px → 칸 픽셀 = 너비*8+5. 한글·전각은 1em, 영문은 글자별 폭.
# 줄 높이는 양식의 Excel 자동 맞춤 값(15pt 글자 2줄 48 / 5줄 120)에 맞춰 글자 크기 × 1.6.
_NARROW = {" ": .29, "-": .38, "[": .33, "]": .33, "(": .33, ")": .33, ":": .27, ".": .27, ",": .27, "/": .38,
           "'": .2, '"': .35, "i": .24, "l": .24, "j": .26, "I": .27, "f": .32, "t": .34, "r": .36}
LINE_PT = 1.6                                   # 줄 높이 = 글자 크기(pt) × 1.6


def _ch_em(ch: str) -> float:
    if ord(ch) > 0x2E7F:
        return 1.0
    if ch in _NARROW:
        return _NARROW[ch]
    if ch.isdigit():
        return .55
    if ch.isupper():
        return .63
    if ch in "mw":
        return .82
    return .53 if ch.isalpha() else .58


def _text_px(t: str, size: float) -> float:
    return sum(_ch_em(c) for c in t) * size * 96 / 72


def _ungroup_cols(ws):
    """양식의 열 너비가 묶음(<col min=9 max=12>)으로 저장돼 있으면 openpyxl 은 첫 열(I)에만 너비를 두고
    J·K·L 을 읽을 때 기본값 13 으로 새로 만든다 → 칸 폭을 크게 어림해 줄을 덜 나누고(엑셀이 다시 줄바꿈),
    저장할 때 겹치는 <col> 이 생긴다. 불러오자마자 열마다 따로 나눠 둔다."""
    from openpyxl.utils import get_column_letter
    from copy import copy as _cp
    for key, dim in list(ws.column_dimensions.items()):
        lo, hi = dim.min, dim.max
        if not lo or not hi or hi <= lo:
            continue
        for i in range(lo + 1, hi + 1):
            col = get_column_letter(i)
            nd = _cp(dim)
            nd.index, nd.min, nd.max = col, i, i
            ws.column_dimensions[col] = nd
        dim.max = lo


def _avail_px(ws, cols: str, indent: int = 0) -> float:
    """칸(병합이면 여러 열) 안에서 글자가 쓸 수 있는 폭 — 여백·들여쓰기를 빼고 8% 여유(엑셀이 글자 폭을 올림해 그려서 4%로는 엑셀이 다시 줄을 바꾼 일이 있었음)."""
    px = sum((ws.column_dimensions[c].width or 10) * 8 + 5 for c in cols)
    return (px - 6 - indent * 10) * 0.92


def _wrap(line: str, avail: float, size: float) -> list:
    """한 줄을 칸 폭에 맞게 나눈다 (Excel 처럼 띄어쓰기 단위, 한 단어가 칸보다 길면 글자 단위)."""
    # 폭이 0 이하(줄 앞 공백이 칸보다 넓은 _hang_text 등)면 빈 토큰도 '넘침'이라 아래 while 이 끝나지 않고
    # CPU 100% 로 돌았다(엑셀 받기를 누를 때마다 스레드가 묶여 포털 전체가 멈춤) — 한 글자 폭은 늘 남긴다
    avail = max(avail, _text_px("가", size))
    out, cur = [], ""
    for tok in re.findall(r"\S+\s*", line) or [""]:
        if _text_px(cur + tok.rstrip(), size) <= avail:
            cur += tok
            continue
        if cur.strip():
            out.append(cur.rstrip()); cur = ""
        while _text_px(tok.rstrip(), size) > avail:          # 긴 단어는 글자 단위로 자름
            k = len(tok)
            while k > 1 and _text_px(tok[:k], size) > avail:
                k -= 1
            out.append(tok[:k]); tok = tok[k:]
        cur = tok
    out.append(cur.rstrip())
    return out


def _count_lines(text, avail: float, size: float) -> int:
    return sum(len(_wrap(l, avail, size)) for l in str(text or "").split("\n")) if text else 0


def _hang_text(text, avail: float, size: float) -> str:
    """여러 줄 글을 칸 폭에 맞게 직접 나누고, '- ' / '1. ' 로 시작하는 줄은 둘째 줄부터 그 뒤에 맞춰 들여 쓴다
    (엑셀 자동 줄바꿈은 둘째 줄이 '-'·번호 아래로 붙는다). 줄을 직접 나누므로 줄 수 = 행 높이 계산과 같다."""
    out = []
    for line in str(text or "").split("\n"):
        line = line.rstrip()
        lead = line[:len(line) - len(line.lstrip())]       # 줄 앞 들여쓰기는 그대로 두고 나머지만 나눈다
        body = line[len(lead):]                            # (_wrap 은 앞 공백을 버리므로 원래 줄에서 자르면 끝 글자가 겹쳤음)
        while lead and _text_px(lead, size) > avail / 2:   # 들여쓰기는 칸 폭의 절반까지만 (공백 수백 개를 붙여 넣은 줄)
            lead = lead[:len(lead) // 2]
        m = re.match(r"^(- |\d+[.)] )", body)
        first = _wrap(body, avail - _text_px(lead, size), size)[0]
        out.append(lead + first)
        rest = body[len(first):].strip()
        if rest:
            pad = lead + (" " * max(1, round(_text_px(m.group(1), size) / _text_px(" ", size))) if m else "")
            out += [pad + x for x in _wrap(rest, avail - _text_px(pad, size), size)]
    return "\n".join(out)


def _bullets(items, avail: float, size: float) -> str:
    """지원요약 '- 내용' 줄들 (_hang_text)."""
    return _hang_text("\n".join("- " + t for t in items), avail, size)


def _wrapped_lines(ws, col: str, text, size: float = 15, width: float = None) -> float:
    """(팀 보고서 등 다른 곳 호환) 셀 글자 줄 수를 15pt 줄 기준으로."""
    avail = ((width or ws.column_dimensions[col].width or 10) * 8 + 5 - 16) * 0.92
    return _count_lines(text, avail, size) * size / 15


def _part_lines(raw) -> list:
    """장애처리 보고서의 사용 파트 → 교체파트 칸 줄 목록: 파트마다 'PN : 파트넘버' / '[ 파트명 ]' 두 줄 (있는 것만)."""
    from routers.incidents import load_parts
    out = []
    for q in load_parts(raw):
        no, name = str(q.get("part_no") or "").strip(), str(q.get("name") or "").strip()
        if no:
            out.append(f"PN : {no}")
        if name:
            out.append(f"[ {name} ]")
    return out


def build_weekly(eng_id: str, start: Optional[str], db: Session):
    eng = db.query(Engineer).filter(Engineer.id == eng_id).first()
    if not eng:
        raise HTTPException(404, detail="엔지니어 정보를 찾을 수 없습니다")
    mon, sun = _week(start)
    nmon, nsun = mon + timedelta(days=7), sun + timedelta(days=7)

    # 구글 캘린더에서 가져온 건(routers/gcal.py) — 지원요약에 캘린더 설명을 쓴다
    from_cal = {e.target_id for e in db.query(CalendarEvent).filter(CalendarEvent.engineer_id == eng_id,
                                                                    CalendarEvent.state == "등록")}
    # 가져온 뒤 아직 내용을 확인(공통 입력 창에서 저장)하지 않은 기술지원·장애처리 — 화면에서 알려 준다
    from routers.gcal import review_ids
    unreviewed, review = review_ids(db, eng_id), []
    def check(r, obj_id, kind, day, site, title):
        if obj_id in unreviewed:
            r["review"] = True
            review.append({"id": obj_id, "kind": kind, "date": day[:10], "site": site, "title": title})

    rows = {}   # (date, site) -> row

    def _span(r, end):
        """여러 날 일정(구글 캘린더 2일 이상 등): 그 줄의 지원일자를 '시작~마지막 날'로. 건수는 그 주에 든 날 수(_days_in), 주를 넘어가면 두 주 모두에 같은 줄"""
        end = (end or "")[:10]
        if end > r["date"] and end > r.get("end", ""):
            r["end"] = end

    def row(day: str, site: str):
        key = (day[:10], site or "(사이트 미지정)")
        if key not in rows:
            rows[key] = {"date": key[0], "site": key[1], "summary": [], "remarks": [], "workers": [], "parts": [],
                         "counts": {c: 0 for c in COUNT_COLS}, "planned": False, "review": False}
        return rows[key]

    # 정기점검: 이번 주 완료된 점검일정 (작업자는 점검일정 모달의 연동 레코드에서)
    # 토·일 일정은 보고서를 주말 전에 내므로 완료 전이어도 등록되어 있으면 포함한다
    scheds = [s for s in Schedule.query(db).filter(Schedule.engineer_id == eng_id).all()
              if _days_in(s.sched_date, s.end_date, mon, sun) and (s.status == "완료" or _weekend(s.sched_date))]
    linked = {p.id: p for p in WorkPlan.query(db).filter(WorkPlan.engineer_id == eng_id,
                                                          WorkPlan.id.in_([s.id for s in scheds]))} if scheds else {}
    for s in scheds:
        n = _days_in(s.sched_date, s.end_date, mon, sun)          # 여러 날이면 이 주에 든 날 수만큼
        if not n:
            continue
        r = row(s.sched_date, s.place)
        _span(r, s.end_date)
        lines = _summary(s.title, s.memo, s.id in from_cal)
        if s.percall and lines:
            lines = [lines[0] + PERCALL_MARK] + lines[1:]
        r["summary"] += lines
        check(r, s.id, "점검", s.sched_date, r["site"], s.title)
        r["planned"] = r["planned"] or s.status != "완료"
        r["counts"]["F"] += n
        for t in (s.extra_types or "").split(","):          # 점검과 함께 한 지원(체크한 구분마다 1건 × 날 수)
            if t in SUPPORT_COL:
                with_check = r.setdefault("with_check", {})
                with_check[SUPPORT_COL[t]] = with_check.get(SUPPORT_COL[t], 0) + n
        lp = linked.get(s.id)
        r["workers"] += _workers(lp.worker if lp else "")

    # 기술지원: 이번 주 완료 건, 체크한 지원 구분마다 H~L 열에 1건씩
    for p in support_only(WorkPlan.query(db).filter(WorkPlan.engineer_id == eng_id)).all():
        n = _days_in(p.work_date, p.end_date, mon, sun)
        if not n or not (p.status == "완료" or _weekend(p.work_date)):
            continue
        r = row(p.work_date, p.site)
        _span(r, p.end_date)
        tps = (p.support_type or "").split(",")
        r["summary"].append(("[실사] " if "실사" in tps else "") + p.title + (PERCALL_MARK if p.percall else ""))   # 포털에 저장된 제목(캘린더에서 가져온 건은 설명 첫 줄 → 사용자가 확인·수정)
        check(r, p.id, "기술지원", p.work_date, r["site"], p.title)
        r["planned"] = r["planned"] or p.status != "완료"
        cols = [SUPPORT_COL[t] for t in (p.support_type or "").split(",") if t in SUPPORT_COL] or ["H"]
        for c in cols:
            r["counts"][c] += n
        r["workers"] += _workers(p.worker)

    # 점검에 체크한 지원과 같은 날·같은 고객사에 따로 등록한 같은 열의 지원은 같은 작업으로 보고 큰 쪽만 센다
    for r in rows.values():
        for c, n in r.get("with_check", {}).items():
            r["counts"][c] = max(r["counts"][c], n)

    # 장애지원: 이번 주 발생한 장애 전체
    for i in Incident.query(db).filter(Incident.engineer_id == eng_id).all():
        if not _in(i.occurred_at, mon, sun):
            continue
        r = row(i.occurred_at, i.site)
        r["summary"].append((i.title if "장애" in (i.title or "") else f"{i.title} 장애처리") + (PERCALL_MARK if i.percall else ""))
        if not (i.entry_id and i.entry_id in unreviewed):   # 일정과 함께 등록한 장애는 그 일정 한 번만
            check(r, i.id, "장애처리", i.occurred_at, r["site"], i.title)
        r["counts"]["G"] += 1
        r["workers"] += _workers(i.worker)
        r["parts"] += _part_lines(i.parts)

    # 평일 일정 중 아직 '완료'가 아니라 집계에서 빠진 것 — 화면에서 알려 주고 바로 완료 처리할 수 있게 한다
    pending = []
    today = date.today().isoformat()       # 아직 오지 않은 날의 일정은 '빠진' 것이 아니므로 알리지 않는다
    for s in Schedule.query(db).filter(Schedule.engineer_id == eng_id).all():
        if _in(s.sched_date, mon, sun) and s.status != "완료" and not _weekend(s.sched_date) and s.sched_date[:10] <= today:
            pending.append({"id": s.id, "kind": "점검", "date": s.sched_date[:10], "title": s.title,
                            "site": s.place})
    for p in support_only(WorkPlan.query(db).filter(WorkPlan.engineer_id == eng_id)).all():
        if _in(p.work_date, mon, sun) and p.status != "완료" and not _weekend(p.work_date) and p.work_date[:10] <= today:
            pending.append({"id": p.id, "kind": "기술지원", "date": p.work_date[:10], "title": p.title, "site": p.site or ""})
    pending.sort(key=lambda x: (x["date"], x["site"]))
    for x in pending:
        x["weekday"] = WD[date.fromisoformat(x["date"]).weekday()]

    out = []
    for key in sorted(rows):
        r = rows[key]
        r["workers"] = ", ".join(dict.fromkeys(r["workers"])) or eng.name
        r["summary"] = list(dict.fromkeys(r["summary"]))       # 같은 줄에 같은 문장은 한 번만
        out.append(r)

    # 특이사항은 자동으로 채우지 않는다 — 엔지니어가 직접 쓴다(사용자 결정 2026-12-21, 예전엔 미해결 이슈·진행 중 장애)

    # 확정사항 기본값: 다음 주(월~일)에 등록된 점검 · 기술지원 · 장애처리 (구분은 [점검/장애처리] 처럼 함께 표시)
    # 점검·기술지원과 함께 등록한 장애는 그 일정 줄에 구분만 붙이고, 장애처리만 한 건은 따로 한 줄
    nxt = []      # (날짜, 사이트, 제목, 구분 목록, 일정 id)
    for s in Schedule.query(db).filter(Schedule.engineer_id == eng_id).all():
        if _in(s.sched_date, nmon, nsun):
            nxt.append((s.sched_date[:10], s.place, s.title,
                        ["점검"] + [t for t in (s.extra_types or "").split(",") if t], s.id))
    for p in support_only(WorkPlan.query(db).filter(WorkPlan.engineer_id == eng_id)).all():
        if _in(p.work_date, nmon, nsun):
            nxt.append((p.work_date[:10], p.site or "", p.title,
                        [t for t in (p.support_type or "").split(",") if t] or ["기술지원"], p.id))
    by_id = {x[4]: x for x in nxt}
    for i in Incident.query(db).filter(Incident.engineer_id == eng_id).all():
        if not _in(i.occurred_at, nmon, nsun):
            continue
        if i.entry_id and i.entry_id in by_id:
            if "장애처리" not in by_id[i.entry_id][3]:
                by_id[i.entry_id][3].append("장애처리")
        else:
            nxt.append((i.occurred_at[:10], i.site or "", i.title, ["장애처리"], i.id))
    # 같은 날·같은 고객사의 점검과 기술지원은 한 줄로: [점검/기술지원] 사이트 : 점검 제목 및 작업 제목
    checks = {}
    for x in nxt:
        if x[1] and "점검" in x[3]:
            checks.setdefault((x[0], x[1]), x)
    joined, works = [], {}
    for x in nxt:
        host = checks.get((x[0], x[1]))
        if host is None or "점검" in x[3] or x[3] == ["장애처리"]:
            joined.append(x)
            continue
        host[3].extend(k for k in x[3] if k not in host[3])
        titles = works.setdefault(host[4], [])
        if x[2] != host[2] and x[2] not in titles:
            titles.append(x[2])
    nxt = [(d, site, title + (" 및 " + ", ".join(works[i]) if works.get(i) else ""), kinds, i)
           for d, site, title, kinds, i in joined]
    nxt.sort(key=lambda x: (x[0], x[1], x[2]))
    confirmed = [f"{n}. [{'/'.join(kinds)}] {site} : {title} ({d[5:7].lstrip('0')}/{d[8:10].lstrip('0')})"
                 for n, (d, site, title, kinds, _id) in enumerate(nxt, 1)]

    totals = {c: sum(r["counts"][c] for r in out) for c in COUNT_COLS}
    return {
        "start": mon.isoformat(), "end": sun.isoformat(),
        "title": f"{mon.year}년 {mon.month:02d}월 {mon.day:02d}일 ~ {sun.year}년 {sun.month:02d}월 {sun.day:02d}일 주간보고서",
        "rows": [{"date": r["date"], "end": r.get("end", ""), "weekday": WD[date.fromisoformat(r["date"]).weekday()], "site": r["site"],
                  "key": f'{r["date"]}|{r["site"]}', "summary": r["summary"],
                  "remark": "",                                         # 비고는 자동으로 채우지 않는다 — 엔지니어가 직접 쓰고 저장(weekly_remarks)
                  "parts": r["parts"], "workers": r["workers"], "counts": r["counts"], "planned": r["planned"],
                  "review": r["review"]}
                 for r in out],
        "totals": totals, "total": sum(totals.values()),
        "pending": pending,
        "review": sorted(review, key=lambda x: (x["date"], x["site"])),
        "notes": "", "confirmed": "\n".join(confirmed),
        "template_ok": os.path.exists(TEMPLATE_PATH),
    }


def _saved_remarks(db, eng_id: str, week_start: str) -> dict:
    return {r.row_key: r.text for r in db.query(WeeklyRemark).filter(WeeklyRemark.engineer_id == eng_id,
                                                                     WeeklyRemark.week_start == week_start)}

EDIT_FIELDS = ("summary", "parts", "workers")      # 지원 내역에서 직접 고칠 수 있는 칸

def _saved_edits(db, eng_id: str, week_start: str) -> dict:
    out = {}
    for r in db.query(WeeklyRowEdit).filter(WeeklyRowEdit.engineer_id == eng_id, WeeklyRowEdit.week_start == week_start):
        out.setdefault(r.row_key, {})[r.field] = r.text or ""
    return out

def _lines(text: str, bullet: bool = False) -> list:
    """여러 줄 입력 → 줄 목록 (빈 줄 버림, 지원요약은 줄 앞 '- '·'•' 를 떼고 저장 모양과 맞춤)."""
    out = []
    for l in str(text or "").splitlines():
        l = l.strip()
        if bullet:
            l = l.lstrip("-•·").strip()
        if l:
            out.append(l)
    return out

def _apply_edits(data: dict, edits: Optional[dict]):
    """직접 고친 지원요약·교체파트·지원엔지니어를 줄에 반영. 자동 내용은 row['auto'] 에 남겨 화면이 '되돌리기'에 쓴다."""
    for row in data["rows"]:
        row["auto"] = {f: row[f] for f in EDIT_FIELDS}
        row["edited"] = []
        for f, text in ((edits or {}).get(row["key"]) or {}).items():
            if f not in EDIT_FIELDS or text is None:
                continue
            row[f] = _lines(text, f == "summary") if f != "workers" else " ".join(str(text).split())
            row["edited"].append(f)
    return data

def _merged(db, eng_id: str, start: str, body=None) -> tuple:
    """저장해 둔 비고·수정 + 화면에서 막 보낸 값(아직 자동 저장 전일 수 있음, None = 자동 내용으로)."""
    remarks = {**_saved_remarks(db, eng_id, start), **((body.remarks if body else None) or {})}
    edits = _saved_edits(db, eng_id, start)
    for k, fs in ((body.edits if body else None) or {}).items():
        for f, t in (fs or {}).items():
            if t is None:
                edits.get(k, {}).pop(f, None)
            else:
                edits.setdefault(k, {})[f] = t
    return remarks, edits

def _weekly_full(eng_id: str, start: Optional[str], db: Session, body=None) -> dict:
    data = build_weekly(eng_id, start, db)
    remarks, edits = _merged(db, eng_id, data["start"], body)
    return _apply_edits(_apply_remarks(data, remarks), edits)


@router.get("/weekly")
def weekly_preview(eng_id: str, start: Optional[str] = None, db: Session = Depends(get_db)):
    return _weekly_full(eng_id, start, db)      # 저장해 둔 비고·직접 고친 칸 반영


class RowEditIn(BaseModel):
    start: str
    key:   str
    field: str
    text:  Optional[str] = None       # None = 자동 내용으로 되돌림

@router.put("/weekly/edit")
def save_row_edit(eng_id: str, body: RowEditIn, db: Session = Depends(get_db)):
    """지원 내역 한 칸(지원요약·교체파트·지원엔지니어) 직접 수정 저장 (text 가 없으면 지워 자동 내용으로)."""
    if body.field not in EDIT_FIELDS:
        raise HTTPException(400, detail="고칠 수 없는 칸입니다")
    mon, _ = _week(body.start)
    q = db.query(WeeklyRowEdit).filter(WeeklyRowEdit.engineer_id == eng_id, WeeklyRowEdit.week_start == mon.isoformat(),
                                       WeeklyRowEdit.row_key == body.key, WeeklyRowEdit.field == body.field)
    row = q.first()
    if body.text is None:
        q.delete()
    elif row:
        row.text = body.text.rstrip()
    else:
        db.add(WeeklyRowEdit(id=str(uuid.uuid4()), engineer_id=eng_id, week_start=mon.isoformat(),
                             row_key=body.key, field=body.field, text=body.text.rstrip()))
    db.commit()
    return {"ok": True}

class RemarkIn(BaseModel):
    start: str
    key:   str
    text:  str = ""

@router.put("/weekly/remark")
def save_remark(eng_id: str, body: RemarkIn, db: Session = Depends(get_db)):
    """비고 한 칸 저장 (비우면 지움)."""
    mon, _ = _week(body.start)
    q = db.query(WeeklyRemark).filter(WeeklyRemark.engineer_id == eng_id, WeeklyRemark.week_start == mon.isoformat(),
                                      WeeklyRemark.row_key == body.key)
    text = body.text.rstrip()
    row = q.first()
    if not text:
        q.delete()
    elif row:
        row.text = text
    else:
        db.add(WeeklyRemark(id=str(uuid.uuid4()), engineer_id=eng_id, week_start=mon.isoformat(), row_key=body.key, text=text))
    db.commit()
    return {"ok": True}


@router.get("/weekly/weeks")
def weekly_weeks(eng_id: str, month: str, db: Session = Depends(get_db)):
    """그 달의 주차 목록 (월요일 기준: 월요일이 그 달에 있는 주 = 그 달 n주차)과 주별 집계 건수."""
    try:
        first = datetime.strptime(month, "%Y-%m").date()
    except ValueError:
        raise HTTPException(400, detail="월 형식이 올바르지 않습니다 (YYYY-MM)")
    mon = first + timedelta(days=(7 - first.weekday()) % 7)      # 그 달 첫 월요일
    out = []
    while mon.month == first.month:
        d = build_weekly(eng_id, mon.isoformat(), db)
        out.append({"no": len(out) + 1, "start": d["start"], "end": d["end"], "total": d["total"]})
        mon += timedelta(days=7)
    return out


class WeeklyExportIn(BaseModel):
    start:     Optional[str] = None
    notes:     Optional[str] = None   # None 이면 기본값 사용
    confirmed: Optional[str] = None
    remarks:   Optional[dict] = None  # 행별 비고 {"날짜|고객사": "내용"} — 화면에서 직접 입력한 값
    edits:     Optional[dict] = None  # 직접 고친 칸 {"날짜|고객사": {"summary": "여러 줄", ...}} — 값 None = 자동 내용으로


# ── 엑셀 작성 ────────────────────────────────────────
def _copy_row_style(ws, src_row: int, dst_row: int, max_col: int):
    for col in range(1, max_col + 1):
        s, d = ws.cell(src_row, col), ws.cell(dst_row, col)
        if s.has_style:
            d._style = copy(s._style)
    ws.row_dimensions[dst_row].height = ws.row_dimensions[src_row].height


def _insert_data_rows(ws, extra: int):
    """데이터 행(4~12) 아래 블록(13~15행)을 extra 행 만큼 아래로 밀고 새 행에 데이터 행 서식 복사."""
    if extra <= 0:
        return
    first_block = DATA_START + TPL_ROWS          # 13
    max_col = ws.max_column
    block_merges = [m for m in list(ws.merged_cells.ranges) if m.min_row >= first_block]
    heights = {r: ws.row_dimensions[r].height for r in range(first_block, ws.max_row + 1)}
    for m in block_merges:
        ws.unmerge_cells(str(m))
    ws.insert_rows(first_block, extra)
    for m in block_merges:
        ws.merge_cells(start_row=m.min_row + extra, start_column=m.min_col,
                       end_row=m.max_row + extra, end_column=m.max_col)
    for r, h in heights.items():
        ws.row_dimensions[r + extra].height = h
    for r in range(first_block, first_block + extra):
        _copy_row_style(ws, first_block - 1, r, max_col)


def date_span(start: str, end: str) -> str:
    """'2026/11/30~12/01' (해가 바뀌면 '2026/12/31~2027/01/01'). 엑셀 지원일자 칸에 글자로 넣는다."""
    s, e = date.fromisoformat(start[:10]), date.fromisoformat(end[:10])
    return f"{s:%Y/%m/%d}~{e:%m/%d}" if s.year == e.year else f"{s:%Y/%m/%d}~{e:%Y/%m/%d}"


def set_text(cell, value):
    """사용자가 적은 값을 칸에: 엑셀이 못 받는 제어 문자(붙여 넣은 터미널 출력의 ESC 등)는 빼고(그대로면 500),
    '=' 로 시작해도 계산식이 아닌 글자로(계산식이면 엑셀이 복구 안내 후 빈칸). 주간·팀 주간·장애 보고서가 함께 쓴다."""
    if isinstance(value, str):
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
    cell.value = value
    if isinstance(value, str) and value.startswith("="):
        cell.data_type = "s"


def write_weekly_xlsx(data: dict, notes: str, confirmed: str) -> bytes:
    import openpyxl
    if not os.path.exists(TEMPLATE_PATH):
        raise HTTPException(500, detail="주간보고서 양식 파일이 없습니다 (data/report_templates/weekly_report.xlsx)")
    wb = openpyxl.load_workbook(TEMPLATE_PATH)
    ws = wb.worksheets[0]
    _ungroup_cols(ws)          # 묶음 열 너비를 열마다 (칸 폭 어림·저장 모두 정확히)

    rows = data["rows"]
    n_rows = max(len(rows), TPL_ROWS)
    extra = n_rows - TPL_ROWS
    _insert_data_rows(ws, extra)
    last = DATA_START + n_rows - 1
    note_row, total_row = last + 1, last + 3

    ws["B1"] = data["title"]

    # 데이터 영역 비우기 (양식 예시 값 제거)
    for r in range(DATA_START, last + 1):
        for col in "BCDEFGHIJKLMNO":
            ws[f"{col}{r}"].value = None

    for idx, item in enumerate(rows):
        r = DATA_START + idx
        set_text(ws[f"B{r}"], item["site"])
        if item.get("end"):                                 # 여러 날: 글자로 '2026/11/30~12/01'
            ws[f"C{r}"] = date_span(item["date"], item["end"])
        else:
            ws[f"C{r}"] = date.fromisoformat(item["date"])
            ws[f"C{r}"].number_format = "yyyy/mm/dd"
        set_text(ws[f"D{r}"], _bullets(item["summary"], _avail_px(ws, "D", 1), 15))
        set_text(ws[f"E{r}"], "\n".join(item.get("parts") or []) or None)
        for col in COUNT_COLS:
            ws[f"{col}{r}"] = item["counts"][col] or None
        set_text(ws[f"N{r}"], item["workers"])
        remark = (item.get("remark") or "").strip()
        set_text(ws[f"O{r}"], remark or None)
        # 정렬은 양식 값을 따르지 않고 칸마다 하나로 맞춘다 (양식은 줄마다 지원요약 들여쓰기가 달라 10행부터 0)
        for col in "BCDEFGHIJKLMNO":
            c = ws[f"{col}{r}"]
            al = copy(c.alignment); al.vertical = "center"
            if col in "DEO":
                al.horizontal, al.indent, al.wrap_text = "left", 1, True
            else:
                al.horizontal, al.indent = "center", 0
            c.alignment = al
        f = copy(ws[f"E{r}"].font); f.sz = PARTS_FONT; ws[f"E{r}"].font = f   # 파트넘버·파트명은 길어서 조금 작게
        # 칸 폭에 맞춰 줄 수를 세어 행 높이를 정한다 (줄 높이 = 글자 크기 × 1.6, 한 줄이면 양식 높이 25.05)
        need = max(_count_lines(ws[f"D{r}"].value, _avail_px(ws, "D", 1), 15) * 15,
                   _count_lines(ws[f"E{r}"].value, _avail_px(ws, "E", 1), PARTS_FONT) * PARTS_FONT,
                   _count_lines(ws[f"O{r}"].value, _avail_px(ws, "O", 1), 15) * 15) * LINE_PT
        ws.row_dimensions[r].height = max(25.05, round(need + 1, 2))
    for r in range(DATA_START + len(rows), last + 1):
        ws.row_dimensions[r].height = 25.05

    # 특이사항·확정사항 칸(두 행 병합, 20pt): 제목·내용이 같은 자리에서 시작하게 들여쓰기 1, 긴 줄은 '- '·번호 뒤에 맞춰 나눔,
    # 줄이 많으면 두 행 높이를 늘림
    nsz = ws[f"C{note_row}"].font.sz or 20
    set_text(ws[f"C{note_row}"], "특이사항\n" + _hang_text(notes or "", _avail_px(ws, "CDEFGH", 1), nsz))
    set_text(ws[f"I{note_row}"], "확정사항\n" + _hang_text(confirmed or "", _avail_px(ws, "IJKLMNO", 1), nsz))
    for a in (f"C{note_row}", f"I{note_row}"):
        al = copy(ws[a].alignment); al.indent, al.horizontal, al.vertical, al.wrap_text = 1, "left", "top", True
        ws[a].alignment = al
    need = max(_count_lines(ws[f"C{note_row}"].value, _avail_px(ws, "CDEFGH", 1), nsz),
               _count_lines(ws[f"I{note_row}"].value, _avail_px(ws, "IJKLMNO", 1), nsz), 1) * nsz * LINE_PT + 10
    cur = sum((ws.row_dimensions[r].height or 25.05) for r in (note_row, note_row + 1))
    if need > cur:
        for r in (note_row, note_row + 1):
            ws.row_dimensions[r].height = round(need / 2, 2)

    for col in COUNT_COLS:
        ws[f"{col}{total_row}"] = f"=SUM({col}{DATA_START}:{col}{last})"
    ws[f"O{total_row}"] = f"=SUM(F{total_row}:L{total_row})"
    if extra:
        ws.print_area = f"A1:P{total_row}"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.post("/weekly/xlsx")
def weekly_export(eng_id: str, body: WeeklyExportIn, db: Session = Depends(get_db)):
    data = _weekly_full(eng_id, body.start, db, body)
    notes = data["notes"] if body.notes is None else body.notes
    confirmed = data["confirmed"] if body.confirmed is None else body.confirmed
    content = write_weekly_xlsx(data, notes, confirmed)
    eng = db.query(Engineer).filter(Engineer.id == eng_id).first()
    # 파일명: 서비스지원본부_<이름>_주간보고-<다운로드한 날짜 yymmdd>
    fname = quote(f"서비스지원본부_{eng.name}_주간보고-{date.today():%y%m%d}.xlsx")
    return StreamingResponse(io.BytesIO(content),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{fname}"})


# ── 제출 (팀장이 팀 주간보고서에서 본다, routers/team.py) ─────────────
def _core(rows) -> list:
    """제출 후 바뀌었는지 비교할 내용 (비고는 뺀다. 지원요약·파트·작업자는 직접 고친 값이 반영된 것)."""
    return [(r["date"], r.get("end", ""), r["site"], r["summary"], r.get("parts") or [], r["workers"], r["counts"]) for r in rows]

def _apply_remarks(data: dict, remarks: Optional[dict]):
    for row in data["rows"]:
        if remarks and row["key"] in remarks:
            row["remark"] = str(remarks[row["key"]] or "")
    return data

def _sub_dict(sub, cur=None):
    if not sub:
        return {"submitted": False}
    snap = json.loads(sub.data or "{}")
    return {"submitted": True, "submitted_at": sub.submitted_at,
            "changed": cur is not None and _core(cur["rows"]) != _core(snap.get("rows", []))}

@router.get("/weekly/submission")
def weekly_submission(eng_id: str, start: Optional[str] = None, db: Session = Depends(get_db)):
    """이 주 제출 상태 + 제출 뒤 포털 내용(일정·제목 등)이 바뀌었는지."""
    cur = _weekly_full(eng_id, start, db)          # 직접 고친 칸을 반영한 지금 내용과 비교
    sub = db.query(WeeklySubmission).filter(WeeklySubmission.engineer_id == eng_id,
                                            WeeklySubmission.week_start == cur["start"]).first()
    return _sub_dict(sub, cur)

@router.post("/weekly/submit")
def weekly_submit(eng_id: str, body: WeeklyExportIn, db: Session = Depends(get_db)):
    """화면의 지금 내용(비고·특이사항·확정사항 포함)을 그 주 보고서로 제출한다. 다시 제출하면 덮어쓴다."""
    data = _weekly_full(eng_id, body.start, db, body)
    snap = {k: data[k] for k in ("start", "end", "title", "rows", "totals", "total")}
    snap["rows"] = [{k: v for k, v in r.items() if k != "auto"} for r in snap["rows"]]   # 자동 내용 사본은 화면용
    sub = db.query(WeeklySubmission).filter(WeeklySubmission.engineer_id == eng_id,
                                            WeeklySubmission.week_start == data["start"]).first()
    if not sub:
        sub = WeeklySubmission(id=str(uuid.uuid4()), engineer_id=eng_id, week_start=data["start"])
        db.add(sub)
    sub.data = json.dumps(snap, ensure_ascii=False)
    sub.notes = data["notes"] if body.notes is None else body.notes
    sub.confirmed = data["confirmed"] if body.confirmed is None else body.confirmed
    sub.submitted_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    db.commit()
    return _sub_dict(sub, data)

@router.delete("/weekly/submission")
def weekly_unsubmit(eng_id: str, start: Optional[str] = None, db: Session = Depends(get_db)):
    mon, _ = _week(start)
    db.query(WeeklySubmission).filter(WeeklySubmission.engineer_id == eng_id,
                                      WeeklySubmission.week_start == mon.isoformat()).delete()
    db.commit()
    return {"ok": True}
