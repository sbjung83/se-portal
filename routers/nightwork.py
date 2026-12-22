"""야간·휴일 지원 보고서 (결재 문서 탭) — 입력 창에서 '야간·휴일'을 체크한 점검·기술지원·장애를 달마다 모아
서버의 양식(`data/doc_templates/night_work.xlsx`)에 채워 내려준다.

양식(시트 1장, 38줄):
  A2       'YYYY년 M월 야간 및 휴일 업무 지원 보고서'
  A4       '<지원 일정 : YYYY년 MM월 01일 ~ MM월 말일>\\n작성일 : YYYY년 MM월 DD일'   (J4~L5 결재란은 그대로)
  9~46행   A 순번(양식 값) / B 지원일시 'M월 D일' / C 요일 / D 고객사 / E(E:H 병합) 지원 내용 / I 지원 시간 'HH:MM ~ HH:MM'
           / J 총 지원 시간 'N시간' / K 지원 엔지니어 / L 담당영업
  A48      비고 (A48:L54 병합)
줄 = entries.night 인 입력(날짜 = entries.day, 장애처리만 한 건은 발생일). 지원 내용·담당영업은 보고서 화면에서 고치면 그 입력에 저장.
체크하지 않았지만 주말·공휴일(holidays_kr)·야간(시작 시각 18시 이후 또는 6시 전)인 입력은 'suggest' 로 알려 주고 [넣기]로 체크한다.

제출(사용자 결정 2026-12-22): 주간보고서처럼 [제출]하면 그 달 내용의 사본(night_submissions)이 팀장 화면(routers/team.py)으로 간다.
달마다 보고하므로 마감은 그 달 말일 — 말일까지 제출하지 않은 엔지니어는 다음 달 1일 00시에 자동 제출(app.py _night_loop
→ auto_submit_due, AUTO_FROM 달부터). 마감 뒤에도 다시 제출할 수 있고(덮어씀) 팀장 화면에 '마감 후 제출'로 보인다.
"""
import io
import json
import os
import uuid
import zipfile
from calendar import monthrange
from datetime import date, datetime, timedelta
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import doc_fill
import holidays_kr
from database import Engineer, Entry, NightReport, NightSubmission, get_db, site_label

router = APIRouter(prefix="/api/engineers/{eng_id}/nightwork", tags=["nightwork"])

TEMPLATE_PATH = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "doc_templates", "night_work.xlsx"))
FIRST_ROW, LAST_ROW = 9, 46
WD = "월화수목금토일"
NIGHT_FROM, NIGHT_UNTIL = "18:00", "06:00"          # 시작 시각이 이 범위면 '야간' 후보
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
AUTO_FROM = "2026-12"        # 자동 제출을 하는 첫 달 (기능을 넣기 전 달을 한꺼번에 자동 제출하지 않게)


def _ym(month: Optional[str]) -> str:
    m = (month or date.today().isoformat())[:7]
    try:
        date.fromisoformat(m + "-01")
    except ValueError:
        raise HTTPException(400, detail="달 형식이 올바르지 않습니다 (YYYY-MM)")
    return m


def hours(t_from: str, t_to: str) -> Optional[float]:
    """'18:00','02:00' → 8.0 (끝이 시작보다 이르거나 같으면 다음 날). 둘 중 하나라도 없으면 None."""
    if not (t_from and t_to):
        return None
    a = int(t_from[:2]) * 60 + int(t_from[3:5])
    b = int(t_to[:2]) * 60 + int(t_to[3:5])
    if b <= a:
        b += 24 * 60
    return round((b - a) / 60, 2)


def hours_text(h: Optional[float]) -> str:
    """8.0 → '8시간', 8.5 → '8.5시간', 1.25 → '1.25시간'."""
    if h is None:
        return ""
    return f"{int(h)}시간" if h == int(h) else f"{h:g}시간"


