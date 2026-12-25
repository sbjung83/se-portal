"""재고 관리 — 서버·스토리지 같은 장비와 디스크·메모리 같은 부품의 재고 (팀 공용 데이터, /api/inventory).

- 품목(inv_items) = 모델·파트 번호 단위. track '수량' = 수량(qty)·보관 위치 하나로 셈, '시리얼' = 한 대씩(inv_units).
- 이력(inv_moves) = 입고·출고·반납·조정·상태 변경. 사이트·장비·작업 이름은 그때 값을 같이 남긴다.
- 권한(사용자 결정 — 담당 엔지니어는 관리자가 계정 관리에서 지정): 보기·출고·반납은 모두(부품을 쓴 사람이 자기
  사이트·장비·작업에 연결해 남김 — 사이트는 엔지니어별이라 담당자가 대신 고를 수 없음),
  품목 추가·수정·삭제, 입고, 수량 조정, 시리얼 상태 변경, 보관 위치는 재고 담당(users.is_inv)·관리자만.
- 최소 수량(min_qty) 아래로 내려가면 목록 '부족' + 재고 담당(없으면 관리자)의 대시보드 To Do(todos.compute → low_items).
"""
import io
import uuid
from datetime import datetime
from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import literal_column
from sqlalchemy.orm import Session

from database import get_db, User, Engineer, Site, Device, Entry, InvLocation, InvItem, InvUnit, InvMove
from routers.auth import get_current_user

router = APIRouter(prefix="/api/inventory", tags=["inventory"])

KINDS = ("장비", "부품")
CATEGORIES = {"장비": ["서버", "스토리지", "네트워크", "SAN 스위치", "테이프·백업", "기타 장비"],
              "부품": ["디스크·SSD", "메모리", "CPU", "HBA·NIC", "RAID·컨트롤러", "전원·팬", "케이블·SFP", "보드·기타 부품"]}
TRACKS = ("수량", "시리얼")
UNIT_STATUSES = ("재고", "출고", "불량", "폐기")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


_NEW = (InvMove.at.desc(), literal_column("inv_moves.rowid").desc())    # 최근 것 먼저 (같은 초면 나중에 넣은 것)


def can_manage(db: Session, user: dict) -> bool:
    if user.get("is_admin"):
        return True
    u = db.get(User, user["user_id"])
    return bool(u and u.is_inv)


def _need_manage(db, user):
    if not can_manage(db, user):
        raise HTTPException(403, "재고 담당자(또는 관리자)만 할 수 있습니다")


def managers(db: Session) -> list:
    """재고 담당 엔지니어 id (사용 중인 계정만)."""
    return [u.engineer_id for u in db.query(User).filter(User.is_inv == True, User.approved != False).all()  # noqa: E712
            if u.engineer_id]


def _stock(it: InvItem) -> int:
    return sum(1 for u in it.units if u.status == "재고") if it.track == "시리얼" else int(it.qty or 0)


def _low(it: InvItem) -> bool:
    return bool(it.min_qty) and _stock(it) < it.min_qty


def low_items(db: Session) -> list:
    return [it for it in db.query(InvItem).all() if not it.archived and _low(it)]


def _locs(db) -> dict:
    return {x.id: x.name for x in db.query(InvLocation).all()}


def _item_dict(it: InvItem, locs: dict) -> dict:
    st = _stock(it)
    d = {k: getattr(it, k) or "" for k in ("id", "kind", "category", "vendor", "model", "part_no", "spec", "track",
                                            "location_id", "memo", "created_at", "updated_at")}
    d.update(qty=int(it.qty or 0), min_qty=int(it.min_qty or 0), stock=st, low=_low(it) and not it.archived,
             location=locs.get(it.location_id or "", ""), archived=bool(it.archived))
    if it.track == "시리얼":
        cnt = {s: 0 for s in UNIT_STATUSES}
        for u in it.units:
            cnt[u.status] = cnt.get(u.status, 0) + 1
        d["units_count"] = cnt
        d["unit_locations"] = sorted({locs.get(u.location_id, "") for u in it.units if u.status == "재고"} - {""})
    return d


