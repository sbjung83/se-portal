"""점검·기술지원·장애처리 규칙 — 여러 날 일정의 지연 기준, 구분을 바꿔도 기술 노트 연결 유지, 예전 저장 API 값 검사."""
from datetime import datetime

import pytest
from fastapi import HTTPException

from database import Entry, TechNote, Incident
from routers import dashboard, incidents, notify, schedules, technotes, todos
from routers.entries import EntryIn, _save

TODAY = "2026-12-23"


def _entry(db, eng, types, day, end="", site=None, **kw):
    data = EntryIn(types=types, title=kw.pop("title", "작업"), day=day, end_date=end, site_id=site.id if site else "",
                   site_name="" if site else "고객사", lead="" if site else "홍길동", **kw)
    return _save(db, eng.id, data, None)


def test_multi_day_not_late_until_last_day(db, eng, make_site):
    """여러 날 일정은 마지막 날이 지나야 지연 — 목록·대시보드 확인할 것·To Do·아침 알림·사이트 목록이 같은 기준
    (예전에는 시작일만 봐서 진행 중인 12/22~24 작업이 12/23 에 '지연 D+1')."""
    s = make_site("가나병원")
    going = _entry(db, eng, ["기술지원"], "2026-12-22", "2026-12-24", s, title="이전 작업")
    chk = _entry(db, eng, ["점검"], "2026-12-21", "2026-12-23", s, title="정기점검")
    old = _entry(db, eng, ["기술지원"], "2026-12-20", "2026-12-22", s, title="끝난 작업")
    one = _entry(db, eng, ["점검"], "2026-12-22", "", s, title="하루 점검")
    late_ids = {going["id"]: False, chk["id"]: False, old["id"]: True, one["id"]: True}

    todo = {t["ref"] for t in todos.compute(db, eng.id, TODAY) if t["kind"] == "일정"}
    assert todo == {k for k, v in late_ids.items() if v}
    d = {t["key"]: t["count"] for t in dashboard._todo(db, eng.id, [s], TODAY)}
    assert d.get("late_sched") == 1 and d.get("late_plan") == 1

    _, sections = notify.build_digest(db, eng.id, datetime(2026, 12, 23, 8, 0))
    sec = dict(sections)
    late = next(v for k, v in sec.items() if k.startswith("지연"))
    today = next(v for k, v in sec.items() if k.startswith("오늘"))
    assert any("끝난 작업" in x for x in late) and any("하루 점검" in x for x in late)
    assert not any("이전 작업" in x or "정기점검" in x for x in late)
    assert any("이전 작업" in x and "~12/24" in x for x in today) and any("정기점검" in x for x in today)

    # 화면 목록이 판단할 수 있게 응답에 마지막 날
    rows = {r["id"]: r for r in schedules.list_schedules(eng.id, month="2026-12", db=db)}
    assert rows[chk["id"]]["end_date"] == "2026-12-23"
    plans = {p["id"]: p for p in technotes.get_work_plans(eng.id, db=db)}
    assert plans[going["id"]]["end_date"] == "2026-12-24"


def test_changing_kind_keeps_technote_link(db, eng, make_site):
    """구분을 바꿔 입력 id 가 바뀌어도(rekey) 기술 노트의 '만든 작업' 연결이 따라감 — 예전에는 작업이 지워진 것처럼 끊겼음."""
    s = make_site("가나병원")
    r = _entry(db, eng, ["기술지원"], "2026-12-22", "", s)
    db.add(TechNote(id="tn-1", engineer_id=eng.id, title="노트", body="본문", entry_id=r["id"], created_at="2026-12-22"))
    db.commit()
    r2 = _save(db, eng.id, EntryIn(types=["점검"], title="작업", day="2026-12-22", site_id=s.id), r["id"])
    assert r2["id"] != r["id"] and db.get(TechNote, "tn-1").entry_id == r2["id"]
    r3 = _save(db, eng.id, EntryIn(types=["장애처리"], title="작업", day="2026-12-22", site_id=s.id), r2["id"])
    assert db.get(TechNote, "tn-1").entry_id == r3["id"]


def test_old_incident_api_checks_values_and_status(db, eng):
    """화면이 쓰지 않는 예전 장애 API 도 공통 입력 창과 같은 값만 받고, 상태를 바꾸면 입력의 완료 여부도 같이."""
    with pytest.raises(HTTPException) as e:
        incidents.create_incident(eng.id, incidents.IncidentIn(title="장애", status="끝"), db=db)
    assert e.value.status_code == 400
    with pytest.raises(HTTPException):
        incidents.create_incident(eng.id, incidents.IncidentIn(title="장애"), db=db)              # 발생 일시 없음
    inc = incidents.create_incident(eng.id, incidents.IncidentIn(title=" 장애 ", occurred_at="2026-12-22T10:00"), db=db)
    assert inc["title"] == "장애"
    for bad in ({"severity": "아주 큼"}, {"recovered_at": "2026-12-22T09:00"}, {"occurred_at": "어제"}, {"title": " "}):
        with pytest.raises(HTTPException) as e:
            incidents.update_incident(eng.id, inc["id"], incidents.IncidentUpdate(**bad), db=db)
        assert e.value.status_code == 400
    incidents.update_incident(eng.id, inc["id"], incidents.IncidentUpdate(status="완료"), db=db)
    assert db.query(Entry).filter(Entry.inc_id == inc["id"]).one().status == "완료"      # 상태는 하나
    incidents.update_incident(eng.id, inc["id"], incidents.IncidentUpdate(status="처리중"), db=db)
    assert db.query(Entry).filter(Entry.inc_id == inc["id"]).one().status == "예정"


