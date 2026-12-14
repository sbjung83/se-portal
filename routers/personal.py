"""개인 일정 (대시보드 주간 시간표의 빈 곳을 눌러 등록): 개인 테스트 · 사내 업무 · 기타.

점검·기술지원(entries)과 다른 표(personal_events)라 주간보고서·서비스 지원 이력·아침 알림에 들어가지 않는다.
대신 '기록'(record: 한 일·결과)을 남기고, 지난 일정을 '개인 일정 기록' 창에서 기간·검색으로 다시 본다.
"""
import re
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from database import get_db, PersonalEvent

router = APIRouter(prefix="/api/engineers/{eng_id}/personal-events", tags=["personal"])

CATEGORIES = ("개인 테스트", "사내 업무", "기타")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class EventIn(BaseModel):
    day: str
    title: str
    time: str = ""
    end_time: str = ""
    category: str = "개인 테스트"
    memo: str = ""
    record: str = ""
    done: bool = False


class EventUpdate(BaseModel):
    day: Optional[str] = None
    title: Optional[str] = None
    time: Optional[str] = None
    end_time: Optional[str] = None
    category: Optional[str] = None
    memo: Optional[str] = None
    record: Optional[str] = None
    done: Optional[bool] = None


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _check(vals: dict):
    if "day" in vals and not _DAY.match(vals["day"] or ""):
        raise HTTPException(400, detail="날짜를 YYYY-MM-DD 형식으로 입력하세요")
    if "title" in vals:
        vals["title"] = (vals["title"] or "").strip()[:200]
        if not vals["title"]:
            raise HTTPException(400, detail="제목을 입력하세요")
    for k in ("time", "end_time"):
        if vals.get(k) and not _TIME.match(vals[k]):
            raise HTTPException(400, detail="시간을 HH:MM 형식으로 입력하세요")
    if "category" in vals and vals["category"] not in CATEGORIES:
        raise HTTPException(400, detail="구분 값이 올바르지 않습니다")
    return vals


def _ev_dict(e: PersonalEvent):
    return {"id": e.id, "day": e.day, "time": e.time or "", "end_time": e.end_time or "", "category": e.category,
            "title": e.title, "memo": e.memo or "", "record": e.record or "", "done": bool(e.done),
            "created_at": e.created_at, "updated_at": e.updated_at}


def _get(db, eng_id, ev_id):
    e = db.query(PersonalEvent).filter(PersonalEvent.id == ev_id, PersonalEvent.engineer_id == eng_id).first()
    if not e:
        raise HTTPException(404, detail="개인 일정을 찾을 수 없습니다")
    return e


@router.get("")
def list_events(eng_id: str, start: str = "", end: str = "", q: str = "", category: str = "",
                db: Session = Depends(get_db)):
    """start~end(날짜, 둘 다 포함) · 검색어(제목·내용·기록) · 구분으로 거른다. 최근 날짜 먼저."""
    qry = db.query(PersonalEvent).filter(PersonalEvent.engineer_id == eng_id)
    if start:
        qry = qry.filter(PersonalEvent.day >= start)
    if end:
        qry = qry.filter(PersonalEvent.day <= end)
    if category:
        qry = qry.filter(PersonalEvent.category == category)
    if q.strip():
        w = f"%{q.strip()}%"
        qry = qry.filter(or_(PersonalEvent.title.like(w), PersonalEvent.memo.like(w), PersonalEvent.record.like(w)))
    rows = qry.order_by(PersonalEvent.day.desc(), PersonalEvent.time.desc()).all()
    return [_ev_dict(e) for e in rows]


@router.post("")
def add_event(eng_id: str, data: EventIn, db: Session = Depends(get_db)):
    vals = _check(data.dict())
    now = _now()
    e = PersonalEvent(id=str(uuid.uuid4()), engineer_id=eng_id, created_at=now, updated_at=now, **vals)
    db.add(e)
    db.commit()
    return _ev_dict(e)


@router.patch("/{ev_id}")
def update_event(eng_id: str, ev_id: str, data: EventUpdate, db: Session = Depends(get_db)):
    e = _get(db, eng_id, ev_id)
    for k, v in _check(data.dict(exclude_none=True)).items():
        setattr(e, k, v)
    e.updated_at = _now()
    db.commit()
    return _ev_dict(e)


@router.delete("/{ev_id}")
def delete_event(eng_id: str, ev_id: str, db: Session = Depends(get_db)):
    db.delete(_get(db, eng_id, ev_id))
    db.commit()
    return {"ok": True}
