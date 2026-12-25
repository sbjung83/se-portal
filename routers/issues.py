from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db, Issue, Site
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import uuid

router = APIRouter(prefix="/api/engineers/{eng_id}/issues", tags=["issues"])

SEVERITIES = ("긴급", "높음", "보통", "낮음")
STATUSES   = ("오픈", "처리중", "완료")

def _check(vals: dict):
    """제목·심각도·상태 값 검사 (화면 issue-severity·issue-status 선택지와 같은 값만)."""
    if "title" in vals:
        vals["title"] = (vals["title"] or "").strip()
        if not vals["title"]:
            raise HTTPException(400, detail="제목을 입력해주세요")
    if vals.get("severity") is not None and vals["severity"] not in SEVERITIES:
        raise HTTPException(400, detail=f"심각도는 {'/'.join(SEVERITIES)} 중 하나입니다")
    if vals.get("status") is not None and vals["status"] not in STATUSES:
        raise HTTPException(400, detail=f"상태는 {'/'.join(STATUSES)} 중 하나입니다")
    return vals

@router.get("")
def list_issues(eng_id: str, status: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(Issue).filter(Issue.engineer_id == eng_id)
    if status:
        q = q.filter(Issue.status == status)
    return [_iss_dict(i, db) for i in q.order_by(Issue.created_at.desc()).all()]

class IssueIn(BaseModel):
    site_id:  str
    title:    str
    body:     Optional[str] = ""
    severity: Optional[str] = "보통"
    status:   Optional[str] = "오픈"

@router.post("")
def create_issue(eng_id: str, data: IssueIn, db: Session = Depends(get_db)):
    # 사이트는 본인 것만 — SQLite 가 외래 키를 강제하지 않아, 보지 않으면 없는 사이트나 다른 엔지니어의 사이트에 이슈가 붙었다
    if not db.query(Site).filter(Site.id == data.site_id, Site.engineer_id == eng_id).first():
        raise HTTPException(400, detail="사이트를 찾을 수 없습니다")
    iss = Issue(id=str(uuid.uuid4()), engineer_id=eng_id,
                created_at=datetime.now().strftime("%Y-%m-%d"),
                **_check({**data.dict(), "severity": data.severity or "보통", "status": data.status or "오픈"}))
    db.add(iss); db.commit()
    return _iss_dict(iss, db)

class IssueUpdate(BaseModel):
    site_id:  Optional[str] = None      # 수정 창에서 사이트를 바꿈 — 예전에는 칸이 없어 말없이 무시되고 '저장됨'으로 보였음
    title:    Optional[str] = None
    body:     Optional[str] = None
    severity: Optional[str] = None
    status:   Optional[str] = None

@router.patch("/{iss_id}")
def update_issue(eng_id: str, iss_id: str, data: IssueUpdate, db: Session = Depends(get_db)):
    iss = db.query(Issue).filter(Issue.id == iss_id, Issue.engineer_id == eng_id).first()
    if not iss: raise HTTPException(404)
    # 빈 문자열도 검사 — 예전에는 site_id "" 가 검사를 건너뛰고 그대로 저장돼 사이트 없는 이슈가 됨
    if data.site_id is not None and data.site_id != iss.site_id and \
            not db.query(Site).filter(Site.id == data.site_id, Site.engineer_id == eng_id).first():
        raise HTTPException(400, detail="사이트를 찾을 수 없습니다")     # 등록과 같이 본인 사이트만
    for k, v in _check(data.dict(exclude_none=True)).items():
        setattr(iss, k, v)
    db.commit()
    return _iss_dict(iss, db)

@router.delete("/{iss_id}")
def delete_issue(eng_id: str, iss_id: str, db: Session = Depends(get_db)):
    iss = db.query(Issue).filter(Issue.id == iss_id, Issue.engineer_id == eng_id).first()
    if not iss: raise HTTPException(404)
    db.delete(iss); db.commit()
    return {"ok": True}

def _iss_dict(i, db):
    site = db.query(Site).filter(Site.id == i.site_id).first()
    return {"id": i.id, "site_id": i.site_id,
            "site_name": site.name if site else "",
            "title": i.title, "body": i.body,
            "severity": i.severity, "status": i.status, "created_at": i.created_at}
