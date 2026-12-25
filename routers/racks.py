"""랙 실장도 (사이트 상세 '랙 실장도' 탭).

- 사이트마다 랙 여러 개(42U / 36U, 앞면만). 랙에는 사이트 장비(device_id) 또는 패치 패널·블랭크·선반·PDU·콘솔·기타를 놓는다.
  u_pos = 맨 아래 U 번호, u_size = 높이. 같은 랙 안에서 겹치면 안 되고, 장비 하나는 한 자리에만 놓인다.
- 장비 앞면은 화면(app.js RACK_FACES)이 모델명으로 그린다.
- 전산실 배치도(rack_rooms, 사이트당 여러 곳): cols×rows 격자에 랙을 놓는다(floor_x/floor_y = 왼쪽 위 칸, 비면 아직 안 놓음).
  랙 바닥 크기 = 1칸 × RACK_DEPTH칸, facing(앞면 방향)이 왼쪽/오른쪽이면 가로로 눕는다. 배경 그림(가지고 있는 배치도)·기둥·출입문 등(objects JSON).
- search_router: 모든 사이트에서 장비명·S/N·모델로 장비 위치(사이트·전산실·랙·U) 찾기.
"""
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
import json
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import os, re, uuid

from database import get_db, Site, Device, Rack, RackItem, RackRoom
from routers.sites import _get_valid_site, UPLOAD_DIR

router = APIRouter(prefix="/api/engineers/{eng_id}/sites/{site_id}/racks", tags=["racks"])
search_router = APIRouter(prefix="/api/engineers/{eng_id}/rack-search", tags=["racks"])

RACK_SIZES = (42, 36)
KINDS = ("장비", "확장 장치", "패치 패널", "블랭크", "선반", "PDU", "콘솔", "기타")
EXT = "확장 장치"          # 본체(parent_device_id)에 딸린 I/O 드로어·디스크 인클로저·확장 셸프 (label = 장치 종류, model)
CONSOLE = "콘솔"           # 랙 TFT 콘솔 (label = 형태: TFT 콘솔 / KVM 일체형 콘솔, model) — 장비 리스트에는 넣지 않음
WITH_MODEL = (EXT, CONSOLE)
IMG_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
ROOM_DIR = os.path.join(UPLOAD_DIR, "rack_rooms")
ROOM_IMG_MAX = 10 * 1024 * 1024
FACINGS = ("아래", "위", "왼쪽", "오른쪽")
RACK_DEPTH = 2                     # 랙 바닥 = 1칸(약 600mm) × 2칸(약 1200mm)
OBJ_KINDS = ("기둥", "출입문", "항온항습기", "UPS", "분전반", "벽", "기타")



# ── 직렬화 ───────────────────────────────────────
def _item_dict(it: RackItem, devs: dict):
    d = devs.get(it.device_id) if it.device_id else None
    p = devs.get(it.parent_device_id) if it.parent_device_id else None
    return {"id": it.id, "rack_id": it.rack_id, "device_id": it.device_id or "", "kind": it.kind or "장비",
            "label": it.label or "", "u_pos": it.u_pos, "u_size": it.u_size, "memo": it.memo or "",
            "model": it.model or "", "parent_device_id": it.parent_device_id or "",
            "parent": {"id": p.id, "name": p.name, "model": p.model or "", "dev_type": p.dev_type or ""} if p else None,
            "device": {"id": d.id, "name": d.name, "model": d.model or "", "serial_no": d.serial_no or "",
                       "dev_type": d.dev_type or "", "status": d.status or ""} if d else None}


def _rack_dict(r: Rack, devs: dict):
    return {"id": r.id, "name": r.name or "", "size": r.size or 42, "location": r.location or "",
            "memo": r.memo or "", "room_id": r.room_id or "", "floor_x": r.floor_x, "floor_y": r.floor_y,
            "facing": r.facing or "아래", "items": [_item_dict(i, devs) for i in r.items]}


def _foot(facing: str):
    """랙 바닥 크기 (가로 칸, 세로 칸)."""
    return (RACK_DEPTH, 1) if facing in ("왼쪽", "오른쪽") else (1, RACK_DEPTH)


def _load_objs(room: RackRoom):
    try:
        v = json.loads(room.objects or "[]")
        return v if isinstance(v, list) else []
    except ValueError:
        return []