def test_old_workplan_and_schedule_api_checks(db, eng, make_site):
    s = make_site("가나병원")
    for bad in ({"title": " "}, {"title": "x", "status": "끝"}, {"title": "x", "work_date": "12/22"}):
        with pytest.raises(HTTPException) as e:
            technotes.create_work_plan(eng.id, technotes.WorkPlanIn(**bad), db=db)
        assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:                                   # 없는 id 로 새 기록을 만들지 않음
        technotes.create_work_plan(eng.id, technotes.WorkPlanIn(id="sched-like", title="x"), db=db)
    assert e.value.status_code == 404
    p = technotes.create_work_plan(eng.id, technotes.WorkPlanIn(title="작업", work_date="2026-12-22T09:00",
                                                                 support_type="납품,모름"), db=db)
    assert p["id"].startswith("wp-") and p["support_type"] == "납품"
    with pytest.raises(HTTPException):
        technotes.update_work_plan(eng.id, p["id"], technotes.WorkPlanUpdate(work_date="내일"), db=db)

    sch = schedules.create_schedule(eng.id, schedules.ScheduleIn(site_id=s.id, title="점검", sched_date="2026-12-22"), db=db)
    r = schedules.update_schedule(eng.id, sch["id"], schedules.ScheduleUpdate(sched_date="2026-12-24T10:00"), db=db)
    assert r["sched_date"] == "2026-12-24"                                    # 날짜 칸에 시간이 붙지 않음


# ── 팀 지원이력 (팀장, routers/team.py /history) ──
def test_team_history_by_engineer(db, eng, make_site):
    """엔지니어마다 자기 기록만, 고른 해만, 긴 MOP 칸은 빼고 돌려준다. 사용 중지된 사람도 기록이 있으면 나온다."""
    import database
    from routers.team import team_history
    site = make_site()
    db.add(database.User(id="u1", username="u1", password="x", engineer_id=eng.id, approved=True, position="대리"))
    db.add(database.Engineer(id="e2", name="둘째"))
    db.commit()
    database.new_schedule(db, eng.id, site.id, "정기점검", "2026-12-02", status="완료", extra_types="기술지원")
    database.new_workplan(db, eng.id, "작년 작업", work_date="2025-12-02", site=site.name, status="완료", support_type="기술지원")
    database.new_workplan(db, "e2", "펌웨어", work_date="2026-12-03", site="다라병원", status="예정", support_type="납품", mop_content="긴 절차")
    database.new_incident(db, "e2", "디스크 장애", site="다라병원", occurred_at="2026-12-04T10:00", status="접수", severity="보통")
    db.commit()
    a, b = team_history(2026, db)["engineers"]
    assert (a["name"], a["position"], [s["title"] for s in a["schedules"]]) == ("테스터", "대리", ["정기점검"])
    assert [(p["title"], p["from_schedule"]) for p in a["plans"]] == [("정기점검", True)] and a["incidents"] == []
    assert b["name"] == "둘째 (사용 중지)" and [p["title"] for p in b["plans"]] == ["펌웨어"]
    assert "mop_content" not in b["plans"][0] and [i["title"] for i in b["incidents"]] == ["디스크 장애"]
    assert [p["title"] for p in team_history(2025, db)["engineers"][0]["plans"]] == ["작년 작업"]


def test_team_api_is_lead_only():
    """팀 API 전체는 팀장만 (app.py 등록)."""
    from fastapi import HTTPException
    from routers.auth import require_lead
    with pytest.raises(HTTPException) as e:
        require_lead({"is_lead": False})
    assert e.value.status_code == 403


def test_companion_records_only_joint_work(db, eng, make_site):
    """본인 '전체 이력'에 넣을 동행 기록: 작업자에 내 이름이 있거나 같은 날·고객사에 함께 등록한 것만 — 남의 다른 기록은 주지 않는다."""
    import database
    from routers.entries import companions
    site = make_site("가나 병원")
    db.add(database.Engineer(id="e2", name="둘째"))
    db.commit()
    def wp(eid, title, day, place, worker, kind="기술지원"):
        database.new_workplan(db, eid, title, work_date=day, site=place, status="완료", support_type=kind, worker=worker)
    wp("e2", "작업자에 나", "2026-12-01", "다라병원", "둘째, 테스터")
    wp("e2", "남의 일", "2026-12-02", "다라병원", "둘째")
    wp(eng.id, "증설", "2026-12-03", site.name, "테스터")
    wp("e2", "증설 지원", "2026-12-03", "가나병원", "둘째")                    # 각자 등록 (띄어쓰기 다름, 구분 겹침)
    wp("e2", "비슷한 이름", "2026-12-04", "다라병원", "둘째, 테스터2")
    wp("e2", "작년", "2025-12-01", "다라병원", "둘째, 테스터")
    db.commit()
    got = companions(eng.id, 2026, db)
    assert [m["name"] for m in got] == ["둘째"]
    assert sorted(p["title"] for p in got[0]["plans"]) == ["작업자에 나", "증설 지원"]
    assert "mop_content" not in got[0]["plans"][0]
    assert [p["title"] for p in companions("e2", 2026, db)[0]["plans"]] == ["증설"]