def fill_times(e) -> None:
    """비어 있는 지원 시간만 실제 기록으로 채운다 (짐작해서 넣지 않음 — 결재 문서라 사실만):
    시작 = 장애 발생 시각 → 일정 시간, 끝 = 장애 복구 시각(시작부터 24시간 안일 때만 — 넘으면 시간 계산이 틀어짐)."""
    occ = e.occurred_at or "" if e.inc_id else ""
    rec = e.recovered_at or "" if e.inc_id else ""
    if not e.night_from:
        e.night_from = occ[11:16] if occ[10:11] == "T" else (e.time or "")[:5]
    if not e.night_to and e.night_from and rec[10:11] == "T":
        start = occ if occ[10:11] == "T" else f"{e.day}T{e.night_from}"
        try:
            gap = datetime.fromisoformat(rec[:16]) - datetime.fromisoformat(start[:16])
        except ValueError:
            return
        if timedelta(0) < gap <= timedelta(hours=24) and start[11:16] == e.night_from:
            e.night_to = rec[11:16]


def why_night(e) -> str:
    """주말·공휴일·야간 시작이면 그 이유, 아니면 '' (체크 안 한 입력을 후보로 알려 줄 때)."""
    kind = holidays_kr.day_kind(e.day)
    if kind:
        return kind
    t = (e.time or "")[:5]
    if t and (t >= NIGHT_FROM or t < NIGHT_UNTIL):
        return f"야간 {t} 시작"
    return ""


def _kind(e) -> str:
    out = (["점검"] if e.is_check else []) + [t for t in (e.support or "").split(",") if t]
    if e.has_plan and not e.is_check and not out:
        out.append("기술지원")
    if e.inc_id:
        out.append("장애처리")
    return "·".join(out) or "기술지원"


def _workers(e, eng_name: str) -> str:
    names = []
    for v in (e.worker, e.inc_worker):
        for w in (v or "").replace("/", ",").split(","):
            w = w.strip()
            if w and w not in names:
                names.append(w)
    return ", ".join(names) or eng_name


def _row(e, eng_name: str) -> dict:
    h = hours(e.night_from or "", e.night_to or "")
    return {"id": e.id, "day": e.day, "weekday": WD[date.fromisoformat(e.day).weekday()] if e.day else "",
            "day_kind": holidays_kr.day_kind(e.day), "customer": site_label(e), "title": e.title or "",
            "kind": _kind(e), "content": e.night_content or "", "from": e.night_from or "", "to": e.night_to or "",
            "hours": h, "hours_text": hours_text(h), "workers": _workers(e, eng_name), "sales": e.night_sales or "",
            "status": e.status}


def _state(eng_id: str, ym: str, db: Session) -> dict:
    eng = db.query(Engineer).filter(Engineer.id == eng_id).first()
    if not eng:
        raise HTTPException(404, detail="엔지니어 정보를 찾을 수 없습니다")
    items = (db.query(Entry).filter(Entry.engineer_id == eng_id, Entry.day.startswith(ym))
             .order_by(Entry.day, Entry.time).all())
    rows = [_row(e, eng.name) for e in items if e.night]
    suggest = []
    for e in items:
        if not e.night and (why := why_night(e)):
            suggest.append({"id": e.id, "day": e.day, "weekday": WD[date.fromisoformat(e.day).weekday()],
                            "customer": site_label(e), "title": e.title or "", "kind": _kind(e), "why": why})
    rep = db.query(NightReport).filter(NightReport.engineer_id == eng_id, NightReport.month == ym).first()
    total = sum(r["hours"] or 0 for r in rows)
    return {"month": ym, "name": eng.name, "rows": rows, "suggest": suggest,
            "written": rep.written if rep else "", "remark": rep.remark if rep else "",
            "total_hours": round(total, 2), "no_time": sum(1 for r in rows if r["hours"] is None),
            "holidays": holidays_kr.month_holidays(ym), "max_rows": LAST_ROW - FIRST_ROW + 1,
            "has_template": os.path.isfile(TEMPLATE_PATH)}


