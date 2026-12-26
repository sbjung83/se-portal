"""점검·기술지원·장애처리 공통 입력 창의 저장 API. 입력 1건 = entries 1줄 (database.Entry).

구분(types)은 여러 개 고를 수 있다: 점검 / 기술지원 / 장애처리 / 납품 / 유선원격 / 이전 / 실사 / 기타. 퍼콜(percall)은 구분과 따로 붙는 표시
 - '점검'이 들어 있으면 is_check, 함께 고른 지원 구분은 support. 작업자·세부 작업계획이 있으면 has_plan.
 - '점검'이 없으면 기술지원 입력(id 'wp-…', 구분은 support 에 쉼표로).
 - '장애처리'가 들어 있으면 장애 보고서 칸(inc_*)을 채운다. 장애처리만 고르면 id = 장애 id.
   체크를 풀고 저장하면 보고서 칸을 비운다.
 - 구분이 바뀌어 점검 ↔ 기술지원 ↔ 장애처리만 사이를 오가면 예전처럼 id 가 바뀐다(화면이 'wp-' 로 기술지원을 구분하고,
   목록·캘린더가 그 id 를 쓰므로). 구글 캘린더 연결도 새 id 로 옮긴다.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import (get_db, Site, Schedule, WorkPlan, CalendarEvent, Incident, Device, Engineer, Entry,
                      get_device_ids, set_device_ids, entry_of, rekey, set_site_name, PLAN_COLS)
from database import _clear_incident, _split_when
from routers.incidents import PartIn, clean_parts, load_parts
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
import re
import uuid

router = APIRouter(prefix="/api/engineers/{eng_id}/entries", tags=["entries"])

CHECK = "점검"
SUPPORT_TYPES = ("기술지원", "납품", "유선원격", "이전", "실사", "기타")
INCIDENT = "장애처리"
ALL_TYPES = (CHECK,) + SUPPORT_TYPES + (INCIDENT,)
INC_SEVERITIES = ("긴급", "높음", "보통", "낮음")
INC_STATUSES = ("접수", "처리중", "완료")
INC_TEXT_FIELDS = ("symptom", "cause", "action", "prevention")
SCHED_TYPES = ("월간", "분기", "특별")
STATUSES = ("예정", "완료")
PLAN_FIELDS = ("worker", "reviewer", "impact", "prerequisites", "mop_content", "verification", "rollback_plan", "plan_mode")
PLAN_MODES = ("", "doc")        # 세부 작업계획: "" = 칸에 직접 입력, "doc" = 정리한 문서 첨부(이슈 문서와 같은 entry_files, kind=mop)


def split_types(value) -> list:
    """'기술지원,납품' → ['기술지원', '납품'] (정해진 순서, 모르는 값 제외)"""
    got = {t.strip() for t in str(value or "").split(",")}
    return [t for t in SUPPORT_TYPES if t in got]


class EntryIn(BaseModel):
    types: List[str]
    title: str
    day: str                              # "YYYY-MM-DD"
    end_date: Optional[str] = None        # 여러 날 일정의 마지막 날 "YYYY-MM-DD" (""=하루, None=기존 값 유지)
    time: Optional[str] = ""              # "HH:MM" (선택)
    site_id: Optional[str] = ""
    site_name: Optional[str] = ""         # 사이트로 등록되지 않은 고객사 이름 (기술지원, 또는 동행 점검)
    lead: Optional[str] = ""              # 동행·대신 점검: 주 담당 엔지니어 이름 (점검인데 내 사이트가 아니고 퍼콜도 아닐 때 필수)
    percall: Optional[bool] = None        # 퍼콜(건당 유상). None = 기존 값 유지
    night: Optional[bool] = None          # 야간·휴일 지원(결재 문서 보고서에 들어감). None = 기존 값 유지
    night_from: Optional[str] = None      # 지원 시간 시작 "HH:MM" (None = 유지)
    night_to: Optional[str] = None        # 지원 시간 끝 "HH:MM" (시작보다 이르면 다음 날)
    sched_type: Optional[str] = "월간"
    status: Optional[str] = "예정"
    memo: Optional[str] = ""              # 점검: 메모 / 기술지원: 작업 목적
    worker: Optional[str] = ""
    reviewer: Optional[str] = ""
    impact: Optional[str] = ""
    prerequisites: Optional[str] = ""
    mop_content: Optional[str] = ""
    verification: Optional[str] = ""
    rollback_plan: Optional[str] = ""
    plan_mode: Optional[str] = ""         # "" = 직접 입력 / "doc" = 문서 첨부
    # 장애처리 보고서 ('장애처리'를 체크했을 때만 쓴다)
    inc_title: Optional[str] = ""         # 장애명 (비우면 제목과 같게)
    inc_device: Optional[str] = ""
    inc_severity: Optional[str] = "보통"
    inc_status: Optional[str] = "접수"
    inc_occurred_at: Optional[str] = ""   # "YYYY-MM-DDTHH:MM" (비우면 일정의 날짜·시간)
    inc_recovered_at: Optional[str] = ""
    symptom: Optional[str] = ""
    cause: Optional[str] = ""
    action: Optional[str] = ""
    prevention: Optional[str] = ""
    inc_parts: Optional[List[PartIn]] = None   # 사용(교체) 파트
    device_ids: Optional[List[str]] = None     # 대상 장비 (그 사이트의 장비 id). None = 기존 값 유지


def _sites(db, eng_id):
    return db.query(Site).filter(Site.engineer_id == eng_id).all()


def _inc_fields(inc) -> dict:
    d = {"inc_id": inc.id if inc else "", "inc_title": (inc.title if inc else "") or "",
         "inc_device": (inc.device if inc else "") or "", "inc_severity": (inc.severity if inc else "") or "보통",
         "inc_status": (inc.status if inc else "") or "접수", "inc_occurred_at": (inc.occurred_at if inc else "") or "",
         "inc_recovered_at": (inc.recovered_at if inc else "") or "",
         "inc_parts": load_parts(inc.parts) if inc else []}
    for f in INC_TEXT_FIELDS:
        d[f] = (getattr(inc, f) if inc else "") or ""
    return d


def _from_incident(i: Incident, sites):
    """장애처리만 한 건 — 제목·날짜·사이트·작업자를 장애 기록에서 가져온다."""
    site = next((s for s in sites if s.name == (i.site or "")), None)
    occ = i.occurred_at or ""
    d = {"id": i.id, "kind": "incident", "types": [INCIDENT], "title": i.title, "day": occ[:10], "time": occ[11:16],
         "site_id": site.id if site else "", "site_name": i.site or "", "sched_type": "월간", "status": "예정",
         "memo": "", "has_plan": False, "worker": i.worker or ""}
    for f in PLAN_FIELDS:
        d.setdefault(f, "")
    d.update(_inc_fields(i))
    return d


def _from_schedule(s: Schedule, plan, site_names: dict):
    wd = (plan.work_date if plan else "") or ""
    d = {"id": s.id, "kind": "schedule", "types": [CHECK] + split_types(s.extra_types),
         "title": s.title, "day": (s.sched_date or "")[:10], "time": wd[11:16] if wd[:10] == (s.sched_date or "")[:10] else "",
         "end_date": s.end_date or "",
         "site_id": s.site_id or "", "site_name": s.place, "lead": s.lead or "", "lead_kind": s.lead_kind, "sched_type": s.sched_type or "월간",
         "status": s.status or "예정", "memo": s.memo or "", "has_plan": bool(plan)}
    for f in PLAN_FIELDS:
        d[f] = (getattr(plan, f) if plan else "") or ""
    return d


def _from_workplan(p: WorkPlan, sites):
    site = next((s for s in sites if s.name == (p.site or "")), None)
    d = {"id": p.id, "kind": "workplan", "types": split_types(p.support_type) or ["기술지원"],
         "title": p.title, "day": (p.work_date or "")[:10], "time": (p.work_date or "")[11:16], "end_date": p.end_date or "",
         "site_id": site.id if site else "", "site_name": p.site or "", "sched_type": "월간",
         "status": p.status if p.status in STATUSES else "예정", "memo": p.purpose or "", "has_plan": True}
    for f in PLAN_FIELDS:
        d[f] = getattr(p, f) or ""
    return d


def _find(db, eng_id, entry_id):
    """(점검 일정, 기술지원/연동 레코드, 장애 기록) 보기 — 모두 같은 입력 한 줄. entry_id 는 입력 id 또는 장애 id."""
    e = entry_of(db, eng_id, entry_id)
    if e is None:
        return None, None, None
    return (Schedule(e) if e.is_check else None, WorkPlan(e) if e.has_plan else None,
            Incident(e) if e.inc_id else None)


@router.get("/companions")
def companions(eng_id: str, year: Optional[int] = None, db: Session = Depends(get_db)):
    """본인 '전체 이력'에 함께 넣을 동행 기록 — 다른 엔지니어가 등록했지만 나도 함께 간 것 (보기 전용)."""
    from routers.team import companion_records, _hist_year
    return companion_records(db, eng_id, _hist_year(year))


@router.get("/{entry_id}")
def get_entry(eng_id: str, entry_id: str, db: Session = Depends(get_db)):
    sch, plan, inc = _find(db, eng_id, entry_id)
    sites = _sites(db, eng_id)
    if sch:
        d = _from_schedule(sch, plan, {s.id: s.name for s in sites})
    elif plan:
        d = _from_workplan(plan, sites)
    elif inc:
        d = _from_incident(inc, sites)
        d["device_ids"] = get_device_ids(db, inc)
        d["percall"] = bool(inc.e.percall)
        d["need_review"] = _need_review(db, eng_id, [inc.id])
        d.update(_night_fields(inc.e))
        return d
    else:
        raise HTTPException(404, detail="일정을 찾을 수 없습니다")
    d.update(_inc_fields(inc))
    if inc:
        d["types"].append(INCIDENT)
    d["percall"] = bool((sch or plan).e.percall)
    d.update(_night_fields((sch or plan).e))
    d["device_ids"] = get_device_ids(db, sch or plan) or get_device_ids(db, inc)
    d["need_review"] = _need_review(db, eng_id, [(sch or plan).id] + ([inc.id] if inc else []))
    return d


def _night_fields(e) -> dict:
    return {"night": bool(e.night), "night_from": e.night_from or "", "night_to": e.night_to or ""}


_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

def _hhmm(v: str, what: str) -> str:
    v = (v or "").strip()
    if v and not _HHMM.match(v):
        raise HTTPException(400, detail=f"{what}은 HH:MM 형식이어야 합니다")
    return v


def _need_review(db, eng_id, ids) -> bool:
    """구글 캘린더에서 가져와 아직 확인(저장)하지 않은 건인지 — routers/gcal.py 의 need_review."""
    return db.query(CalendarEvent).filter(CalendarEvent.engineer_id == eng_id, CalendarEvent.target_id.in_(ids),
                                          CalendarEvent.need_review == True).first() is not None  # noqa: E712


def _save(db, eng_id: str, data: EntryIn, entry_id: Optional[str]):
    types = [t for t in ALL_TYPES if t in set(data.types or [])]
    if not types:
        raise HTTPException(400, detail="구분을 하나 이상 골라주세요 (점검 / 기술지원 / 장애처리 / 납품 / 유선원격 / 이전 / 실사 / 기타)")
    title = (data.title or "").strip()
    if not title:
        raise HTTPException(400, detail="제목을 입력해주세요")
    try:
        day = datetime.strptime((data.day or "")[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, detail="날짜를 입력해주세요")
    tm = (data.time or "").strip()[:5]
    if tm:
        try:
            datetime.strptime(tm, "%H:%M")
        except ValueError:
            raise HTTPException(400, detail="시간 형식이 올바르지 않습니다 (HH:MM)")
    when = f"{day}T{tm}" if tm else day
    end_in = None if data.end_date is None else (data.end_date or "").strip()[:10]
    if end_in:
        try:
            datetime.strptime(end_in, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(400, detail="종료일 형식이 올바르지 않습니다")
        if end_in < day:
            raise HTTPException(400, detail="종료일이 날짜보다 빠릅니다")
    status = data.status or "예정"
    if status not in STATUSES:
        raise HTTPException(400, detail="상태 값이 올바르지 않습니다 (예정 / 완료)")
    sched_type = data.sched_type or "월간"
    if sched_type not in SCHED_TYPES:
        raise HTTPException(400, detail="점검 유형이 올바르지 않습니다 (월간 / 분기 / 특별)")
    site = None
    if data.site_id:
        site = db.query(Site).filter(Site.id == data.site_id, Site.engineer_id == eng_id).first()
        if not site:
            raise HTTPException(404, detail="사이트를 찾을 수 없습니다")
    is_check = CHECK in types
    has_inc = INCIDENT in types
    supports = [t for t in types if t in SUPPORT_TYPES]
    inc_only = has_inc and not is_check and not supports
    if has_inc:
        # 상태는 하나: 장애 처리 상태(접수/처리중/완료)를 따르고, 일정 쪽은 완료면 '완료' 아니면 '예정'
        status = "완료" if (data.inc_status or "접수") == "완료" else "예정"
        if (data.inc_severity or "보통") not in INC_SEVERITIES:
            raise HTTPException(400, detail="장애 등급이 올바르지 않습니다 (긴급 / 높음 / 보통 / 낮음)")
        if (data.inc_status or "접수") not in INC_STATUSES:
            raise HTTPException(400, detail="장애 처리 상태가 올바르지 않습니다 (접수 / 처리중 / 완료)")
        occurred = (data.inc_occurred_at or "").strip()[:16] or when
        recovered = (data.inc_recovered_at or "").strip()[:16]
        try:
            datetime.fromisoformat(occurred)
            if recovered:
                datetime.fromisoformat(recovered)
        except ValueError:
            raise HTTPException(400, detail="장애 발생/복구 일시 형식이 올바르지 않습니다")
        if recovered and recovered < occurred:
            raise HTTPException(400, detail="복구 일시가 발생 일시보다 빠릅니다")
    site_name = site.name if site else (data.site_name or "").strip()
    lead = "" if site else (data.lead or "").strip()[:40]
    if is_check and not site and not site_name:
        raise HTTPException(400, detail="점검은 사이트를 고르거나 고객사 이름을 적어야 합니다")
    plan_vals = {f: getattr(data, f) or "" for f in PLAN_FIELDS}
    if plan_vals["plan_mode"] not in PLAN_MODES:
        raise HTTPException(400, detail="세부 작업계획 작성 방식이 올바르지 않습니다 (직접 입력 / 문서 첨부)")
    # 작업자를 비워 두면 본인 이름 (점검은 작업자를 연동 레코드에 두므로 이것으로 레코드도 늘 생긴다)
    if not plan_vals["worker"].strip():
        me = db.query(Engineer).filter(Engineer.id == eng_id).first()
        plan_vals["worker"] = me.name if me else ""
    has_plan_vals = any(v for f, v in plan_vals.items() if not (f == "impact" and v == "없음"))

    old_sch, old_plan, old_inc = _find(db, eng_id, entry_id) if entry_id else (None, None, None)
    if entry_id and not old_sch and not old_plan and not old_inc:
        raise HTTPException(404, detail="일정을 찾을 수 없습니다")
    e = next((o.e for o in (old_sch, old_plan, old_inc) if o is not None), None)
    base_id = old_sch.id if old_sch else (old_plan.id if old_plan else None)     # 고치기 전 일정 id
    old_inc_id = old_inc.id if old_inc is not None else None

    # 대상 장비: 고른 사이트의 장비만. 안 보냈으면(None) 기존 값 유지, 사이트가 없으면 비움
    if data.device_ids is None:
        dev_ids = get_device_ids(db, e) if e is not None else []
    else:
        dev_ids = list(dict.fromkeys(x for x in data.device_ids if x))
    devs = db.query(Device).filter(Device.site_id == site.id, Device.id.in_(dev_ids)).all() if (site and dev_ids) else []
    dev_ids = [x for x in dev_ids if any(d.id == x for d in devs)]
    # 여러 날 일정의 마지막 날: 안 보냈으면 기존 값(점검 ↔ 기술지원으로 옮겨도 따라감), 날짜와 같거나 빠르면 하루짜리
    end = end_in if end_in is not None else ((e.end_date or "") if (old_sch or old_plan) else "")
    end = end if end and end > day else ""

    # id: 같은 구분(점검 / 기술지원 / 장애처리만)이면 그대로, 바뀌면 예전 규칙대로 새 id
    if is_check:
        new_id, kind = (e.id if old_sch else str(uuid.uuid4())), "schedule"
    elif inc_only:
        new_id, kind = (old_inc_id or str(uuid.uuid4())), "incident"
    else:
        new_id, kind = (e.id if (old_plan and not old_sch) else f"wp-{uuid.uuid4().hex[:8]}"), "workplan"
    if e is None:
        e = Entry(id=new_id, engineer_id=eng_id, inc_id="")
        db.add(e)
    else:
        rekey(db, e, new_id)

    e.title, e.status, e.is_check = title, status, is_check
    if site:
        e.site_id, e.customer = site.id, ""
    else:
        set_site_name(e, site_name)
    e.lead = lead if (is_check and not e.site_id) else ""     # 고객사 이름이 내 사이트와 같으면 내 점검
    if data.percall is not None:
        e.percall = bool(data.percall)
    if data.night is not None:
        e.night = bool(data.night)
    if data.night_from is not None:
        e.night_from = _hhmm(data.night_from, "지원 시작 시간")
    if data.night_to is not None:
        e.night_to = _hhmm(data.night_to, "지원 끝 시간")
    if is_check and not e.site_id and not e.lead and not e.percall:
        raise HTTPException(400, detail="내 사이트가 아닌 점검은 주 담당(동행·대신)을 적거나 '퍼콜'을 체크해야 합니다")
    if inc_only:                                         # 장애처리만: 날짜·시간 = 발생 일시, 일정 쪽 칸은 비움
        _split_when(e, occurred)
        e.sched_type, e.support, e.memo, e.end_date, e.has_plan = "월간", "", "", "", False
        for f in PLAN_COLS:
            setattr(e, f, "")
    else:
        e.day, e.time, e.end_date, e.memo = day, tm, end, data.memo or ""
        e.sched_type = sched_type if is_check else "월간"
        e.support = ",".join(supports)
        # 점검의 작업자·세부 작업계획(예전 연동 레코드): 이미 있었거나 쓸 내용·시간이 있으면 둔다
        e.has_plan = (not is_check) or bool(old_sch and old_plan) or has_plan_vals or bool(tm)
        for f, v in plan_vals.items():
            setattr(e, f, v if e.has_plan else "")
    set_device_ids(db, e, dev_ids)

    inc_id = ""
    if has_inc:                                          # 장애처리 보고서
        if not e.inc_id:
            e.inc_id = new_id if inc_only else str(uuid.uuid4())
            e.inc_created = datetime.now().strftime("%Y-%m-%d")
        e.inc_title = title if inc_only else ((data.inc_title or "").strip() or title)
        e.inc_worker, e.inc_device = plan_vals["worker"].strip(), (data.inc_device or "").strip()
        if not e.inc_device and devs:                    # 장애 장비 칸이 비었으면 고른 장비 이름으로
            e.inc_device = ", ".join(d.name for d in devs if d.id in dev_ids)
        e.inc_severity = data.inc_severity or "보통"
        e.inc_status = "처리중" if recovered and (data.inc_status or "접수") == "접수" else (data.inc_status or "접수")
        e.occurred_at, e.recovered_at = occurred, recovered
        for f in INC_TEXT_FIELDS:
            setattr(e, f, getattr(data, f) or "")
        if data.inc_parts is not None:                   # 안 보냈으면 기존 파트 기록 유지
            e.parts = clean_parts(data.inc_parts)
        inc_id = e.inc_id
    elif e.inc_id:                                       # 체크를 풀었으면 보고서를 지운다
        _clear_incident(e)

    # 공통 입력 창에서 저장 = 사용자가 내용을 확인한 것 → 구글 캘린더 동기화가 더는 내용을 덮어쓰지 않고, 주간보고서는 이 내용을 쓴다
    seen_ids = [x for x in (base_id, old_inc_id, new_id, inc_id) if x]
    for ev in db.query(CalendarEvent).filter(CalendarEvent.engineer_id == eng_id, CalendarEvent.target_id.in_(seen_ids)):
        ev.need_review = False
    old_target = base_id or old_inc_id                   # 구글 캘린더가 가리키던 레코드
    if old_target and new_id != old_target:              # 구글 캘린더 연결도 새 레코드로 옮긴다 (장애처리만 남기면 장애로)
        for ev in db.query(CalendarEvent).filter(CalendarEvent.engineer_id == eng_id, CalendarEvent.target_id == old_target):
            ev.target_id, ev.target_type = new_id, kind
            ev.kind = CHECK if is_check else INCIDENT if inc_only else "기술지원"
            ev.sub_type = sched_type if is_check else "" if inc_only else ",".join(supports)
            ev.site_id = site.id if site else ""
    if e.night:                       # 야간·휴일: 비운 지원 시간은 일정 시간·장애 발생/복구 시각으로 채움 (routers/nightwork.py)
        from routers.nightwork import fill_times
        fill_times(e)
    db.commit()
    return {"ok": True, "id": new_id, "kind": kind, "inc_id": inc_id}


@router.post("")
def create_entry(eng_id: str, data: EntryIn, db: Session = Depends(get_db)):
    return _save(db, eng_id, data, None)


@router.put("/{entry_id}")
def update_entry(eng_id: str, entry_id: str, data: EntryIn, db: Session = Depends(get_db)):
    return _save(db, eng_id, data, entry_id)