def _unit_dict(u: InvUnit, locs: dict) -> dict:
    return {"id": u.id, "serial_no": u.serial_no, "status": u.status, "location_id": u.location_id or "",
            "location": locs.get(u.location_id or "", ""), "site_name": u.site_name or "", "device_name": u.device_name or "",
            "out_at": u.out_at or "", "in_at": u.in_at or "", "memo": u.memo or ""}


def _move_dict(m: InvMove, it: Optional[InvItem] = None) -> dict:
    d = {k: getattr(m, k) or "" for k in ("id", "item_id", "unit_id", "serial_no", "kind", "location_name", "site_id",
                                           "site_name", "device_id", "device_name", "entry_id", "entry_label", "to_text",
                                           "engineer_id", "engineer_name", "at", "memo")}
    d.update(qty=int(m.qty or 0), stock_after=int(m.stock_after or 0))
    if it is not None:
        d["item"] = " ".join(x for x in (it.vendor, it.model) if x)
        d["part_no"] = it.part_no or ""
    return d


def _item(db, item_id) -> InvItem:
    it = db.get(InvItem, item_id)
    if not it:
        raise HTTPException(404, "품목을 찾을 수 없습니다")
    return it


def _loc_check(db, loc_id: str) -> str:
    loc_id = (loc_id or "").strip()
    if loc_id and not db.get(InvLocation, loc_id):
        raise HTTPException(400, "보관 위치를 찾을 수 없습니다")
    return loc_id


def _outstanding(it: InvItem, engineer_id: str = "") -> int:
    """수량 품목에서 출고했고 아직 반납하지 않은 수 (출고 −qty, 반납 +qty 이력으로 셈).
    engineer_id 를 주면 그 사람이 출고·반납한 것만 — 담당이 아닌 사람은 자기가 꺼낸 만큼만 되돌린다
    (품목 전체로 세면 남이 꺼내 설치한 부품을 '반납'해 실물 없이 재고를 만들 수 있었음)."""
    ms = [m for m in it.moves if not engineer_id or m.engineer_id == engineer_id]
    n = sum(-int(m.qty or 0) for m in ms if m.kind == "출고") - sum(int(m.qty or 0) for m in ms if m.kind == "반납")
    return max(n, 0)


def _not_archived(it: InvItem):
    if it.archived:
        raise HTTPException(400, "보관(숨김)한 품목입니다 — 먼저 품목 보기 창에서 [되살리기]를 눌러주세요")


def _move(db, it: InvItem, user: dict, kind: str, qty: int, **kw) -> InvMove:
    m = InvMove(id=str(uuid.uuid4()), item_id=it.id, kind=kind, qty=qty, engineer_id=user["engineer_id"],
                engineer_name=user["engineer_name"], at=_now(), **{k: (v or "") for k, v in kw.items()})
    db.add(m)
    return m


# ── 목록 ───────────────────────────────────────────────────────
@router.get("")
def list_inventory(user=Depends(get_current_user), db: Session = Depends(get_db)):
    locs = _locs(db)
    items = [_item_dict(it, locs) for it in db.query(InvItem).order_by(InvItem.kind, InvItem.category, InvItem.vendor, InvItem.model).all()]
    used = {}
    # SQL 의 `archived != True` 는 NULL(0030 전에 만든 품목)을 빼 버림 — 파이썬에서 거른다
    for it in [x for x in db.query(InvItem).all() if not x.archived]:
        used[it.location_id or ""] = used.get(it.location_id or "", 0) + (1 if it.track == "수량" else 0)
        for u in it.units:
            if u.status == "재고":
                used[u.location_id or ""] = used.get(u.location_id or "", 0) + 1
    eng = {e.id: e.name for e in db.query(Engineer).all()}
    month = datetime.now().strftime("%Y-%m")
    out_month = sum(-(m.qty or 0) for m in db.query(InvMove).filter(InvMove.kind == "출고", InvMove.at.startswith(month)))
    return {"can_manage": can_manage(db, user), "managers": [eng.get(e, "") for e in managers(db)],
            "kinds": list(KINDS), "categories": CATEGORIES, "tracks": list(TRACKS), "unit_statuses": list(UNIT_STATUSES),
            "locations": [{"id": x.id, "name": x.name, "memo": x.memo or "", "count": used.get(x.id, 0)}
                          for x in db.query(InvLocation).order_by(InvLocation.order_idx, InvLocation.name).all()],
            "items": items, "out_month": out_month}


