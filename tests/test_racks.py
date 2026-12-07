"""랙 실장도: 장비가 아닌 항목(콘솔 등) 저장 규칙."""
from routers import racks


def _rack(db, eng, site):
    return racks.create_rack(eng.id, site.id, racks.RackIn(name="A01"), db)["id"]


def _items(db, eng, site):
    return [i for r in racks.list_racks(eng.id, site.id, db)["racks"] for i in r["items"]]


def test_console_keeps_form_and_model(db, eng, make_site):
    site = make_site()
    rid = _rack(db, eng, site)
    iid = racks.add_item(eng.id, site.id, rid, racks.ItemIn(kind="콘솔", label="KVM 일체형 콘솔",
                                                                  model="LCD 콘솔 KVM 1x8", u_pos=20), db)["id"]
    it = next(i for i in _items(db, eng, site) if i["id"] == iid)
    assert (it["kind"], it["label"], it["model"], it["u_size"]) == ("콘솔", "KVM 일체형 콘솔", "LCD 콘솔 KVM 1x8", 1)
    racks.update_item(eng.id, site.id, iid, racks.ItemUpdate(model="TFT 18.5"), db)
    assert next(i for i in _items(db, eng, site) if i["id"] == iid)["model"] == "TFT 18.5"


def test_plain_kinds_do_not_store_model(db, eng, make_site):
    site = make_site()
    rid = _rack(db, eng, site)
    iid = racks.add_item(eng.id, site.id, rid, racks.ItemIn(kind="PDU", label="PDU-A", model="x", u_pos=1), db)["id"]
    assert next(i for i in _items(db, eng, site) if i["id"] == iid)["model"] == ""
