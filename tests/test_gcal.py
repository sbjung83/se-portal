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


# ── 동행 점검: 다른 엔지니어 사이트 점검에 함께 간 경우 ──
@pytest.fixture
def other(db):
    from database import Engineer, Site
    o = Engineer(id=str(uuid.uuid4()), name="홍길동")
    db.add(o)
    db.add(Site(id=str(uuid.uuid4()), engineer_id=o.id, name="다라병원"))
    db.commit()
    return o


def test_companion_inspection_from_calendar(db, eng, linked, other):
    from routers import reports
    run(db, eng, ev("e1", "[점검] 다라병원 - 홍길동, 테스터", "2026-12-02"))
    s = Schedule.query(db).one()
    assert (s.site_id, s.customer, s.lead, s.place) == (None, "다라병원", "홍길동", "다라병원")
    assert db.query(CalendarEvent).one().state == "등록"
    # 날짜를 옮겨도 동행 점검 그대로
    run(db, eng, ev("e1", "[점검] 다라병원 - 홍길동, 테스터", "2026-12-03"))
    s = Schedule.query(db).one()
    assert (s.sched_date, s.lead, s.customer) == ("2026-12-03", "홍길동", "다라병원")
    # 내 주간보고서에는 정기점검 1건으로
    s.status = "완료"; db.commit()
    w = reports.build_weekly(eng.id, "2026-11-30", db)
    assert [(r["site"], r["counts"]["F"]) for r in w["rows"]] == [("다라병원", 1)]


def test_companion_unknown_or_own_site(db, eng, linked, other):
    run(db, eng, ev("e1", "[점검] 없는병원 - 홍길동, 테스터", "2026-12-02"))          # 아무 사이트에도 없으면 확인 대기
    assert Schedule.query(db).count() == 0 and db.query(CalendarEvent).one().state == "확인 대기"
    run(db, eng, ev("e2", "[점검] 가나병원 - 홍길동, 테스터", "2026-12-04"))         # 내 사이트면 내 점검 (동행 아님)
    s = Schedule.query(db).one()
    assert (s.site_id, s.lead) == (linked.id, "")


def test_named_colleague_without_site_waits(db, eng, linked, other):
    """함께 적은 사람 사이트에 없으면(계정 없는 사람·오타) 전체에서 찾지 않고 확인 대기 — 예전에는 제3의 엔지니어
    (홍길동) '대신 점검'으로 등록돼 그 사람의 점검 누락이 가려졌음. 문서 규칙: 다른 사람이 없을 때만 전체에서."""
    run(db, eng, ev("e1", "[점검] 다라병원 - 김철수, 테스터", "2026-12-02"))
    assert Schedule.query(db).count() == 0 and db.query(CalendarEvent).one().state == "확인 대기"


def test_companion_entry_save(db, eng, linked):
    from fastapi import HTTPException
    from routers.entries import EntryIn, _save, get_entry
    base = dict(types=["점검"], title="정기점검", day="2026-12-02", site_id="", site_name="다라병원")
    with pytest.raises(HTTPException):
        _save(db, eng.id, EntryIn(**base), None)                                       # 주 담당 없음 → 거부
    r = _save(db, eng.id, EntryIn(**base, lead="홍길동"), None)
    got = get_entry(eng.id, r["id"], db)
    assert (got["site_name"], got["lead"], got["site_id"]) == ("다라병원", "홍길동", "")
    r2 = _save(db, eng.id, EntryIn(**dict(base, site_name="가나병원"), lead="홍길동"), r["id"])   # 내 사이트 이름이면 내 점검
    got = get_entry(eng.id, r2["id"], db)
    assert (got["site_id"], got["lead"]) == (linked.id, "")