@router.get("/items/{item_id}")
def get_item(item_id: str, db: Session = Depends(get_db)):
    it = _item(db, item_id)
    locs = _locs(db)
    order = {s: i for i, s in enumerate(UNIT_STATUSES)}
    units = sorted(it.units, key=lambda u: (order.get(u.status, 9), u.serial_no))
    moves = db.query(InvMove).filter(InvMove.item_id == it.id).order_by(*_NEW).limit(200).all()
    return {"item": _item_dict(it, locs), "units": [_unit_dict(u, locs) for u in units], "moves": [_move_dict(m) for m in moves]}


@router.get("/moves")
def list_moves(q: str = "", kind: str = "", month: str = "", db: Session = Depends(get_db)):
    """입출고 이력 (최근 500건). q = 품목·시리얼·사이트·장비·작업·담당·메모, month = YYYY-MM."""
    qry = db.query(InvMove)
    if kind:
        qry = qry.filter(InvMove.kind == kind)
    if month:
        qry = qry.filter(InvMove.at.startswith(month))
    items = {it.id: it for it in db.query(InvItem).all()}
    words = q.lower().split()
    out = []
    for m in qry.order_by(*_NEW).all():
        it = items.get(m.item_id)
        d = _move_dict(m, it)
        if words:
            hay = " ".join(str(d.get(k, "")) for k in ("item", "part_no", "serial_no", "site_name", "device_name", "entry_label",
                                                        "to_text", "engineer_name", "memo", "location_name")).lower()
            if not all(w in hay for w in words):
                continue
        out.append(d)
        if len(out) >= 500:
            break
    return out


# ── 품목 (재고 담당) ─────────────────────────────────────────────
class ItemIn(BaseModel):
    kind: str = "부품"
    category: str = ""
    vendor: str = ""
    model: str
    part_no: str = ""
    spec: str = ""
    track: str = "수량"
    min_qty: int = 0
    location_id: str = ""
    memo: str = ""


def _check_item(db, d: ItemIn):
    if d.kind not in KINDS:
        raise HTTPException(400, "구분 값이 올바르지 않습니다")
    if d.category and d.category not in CATEGORIES[d.kind]:
        raise HTTPException(400, "분류 값이 올바르지 않습니다")
    if d.track not in TRACKS:
        raise HTTPException(400, "관리 방식 값이 올바르지 않습니다")
    if not d.model.strip():
        raise HTTPException(400, "모델(품명)을 입력해주세요")
    if d.min_qty < 0:
        raise HTTPException(400, "최소 수량은 0 이상이어야 합니다")
    _loc_check(db, d.location_id)