def _room_dict(r: RackRoom):
    return {"id": r.id, "name": r.name or "", "cols": r.cols or 30, "rows": r.rows or 16, "memo": r.memo or "",
            "objects": _load_objs(r),
            "bg_url": f"/api/engineers/{{eng}}/sites/{r.site_id}/racks/rooms/{r.id}/bg?v={r.bg_image[:8]}" if r.bg_image else ""}


# ── 사이트 랙 ─────────────────────────────────────
class RackIn(BaseModel):
    name:     str
    size:     int = 42
    location: Optional[str] = ""
    memo:     Optional[str] = ""
    room_id:  Optional[str] = None     # None = 그대로(수정) / 없음(추가), "" = 전산실에서 빼기
    facing:   Optional[str] = None


class FloorIn(BaseModel):
    room_id: str
    x:       Optional[int] = None      # None = 배치도에서 빼기 (전산실은 유지)
    y:       Optional[int] = None
    facing:  Optional[str] = None


class RoomIn(BaseModel):
    name:    str
    cols:    int = 30
    rows:    int = 16
    memo:    Optional[str] = ""
    objects: Optional[list] = None     # None = 그대로


class ItemIn(BaseModel):
    device_id: Optional[str] = ""
    kind:      str = "장비"
    label:     Optional[str] = ""
    u_pos:     int
    u_size:    int = 1
    memo:      Optional[str] = ""
    parent_device_id: Optional[str] = ""     # 확장 장치의 본체
    model:     Optional[str] = ""


class ItemUpdate(BaseModel):
    rack_id: Optional[str] = None
    u_pos:   Optional[int] = None
    u_size:  Optional[int] = None
    label:   Optional[str] = None
    memo:    Optional[str] = None
    parent_device_id: Optional[str] = None
    model:   Optional[str] = None


def _check_parent(db: Session, site_id: str, pid: str) -> str:
    if not pid:
        raise HTTPException(400, detail="확장 장치를 붙일 본체 장비를 고르세요")
    if not db.query(Device.id).filter(Device.id == pid, Device.site_id == site_id).first():
        raise HTTPException(400, detail="본체는 이 사이트의 장비여야 합니다")
    return pid


def _get_rack(site_id: str, rack_id: str, db: Session) -> Rack:
    r = db.query(Rack).filter(Rack.id == rack_id, Rack.site_id == site_id).first()
    if not r:
        raise HTTPException(404, detail="랙을 찾을 수 없습니다")
    return r


def _get_room(site_id: str, room_id: str, db: Session) -> RackRoom:
    r = db.query(RackRoom).filter(RackRoom.id == room_id, RackRoom.site_id == site_id).first()
    if not r:
        raise HTTPException(404, detail="전산실을 찾을 수 없습니다")
    return r


def _check_floor(db: Session, room: RackRoom, rack: Rack, x: int, y: int, facing: str):
    """격자 안이고 다른 랙과 겹치지 않는지."""
    w, h = _foot(facing)
    if x < 0 or y < 0 or x + w > room.cols or y + h > room.rows:
        raise HTTPException(400, detail=f"배치도 격자({room.cols}×{room.rows}칸) 안에 놓아야 합니다")
    for o in db.query(Rack).filter(Rack.room_id == room.id, Rack.id != rack.id, Rack.floor_x.isnot(None)):
        ow, oh = _foot(o.facing or "아래")
        if x < o.floor_x + ow and o.floor_x < x + w and y < o.floor_y + oh and o.floor_y < y + h:
            raise HTTPException(400, detail=f"그 자리에 '{o.name}' 랙이 있습니다")
    for ob in _load_objs(room):   # 기둥·항온항습기 등과도 겹치면 안 됨 (겹치면 랙 밑에 가려 안 보임)
        if x < ob["x"] + ob["w"] and ob["x"] < x + w and y < ob["y"] + ob["h"] and ob["y"] < y + h:
            raise HTTPException(400, detail=f"그 자리에 '{ob.get('label') or ob.get('kind')}' 표시가 있습니다")


def _clean_objs(objs: list, room_cols: int, room_rows: int):
    out = []
    for o in objs[:200]:
        if not isinstance(o, dict):
            continue
        kind = o.get("kind") if o.get("kind") in OBJ_KINDS else "기타"
        try:
            x, y, w, h = (int(o.get(k) or 0) for k in ("x", "y", "w", "h"))
        except (TypeError, ValueError):
            continue
        w, h = max(1, min(w, room_cols)), max(1, min(h, room_rows))
        x, y = max(0, min(x, room_cols - w)), max(0, min(y, room_rows - h))
        out.append({"id": str(o.get("id") or uuid.uuid4().hex[:8])[:40], "kind": kind,
                    "label": str(o.get("label") or "")[:40], "x": x, "y": y, "w": w, "h": h})
    return out