def deadline(ym: str) -> date:
    """제출 마감 = 그 달 말일."""
    y, m = int(ym[:4]), int(ym[5:7])
    return date(y, m, monthrange(y, m)[1])


def _core(rows: list, remark: str) -> list:
    """제출 뒤 바뀌었는지 비교할 내용 (보고서에 들어가는 칸만)."""
    return [[r["day"], r["customer"], r["content"] or r["title"], r["from"], r["to"], r["workers"], r["sales"]]
            for r in rows] + [[(remark or "").rstrip()]]


def _sub(db, eng_id: str, ym: str):
    return db.query(NightSubmission).filter(NightSubmission.engineer_id == eng_id, NightSubmission.month == ym).first()


def sub_info(sub, st: Optional[dict] = None) -> dict:
    """제출 상태: submitted·submitted_at·auto·late(마감 뒤 직접 제출)·changed(제출 뒤 포털 내용이 바뀜)."""
    if not sub:
        return {"submitted": False, "submitted_at": "", "auto": False, "late": False, "changed": False}
    snap = json.loads(sub.data or "{}")
    late = not sub.auto and sub.submitted_at[:10] > deadline(sub.month).isoformat()
    changed = st is not None and _core(st["rows"], st["remark"]) != _core(snap.get("rows", []), snap.get("remark", ""))
    return {"submitted": True, "submitted_at": sub.submitted_at, "auto": bool(sub.auto), "late": late, "changed": changed}


def submit(db, eng_id: str, ym: str, auto: bool = False, now: Optional[datetime] = None) -> dict:
    """지금 내용으로 제출(다시 제출하면 덮어씀). 작성일이 비면 자동 제출은 말일, 직접 제출은 제출한 날."""
    now = now or datetime.now()
    st = _state(eng_id, ym, db)
    written = st["written"] or (deadline(ym) if auto else now.date()).isoformat()
    snap = {k: st[k] for k in ("month", "name", "rows", "total_hours", "no_time", "remark")}
    snap["written"] = written
    vals = {"data": json.dumps(snap, ensure_ascii=False), "submitted_at": now.strftime("%Y-%m-%d %H:%M"), "auto": auto}
    sub = _sub(db, eng_id, ym)
    if not sub:
        sub = NightSubmission(id=str(uuid.uuid4()), engineer_id=eng_id, month=ym, **vals)
        db.add(sub)
        try:
            db.commit()
            return sub_info(sub, st)
        except IntegrityError:
            # 같은 순간 다른 제출(직접/자동)이 먼저 넣음 — 유일 인덱스(0026)에 막힘 → 그 줄을 덮어씀
            db.rollback()
            sub = _sub(db, eng_id, ym)
            if auto:                    # 자동 제출이 진 경우: 사람이 방금 낸 것을 자동 사본으로 덮지 않는다
                return sub_info(sub, st)
    for k, v in vals.items():
        setattr(sub, k, v)
    db.commit()
    return sub_info(sub, st)


