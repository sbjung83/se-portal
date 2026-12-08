"""개인 경비(routers/expenses.py) — 지출 줄 추가 위치."""
from routers import expenses


def _add(db, eng, ym="2026-11", day=""):
    return expenses.add_item(eng.id, expenses.ItemNew(month=ym, spend_date=day), db)


def test_new_row_goes_to_bottom(db, eng):
    """목록이 날짜순이라, 날짜를 안 준 새 줄은 이미 있는 가장 늦은 날짜로 → 맨 아래에 생긴다 (예전엔 1일·오늘로 들어가 위에 끼었음)."""
    st = _add(db, eng)
    first = st["items"][0]
    assert first["spend_date"] == "2026-11-01"                 # 지난달·빈 목록 = 1일
    expenses.update_item(eng.id, first["id"], expenses.ItemUpdate(spend_date="2026-11-20"), db)
    st = _add(db, eng)
    assert [i["spend_date"] for i in st["items"]] == ["2026-11-20", "2026-11-20"]
    assert st["items"][-1]["id"] != first["id"]                 # 새 줄이 아래
    st = _add(db, eng, day="2026-11-03")                        # 날짜를 주면 그 날짜 (정렬대로 위로)
    assert st["items"][0]["spend_date"] == "2026-11-03"
    st = _add(db, eng)
    assert st["items"][-1]["spend_date"] == "2026-11-20" and len(st["items"]) == 4