def _check_fit(db: Session, rack: Rack, u_pos: int, u_size: int, skip_id: str = ""):
    """랙 범위 안이고 다른 항목과 겹치지 않는지."""
    if not (1 <= u_size <= 12):
        raise HTTPException(400, detail="높이는 1~12U 입니다")
    if u_pos < 1 or u_pos + u_size - 1 > rack.size:
        raise HTTPException(400, detail=f"{rack.name or '랙'}의 1~{rack.size}U 안에 들어가야 합니다 ({u_pos}~{u_pos + u_size - 1}U)")
    for o in db.query(RackItem).filter(RackItem.rack_id == rack.id, RackItem.id != skip_id):
        if u_pos <= o.u_pos + o.u_size - 1 and o.u_pos <= u_pos + u_size - 1:
            name = o.label or (db.get(Device, o.device_id).name if o.device_id and db.get(Device, o.device_id) else o.kind)
            if o.kind == EXT and o.parent_device_id and db.get(Device, o.parent_device_id):
                name = f"{db.get(Device, o.parent_device_id).name} {o.label or '확장 장치'}"
            raise HTTPException(400, detail=f"{o.u_pos}~{o.u_pos + o.u_size - 1}U 에 이미 '{name}' 이(가) 있습니다")


@router.get("")
def list_racks(eng_id: str, site_id: str, db: Session = Depends(get_db)):
    site = _get_valid_site(eng_id, site_id, db)
    devs = {d.id: d for d in site.devices}
    racks = db.query(Rack).filter(Rack.site_id == site_id).order_by(Rack.order_idx, Rack.name).all()
    placed = {i.device_id for r in racks for i in r.items if i.device_id}
    rooms = db.query(RackRoom).filter(RackRoom.site_id == site_id).order_by(RackRoom.order_idx, RackRoom.name).all()
    room_list = []
    for rm in rooms:
        d = _room_dict(rm); d["bg_url"] = d["bg_url"].replace("{eng}", eng_id); room_list.append(d)
    return {"racks": [_rack_dict(r, devs) for r in racks], "rooms": room_list,
            "unplaced": [{"id": d.id, "name": d.name, "model": d.model or "", "serial_no": d.serial_no or "",
                          "dev_type": d.dev_type or "", "status": d.status or ""}
                         for d in sorted(site.devices, key=lambda d: (d.dev_type or "", d.name or ""))
                         if d.id not in placed and d.status != "철수"]}