def auto_submit_due(now: Optional[datetime] = None) -> list:
    """다음 달 1일 00시부터: 지난달을 제출하지 않은 엔지니어(사용 중인 계정)를 자동 제출. 제출한 이름 목록을 돌려준다.
    서버가 꺼져 있었으면 켜진 뒤 처음 돌 때 한다(지난달 한 달만 — 더 옛날 달은 건드리지 않음)."""
    from database import SessionLocal
    from routers.team import _members
    now = now or datetime.now()
    first = now.date().replace(day=1)
    ym = (first - timedelta(days=1)).strftime("%Y-%m")
    if ym < AUTO_FROM:
        return []
    db = SessionLocal()
    try:
        done, failed, first_err = [], [], None
        for m in _members(db):
            if _sub(db, m["id"], ym):
                continue
            try:
                submit(db, m["id"], ym, auto=True, now=now)
                done.append(f"{m['name']} {ym}")
            except Exception as e:      # 한 사람이 실패해도 뒷사람은 제출 — 실패는 아래에서 모아 올림
                db.rollback()
                failed.append(f"{m['name']}: {type(e).__name__}: {e}")
                first_err = first_err or e
        if failed:
            # 주기 작업 로그(_bg)에 남김 — 같은 실패가 이어지면 처음 한 번만 (성공한 사람은 다음 분부터 빠지므로 글이 같아짐)
            raise RuntimeError(f"야간·휴일 자동 제출 {ym} 실패 {len(failed)}명 — " + " / ".join(failed)
                               + (f" (이번에 제출: {', '.join(done)})" if done else "")) from first_err
        return done
    finally:
        db.close()


@router.get("")
def get_month(eng_id: str, month: Optional[str] = None, db: Session = Depends(get_db)):
    ym = _ym(month)
    st = _state(eng_id, ym, db)
    st["submission"] = sub_info(_sub(db, eng_id, ym), st)
    st["deadline"] = deadline(ym).isoformat()
    st["auto_on"] = ym >= AUTO_FROM
    return st


class SubmitIn(BaseModel):
    month: str


@router.post("/submit")
def post_submit(eng_id: str, data: SubmitIn, db: Session = Depends(get_db)):
    """팀장에게 제출 (다시 누르면 지금 내용으로 덮어씀)."""
    return submit(db, eng_id, _ym(data.month))


@router.get("/holidays")
def get_holidays(eng_id: str, year: Optional[str] = None):
    """입력 창이 날짜 옆에 '공휴일(이름)'을 알려 줄 때 쓴다."""
    y = (year or str(date.today().year))[:4]
    return {d: n for d, n in holidays_kr.HOLIDAYS.items() if d.startswith(y)}


def _entry(db, eng_id: str, entry_id: str) -> Entry:
    e = db.query(Entry).filter(Entry.engineer_id == eng_id, Entry.id == entry_id).first()
    if not e:
        raise HTTPException(404, detail="입력을 찾을 수 없습니다")
    return e


class RowIn(BaseModel):
    night: Optional[bool] = None       # False = 보고서에서 뺌, True = 넣기(후보에서)
    content: Optional[str] = None
    sales: Optional[str] = None
    t_from: Optional[str] = None
    t_to: Optional[str] = None


@router.patch("/rows/{entry_id}")
def patch_row(eng_id: str, entry_id: str, data: RowIn, db: Session = Depends(get_db)):
    from routers.entries import _hhmm
    e = _entry(db, eng_id, entry_id)
    if data.night is not None:
        e.night = data.night
        if e.night:                    # 후보에서 [넣기]: 일정 시간·장애 발생/복구 시각으로 빈 지원 시간 채움
            fill_times(e)
    if data.content is not None:
        e.night_content = data.content.strip()
    if data.sales is not None:
        e.night_sales = data.sales.strip()
    if data.t_from is not None:
        e.night_from = _hhmm(data.t_from, "지원 시작 시간")
    if data.t_to is not None:
        e.night_to = _hhmm(data.t_to, "지원 끝 시간")
    db.commit()
    return _row(e, db.get(Engineer, eng_id).name)


class ReportIn(BaseModel):
    month: str
    written: Optional[str] = None
    remark: Optional[str] = None


@router.put("/report")
def put_report(eng_id: str, data: ReportIn, db: Session = Depends(get_db)):
    ym = _ym(data.month)
    rep = db.query(NightReport).filter(NightReport.engineer_id == eng_id, NightReport.month == ym).first()
    if not rep:
        rep = NightReport(id=str(uuid.uuid4()), engineer_id=eng_id, month=ym, written="", remark="")
        db.add(rep)
    if data.written is not None:
        if data.written:
            try:
                date.fromisoformat(data.written)
            except ValueError:
                raise HTTPException(400, detail="작성일 형식이 올바르지 않습니다 (YYYY-MM-DD)")
        rep.written = data.written
    if data.remark is not None:
        rep.remark = data.remark.rstrip()
    db.commit()
    return {"ok": True}


