from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db, Schedule, Site, WorkPlan, new_schedule, add_plan, remove
from routers.incidents import sync_entry_status
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime

router = APIRouter(prefix="/api/engineers/{eng_id}/schedules", tags=["schedules"])

SCHED_TYPES = ("월간", "분기", "특별")
SCHED_STATUSES = ("예정", "완료")

def _validate(db: Session, eng_id: str, site_id=None, title=None, sched_date=None, sched_type=None, status=None):
    """넘어온 값만 검사한다 (None은 건너뜀)."""
    if site_id is not None and not db.query(Site).filter(Site.id == site_id, Site.engineer_id == eng_id).first():
        raise HTTPException(404, detail="사이트를 찾을 수 없습니다")
    if title is not None and not title.strip():
        raise HTTPException(400, detail="제목을 입력해주세요")
    if sched_date is not None:
        try:
            datetime.strptime(sched_date[:10], "%Y-%m-%d")
        except ValueError:
            raise HTTPException(400, detail="점검일 형식이 올바르지 않습니다 (YYYY-MM-DD)")
    if sched_type is not None and sched_type not in SCHED_TYPES:
        raise HTTPException(400, detail=f"점검 유형이 올바르지 않습니다 ({' / '.join(SCHED_TYPES)})")
    if status is not None and status not in SCHED_STATUSES:
        raise HTTPException(400, detail=f"상태 값이 올바르지 않습니다 ({' / '.join(SCHED_STATUSES)})")

def _site_names(db: Session, eng_id: str) -> dict:
    return {s.id: s.name for s in db.query(Site).filter(Site.engineer_id == eng_id).all()}

def _sch_list(rows, db: Session, eng_id: str):
    names = _site_names(db, eng_id)      # 일정마다 사이트를 따로 조회하지 않도록 한 번에 읽음
    return [_sch_dict(r, db, names) for r in rows]

def _quarter(month: int) -> int:
    return (month - 1) // 3 + 1

def _quarter_months(q: int, year: int) -> list:
    start = (q - 1) * 3 + 1
    return [f"{year}-{str(m).zfill(2)}" for m in range(start, start + 3)]

@router.get("")
def list_schedules(
    eng_id: str,
    month:   Optional[str] = None,
    quarter: Optional[int] = None,
    year:    Optional[int] = None,
    db: Session = Depends(get_db)
):
    now   = datetime.now()
    yr    = year or now.year
    query = Schedule.query(db).filter(Schedule.engineer_id == eng_id)

    if quarter:
        months = _quarter_months(quarter, yr)
        query  = query.filter(
            Schedule.sched_date.startswith(months[0]) |
            Schedule.sched_date.startswith(months[1]) |
            Schedule.sched_date.startswith(months[2])
        )
    elif month:
        query = query.filter(Schedule.sched_date.startswith(month))
    else:
        ym    = now.strftime("%Y-%m")
        query = query.filter(Schedule.sched_date.startswith(ym))

    rows = query.order_by(Schedule.sched_date).all()
    return _sch_list(rows, db, eng_id)

@router.get("/history")
def list_schedule_history(eng_id: str, db: Session = Depends(get_db)):
    """완료된 점검 이력 반환"""
    rows = Schedule.query(db).filter(
        Schedule.engineer_id == eng_id,
        Schedule.status == "완료"
    ).order_by(Schedule.sched_date.desc()).all()
    return _sch_list(rows, db, eng_id)

@router.get("/all")
def list_all_schedules(eng_id: str, year: Optional[int] = None, db: Session = Depends(get_db)):
    """연도 전체 일정 반환 (점검 일정 관리 페이지용)"""
    yr    = str(year or datetime.now().year)
    rows  = Schedule.query(db).filter(
        Schedule.engineer_id == eng_id,
        Schedule.sched_date.startswith(yr)
    ).order_by(Schedule.sched_date).all()
    return _sch_list(rows, db, eng_id)

class ScheduleIn(BaseModel):
    site_id:    str
    title:      str
    sched_date: str
    sched_type: Optional[str] = "월간"
    status:     Optional[str] = "예정"
    memo:       Optional[str] = ""

@router.post("")
def create_schedule(eng_id: str, data: ScheduleIn, db: Session = Depends(get_db)):
    _validate(db, eng_id, data.site_id, data.title, data.sched_date, data.sched_type, data.status)
    sch = new_schedule(db, eng_id, **{**data.dict(), "title": data.title.strip()})
    db.commit()
    return _sch_dict(sch, db)