@router.post("")
def create_rack(eng_id: str, site_id: str, data: RackIn, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    if data.size not in RACK_SIZES:
        raise HTTPException(400, detail="랙 크기는 42U 또는 36U 입니다")
    if not data.name.strip():
        raise HTTPException(400, detail="랙 이름을 입력하세요")
    n = db.query(Rack).filter(Rack.site_id == site_id).count()
    room_id = _get_room(site_id, data.room_id, db).id if data.room_id else None
    r = Rack(id=str(uuid.uuid4()), site_id=site_id, name=data.name.strip(), size=data.size,
             location=data.location or "", memo=data.memo or "", order_idx=n, room_id=room_id,
             facing=data.facing if data.facing in FACINGS else "아래")
    db.add(r); db.commit()
    return _rack_dict(r, {})


@router.put("/{rack_id}")
def update_rack(eng_id: str, site_id: str, rack_id: str, data: RackIn, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    r = _get_rack(site_id, rack_id, db)
    if data.size not in RACK_SIZES:
        raise HTTPException(400, detail="랙 크기는 42U 또는 36U 입니다")
    if not data.name.strip():
        raise HTTPException(400, detail="랙 이름을 입력하세요")
    over = [i for i in r.items if i.u_pos + i.u_size - 1 > data.size]
    if over:
        raise HTTPException(400, detail=f"{data.size}U 위에 놓인 항목이 {len(over)}개 있습니다. 먼저 옮기거나 빼세요")
    r.name, r.size, r.location, r.memo = data.name.strip(), data.size, data.location or "", data.memo or ""
    if data.room_id is not None and data.room_id != (r.room_id or ""):   # 다른 전산실로 옮기면 배치도 자리는 다시 놓는다
        r.room_id = _get_room(site_id, data.room_id, db).id if data.room_id else None
        r.floor_x = r.floor_y = None
    if data.facing in FACINGS and data.facing != r.facing:
        if r.room_id and r.floor_x is not None:
            _check_floor(db, _get_room(site_id, r.room_id, db), r, r.floor_x, r.floor_y, data.facing)
        r.facing = data.facing
    db.commit()
    return {"ok": True}


@router.delete("/{rack_id}")
def delete_rack(eng_id: str, site_id: str, rack_id: str, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    db.delete(_get_rack(site_id, rack_id, db)); db.commit()
    return {"ok": True}


@router.patch("/{rack_id}/floor")
def place_on_floor(eng_id: str, site_id: str, rack_id: str, data: FloorIn, db: Session = Depends(get_db)):
    """배치도에 놓기·옮기기·돌리기 (x 가 None 이면 배치도에서 빼기)."""
    _get_valid_site(eng_id, site_id, db)
    r = _get_rack(site_id, rack_id, db)
    room = _get_room(site_id, data.room_id, db)
    facing = data.facing if data.facing in FACINGS else (r.facing or "아래")
    if data.x is None or data.y is None:
        r.room_id, r.floor_x, r.floor_y = room.id, None, None
    else:
        _check_floor(db, room, r, data.x, data.y, facing)
        r.room_id, r.floor_x, r.floor_y = room.id, data.x, data.y
    r.facing = facing
    db.commit()
    return {"ok": True}


# ── 전산실 배치도 ──────────────────────────────────
def _room_size_ok(cols: int, rows: int):
    if not (5 <= cols <= 120 and 5 <= rows <= 80):
        raise HTTPException(400, detail="격자는 가로 5~120칸, 세로 5~80칸입니다")


@router.post("/rooms")
def create_room(eng_id: str, site_id: str, data: RoomIn, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    if not data.name.strip():
        raise HTTPException(400, detail="전산실 이름을 입력하세요")
    _room_size_ok(data.cols, data.rows)
    n = db.query(RackRoom).filter(RackRoom.site_id == site_id).count()
    rm = RackRoom(id=str(uuid.uuid4()), site_id=site_id, name=data.name.strip(), cols=data.cols, rows=data.rows,
                  memo=data.memo or "", objects=json.dumps(_clean_objs(data.objects or [], data.cols, data.rows), ensure_ascii=False),
                  order_idx=n)
    db.add(rm)
    if n == 0:   # 첫 전산실: 아직 전산실이 없는 랙을 모두 이 전산실 목록에 넣는다 (배치도 자리는 사용자가 놓음)
        for r in db.query(Rack).filter(Rack.site_id == site_id, Rack.room_id.is_(None)):
            r.room_id = rm.id
    db.commit()
    return {"ok": True, "id": rm.id}


@router.put("/rooms/{room_id}")
def update_room(eng_id: str, site_id: str, room_id: str, data: RoomIn, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    rm = _get_room(site_id, room_id, db)
    if not data.name.strip():
        raise HTTPException(400, detail="전산실 이름을 입력하세요")
    _room_size_ok(data.cols, data.rows)
    if (data.cols, data.rows) != (rm.cols, rm.rows):
        for r in db.query(Rack).filter(Rack.room_id == rm.id, Rack.floor_x.isnot(None)):
            w, h = _foot(r.facing or "아래")
            if r.floor_x + w > data.cols or r.floor_y + h > data.rows:
                raise HTTPException(400, detail=f"'{r.name}' 랙이 줄인 격자 밖에 있습니다. 먼저 옮기세요")
    old_cols, old_rows = rm.cols, rm.rows
    rm.name, rm.cols, rm.rows, rm.memo = data.name.strip(), data.cols, data.rows, data.memo or ""
    objs = _clean_objs(_load_objs(rm) if data.objects is None else data.objects, rm.cols, rm.rows)
    # 표시가 배치도에 놓인 랙과 겹치면 거부 — 격자를 줄일 때도(objects 생략) 가장자리 표시가 안쪽으로 밀려 랙 밑에 숨을 수 있음
    if data.objects is not None or (data.cols, data.rows) != (old_cols, old_rows):
        for r in db.query(Rack).filter(Rack.room_id == rm.id, Rack.floor_x.isnot(None)):
            w, h = _foot(r.facing or "아래")
            for ob in objs:
                if r.floor_x < ob["x"] + ob["w"] and ob["x"] < r.floor_x + w and r.floor_y < ob["y"] + ob["h"] and ob["y"] < r.floor_y + h:
                    raise HTTPException(400, detail=f"'{ob['label'] or ob['kind']}' 표시가 '{r.name}' 랙과 겹칩니다"
                                        + ("" if data.objects is not None else " — 격자를 줄이면 가장자리 표시가 안쪽으로 밀립니다. 표시를 먼저 옮기세요"))
    rm.objects = json.dumps(objs, ensure_ascii=False)
    db.commit()
    return {"ok": True}


@router.delete("/rooms/{room_id}")
def delete_room(eng_id: str, site_id: str, room_id: str, db: Session = Depends(get_db)):
    """전산실 삭제: 그 안의 랙은 지우지 않고 '전산실 없음'으로 남긴다."""
    _get_valid_site(eng_id, site_id, db)
    rm = _get_room(site_id, room_id, db)
    for r in db.query(Rack).filter(Rack.room_id == rm.id):
        r.room_id, r.floor_x, r.floor_y = None, None, None
    _rm_file(ROOM_DIR, rm.bg_image)
    db.delete(rm); db.commit()
    return {"ok": True}


def _rm_file(folder: str, name: str):
    if name:
        try: os.remove(os.path.join(folder, name))
        except OSError: pass


def _check_image(name: str, data: bytes, limit: int):
    ext = os.path.splitext(name or "")[1].lower()
    if ext not in IMG_TYPES:
        raise HTTPException(400, detail="그림은 PNG·JPG·WEBP 만 올릴 수 있습니다")
    if len(data) > limit:
        raise HTTPException(400, detail=f"그림은 {limit // 1048576}MB 이하만 올릴 수 있습니다")
    if not (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")):
        raise HTTPException(400, detail="이미지 파일이 아닙니다")
    return ext


@router.post("/rooms/{room_id}/bg")
async def upload_room_bg(eng_id: str, site_id: str, room_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """배경 그림 (가지고 있는 전산실 배치도) — 격자 전체에 맞춰 늘려 흐리게 깐다."""
    _get_valid_site(eng_id, site_id, db)
    rm = _get_room(site_id, room_id, db)
    data = await file.read()
    ext = _check_image(file.filename, data, ROOM_IMG_MAX)
    os.makedirs(ROOM_DIR, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{ext}"
    with open(os.path.join(ROOM_DIR, stored), "wb") as f:
        f.write(data)
    _rm_file(ROOM_DIR, rm.bg_image)
    rm.bg_image = stored
    db.commit()
    return {"ok": True}


@router.delete("/rooms/{room_id}/bg")
def delete_room_bg(eng_id: str, site_id: str, room_id: str, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    rm = _get_room(site_id, room_id, db)
    _rm_file(ROOM_DIR, rm.bg_image)
    rm.bg_image = ""
    db.commit()
    return {"ok": True}


@router.get("/rooms/{room_id}/bg")
def room_bg(eng_id: str, site_id: str, room_id: str, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    rm = _get_room(site_id, room_id, db)
    path = os.path.join(ROOM_DIR, rm.bg_image or "")
    if not rm.bg_image or not os.path.isfile(path):
        raise HTTPException(404)
    return FileResponse(path, media_type=IMG_TYPES[os.path.splitext(rm.bg_image)[1].lower()],
                        headers={"Cache-Control": "private, max-age=86400"})


@router.post("/{rack_id}/items")
def add_item(eng_id: str, site_id: str, rack_id: str, data: ItemIn, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    r = _get_rack(site_id, rack_id, db)
    if data.kind not in KINDS:
        raise HTTPException(400, detail="종류가 올바르지 않습니다")
    dev_id = data.device_id or None
    if data.kind == "장비":
        if not dev_id:
            raise HTTPException(400, detail="놓을 장비를 고르세요")
        dev = db.query(Device).filter(Device.id == dev_id, Device.site_id == site_id).first()
        if not dev:
            raise HTTPException(400, detail="이 사이트의 장비가 아닙니다")
        other = db.query(RackItem).filter(RackItem.device_id == dev_id).first()
        if other:
            rk = db.get(Rack, other.rack_id)
            raise HTTPException(400, detail=f"'{dev.name}' 은(는) 이미 {rk.name if rk else '다른 랙'} {other.u_pos}U 에 있습니다")
    else:
        dev_id = None
    parent = _check_parent(db, site_id, data.parent_device_id) if data.kind == EXT else None
    _check_fit(db, r, data.u_pos, data.u_size)
    it = RackItem(id=str(uuid.uuid4()), rack_id=r.id, device_id=dev_id, kind=data.kind,
                  label=(data.label or "").strip(), u_pos=data.u_pos, u_size=data.u_size, memo=data.memo or "",
                  parent_device_id=parent, model=(data.model or "").strip() if data.kind in WITH_MODEL else "")
    db.add(it); db.commit()
    return {"ok": True, "id": it.id}


@router.patch("/items/{item_id}")
def update_item(eng_id: str, site_id: str, item_id: str, data: ItemUpdate, db: Session = Depends(get_db)):
    """옮기기(rack_id·u_pos)·높이·이름·메모 수정."""
    _get_valid_site(eng_id, site_id, db)
    it = db.query(RackItem).join(Rack, Rack.id == RackItem.rack_id).filter(RackItem.id == item_id, Rack.site_id == site_id).first()
    if not it:
        raise HTTPException(404, detail="랙 항목을 찾을 수 없습니다")
    rack = _get_rack(site_id, data.rack_id, db) if data.rack_id else db.get(Rack, it.rack_id)
    u_pos = it.u_pos if data.u_pos is None else data.u_pos
    u_size = it.u_size if data.u_size is None else data.u_size
    _check_fit(db, rack, u_pos, u_size, skip_id=it.id)
    it.rack_id, it.u_pos, it.u_size = rack.id, u_pos, u_size
    if data.label is not None: it.label = data.label.strip()
    if data.memo is not None: it.memo = data.memo
    if it.kind == EXT and data.parent_device_id is not None:
        it.parent_device_id = _check_parent(db, site_id, data.parent_device_id)
    if it.kind in WITH_MODEL and data.model is not None:
        it.model = data.model.strip()
    db.commit()
    return {"ok": True}


@router.delete("/items/{item_id}")
def delete_item(eng_id: str, site_id: str, item_id: str, db: Session = Depends(get_db)):
    _get_valid_site(eng_id, site_id, db)
    it = db.query(RackItem).join(Rack, Rack.id == RackItem.rack_id).filter(RackItem.id == item_id, Rack.site_id == site_id).first()
    if not it:
        raise HTTPException(404, detail="랙 항목을 찾을 수 없습니다")
    db.delete(it); db.commit()
    return {"ok": True}


# ── 모든 사이트에서 장비 위치 찾기 ─────────────────────
@search_router.get("")
def search_devices(eng_id: str, q: str = "", db: Session = Depends(get_db)):
    """장비명·S/N·모델 일부로 찾기 → 사이트·전산실·랙·U (랙에 없으면 rack 비어 있음). 최대 50건."""
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    sites = {s.id: s for s in db.query(Site).filter(Site.engineer_id == eng_id)}
    if not sites:
        return []
    like = f"%{q}%"
    from sqlalchemy import func, or_
    devs = (db.query(Device).filter(Device.site_id.in_(list(sites)),
                                    or_(func.lower(Device.name).like(like), func.lower(Device.serial_no).like(like),
                                        func.lower(Device.model).like(like)))
            .order_by(Device.name).limit(50).all())
    items = {i.device_id: i for i in db.query(RackItem).filter(RackItem.device_id.in_([d.id for d in devs]))} if devs else {}
    racks = {r.id: r for r in db.query(Rack).filter(Rack.id.in_([i.rack_id for i in items.values()]))} if items else {}
    rooms = {r.id: r for r in db.query(RackRoom).filter(RackRoom.id.in_([r.room_id for r in racks.values() if r.room_id]))} if racks else {}
    out = []
    for d in devs:
        it = items.get(d.id); rk = racks.get(it.rack_id) if it else None; rm = rooms.get(rk.room_id) if rk and rk.room_id else None
        s = sites[d.site_id]
        out.append({"device_id": d.id, "name": d.name, "serial_no": d.serial_no or "", "model": d.model or "",
                    "dev_type": d.dev_type or "", "status": d.status or "", "site_id": s.id, "site_name": s.name,
                    "archived": bool(getattr(s, "archived", False)),
                    "rack_id": rk.id if rk else "", "rack_name": rk.name if rk else "", "room_name": rm.name if rm else "",
                    "item_id": it.id if it else "", "u_pos": it.u_pos if it else None, "u_size": it.u_size if it else None})
    # 랙에 놓인 장비를 먼저
    out.sort(key=lambda x: (not x["rack_id"], x["site_name"], x["name"]))
    return out