def _content_text(r: dict) -> str:
    """지원 내용 칸: 줄마다 ' - ' (양식 예시와 같은 모양). 비면 제목."""
    lines = [l.strip().lstrip("-•·").strip() for l in (r["content"] or r["title"]).splitlines()]
    return "\n".join(" - " + l for l in lines if l)


def build_edits(st: dict, sheet: str, today: Optional[date] = None) -> dict:
    ym = st["month"]
    y, m = int(ym[:4]), int(ym[5:7])
    last = monthrange(y, m)[1]
    w = date.fromisoformat(st["written"]) if st["written"] else (today or date.today())
    edits = {f"{sheet}!A2": f"{y}년 {m}월 야간 및 휴일 업무 지원 보고서",
             f"{sheet}!A4": f"<지원 일정 : {y}년 {m:02d}월 01일 ~ {m:02d}월 {last:02d}일>\n작성일 : {w.year}년 {w.month:02d}월 {w.day:02d}일",
             f"{sheet}!A48": st["remark"] or ""}
    for row in range(FIRST_ROW, LAST_ROW + 1):                 # 양식에 예시로 적혀 있던 줄을 지운다 (순번 A 는 양식 값)
        for col in "BCDEIJKL":
            edits[f"{sheet}!{col}{row}"] = ""
    for i, r in enumerate(st["rows"]):
        row, d = FIRST_ROW + i, date.fromisoformat(r["day"])
        vals = {"B": f"{d.month}월 {d.day}일", "C": WD[d.weekday()] + "요일", "D": r["customer"], "E": _content_text(r),
                "I": f"{r['from']} ~ {r['to']}" if r["from"] and r["to"] else (r["from"] or ""),
                "J": r["hours_text"], "K": r["workers"], "L": r["sales"]}
        for col, v in vals.items():
            edits[f"{sheet}!{col}{row}"] = v
    return edits


@router.get("/download")
def download(eng_id: str, month: Optional[str] = None, db: Session = Depends(get_db)):
    return xlsx_response(_state(eng_id, _ym(month), db))


def xlsx_response(st: dict) -> StreamingResponse:
    """st(_state 결과 또는 제출 사본: month·name·rows·written·remark)를 양식에 채워 내려준다 — 팀장 화면도 쓴다."""
    if not os.path.isfile(TEMPLATE_PATH):
        raise HTTPException(404, detail="야간·휴일 지원 보고서 양식이 서버에 없습니다 (data/doc_templates/night_work.xlsx)")
    max_rows = LAST_ROW - FIRST_ROW + 1
    if len(st["rows"]) > max_rows:
        raise HTTPException(400, detail=f"양식에는 {max_rows}줄까지만 들어갑니다 (지금 {len(st['rows'])}줄)")
    with open(TEMPLATE_PATH, "rb") as f:
        template = f.read()
    try:
        sheet = next(iter(doc_fill._sheet_parts(zipfile.ZipFile(io.BytesIO(template)))))
        out = doc_fill.xlsx_view_top(doc_fill.apply(template, "xlsx", build_edits(st, sheet)))   # 엑셀이 9행부터 보이게
    except (doc_fill.TemplateError, StopIteration, zipfile.BadZipFile) as e:
        raise HTTPException(400, detail=f"양식을 읽지 못했습니다 ({e})")
    ym = st["month"]
    filename = f"{ym[:4]}년{int(ym[5:7])}월_야간 및 휴일 업무 지원보고서_{st['name']}.xlsx"
    return StreamingResponse(io.BytesIO(out), media_type=XLSX_MIME,
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})
