"""대시보드 이번 주 시간표: 여러 날 일정(구글 캘린더 종료일 포함)은 종료일을 함께 보내고,
지난주에 시작해 이번 주에 끝난 완료 일정도 이번 주에 들어온다(화면은 걸친 날만큼 막대 하나)."""
from datetime import datetime, timedelta

import database
from routers import dashboard


def test_week_sends_end_date_and_spanning_done(db, eng, make_site):
    now = datetime.now()
    mon = now - timedelta(days=now.weekday())
    d = lambda n: (mon + timedelta(days=n)).strftime("%Y-%m-%d")
    s = make_site("가나병원")
    database.new_schedule(db, eng.id, s.id, "이틀 점검", d(1), end_date=d(2))
    database.new_workplan(db, eng.id, "지난주부터 이전 작업", work_date=d(-2) + "T09:00", site="가나병원",
                          status="완료", end_date=d(1))
    database.new_workplan(db, eng.id, "지난주에 끝난 작업", work_date=d(-3) + "T09:00", site="가나병원",
                          status="완료", end_date=d(-2))
    db.commit()
    w = dashboard.get_dashboard(eng.id, db)["week"]
    assert [(x["title"], x["end_date"]) for x in w["schedules"]] == [("이틀 점검", d(2))]
    assert [(x["title"], x["end_date"]) for x in w["workplans"]] == [("지난주부터 이전 작업", d(1))]