def test_substitute_inspection_covers_owner_site(db, eng, linked, other):
    """담당자가 못 가서 혼자 대신 간 점검: 제목에 담당자가 없어도 다른 엔지니어 사이트 한 곳만 맞으면 '대신', 담당자 사이트 점검 현황에 잡힘."""
    from database import Site
    from routers import sites as sites_r
    owner_site = db.query(Site).filter(Site.engineer_id == other.id).one()
    import uuid
    from database import SupportContract
    db.add(SupportContract(id=str(uuid.uuid4()), site_id=owner_site.id, kind="자체 유지보수", check_cycle="월간",
                           start_date="2026-01-01", end_date="2027-12-31"))     # 점검 주기는 지원 계약에 (inspection.py)
    db.commit()
    assert sites_r.check_missing(owner_site, "2026-12-06") == "12월"
    run(db, eng, ev("e1", "[점검] 다라병원 - 테스터", "2026-12-02"))
    s = Schedule.query(db).one()
    assert (s.customer, s.lead, s.lead_kind) == ("다라병원", "홍길동", "대신")
    assert sites_r.check_missing(owner_site, "2026-12-06") == ""                     # 담당자 쪽 누락 해소
    ms = sites_r._site_status(owner_site, "2026-12-06", "2026-12")["month_sched"]
    assert (ms["total"], ms["others"]) == (1, ["테스터 대신 12/2"])
    assert sites_r.check_missing(owner_site, "2027-01-06") == "1월"                  # 다음 달은 다시 누락


def test_companion_is_not_counted_twice_for_owner(db, eng, linked, other):
    from database import Site
    from routers import sites as sites_r
    run(db, eng, ev("e1", "[점검] 다라병원 - 홍길동, 테스터", "2026-12-02"))
    assert Schedule.query(db).one().lead_kind == "동행"
    owner_site = db.query(Site).filter(Site.engineer_id == other.id).one()
    assert sites_r._site_status(owner_site, "2026-12-06", "2026-12")["month_sched"]["total"] == 0   # 동행은 담당자 본인 점검으로


def test_substitute_ambiguous_site_waits(db, eng, linked, other):
    from database import Engineer, Site
    o2 = Engineer(id=str(uuid.uuid4()), name="김철수")
    db.add(o2); db.add(Site(id=str(uuid.uuid4()), engineer_id=o2.id, name="다라병원")); db.commit()
    run(db, eng, ev("e1", "[점검] 다라병원 - 테스터", "2026-12-02"))               # 두 사람에게 같은 사이트 → 정할 수 없음
    assert Schedule.query(db).count() == 0 and db.query(CalendarEvent).one().state == "확인 대기"


# ── 퍼콜(건당 유상) · 실사 ──
def test_classify_percall_and_survey():
    from routers.gcal import is_percall
    assert classify("퍼콜 점검")[:2] == ("점검", "월간") and is_percall("퍼콜 점검")
    assert classify("퍼콜/장애처리")[0] == "장애처리" and is_percall("퍼콜/장애처리")
    assert classify("실사")[:2] == ("기술지원", "실사") and not is_percall("실사")


def test_percall_inspection_without_any_site(db, eng, linked):
    from routers import reports
    run(db, eng, ev("e1", "[퍼콜 점검] 마바상사 - 테스터", "2026-12-02"), ev("e2", "[실사] 사아병원 - 테스터", "2026-12-03"))
    s = Schedule.query(db).one()
    assert (s.site_id, s.customer, s.lead, bool(s.percall)) == (None, "마바상사", "", True)
    wp = WorkPlan.query(db).filter(WorkPlan.id.startswith("wp-")).one()
    assert (wp.support_type, wp.site, bool(wp.percall)) == ("실사", "사아병원", False)
    s.status = wp.status = "완료"; wp.title = "전산실 실사"; db.commit()
    rows = {r["site"]: r for r in reports.build_weekly(eng.id, "2026-11-30", db)["rows"]}
    assert rows["마바상사"]["counts"]["F"] == 1 and rows["마바상사"]["summary"][0].endswith("(퍼콜)")
    assert rows["사아병원"]["counts"]["L"] == 1 and rows["사아병원"]["summary"] == ["[실사] 전산실 실사"]


def test_percall_entry_save(db, eng, linked):
    from fastapi import HTTPException
    from routers.entries import EntryIn, _save, get_entry
    base = dict(types=["점검"], title="점검", day="2026-12-02", site_id="", site_name="마바상사")
    with pytest.raises(HTTPException):
        _save(db, eng.id, EntryIn(**base), None)                      # 사이트·주 담당·퍼콜 모두 없음
    r = _save(db, eng.id, EntryIn(**base, percall=True), None)
    got = get_entry(eng.id, r["id"], db)
    assert (got["site_name"], got["percall"], got["lead"]) == ("마바상사", True, "")
    r = _save(db, eng.id, EntryIn(**base), r["id"])                   # percall 안 보내면 유지
    assert get_entry(eng.id, r["id"], db)["percall"] is True


