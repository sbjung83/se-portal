"""지원 계약 (사이트 상세 '지원 계약' 탭).

- 종류: 워런티(신규 납품 장비) / 백계약(파트만 벤더와 계약) / 자체 유지보수(자체 부품) — support.KINDS
- 계약 하나에 그 사이트 장비 여러 대를 연결(device_ids 를 통째로 보냄). 장비 하나가 여러 계약에 들어가도 된다(워런티 → 백계약처럼 이어짐).
- 워런티 계약을 저장하면 연결된 장비의 워런티 만료일 칸도 계약 종료일로 맞춘다 (엑셀·예전 화면과 같은 값).
- 장비의 '지금 지원'은 support.device_support() 로 계산한다.
- 점검 주기(check_cycle 월간/분기)를 정한 계약이 점검 이행 판정의 기준이다 (inspection.py).
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime, date
import re, uuid

from database import get_db, Device, SupportContract, SupportContractDevice
from routers.sites import _get_valid_site
import support
import inspection

router = APIRouter(prefix="/api/engineers/{eng_id}/sites/{site_id}/contracts", tags=["contracts"])


class ContractIn(BaseModel):
    kind:        str
    title:       Optional[str] = ""
    vendor:      Optional[str] = ""
    contract_no: Optional[str] = ""
    sla:         Optional[str] = ""
    start_date:  Optional[str] = ""
    end_date:    Optional[str] = ""
    memo:        Optional[str] = ""
    check_cycle: Optional[str] = ""            # "" 없음 / 월간 / 분기
    device_ids:  Optional[List[str]] = None     # None = 그대로


def _days(d):
    try:
        return (date.fromisoformat(d) - date.today()).days
    except (TypeError, ValueError):
        return None


def _clean(data: ContractIn):
    if data.kind not in support.KINDS:
        raise HTTPException(400, detail="종류는 워런티·백계약·자체 유지보수 중 하나입니다")
    for k in ("start_date", "end_date"):
        v = (getattr(data, k) or "").strip()
        if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            raise HTTPException(400, detail="날짜는 YYYY-MM-DD 형식으로 입력해주세요")
        setattr(data, k, v)
    if not data.end_date:
        raise HTTPException(400, detail="종료일(만료일)을 입력해주세요")
    if data.start_date and data.start_date > data.end_date:
        raise HTTPException(400, detail="시작일이 종료일보다 늦습니다")
    data.check_cycle = data.check_cycle or ""
    if data.check_cycle not in ("",) + inspection.CYCLES:
        raise HTTPException(400, detail="점검 주기는 없음·월간·분기 중 하나입니다")
    return data


def _set_devices(db: Session, c: SupportContract, site_id: str, ids: list):
    ids = list(dict.fromkeys(i for i in ids if i))
    valid = {d.id for d in db.query(Device.id).filter(Device.site_id == site_id, Device.id.in_(ids))} if ids else set()
    if len(valid) != len(ids):
        raise HTTPException(400, detail="이 사이트의 장비가 아닌 것이 있습니다")
    cur = {l.device_id: l for l in c.links}
    for did, l in cur.items():
        if did not in valid:
            db.delete(l)
    for did in ids:
        if did not in cur:
            db.add(SupportContractDevice(id=str(uuid.uuid4()), contract_id=c.id, device_id=did))


def _sync_warranty(db: Session, c: SupportContract):
    """워런티 계약: 연결된 장비의 워런티 만료일 칸 = 계약 종료일."""
    if c.kind != "워런티" or not c.end_date:
        return
    ids = [l.device_id for l in c.links]
    for d in db.query(Device).filter(Device.id.in_(ids)) if ids else []:
        d.warranty = c.end_date


@router.get("")
def list_contracts(eng_id: str, site_id: str, db: Session = Depends(get_db)):
    site = _get_valid_site(eng_id, site_id, db)
    today = date.today().isoformat()
    cons = sorted(site.support_contracts, key=lambda c: (c.end_date or "9999", c.kind))
    # 장비별 연결 (갱신 여부 계산용)
    links_by_dev = {}
    for c in cons:
        for l in c.links:
            links_by_dev.setdefault(l.device_id, []).append(c)
    out = []
    for c in cons:
        d = {"id": c.id, "kind": c.kind, "title": c.title or "", "vendor": c.vendor or "", "contract_no": c.contract_no or "",
             "sla": c.sla or "", "start_date": c.start_date or "", "end_date": c.end_date or "", "memo": c.memo or "",
             "check_cycle": c.check_cycle or "",
             "days": _days(c.end_date), "active": support.contract_active(c, today), "device_ids": [l.device_id for l in c.links]}
        # 든 장비가 모두 더 늦게 끝나는 다른 계약으로 넘어갔으면 '이어짐' (만료 알림 대상 아님)
        d["renewed"] = bool(c.links) and all(
            any(o.id != c.id and (o.end_date or "9999") > (c.end_date or "9999") for o in links_by_dev.get(l.device_id, []))
            for l in c.links)
        out.append(d)
    # 지원이 없는 장비 (철수 제외): 계약도 워런티 날짜도 없거나 끝난 것
    no_support = []
    for dv in site.devices:
        if dv.status == "철수":
            continue
        s = support.device_support(dv, today)
        if not s or (s["days"] is not None and s["days"] < 0):
            no_support.append({"id": dv.id, "name": dv.name, "model": dv.model or "", "dev_type": dv.dev_type or "",
                               "last": s})
    return {"contracts": out, "no_support": no_support, "site_contract": {"start": site.contract_start or "", "end": site.contract_end or ""}}


@router.post("")
def create_contract(eng_id: str, site_id: str, data: ContractIn, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    data = _clean(data)
    c = SupportContract(id=str(uuid.uuid4()), site_id=site_id, kind=data.kind, title=(data.title or "").strip(),
                        vendor=(data.vendor or "").strip(), contract_no=(data.contract_no or "").strip(), sla=(data.sla or "").strip(),
                        start_date=data.start_date, end_date=data.end_date, memo=data.memo or "", check_cycle=data.check_cycle,
                        created_at=datetime.now().strftime("%Y-%m-%d %H:%M"))
    db.add(c); db.flush()
    _set_devices(db, c, site_id, data.device_ids or [])
    db.flush(); db.refresh(c)
    _sync_warranty(db, c)
    db.commit()
    return {"ok": True, "id": c.id}


@router.put("/{contract_id}")
def update_contract(eng_id: str, site_id: str, contract_id: str, data: ContractIn, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    c = db.query(SupportContract).filter(SupportContract.id == contract_id, SupportContract.site_id == site_id).first()
    if not c:
        raise HTTPException(404, detail="계약을 찾을 수 없습니다")
    data = _clean(data)
    c.kind, c.title, c.vendor, c.contract_no, c.sla = data.kind, (data.title or "").strip(), (data.vendor or "").strip(), \
        (data.contract_no or "").strip(), (data.sla or "").strip()
    c.start_date, c.end_date, c.memo, c.check_cycle = data.start_date, data.end_date, data.memo or "", data.check_cycle
    if data.device_ids is not None:
        _set_devices(db, c, site_id, data.device_ids)
    db.flush(); db.refresh(c)
    _sync_warranty(db, c)
    db.commit()
    return {"ok": True}


@router.delete("/{contract_id}")
def delete_contract(eng_id: str, site_id: str, contract_id: str, db: Session = Depends(get_db)):
    """계약 삭제 (장비는 그대로, 워런티 만료일 칸도 그대로 둔다)."""
    _get_valid_site(eng_id, site_id, db)
    c = db.query(SupportContract).filter(SupportContract.id == contract_id, SupportContract.site_id == site_id).first()
    if not c:
        raise HTTPException(404, detail="계약을 찾을 수 없습니다")
    db.delete(c); db.commit()
    return {"ok": True}