# ── 여러 일정 한 번에 등록 (지난 일정 복사) ─────────
class BulkItem(BaseModel):
    site_id:    str
    title:      str
    sched_date: str
    sched_type: Optional[str] = "월간"
    memo:       Optional[str] = ""
    copy_plan_from: Optional[str] = None   # 원본 일정 id — 그 일정의 작업자/결재자/MOP 보관 레코드를 함께 복사

class BulkIn(BaseModel):
    items: List[BulkItem]

@router.post("/bulk")
def create_schedules_bulk(eng_id: str, data: BulkIn, db: Session = Depends(get_db)):
    if not data.items:
        raise HTTPException(400, detail="등록할 일정이 없습니다")
    if len(data.items) > 200:
        raise HTTPException(400, detail="한 번에 200건까지 등록할 수 있습니다")
    names = _site_names(db, eng_id)
    for it in data.items:            # 하나라도 잘못되면 아무것도 등록하지 않음
        if it.site_id not in names:
            raise HTTPException(404, detail="사이트를 찾을 수 없습니다")
        _validate(db, eng_id, None, it.title, it.sched_date, it.sched_type)
    created = []
    for it in data.items:
        sch = new_schedule(db, eng_id, it.site_id, it.title.strip(), it.sched_date[:10], it.sched_type, "예정", it.memo or "")
        if it.copy_plan_from:
            src = WorkPlan.query(db).filter(WorkPlan.id == it.copy_plan_from, WorkPlan.engineer_id == eng_id).first()
            if src and (src.worker or src.reviewer or src.mop_content):
                add_plan(sch, **{f: getattr(src, f) for f in ("worker", "reviewer", "impact", "prerequisites",
                                                               "mop_content", "verification", "rollback_plan")})
        created.append(sch)
    db.commit()
    return {"ok": True, "count": len(created), "items": [_sch_dict(s, db, names) for s in created]}

class ScheduleUpdate(BaseModel):
    site_id:    Optional[str] = None
    title:      Optional[str] = None
    sched_date: Optional[str] = None
    sched_type: Optional[str] = None
    status:     Optional[str] = None
    memo:       Optional[str] = None

@router.patch("/{sch_id}")
def update_schedule(eng_id: str, sch_id: str, data: ScheduleUpdate, db: Session = Depends(get_db)):
    sch = Schedule.query(db).filter(Schedule.id == sch_id, Schedule.engineer_id == eng_id).first()
    if not sch: raise HTTPException(404, detail="점검 일정을 찾을 수 없습니다")
    _validate(db, eng_id, data.site_id, data.title, data.sched_date, data.sched_type, data.status)
    vals = data.dict(exclude_none=True)
    if "sched_date" in vals:                    # 날짜 칸은 'YYYY-MM-DD' 만 (시간까지 붙으면 목록·달 필터가 어긋남)
        vals["sched_date"] = vals["sched_date"][:10]
        if (sch.end_date or "") <= vals["sched_date"]:
            sch.end_date = ""                   # 마지막 날이 새 날짜보다 앞이면 하루짜리로
    if "title" in vals:
        vals["title"] = vals["title"].strip()
    for k, v in vals.items():
        setattr(sch, k, v)
    if "site_id" in vals:
        sch.lead = ""                           # 내 사이트로 바꾸면 동행·대신 표시는 없앰 (entries._save 와 같음)
    if data.status is not None:
        sync_entry_status(db, eng_id, sch.id, data.status)
    db.commit()
    return _sch_dict(sch, db)

@router.delete("/{sch_id}")
def delete_schedule(eng_id: str, sch_id: str, db: Session = Depends(get_db)):
    sch = Schedule.query(db).filter(Schedule.id == sch_id, Schedule.engineer_id == eng_id).first()
    if not sch: raise HTTPException(404, detail="점검 일정을 찾을 수 없습니다")
    remove(db, sch)          # 작업자/MOP(연동 레코드)도 함께, 함께 등록한 장애는 단독으로 남는다
    db.commit()
    return {"ok": True}

def _sch_dict(s, db, names: dict = None):
    if names is None:
        site = db.query(Site).filter(Site.id == s.site_id).first()
        name = site.name if site else ""
    else:
        name = names.get(s.site_id, "")
    name = name or (s.customer or "")          # 동행 점검 = 사이트 없이 고객사 이름
    return {
        "id": s.id, "site_id": s.site_id,
        "site_name": name, "lead": s.lead or "", "lead_kind": s.lead_kind, "percall": bool(s.percall), "night": bool(s.night),
        "title": s.title, "sched_date": s.sched_date, "end_date": s.end_date or "",   # 여러 날 일정의 마지막 날 (지연은 이 날 기준)
        "sched_type": s.sched_type, "status": s.status,
        "memo": s.memo or "",
        "extra_types": [t for t in (s.extra_types or "").split(",") if t],   # 점검과 함께 한 지원 구분
    }
