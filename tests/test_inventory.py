"""재고 관리 (routers/inventory.py): 권한(재고 담당·관리자 / 출고·반납은 누구나), 수량·시리얼 입출고, 이력, 부족 To Do, 장비 이력."""
import uuid

import pytest
from fastapi import HTTPException

import database
from database import User, Device, InvMove
from routers import inventory as inv, todos, sites, auth


def _user(db, eng, admin=False, is_inv=False):
    u = User(id=str(uuid.uuid4()), username=f"u{uuid.uuid4().hex[:6]}", password="x", engineer_id=eng.id,
             is_admin=admin, is_inv=is_inv, approved=True)
    db.add(u)
    db.commit()
    return {"user_id": u.id, "engineer_id": eng.id, "engineer_name": eng.name, "is_admin": admin}


def _other(db, name="다른사람"):
    e = database.Engineer(id=str(uuid.uuid4()), name=name)
    db.add(e)
    db.commit()
    return e


def test_permissions_and_quantity_flow(db, eng, make_site):
    me = _user(db, eng)                                    # 담당 아님
    with pytest.raises(HTTPException) as e:
        inv.create_item(inv.ItemIn(model="1.2TB SAS"), user=me, db=db)
    assert e.value.status_code == 403
    boss = _user(db, _other(db, "담당자"), is_inv=True)
    assert inv.list_inventory(user=boss, db=db)["can_manage"] and not inv.list_inventory(user=me, db=db)["can_manage"]
    assert inv.list_inventory(user=me, db=db)["managers"] == ["담당자"]
    loc = inv.create_location(inv.LocIn(name="창고 A"), user=boss, db=db)
    it = inv.create_item(inv.ItemIn(kind="부품", category="디스크·SSD", vendor="Dell", model="1.2TB 10K SAS", part_no="400-AJPI",
                                    min_qty=3, location_id=loc["id"]), user=boss, db=db)
    with pytest.raises(HTTPException):                     # 분류는 구분에 맞는 것만
        inv.create_item(inv.ItemIn(kind="장비", category="메모리", model="x"), user=boss, db=db)
    with pytest.raises(HTTPException):                     # 입고는 담당만
        inv.stock_in(it["id"], inv.InIn(qty=5), user=me, db=db)
    r = inv.stock_in(it["id"], inv.InIn(qty=5, memo="구매"), user=boss, db=db)
    assert r["stock"] == 5 and not r["low"] and r["location"] == "창고 A"

    site = make_site("가나병원")
    dev = Device(id="d1", site_id=site.id, name="DB01", serial_no="SN1")
    db.add(dev)
    database.new_incident(db, eng.id, "디스크 장애", site="가나병원", occurred_at="2026-12-20T10:00", id="inc-1")
    db.commit()
    ent = database.Incident.query(db).filter(database.Incident.id == "inc-1").one().e
    with pytest.raises(HTTPException):                     # 재고보다 많이
        inv.stock_out(it["id"], inv.OutIn(qty=6, site_id=site.id), user=me, db=db)
    with pytest.raises(HTTPException):                     # 사이트도 출고처도 없음
        inv.stock_out(it["id"], inv.OutIn(qty=1), user=me, db=db)
    with pytest.raises(HTTPException):                     # 남의 사이트(담당자는 내 사이트를 못 고름)
        inv.stock_out(it["id"], inv.OutIn(qty=1, site_id=site.id), user=boss, db=db)
    r = inv.stock_out(it["id"], inv.OutIn(qty=3, site_id=site.id, device_id="d1", entry_id=ent.id), user=me, db=db)
    assert r["stock"] == 2 and r["low"]
    m = db.query(InvMove).filter(InvMove.kind == "출고").one()
    assert m.qty == -3 and m.stock_after == 2 and m.site_name == "가나병원" and m.device_name == "DB01 (SN1)"
    assert "장애" in m.entry_label and m.engineer_name == eng.name
    # 장비 이력에 보임
    hist = sites.device_history(eng.id, site.id, "d1", db=db)["items"]
    assert any(x["kinds"] == ["재고 출고"] and x["open_inventory"] == it["id"] for x in hist)
    # 반납·조정
    assert inv.stock_return(it["id"], inv.OutIn(qty=1, site_id=site.id), user=me, db=db)["stock"] == 3
    with pytest.raises(HTTPException):
        inv.adjust(it["id"], inv.AdjustIn(qty=1), user=me, db=db)
    assert inv.adjust(it["id"], inv.AdjustIn(qty=1, memo="실사"), user=boss, db=db)["stock"] == 1
    with pytest.raises(HTTPException):                     # 재고가 남은 품목은 못 지움
        inv.delete_item(it["id"], user=boss, db=db)
    with pytest.raises(HTTPException):                     # 둔 품목이 있는 위치는 못 지움
        inv.delete_location(loc["id"], user=boss, db=db)
    kinds = [x["kind"] for x in inv.list_moves(db=db)]
    assert kinds == ["조정", "반납", "출고", "입고"]
    assert [x["kind"] for x in inv.list_moves(q="가나병원", db=db)] == ["반납", "출고"]

    # 최소 수량 부족 → 재고 담당의 To Do (담당 아닌 사람은 안 나옴)
    t = {x["key"]: x for x in todos.compute(db, boss["engineer_id"])}
    assert t["go:inv_low"]["go"] == "inventory" and "1/3" in t["go:inv_low"]["sub"]
    assert "go:inv_low" not in {x["key"] for x in todos.compute(db, eng.id)}


