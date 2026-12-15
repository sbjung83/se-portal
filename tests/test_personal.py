"""개인 일정 (routers/personal.py): 등록·수정·삭제·기간/검색, 본인 것만, 주간보고서에 안 들어감."""
import pytest
from fastapi import HTTPException

import database
from routers import personal


def _add(db, eng, **kw):
    base = dict(day="2026-12-15", title="PowerVC 배포 테스트", category="개인 테스트")
    base.update(kw)
    return personal.add_event(eng.id, personal.EventIn(**base), db)


def test_crud_and_filters(db, eng):
    a = _add(db, eng, time="10:00", memo="이미지 배포", record="성공, 12분")
    _add(db, eng, day="2026-12-20", title="사내 교육", category="사내 업무")
    _add(db, eng, day="2026-11-02", title="옛 테스트")
    assert [r["title"] for r in personal.list_events(eng.id, start="2026-12-14", end="2026-12-20", db=db)] == ["사내 교육", "PowerVC 배포 테스트"]
    assert [r["title"] for r in personal.list_events(eng.id, q="12분", db=db)] == ["PowerVC 배포 테스트"]
    assert [r["title"] for r in personal.list_events(eng.id, category="사내 업무", db=db)] == ["사내 교육"]
    r = personal.update_event(eng.id, a["id"], personal.EventUpdate(done=True, record="성공, 12분 · 재부팅 1회"), db)
    assert r["done"] and r["record"].endswith("재부팅 1회") and r["time"] == "10:00"
    assert personal.delete_event(eng.id, a["id"], db) == {"ok": True}
    assert len(personal.list_events(eng.id, db=db)) == 2


@pytest.mark.parametrize("kw", [dict(title="  "), dict(day="2026/12/15"), dict(time="25:00"), dict(category="점검")])
def test_validation(db, eng, kw):
    with pytest.raises(HTTPException):
        _add(db, eng, **kw)


def test_owner_only_and_not_in_entries(db, eng):
    a = _add(db, eng)
    other = database.Engineer(id="other", name="남")
    db.add(other); db.commit()
    with pytest.raises(HTTPException):
        personal.update_event("other", a["id"], personal.EventUpdate(done=True), db)
    assert personal.list_events("other", db=db) == []
    assert db.query(database.Entry).count() == 0        # 점검·기술지원 표(주간보고서 원본)에는 아무것도 안 생김


def test_multi_day(db, eng):
    """여러 날 일정: 기간이 겹치면 나옴(지난주 시작 → 이번 주), 종료일 < 시작일 거부, 같은 날이면 하루로."""
    a = _add(db, eng, day="2026-12-10", end_day="2026-12-16", title="클러스터 구성 테스트")
    _add(db, eng, day="2026-12-01", end_day="2026-12-05", title="지난 일")
    assert a["end_day"] == "2026-12-16"
    assert [r["title"] for r in personal.list_events(eng.id, start="2026-12-14", end="2026-12-20", db=db)] == ["클러스터 구성 테스트"]
    assert personal.list_events(eng.id, start="2026-12-17", end="2026-12-20", db=db) == []
    with pytest.raises(HTTPException):
        _add(db, eng, day="2026-12-10", end_day="2026-12-09")
    assert _add(db, eng, day="2026-12-11", end_day="2026-12-11")["end_day"] == ""
    with pytest.raises(HTTPException):                    # 종료일만 바꿀 때도 지금 시작일과 비교
        personal.update_event(eng.id, a["id"], personal.EventUpdate(end_day="2026-12-01"), db)
    r = personal.update_event(eng.id, a["id"], personal.EventUpdate(day="2026-12-20"), db)
    assert r["day"] == "2026-12-20" and r["end_day"] == ""          # 시작일을 종료일 뒤로 → 하루 일정
