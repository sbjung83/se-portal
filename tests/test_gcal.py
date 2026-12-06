"""구글 캘린더 가져오기 규칙 (routers/gcal.py)."""
import uuid
from datetime import date

import pytest

from database import CalendarLink, Schedule, WorkPlan, Incident, CalendarEvent, new_schedule
from routers.gcal import parse_title, classify, parse_ics, desc_title, sync_engineer


# ── 제목 해석 ──
@pytest.mark.parametrize("summary, expected", [
    ("[점검] 가나병원 - 테스터", ("점검", "가나병원", ["테스터"])),
    ("[기술지원] 가-나 병원 - 테스터, 홍길동", ("기술지원", "가-나 병원", ["테스터", "홍길동"])),
    ("[점검] 가나 - 다라 - 테스터/홍길동", ("점검", "가나 - 다라", ["테스터", "홍길동"])),
    ("점검 가나병원 - 테스터", None),
    ("[점검] 가나병원", None),
    ("", None),
])
def test_parse_title(summary, expected):
    assert parse_title(summary) == expected


@pytest.mark.parametrize("tag, expected", [
    ("점검", ("점검", "월간", [], False)),
    ("PM", ("점검", "월간", [], False)),
    ("분기점검", ("점검", "분기", [], False)),
    ("특별점검", ("점검", "특별", [], False)),
    ("점검 및 기술지원", ("점검", "월간", ["기술지원"], False)),
    ("점검/장애처리", ("점검", "월간", [], True)),
    ("기술지원", ("기술지원", "기술지원", [], False)),
    ("기술지원 및 장애처리", ("기술지원", "기술지원", [], True)),
    ("장애처리", ("장애처리", "", [], True)),
    ("회식", ("", "", [], False)),
    ("점검 회의", ("", "", [], False)),               # 모르는 단어가 섞이면 자동 등록 안 함
])
def test_classify(tag, expected):
    assert classify(tag) == expected


def test_desc_title():
    assert desc_title("- 스토리지 펌웨어 업그레이드\n둘째 줄") == "스토리지 펌웨어 업그레이드"
    assert desc_title("\n  1. 디스크 교체") == "디스크 교체"
    assert desc_title("", "가나 기술지원") == "가나 기술지원"