def test_serial_flow_and_admin_without_managers(db, eng, make_site):
    admin = _user(db, eng, admin=True)                     # 담당이 없으면 관리자가 고치고 To Do 도 관리자
    it = inv.create_item(inv.ItemIn(kind="장비", category="서버", vendor="Lenovo", model="SR650 V3", track="시리얼", min_qty=1),
                         user=admin, db=db)
    with pytest.raises(HTTPException):
        inv.stock_in(it["id"], inv.InIn(), user=admin, db=db)
    r = inv.stock_in(it["id"], inv.InIn(serials=["A1", " A2 ", "", "A1"]), user=admin, db=db)
    assert r["stock"] == 2 and r["units_count"]["재고"] == 2
    with pytest.raises(HTTPException):                     # 같은 시리얼 다시
        inv.stock_in(it["id"], inv.InIn(serials=["A2"]), user=admin, db=db)
    units = {u["serial_no"]: u["id"] for u in inv.get_item(it["id"], db=db)["units"]}
    r = inv.stock_out(it["id"], inv.OutIn(unit_ids=[units["A1"]], to_text="사내 테스트"), user=admin, db=db)
    assert r["stock"] == 1 and r["units_count"]["출고"] == 1
    with pytest.raises(HTTPException):                     # 출고된 것을 또 출고
        inv.stock_out(it["id"], inv.OutIn(unit_ids=[units["A1"]], to_text="x"), user=admin, db=db)
    with pytest.raises(HTTPException):                     # 출고된 것은 상태 바꾸기 대신 반납
        inv.update_unit(units["A1"], inv.UnitIn(serial_no="A1", status="재고"), user=admin, db=db)
    r = inv.stock_return(it["id"], inv.OutIn(unit_ids=[units["A1"]], status="불량"), user=admin, db=db)
    assert r["stock"] == 1 and r["units_count"]["불량"] == 1
    inv.update_unit(units["A2"], inv.UnitIn(serial_no="A2", status="폐기", memo="파손"), user=admin, db=db)
    it2 = inv.get_item(it["id"], db=db)
    assert it2["item"]["stock"] == 0 and it2["item"]["low"]
    assert it2["moves"][0]["kind"] == "상태 변경" and "재고 → 폐기" in it2["moves"][0]["memo"]
    assert "go:inv_low" in {x["key"] for x in todos.compute(db, eng.id)}
    with pytest.raises(HTTPException):                     # 재고·이력 있으면 관리 방식 못 바꿈
        inv.update_item(it["id"], inv.ItemIn(kind="장비", model="SR650 V3", track="수량"), user=admin, db=db)
    assert inv.delete_item(it["id"], user=admin, db=db)["archived"]    # 이력이 있으니 보관
    assert db.query(InvMove).count() > 0


def test_assign_manager(db, eng):
    admin = _user(db, eng, admin=True)
    other = _other(db)
    u = User(id="u2", username="u2", password="x", engineer_id=other.id, approved=True)
    db.add(u)
    db.commit()
    auth.set_inv("u2", auth.LeadIn(on=True), current=admin, db=db)
    assert db.get(User, "u2").is_inv and next(x for x in auth.list_users(current=admin, db=db) if x["id"] == "u2")["is_inv"]
    assert inv.managers(db) == [other.id]