@router.post("/items")
def create_item(d: ItemIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    _need_manage(db, user)
    _check_item(db, d)
    now = _now()
    it = InvItem(id=str(uuid.uuid4()), kind=d.kind, category=d.category, vendor=d.vendor.strip(), model=d.model.strip(),
                 part_no=d.part_no.strip(), spec=d.spec.strip(), track=d.track, qty=0, min_qty=d.min_qty,
                 location_id=d.location_id if d.track == "수량" else "", memo=d.memo, created_at=now, updated_at=now)
    db.add(it)
    db.commit()
    return _item_dict(it, _locs(db))


@router.put("/items/{item_id}")
def update_item(item_id: str, d: ItemIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    _need_manage(db, user)
    it = _item(db, item_id)
    _check_item(db, d)
    if d.track != it.track and (it.units or it.qty or it.moves):   # 재고가 0 이 됐어도 이력이 있으면 안 됨 (옛 수량 이력이 시리얼 품목에 붙음)
        raise HTTPException(400, "재고·이력이 있는 품목은 관리 방식(수량·시리얼)을 바꿀 수 없습니다")
    it.kind, it.category, it.vendor, it.model = d.kind, d.category, d.vendor.strip(), d.model.strip()
    it.part_no, it.spec, it.track, it.min_qty, it.memo = d.part_no.strip(), d.spec.strip(), d.track, d.min_qty, d.memo
    it.location_id = d.location_id if d.track == "수량" else ""
    it.updated_at = _now()
    db.commit()
    return _item_dict(it, _locs(db))


@router.delete("/items/{item_id}")
def delete_item(item_id: str, user=Depends(get_current_user), db: Session = Depends(get_db)):
    """재고가 남은 품목은 지우지 않는다(먼저 출고·조정).
    이력이 없으면 지우고, 이력이 있으면 지우지 않고 보관(숨김)한다 — 지우면 cascade 로 시리얼·입출고 이력과
    장비 이력의 '재고 출고'가 함께 사라지고, 소모성 부품은 반납이 없어 '나가 있는 수'로 막으면 영원히 못 지웠음."""
    _need_manage(db, user)
    it = _item(db, item_id)
    if _stock(it):
        raise HTTPException(400, f"재고가 {_stock(it)}개 남아 있어 지울 수 없습니다 — 출고하거나 수량을 0 으로 조정한 뒤 지워주세요")
    if it.moves or it.units:
        it.archived = True
        it.updated_at = _now()
        db.commit()
        return {"ok": True, "archived": True}
    db.delete(it)
    db.commit()
    return {"ok": True, "archived": False}


@router.post("/items/{item_id}/restore")
def restore_item(item_id: str, user=Depends(get_current_user), db: Session = Depends(get_db)):
    """보관(숨김)한 품목을 다시 목록으로."""
    _need_manage(db, user)
    it = _item(db, item_id)
    it.archived = False
    it.updated_at = _now()
    db.commit()
    return _item_dict(it, _locs(db))


# ── 입고 (재고 담당) ─────────────────────────────────────────────
class InIn(BaseModel):
    qty: int = 0                       # 수량 품목
    serials: List[str] = []            # 시리얼 품목 (한 줄에 하나)
    location_id: str = ""
    memo: str = ""


@router.post("/items/{item_id}/in")
def stock_in(item_id: str, d: InIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    _need_manage(db, user)
    it = _item(db, item_id)
    _not_archived(it)
    loc = _loc_check(db, d.location_id)
    lname = _locs(db).get(loc, "")
    if it.track == "수량":
        if d.qty <= 0:
            raise HTTPException(400, "입고 수량을 입력해주세요")
        it.qty = int(it.qty or 0) + d.qty
        if loc:
            it.location_id = loc
        _move(db, it, user, "입고", d.qty, stock_after=it.qty, location_name=lname or _locs(db).get(it.location_id, ""), memo=d.memo)
    else:
        sns = []
        for s in d.serials:
            s = s.strip()
            if s and s not in sns:
                sns.append(s)
        if not sns:
            raise HTTPException(400, "입고할 시리얼 번호를 입력해주세요 (한 줄에 하나)")
        have = {u.serial_no for u in it.units}
        dup = [s for s in sns if s in have]
        if dup:
            raise HTTPException(400, "이미 등록된 시리얼입니다: " + ", ".join(dup[:5]))
        now = _now()
        stock = _stock(it)
        for s in sns:
            u = InvUnit(id=str(uuid.uuid4()), item_id=it.id, serial_no=s, status="재고", location_id=loc, in_at=now)
            db.add(u)
            it.units.append(u)
            stock += 1
            _move(db, it, user, "입고", 1, unit_id=u.id, serial_no=s, stock_after=stock, location_name=lname, memo=d.memo)
    it.updated_at = _now()
    db.commit()
    return _item_dict(it, _locs(db))


# ── 출고·반납 (모두 — 자기 사이트·장비·작업에 연결) ──────────────────
class OutIn(BaseModel):
    qty: int = 0
    unit_ids: List[str] = []
    site_id: str = ""
    device_id: str = ""
    entry_id: str = ""
    to_text: str = ""                  # 출고처·사유 (사이트를 안 고를 때)
    memo: str = ""
    status: str = "재고"               # 반납: 재고(다시 씀) / 불량(회수한 고장품)
    location_id: str = ""              # 반납 때 둘 곳


def _target(db, user, d: OutIn) -> dict:
    """출고·반납 대상: 본인 사이트·그 사이트 장비·본인 작업만."""
    eng = user["engineer_id"]
    t = {"site_id": "", "site_name": "", "device_id": "", "device_name": "", "entry_id": "", "entry_label": ""}
    if d.site_id:
        s = db.query(Site).filter(Site.id == d.site_id, Site.engineer_id == eng).first()
        if not s:
            raise HTTPException(400, "사이트를 찾을 수 없습니다")
        t.update(site_id=s.id, site_name=s.name)
    if d.device_id:
        dev = db.query(Device).filter(Device.id == d.device_id, Device.site_id == (d.site_id or "-")).first()
        if not dev:
            raise HTTPException(400, "장비를 찾을 수 없습니다 (사이트의 장비만 고를 수 있습니다)")
        t.update(device_id=dev.id, device_name=dev.name + (f" ({dev.serial_no})" if dev.serial_no else ""))
    if d.entry_id:
        e = db.query(Entry).filter(Entry.id == d.entry_id, Entry.engineer_id == eng).first()
        if not e:
            raise HTTPException(400, "작업을 찾을 수 없습니다")
        t.update(entry_id=e.id, entry_label=_entry_label(e))
    return t


def _entry_label(e: Entry) -> str:
    kinds = (["점검"] if e.is_check else []) + [x for x in (e.support or "").split(",") if x] + (["장애"] if e.inc_id else [])
    return f"{e.day or ''} [{'·'.join(kinds) or '작업'}] {e.inc_title or e.title or ''}".strip()


def _pick_units(it: InvItem, ids: List[str], status: str) -> list:
    us = [u for u in it.units if u.id in set(ids)]
    if not us or len(us) != len(set(ids)):
        raise HTTPException(400, "시리얼을 골라주세요")
    bad = [u.serial_no for u in us if u.status != status]
    if bad:
        raise HTTPException(400, f"'{status}' 상태가 아닌 시리얼입니다: " + ", ".join(bad[:5]))
    return us


@router.post("/items/{item_id}/out")
def stock_out(item_id: str, d: OutIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    it = _item(db, item_id)
    _not_archived(it)
    t = _target(db, user, d)
    if not (t["site_id"] or d.to_text.strip()):
        raise HTTPException(400, "출고할 사이트를 고르거나 출고처·사유를 적어주세요")
    lname = _locs(db)
    if it.track == "수량":
        if d.qty <= 0:
            raise HTTPException(400, "출고 수량을 입력해주세요")
        if d.qty > int(it.qty or 0):
            raise HTTPException(400, f"재고({it.qty}개)보다 많이 출고할 수 없습니다")
        it.qty = int(it.qty or 0) - d.qty
        _move(db, it, user, "출고", -d.qty, stock_after=it.qty, location_name=lname.get(it.location_id, ""),
              to_text=d.to_text.strip(), memo=d.memo, **t)
    else:
        stock = _stock(it)
        now = _now()
        for u in _pick_units(it, d.unit_ids, "재고"):
            stock -= 1
            _move(db, it, user, "출고", -1, unit_id=u.id, serial_no=u.serial_no, stock_after=stock,
                  location_name=lname.get(u.location_id, ""), to_text=d.to_text.strip(), memo=d.memo, **t)
            u.status, u.out_at = "출고", now
            u.site_name = t["site_name"] or d.to_text.strip()
            u.device_name = t["device_name"]
    it.updated_at = _now()
    db.commit()
    return _item_dict(it, _locs(db))


@router.post("/items/{item_id}/return")
def stock_return(item_id: str, d: OutIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    """출고한 것을 되돌림 — 안 쓰고 돌아온 것(재고) 또는 회수한 고장품(불량, 시리얼만)."""
    it = _item(db, item_id)
    t = _target(db, user, d)
    # 보관 위치는 담당·관리자만 정한다 — 그 밖의 사람이 반납하면 원래 자리로
    loc = _loc_check(db, d.location_id) if can_manage(db, user) else ""
    lname = _locs(db)
    if d.status not in ("재고", "불량"):
        raise HTTPException(400, "반납 상태는 재고 또는 불량입니다")
    if it.track == "수량":
        if d.status != "재고":
            raise HTTPException(400, "수량 품목은 다시 쓸 수 있는 것만 반납합니다 (고장품은 메모로 남겨주세요)")
        if d.qty <= 0:
            raise HTTPException(400, "반납 수량을 입력해주세요")
        # 반납으로 입고 권한 없이 재고를 늘리지 못하게 — 담당·관리자는 품목 전체에서 나간 만큼, 그 밖의 사람은 자기가 꺼낸 만큼만
        mine = not can_manage(db, user)
        out = _outstanding(it, user["engineer_id"] if mine else "")
        if d.qty > out:
            raise HTTPException(400, f"{'내가 출고한' if mine else '출고된'} 수({out}개)보다 많이 반납할 수 없습니다"
                                + (" — 남이 출고한 것은 그 사람이나 재고 담당이 반납합니다" if mine else " — 새로 들어온 것은 입고로 넣어주세요"))
        it.qty = int(it.qty or 0) + d.qty
        if loc:
            it.location_id = loc
        _move(db, it, user, "반납", d.qty, stock_after=it.qty, location_name=lname.get(it.location_id, ""),
              to_text=d.to_text.strip(), memo=d.memo, **t)
    else:
        stock = _stock(it)
        for u in _pick_units(it, d.unit_ids, "출고"):
            if d.status == "재고":
                stock += 1
            keep = u.location_id if u.location_id in lname else ""     # 나가 있는 사이 지운 위치면 비움
            u.status, u.location_id = d.status, loc or keep
            u.site_name, u.device_name, u.out_at = "", "", ""
            _move(db, it, user, "반납", 1 if d.status == "재고" else 0, unit_id=u.id, serial_no=u.serial_no,
                  stock_after=stock, location_name=lname.get(u.location_id, ""), to_text=d.to_text.strip(),
                  memo=(f"불량 회수 · {d.memo}" if d.memo else "불량 회수") if d.status == "불량" else d.memo, **t)
    it.updated_at = _now()
    db.commit()
    return _item_dict(it, _locs(db))


# ── 수량 조정·시리얼 상태 (재고 담당) ──────────────────────────────
class AdjustIn(BaseModel):
    qty: int                            # 실제로 센 수량
    memo: str = ""


@router.post("/items/{item_id}/adjust")
def adjust(item_id: str, d: AdjustIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    _need_manage(db, user)
    it = _item(db, item_id)
    if it.track != "수량":
        raise HTTPException(400, "시리얼 품목은 시리얼마다 상태를 바꿔주세요")
    if d.qty < 0:
        raise HTTPException(400, "수량은 0 이상이어야 합니다")
    diff = d.qty - int(it.qty or 0)
    if not diff:
        raise HTTPException(400, "지금 재고와 같습니다")
    it.qty = d.qty
    _move(db, it, user, "조정", diff, stock_after=it.qty, location_name=_locs(db).get(it.location_id, ""), memo=d.memo or "실사 조정")
    it.updated_at = _now()
    db.commit()
    return _item_dict(it, _locs(db))


class UnitIn(BaseModel):
    serial_no: str
    status: str
    location_id: str = ""
    memo: str = ""


@router.put("/units/{unit_id}")
def update_unit(unit_id: str, d: UnitIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    """시리얼 고치기·상태 바꾸기(재고/불량/폐기 — '출고'는 출고로, 출고된 것은 반납으로)."""
    _need_manage(db, user)
    u = db.get(InvUnit, unit_id)
    if not u:
        raise HTTPException(404, "시리얼을 찾을 수 없습니다")
    it = _item(db, u.item_id)
    sn = d.serial_no.strip()
    if not sn:
        raise HTTPException(400, "시리얼 번호를 입력해주세요")
    if sn != u.serial_no and any(x.serial_no == sn for x in it.units if x.id != u.id):
        raise HTTPException(400, "이미 등록된 시리얼입니다")
    if d.status not in ("재고", "불량", "폐기") and d.status != u.status:
        raise HTTPException(400, "상태는 재고·불량·폐기 중에서 고릅니다 (출고는 [출고]로)")
    if u.status == "출고" and d.status != "출고":
        raise HTTPException(400, "출고된 시리얼은 [반납]으로 되돌려주세요")
    loc = _loc_check(db, d.location_id)
    before = _stock(it)
    old = u.status
    u.serial_no, u.status, u.location_id, u.memo = sn, d.status, loc, d.memo
    if old != d.status:
        _move(db, it, user, "상태 변경", _stock(it) - before, unit_id=u.id, serial_no=sn, stock_after=_stock(it),
              location_name=_locs(db).get(loc, ""), memo=f"{old} → {d.status}" + (f" · {d.memo}" if d.memo else ""))
    it.updated_at = _now()
    db.commit()
    return _unit_dict(u, _locs(db))


# ── 보관 위치 (재고 담당) ────────────────────────────────────────
class LocIn(BaseModel):
    name: str
    memo: str = ""


@router.post("/locations")
def create_location(d: LocIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    _need_manage(db, user)
    if not d.name.strip():
        raise HTTPException(400, "위치 이름을 입력해주세요")
    if db.query(InvLocation).filter(InvLocation.name == d.name.strip()).first():
        raise HTTPException(400, "같은 이름의 위치가 있습니다")
    n = db.query(InvLocation).count()
    x = InvLocation(id=str(uuid.uuid4()), name=d.name.strip(), memo=d.memo.strip(), order_idx=n + 1)
    db.add(x)
    db.commit()
    return {"id": x.id, "name": x.name, "memo": x.memo}


@router.put("/locations/{loc_id}")
def update_location(loc_id: str, d: LocIn, user=Depends(get_current_user), db: Session = Depends(get_db)):
    _need_manage(db, user)
    x = db.get(InvLocation, loc_id)
    if not x:
        raise HTTPException(404, "위치를 찾을 수 없습니다")
    if not d.name.strip():
        raise HTTPException(400, "위치 이름을 입력해주세요")
    if db.query(InvLocation).filter(InvLocation.name == d.name.strip(), InvLocation.id != loc_id).first():
        raise HTTPException(400, "같은 이름의 위치가 있습니다")
    x.name, x.memo = d.name.strip(), d.memo.strip()
    db.commit()
    return {"id": x.id, "name": x.name, "memo": x.memo}


@router.delete("/locations/{loc_id}")
def delete_location(loc_id: str, user=Depends(get_current_user), db: Session = Depends(get_db)):
    _need_manage(db, user)
    x = db.get(InvLocation, loc_id)
    if not x:
        raise HTTPException(404, "위치를 찾을 수 없습니다")
    n = db.query(InvItem).filter(InvItem.location_id == loc_id).count() + \
        db.query(InvUnit).filter(InvUnit.location_id == loc_id, InvUnit.status != "출고").count()
    if n:
        raise HTTPException(400, f"이 위치에 둔 품목·시리얼이 {n}건 있어 지울 수 없습니다 — 다른 위치로 옮긴 뒤 지워주세요")
    db.delete(x)
    db.commit()
    return {"ok": True}


# ── 출고 대상 고르기 (본인 사이트·장비·작업) ─────────────────────────
@router.get("/targets")
def targets(site_id: str = "", user=Depends(get_current_user), db: Session = Depends(get_db)):
    """site_id 없으면 본인 사이트(보관 제외), 있으면 그 사이트의 장비와 최근 작업(점검·기술지원·장애) 60건."""
    eng = user["engineer_id"]
    if not site_id:
        return {"sites": [{"id": s.id, "name": s.name} for s in
                          db.query(Site).filter(Site.engineer_id == eng).order_by(Site.name).all() if not s.archived]}
    s = db.query(Site).filter(Site.id == site_id, Site.engineer_id == eng).first()
    if not s:
        raise HTTPException(404, "사이트를 찾을 수 없습니다")
    devs = db.query(Device).filter(Device.site_id == s.id).order_by(Device.name).all()
    ents = db.query(Entry).filter(Entry.engineer_id == eng, Entry.site_id == s.id).order_by(Entry.day.desc()).limit(60).all()
    return {"devices": [{"id": d.id, "name": d.name, "model": d.model or "", "serial_no": d.serial_no or "",
                         "status": d.status or ""} for d in devs],
            "entries": [{"id": e.id, "label": _entry_label(e)} for e in ents]}


def device_moves(db: Session, device_id: str) -> list:
    """장비 이력(sites.device_history)에 넣을 이 장비로 출고·반납한 재고."""
    items = {it.id: it for it in db.query(InvItem).all()}
    return [_move_dict(m, items.get(m.item_id)) for m in
            db.query(InvMove).filter(InvMove.device_id == device_id).order_by(*_NEW).all()]


# ── 엑셀 ───────────────────────────────────────────────────────
@router.get("/export")
def export(db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from routers.sites import _xl_head, xl_safe
    locs = _locs(db)
    wb = Workbook()
    ws = wb.active
    ws.title = "재고 현황"

    def put(sheet, row):
        # 사용자가 적은 글자: 엑셀에 못 넣는 제어 문자는 빼고(있으면 openpyxl 이 예외 → 500),
        # '=' 로 시작해도 계산식이 아닌 글자로 (엑셀 수식 주입 방지 — technotes 와 같은 방식)
        sheet.append([xl_safe(v) for v in row])
        for c in sheet[sheet.max_row]:
            if isinstance(c.value, str) and c.value.startswith("="):
                c.data_type = "s"
    _xl_head(ws, [("구분", 8), ("분류", 14), ("제조사", 14), ("모델·품명", 30), ("파트 번호", 18), ("사양", 22),
                  ("관리", 8), ("재고", 8), ("최소", 8), ("부족", 8), ("보관 위치", 20), ("메모", 30)])
    items = db.query(InvItem).order_by(InvItem.kind, InvItem.category, InvItem.vendor, InvItem.model).all()
    for it in items:
        if it.archived:
            continue
        d = _item_dict(it, locs)
        loc = d["location"] if it.track == "수량" else ", ".join(d.get("unit_locations") or [])
        put(ws, [it.kind, it.category, it.vendor, it.model, it.part_no, it.spec, it.track, d["stock"],
                   it.min_qty or "", "부족" if d["low"] else "", loc, it.memo])
    ws2 = wb.create_sheet("시리얼")
    _xl_head(ws2, [("모델·품명", 30), ("파트 번호", 18), ("시리얼", 22), ("상태", 8), ("보관 위치", 20),
                   ("출고처", 24), ("장비", 24), ("출고일", 17), ("입고일", 17), ("메모", 30)])
    for it in items:
        for u in sorted(it.units, key=lambda x: (x.status, x.serial_no)):
            put(ws2, [" ".join(x for x in (it.vendor, it.model) if x), it.part_no, u.serial_no, u.status,
                        locs.get(u.location_id, ""), u.site_name, u.device_name, u.out_at, u.in_at, u.memo])
    ws3 = wb.create_sheet("입출고 이력")
    _xl_head(ws3, [("일시", 17), ("구분", 9), ("품목", 30), ("시리얼", 20), ("수량", 7), ("이후 재고", 9),
                   ("보관 위치", 18), ("사이트", 20), ("장비", 24), ("작업", 34), ("출고처·사유", 22), ("담당", 10), ("메모", 30)])
    byid = {it.id: it for it in items}
    for m in db.query(InvMove).order_by(*_NEW).all():
        it = byid.get(m.item_id)
        put(ws3, [m.at, m.kind, " ".join(x for x in (it.vendor, it.model) if x) if it else "", m.serial_no, m.qty,
                    m.stock_after, m.location_name, m.site_name, m.device_name, m.entry_label, m.to_text, m.engineer_name, m.memo])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    name = f"재고현황_{datetime.now().strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