# ── iCal 읽기: 종료일 ──
ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:allday2
SUMMARY:[\xea\xb8\xb0\xec\x88\xa0\xec\xa7\x80\xec\x9b\x90] A - B
DTSTART;VALUE=DATE:20261130
DTEND;VALUE=DATE:20261202
END:VEVENT
BEGIN:VEVENT
UID:allday1
SUMMARY:one
DTSTART;VALUE=DATE:20261203
DTEND;VALUE=DATE:20261204
END:VEVENT
BEGIN:VEVENT
UID:timed
SUMMARY:timed
DTSTART:20261204T010000Z
DTEND:20261204T030000Z
END:VEVENT
BEGIN:VEVENT
UID:timed2
SUMMARY:timed2
DTSTART:20261205T010000Z
DTEND:20261206T030000Z
END:VEVENT
BEGIN:VEVENT
UID:cancel
SUMMARY:cancel
STATUS:CANCELLED
DTSTART;VALUE=DATE:20261203
END:VEVENT
END:VCALENDAR
"""


def test_parse_ics_end_dates():
    evs, total, _ = parse_ics(ICS, "2026-11-01", date(2026, 11, 20))
    got = {e["key"]: (e["date"], e["end"]) for e in evs}
    assert got["allday2"] == ("2026-11-30", "2026-12-01")      # 종일: DTEND 는 끝 제외 → 하루 뺌
    assert got["allday1"] == ("2026-12-03", "")                # 하루짜리는 빈 값
    assert got["timed"] == ("2026-12-04", "")
    assert got["timed2"] == ("2026-12-05", "2026-12-06")
    assert "cancel" not in got and total == 5


def test_parse_ics_rejects_garbage():
    with pytest.raises(ValueError):
        parse_ics(b"not a calendar")


# ── 동기화 → 포털 레코드 ──
@pytest.fixture
def linked(db, eng, make_site):
    db.add(CalendarLink(engineer_id=eng.id, url="", start_date="2026-11-01"))
    db.commit()
    return make_site("가나병원")


def ev(key, summary, day, end="", desc=""):
    return {"key": key, "summary": summary, "date": day, "end": end, "desc": desc}


def run(db, eng, *events):
    r = sync_engineer(db, eng.id, events=(list(events), len(events), ("2026-11-01", "2027-06-01")))
    db.commit()
    return r


def test_inspection_import_default_title(db, eng, linked):
    run(db, eng, ev("e1", "[점검] 가나병원 - 테스터", "2026-12-02"))
    s = Schedule.query(db).one()
    assert (s.title, s.sched_type, s.status, s.site_id) == ("정기점검", "월간", "예정", linked.id)
    assert WorkPlan.query(db).filter(WorkPlan.id == s.id).first() is not None   # 혼자 가도 작업자(연동 레코드)


def test_other_engineers_event_ignored(db, eng, linked):
    run(db, eng, ev("e1", "[점검] 가나병원 - 홍길동", "2026-12-02"))
    assert Schedule.query(db).count() == 0


def test_support_import_title_from_description(db, eng, linked):
    run(db, eng, ev("e1", "[기술지원] 가나병원 - 테스터", "2026-12-02", desc="- 펌웨어 업그레이드\n상세"))
    p = WorkPlan.query(db).filter(WorkPlan.id.startswith("wp-")).one()
    assert p.title == "펌웨어 업그레이드"
    assert db.query(CalendarEvent).one().need_review is True


def test_multi_day_import_and_update(db, eng, linked):
    run(db, eng, ev("e1", "[기술지원] 가나병원 - 테스터", "2026-11-30", end="2026-12-01"))
    p = WorkPlan.query(db).one()
    assert p.end_date == "2026-12-01"
    run(db, eng, ev("e1", "[기술지원] 가나병원 - 테스터", "2026-11-30", end="2026-12-02"))
    assert WorkPlan.query(db).one().end_date == "2026-12-02"   # 구글에서 늘리면 따라감


def test_portal_edited_end_date_kept(db, eng, linked):
    run(db, eng, ev("e1", "[기술지원] 가나병원 - 테스터", "2026-11-30", end="2026-12-01"))
    p = WorkPlan.query(db).one()
    p.end_date = "2026-12-03"                                  # 포털에서 직접 고침
    db.commit()
    run(db, eng, ev("e1", "[기술지원] 가나병원 - 테스터", "2026-11-30", end="2026-12-02"))
    assert WorkPlan.query(db).one().end_date == "2026-12-03"


def test_date_move_follows_google(db, eng, linked):
    run(db, eng, ev("e1", "[점검] 가나병원 - 테스터", "2026-12-02"))
    run(db, eng, ev("e1", "[점검] 가나병원 - 테스터", "2026-12-04"))
    assert Schedule.query(db).one().sched_date == "2026-12-04"


def test_completed_inspection_kept_when_deleted_in_google(db, eng, linked):
    run(db, eng, ev("e1", "[점검] 가나병원 - 테스터", "2026-12-02"))
    s = Schedule.query(db).one()
    s.status = "완료"
    db.commit()
    run(db, eng)                                               # 구글에서 사라짐
    assert Schedule.query(db).count() == 1


def test_existing_portal_entry_is_adopted(db, eng, linked):
    new_schedule(db, eng.id, linked.id, "직접 등록", "2026-12-02", status="예정")
    db.commit()
    run(db, eng, ev("e1", "[점검] 가나병원 - 테스터", "2026-12-02"))
    assert Schedule.query(db).count() == 1
    assert db.query(CalendarEvent).one().adopted is True


def test_inspection_with_incident_links_incident(db, eng, linked):
    run(db, eng, ev("e1", "[점검/장애처리] 가나병원 - 테스터", "2026-12-02", desc="디스크 경고"))
    s = Schedule.query(db).one()
    inc = Incident.query(db).one()
    assert inc.entry_id == s.id and inc.status == "접수"


# ── 가져오기 실패·확인 대기 알림 (대시보드 '확인할 것'·아침 알림) ──
def test_last_ok_and_sync_trouble(db, eng, linked):
    from datetime import datetime
    from routers import gcal
    run(db, eng, ev("e1", "[점검] 가나병원 - 테스터", "2026-12-02"))
    link = db.get(CalendarLink, eng.id)
    assert link.last_ok and link.last_ok == link.last_sync and gcal.sync_trouble(link) is None
    link.last_result, link.last_ok = "실패: HTTP 404", "2026-12-05 09:00"
    assert gcal.sync_trouble(link, datetime(2026, 12, 5, 20, 0)) is None            # 하루 안 = 아직 알리지 않음
    tr = gcal.sync_trouble(link, datetime(2026, 12, 6, 9, 30))
    assert tr == {"since": "2026-12-05 09:00", "reason": "HTTP 404"}
    link.last_ok = ""                                                              # 한 번도 성공 못 함 = 바로
    assert gcal.sync_trouble(link)["since"] == ""


def test_waiting_events_in_dashboard_todo(db, eng, linked):
    from routers import dashboard, gcal
    run(db, eng, ev("e1", "[점검] 없는병원 - 테스터", "2026-12-03"), ev("e2", "[점검] 가나병원 - 테스터", "2026-12-02"))
    assert [w.summary for w in gcal.waiting_events(db, eng.id)] == ["[점검] 없는병원 - 테스터"]
    todo = {t["key"]: t for t in dashboard._todo(db, eng.id, [linked], "2026-12-06")}
    assert todo["gcal_wait"]["count"] == 1 and todo["gcal_wait"]["go"] == "gcal" and "12/3" in todo["gcal_wait"]["detail"]
    assert "gcal_fail" not in todo