def test_review_fixes(db, eng, make_site):
    """코드 리뷰(12-25)에서 나온 것: 반납으로 재고 늘리기·반납 위치·지우기·관리 방식·지운 위치·엑셀 수식."""
    me = _user(db, eng)
    boss = _user(db, _other(db, "담당자"), is_inv=True)
    a = inv.create_location(inv.LocIn(name="창고 A"), user=boss, db=db)
    b = inv.create_location(inv.LocIn(name="창고 B"), user=boss, db=db)
    it = inv.create_item(inv.ItemIn(model="300GB SAS", location_id=a["id"]), user=boss, db=db)
    # 재고 0 품목을 누구나 '반납'해 재고를 만들 수 없음 — 나간 만큼만
    with pytest.raises(HTTPException) as e:
        inv.stock_return(it["id"], inv.OutIn(qty=100, to_text="x"), user=me, db=db)
    assert "0개" in e.value.detail
    inv.stock_in(it["id"], inv.InIn(qty=5), user=boss, db=db)
    site = make_site("가나병원")
    db.add(Device(id="d9", site_id=site.id, name="DB09"))
    db.commit()
    inv.stock_out(it["id"], inv.OutIn(qty=2, site_id=site.id, device_id="d9"), user=me, db=db)
    with pytest.raises(HTTPException):
        inv.stock_return(it["id"], inv.OutIn(qty=3, site_id=site.id), user=me, db=db)
    # 담당이 아닌 사람의 반납은 보관 위치를 못 바꿈
    r = inv.stock_return(it["id"], inv.OutIn(qty=1, site_id=site.id, location_id=b["id"]), user=me, db=db)
    assert r["stock"] == 4 and r["location"] == "창고 A"
    # 남이 출고한 것은 담당이 아니면 반납 못 함 (자기가 꺼낸 만큼만)
    other = _user(db, _other(db, "다른엔지니어"))
    with pytest.raises(HTTPException) as e:
        inv.stock_return(it["id"], inv.OutIn(qty=1, to_text="x"), user=other, db=db)
    assert "내가 출고한 수(0개)" in e.value.detail
    # 이력이 있는 품목은 지우지 않고 보관(숨김) — 장비 이력의 출고 기록이 남음, 소모성 부품도 지울 수 있음
    with pytest.raises(HTTPException):                     # 재고가 남으면 거부
        inv.delete_item(it["id"], user=boss, db=db)
    inv.adjust(it["id"], inv.AdjustIn(qty=0), user=boss, db=db)
    assert inv.delete_item(it["id"], user=boss, db=db) == {"ok": True, "archived": True}
    assert db.get(database.InvItem, it["id"]) and db.query(InvMove).filter(InvMove.device_id == "d9").count()
    assert [x["archived"] for x in inv.list_inventory(user=boss, db=db)["items"] if x["id"] == it["id"]] == [True]
    with pytest.raises(HTTPException):                     # 보관한 품목은 입고·출고 거부
        inv.stock_in(it["id"], inv.InIn(qty=1), user=boss, db=db)
    assert not inv.restore_item(it["id"], user=boss, db=db)["archived"]
    empty = inv.create_item(inv.ItemIn(model="새 품목"), user=boss, db=db)   # 이력 없는 품목은 진짜 삭제
    assert inv.delete_item(empty["id"], user=boss, db=db)["archived"] is False and not db.get(database.InvItem, empty["id"])
    # 재고가 0 이어도 이력이 있으면 관리 방식을 못 바꿈
    with pytest.raises(HTTPException):
        inv.update_item(it["id"], inv.ItemIn(model="300GB SAS", track="시리얼"), user=boss, db=db)
    # 출고된 시리얼의 위치를 지운 뒤 반납하면 지운 위치를 되살리지 않음
    s = inv.create_item(inv.ItemIn(kind="장비", category="서버", model="SR650", track="시리얼"), user=boss, db=db)
    inv.stock_in(s["id"], inv.InIn(serials=["Z1"], location_id=b["id"]), user=boss, db=db)
    uid = inv.get_item(s["id"], db=db)["units"][0]["id"]
    inv.stock_out(s["id"], inv.OutIn(unit_ids=[uid], to_text="사내"), user=me, db=db)
    inv.delete_location(b["id"], user=boss, db=db)
    inv.stock_return(s["id"], inv.OutIn(unit_ids=[uid]), user=me, db=db)
    assert db.get(database.InvUnit, uid).location_id == ""
    # 엑셀: '=' 로 시작하는 메모는 계산식이 아닌 글자
    inv.stock_out(s["id"], inv.OutIn(unit_ids=[uid], to_text="x", memo='=HYPERLINK("http://e/","a")\x0b\x1b[0m'), user=me, db=db)
    import io
    from openpyxl import load_workbook
    resp = inv.export(db=db)
    import asyncio

    async def _read():
        return b"".join([c async for c in resp.body_iterator])
    body = asyncio.run(_read())
    ws = load_workbook(io.BytesIO(body))["입출고 이력"]
    cell = next(c for row in ws.iter_rows() for c in row if isinstance(c.value, str) and "HYPERLINK" in c.value)
    assert cell.data_type == "s" and "\x0b" not in cell.value and "\x1b" not in cell.value   # 제어 문자가 있어도 500 이 아님


def test_items_before_0030_count_as_live(db, eng):
    """마이그레이션 0030 전에 만든 품목(archived = NULL)도 보관 아님 — SQL `archived != 1` 로 거르면 위치 건수에서 빠졌음."""
    boss = _user(db, eng, admin=True)
    loc = inv.create_location(inv.LocIn(name="본사 창고"), user=boss, db=db)
    it = inv.create_item(inv.ItemIn(model="옛 품목", location_id=loc["id"]), user=boss, db=db)
    db.query(database.InvItem).filter(database.InvItem.id == it["id"]).update({"archived": None})
    db.commit()
    d = inv.list_inventory(user=boss, db=db)
    assert d["locations"][0]["count"] == 1 and d["items"][0]["archived"] is False
    inv.stock_in(it["id"], inv.InIn(qty=1), user=boss, db=db)          # 입고도 됨
