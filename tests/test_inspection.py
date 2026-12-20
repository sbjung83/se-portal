"""점검 이행 (inspection.py): 지원 계약의 점검 주기(월간/분기)별로 기간마다 같은 유형 점검이 '완료'인지."""
import pytest
from fastapi import HTTPException

import inspection
from database import SupportContract, new_schedule
from routers import contracts as con_r, sites as sites_r

TODAY = "2026-12-05"


def _con(db, site, cycle, start="2026-10-01", end="2027-09-30", created="", cid=None):
    c = SupportContract(id=cid or f"c-{cycle}-{start}", site_id=site.id, kind="자체 유지보수", title=f"{cycle} 점검",
                        check_cycle=cycle, start_date=start, end_date=end, created_at=created)
    db.add(c); db.commit()
    return c


def _chk(db, eng, site, day, typ, status="완료"):
    new_schedule(db, eng.id, site.id, f"{typ} 점검", day, sched_type=typ, status=status)
    db.commit()


@pytest.fixture
def site(db, eng, make_site):
    s = make_site("가나병원")
    _con(db, s, "월간"); _con(db, s, "분기")
    _chk(db, eng, s, "2026-10-12", "월간")                 # 10월 월간 완료
    _chk(db, eng, s, "2026-11-20", "월간", "예정")          # 11월은 예정만 → 지나서 누락
    _chk(db, eng, s, "2026-12-03", "분기")                 # 12월 분기 완료 — 12월 월간은 대신하지 않음
    db.refresh(s)
    return s


def test_year_cells_by_cycle(site):
    rows = {r["cycle"]: r for r in inspection.site_year(site, "2026", TODAY)}
    assert list(rows) == ["월간", "분기"]
    m = [c["state"] for c in rows["월간"]["cells"]]
    assert m[:9] == ["out"] * 9                                        # 계약 시작(10월) 전
    assert m[9:] == ["done", "miss", "none"]                            # 10월 완료 / 11월 예정만 = 누락 / 12월 분기만 = 일정 없음
    assert rows["월간"]["cells"][9]["done"][0]["day"] == "2026-10-12"
    q = [c["state"] for c in rows["분기"]["cells"]]
    assert q == ["out", "out", "out", "done"]
    nxt = [c["state"] for c in inspection.site_year(site, "2027", TODAY)[0]["cells"]]
    assert nxt[:9] == ["future"] * 9 and nxt[9:] == ["out"] * 3        # 계약 끝(2027-09) 뒤


def test_status_missing_late_due(site):
    st = inspection.site_status(site, TODAY)
    assert st["cycles"] == ["월간", "분기"]
    assert st["missing"] == "12월"                                     # 4분기는 완료
    assert [(x["cycle"], x["label"]) for x in st["late"]] == [("월간", "11월")]
    assert st["due"] == []
    st = inspection.site_status(site, "2026-12-26")                     # 기간 끝 7일 안
    assert [(d["cycle"], d["label"], d["end"]) for d in st["due"]] == [("월간", "12월", "2026-12-31")]
    assert sites_r.check_missing(site, TODAY) == "12월"


def test_late_window_and_year_label(db, eng, make_site):
    s = make_site("다라병원")
    _con(db, s, "월간", start="2025-01-01")
    db.refresh(s)
    late = inspection.site_status(s, "2026-02-10")["late"]
    assert [x["label"] for x in late] == [f"25년 {m}월" for m in range(2, 13)] + ["1월"]    # 이번 달 앞 12달


def test_empty_start_uses_created_month_and_archived(db, eng, make_site):
    s = make_site("마바병원")
    _con(db, s, "분기", start="", end="", created="2026-11-03 10:00")
    db.refresh(s)
    cells = inspection.site_year(s, "2026", TODAY)[0]["cells"]
    assert [c["state"] for c in cells] == ["out", "out", "out", "none"]
    s.archived = True; db.commit()
    assert inspection.site_status(s, TODAY)["cycles"] == [] and inspection.site_year(s, "2026", TODAY) == []


def test_contract_api_cycle(db, eng, make_site):
    s = make_site("사아병원")
    body = dict(kind="자체 유지보수", title="서버 월간", end_date="2027-12-31", check_cycle="월간")
    r = con_r.create_contract(eng.id, s.id, con_r.ContractIn(**body), db)
    got = con_r.list_contracts(eng.id, s.id, db)["contracts"][0]
    assert got["check_cycle"] == "월간"
    with pytest.raises(HTTPException) as ex:
        con_r.update_contract(eng.id, s.id, r["id"], con_r.ContractIn(**{**body, "check_cycle": "반기"}), db)
    assert ex.value.status_code == 400
    con_r.update_contract(eng.id, s.id, r["id"], con_r.ContractIn(**{**body, "check_cycle": ""}), db)
    assert con_r.list_contracts(eng.id, s.id, db)["contracts"][0]["check_cycle"] == ""


def test_site_list_and_inspection_api(db, eng, site, make_site):
    make_site("주기없는병원")
    row = next(x for x in sites_r.list_sites(eng.id, db) if x["id"] == site.id)
    assert row["check_cycles"] == ["월간", "분기"] and "check_cycle" not in row
    d = sites_r.inspection_year(eng.id, "2026", db)
    assert [(r["site"], r["cycle"]) for r in d["rows"]] == [("가나병원", "월간"), ("가나병원", "분기")]
    assert [x["name"] for x in d["no_cycle"]] == ["주기없는병원"]
    assert len(d["rows"][0]["cells"]) == 12 and len(d["rows"][1]["cells"]) == 4


def test_dashboard_todo_and_morning_digest(db, eng, site):
    from datetime import datetime
    from routers import dashboard, notify
    todo = {t["key"]: t for t in dashboard._todo(db, eng.id, [site], "2026-12-26")}
    assert todo["check_missing"]["detail"] == "가나병원(12월)"
    assert todo["check_late"]["count"] == 1 and todo["check_late"]["detail"] == "가나병원(11월)"
    _, sections = notify.build_digest(db, eng.id, datetime(2026, 12, 26, 8, 0))
    sec = dict(sections)
    due = next(v for k, v in sec.items() if k.startswith("점검 기간 끝"))
    assert due == ["가나병원 — 12월 월간 점검 아직 완료 안 함 (기간 끝 12/31(목), 일정 없음)"]
    assert not any(k.startswith("점검 일정 없는") for k in sec)        # 위에 나온 것은 두 번 안 나옴