# ── 구글에서 지워진 일정의 올린 문서 (entry_files) 보호 ──
def _add_file(db, eng, entry_id, kind="issue"):
    from database import EntryFile
    db.add(EntryFile(id=str(uuid.uuid4()), engineer_id=eng.id, entry_id=entry_id, filename="이슈.docx",
                     stored_name=f"{uuid.uuid4()}.docx", kind=kind))
    db.commit()


def test_deleted_in_google_with_files_is_only_unlinked(db, eng, linked):
    run(db, eng, ev("e1", "[점검] 가나병원 - 테스터", "2026-12-02"), ev("e2", "[점검] 가나병원 - 테스터", "2026-12-03"))
    s = Schedule.query(db).filter(Schedule.sched_date == "2026-12-02").one()
    _add_file(db, eng, s.id)
    r = run(db, eng, ev("e2", "[점검] 가나병원 - 테스터", "2026-12-03"))      # e1 만 구글에서 사라짐
    assert Schedule.query(db).filter(Schedule.id == s.id).count() == 1         # 문서를 올린 일정은 남김
    assert db.query(CalendarEvent).filter(CalendarEvent.target_id == s.id).count() == 0   # 연결만 끊음
    assert r["removed"] == 0


def test_deleted_in_google_without_files_is_removed(db, eng, linked):
    run(db, eng, ev("e1", "[점검] 가나병원 - 테스터", "2026-12-02"), ev("e2", "[점검] 가나병원 - 테스터", "2026-12-03"))
    run(db, eng, ev("e2", "[점검] 가나병원 - 테스터", "2026-12-03"))
    assert Schedule.query(db).filter(Schedule.sched_date == "2026-12-02").count() == 0


def test_detach_incident_moves_files(db, eng, linked):
    from database import EntryFile, detach_incident
    run(db, eng, ev("e1", "[점검/장애처리] 가나병원 - 테스터", "2026-12-02", desc="디스크 경고"))
    s = Schedule.query(db).one()
    _add_file(db, eng, s.id)
    _add_file(db, eng, s.id, kind="mop")
    inc = detach_incident(db, Incident.query(db).one())
    db.commit()
    assert {f.entry_id for f in db.query(EntryFile).all()} == {inc.id}


def test_recurring_edit_keeps_portal_entry(db, eng, linked):
    """반복 일정을 구글에서 고쳐 회차 키가 바뀌어도(모든 일정 날짜 이동 / 이 일정 및 향후 일정 = 새 UID) 포털 건을 이어 감
    — 예전에는 빈 건을 새로 만들고 메모를 적어 둔 원래 건을 지웠음."""
    T = "[점검] 가나병원 - 테스터"
    run(db, eng, ev("abc@google.com|2026-12-02", T, "2026-12-02"), ev("abc@google.com|2027-01-06", T, "2027-01-06"))
    s1 = Schedule.query(db).filter(Schedule.sched_date == "2026-12-02").one()
    s1.memo = "UPS 배터리 확인"; db.commit()
    keep = s1.id
    # '모든 일정' — 반복 날짜를 하루 뒤로 (원래 날짜 키가 바뀜)
    r = run(db, eng, ev("abc@google.com|2026-12-03", T, "2026-12-03"), ev("abc@google.com|2027-01-07", T, "2027-01-07"))
    assert r["added"] == 0 and r["removed"] == 0 and Schedule.query(db).count() == 2
    s1 = Schedule.query(db).filter(Schedule.id == keep).one()
    assert (s1.sched_date, s1.memo) == ("2026-12-03", "UPS 배터리 확인")
    # '이 일정 및 향후 일정' — 1월부터 새 UID
    r = run(db, eng, ev("abc@google.com|2026-12-03", T, "2026-12-03"),
            ev("abc_R20270107T010000@google.com|2027-01-07", T, "2027-01-07"))
    assert r["added"] == 0 and r["removed"] == 0 and Schedule.query(db).count() == 2
    # 다른 고객사·다른 묶음은 잇지 않음
    r = run(db, eng, ev("abc@google.com|2026-12-03", T, "2026-12-03"), ev("zzz@google.com|2027-01-07", T, "2027-01-07"))
    assert r["removed"] == 1
