"""주간보고서 집계 규칙 (routers/reports.py build_weekly) — 기획서 2-3 '업무 규칙' 표."""
import uuid
from datetime import date

import pytest

from database import Schedule, WorkPlan, Incident, CalendarEvent, new_schedule, new_workplan, new_incident, add_plan
from routers.reports import build_weekly, _days_in, date_span, _summary, _week, _weekend, _part_lines

MON = "2026-11-30"          # 월요일 (11/30 ~ 12/06 주)


def sched(db, eng, site, day, status="완료", **kw):
    s = new_schedule(db, eng.id, site.id, kw.pop("title", "정기점검"), day, status=status, **kw)
    db.commit()
    return s


def plan(db, eng, site_name, day, status="완료", **kw):
    pid = kw.pop("id", None)
    host = Schedule.query(db).filter(Schedule.id == pid).first() if pid else None
    if host is not None:                       # 점검 일정의 작업자(연동 레코드)
        p = add_plan(host, work_date=day, **kw)
    else:
        p = new_workplan(db, eng.id, kw.pop("title", "작업"), work_date=day, site=site_name, status=status,
                         support_type=kw.pop("support_type", "기술지원"), id=pid, **kw)
    db.commit()
    return p


def rows(db, eng, start=MON):
    return build_weekly(eng.id, start, db)


def only_counts(r):
    return {k: v for k, v in r["counts"].items() if v}


# ── 한 건 = 한 줄, 구분별 건수 ──
def test_completed_inspection_counts_once(db, eng, make_site):
    s = make_site()
    sched(db, eng, s, "2026-12-02")
    d = rows(db, eng)
    assert [(r["date"], r["site"]) for r in d["rows"]] == [("2026-12-02", "가나병원")]
    assert only_counts(d["rows"][0]) == {"F": 1}
    assert d["total"] == 1


def test_planned_weekday_inspection_excluded(db, eng, make_site):
    sched(db, eng, make_site(), "2026-12-02", status="예정")
    assert rows(db, eng)["rows"] == []


def test_weekend_inspection_included_before_completion(db, eng, make_site):
    sched(db, eng, make_site(), "2026-12-05", status="예정")        # 토요일
    r = rows(db, eng)["rows"][0]
    assert r["planned"] is True and only_counts(r) == {"F": 1}


def test_inspection_with_extra_support_counts_each_type(db, eng, make_site):
    sched(db, eng, make_site(), "2026-12-02", extra_types="기술지원,납품")
    assert only_counts(rows(db, eng)["rows"][0]) == {"F": 1, "H": 1, "I": 1}


def test_support_types_map_to_columns(db, eng, make_site):
    make_site()
    plan(db, eng, "가나병원", "2026-12-03", support_type="유선원격,이전,기타")
    assert only_counts(rows(db, eng)["rows"][0]) == {"J": 1, "K": 1, "L": 1}


def test_linked_plan_of_inspection_is_not_support(db, eng, make_site):
    """점검 일정의 작업자 연동 레코드(id = 일정 id)는 기술지원 건수에 들어가지 않는다."""
    s = sched(db, eng, make_site(), "2026-12-02")
    plan(db, eng, "가나병원", "2026-12-02", id=s.id, worker="홍길동")
    r = rows(db, eng)["rows"][0]
    assert only_counts(r) == {"F": 1}
    assert "홍길동" in r["workers"]


def test_same_day_same_site_merges_into_one_row(db, eng, make_site):
    sched(db, eng, make_site(), "2026-12-02")
    plan(db, eng, "가나병원", "2026-12-02")
    d = rows(db, eng)
    assert len(d["rows"]) == 1 and only_counts(d["rows"][0]) == {"F": 1, "H": 1}


def test_support_checked_on_inspection_not_counted_twice(db, eng, make_site):
    """점검에 체크한 기술지원과 같은 날·같은 고객사에 따로 등록한 기술지원은 같은 작업 — 한 번만 센다."""
    sched(db, eng, make_site(), "2026-12-02", extra_types="기술지원,납품")
    plan(db, eng, "가나병원", "2026-12-02", title="vCenter 패치")
    r = rows(db, eng)["rows"][0]
    assert only_counts(r) == {"F": 1, "H": 1, "I": 1}
    assert r["summary"] == ["정기점검", "vCenter 패치"]
    plan(db, eng, "가나병원", "2026-12-02", title="다른 작업")       # 따로 등록한 건끼리는 각각 센다
    assert only_counts(rows(db, eng)["rows"][0]) == {"F": 1, "H": 2, "I": 1}


def test_incident_counts_in_g(db, eng, make_site):
    make_site()
    new_incident(db, eng.id, "디스크 장애", site="가나병원", occurred_at="2026-12-03T10:00", status="접수", severity="보통")
    db.commit()
    assert only_counts(rows(db, eng)["rows"][0]) == {"G": 1}


def test_other_week_excluded(db, eng, make_site):
    sched(db, eng, make_site(), "2026-12-08")
    assert rows(db, eng)["rows"] == []


# ── 여러 날 일정: 한 줄에 기간, 건수 = 그 주에 든 날 수 ──
def test_multi_day_support_counts_days(db, eng, make_site):
    make_site()
    plan(db, eng, "가나병원", "2026-11-30", end_date="2026-12-01")
    r = rows(db, eng)["rows"][0]
    assert r["end"] == "2026-12-01"
    assert only_counts(r) == {"H": 2}


def test_multi_day_inspection_counts_days(db, eng, make_site):
    sched(db, eng, make_site(), "2026-12-01", end_date="2026-12-03", extra_types="기술지원")
    assert only_counts(rows(db, eng)["rows"][0]) == {"F": 3, "H": 3}


def test_cross_week_event_split_by_week(db, eng, make_site):
    make_site()
    plan(db, eng, "가나병원", "2026-11-29", end_date="2026-12-01")     # 일 ~ 화
    prev = rows(db, eng, "2026-11-23")["rows"]
    this = rows(db, eng, MON)["rows"]
    assert [(r["date"], r["end"], only_counts(r)) for r in prev] == [("2026-11-29", "2026-12-01", {"H": 1})]
    assert [(r["date"], r["end"], only_counts(r)) for r in this] == [("2026-11-29", "2026-12-01", {"H": 2})]


def test_days_in():
    mon, sun = date(2026, 11, 30), date(2026, 12, 6)
    assert _days_in("2026-12-02", "", mon, sun) == 1
    assert _days_in("2026-12-02", "2026-12-02", mon, sun) == 1
    assert _days_in("2026-12-05", "2026-12-08", mon, sun) == 2
    assert _days_in("2026-12-07", "", mon, sun) == 0
    assert _days_in("2026-12-02", "2026-12-01", mon, sun) == 1         # 종료일이 더 빠르면 하루짜리
    assert _days_in("잘못된", "", mon, sun) == 0


def test_date_span():
    assert date_span("2026-11-30", "2026-12-01") == "2026/11/30~12/01"
    assert date_span("2026-12-31", "2027-01-02") == "2026/12/31~2027/01/02"


# ── 지원요약 ──
def test_summary_calendar_description_lines():
    assert _summary("정기점검", "- 정기점검\n• 드라이브 연결\n\n", True) == ["정기점검", "드라이브 연결"]


def test_summary_falls_back_to_title():
    assert _summary("정기점검", "구글 캘린더에서 가져옴", True) == ["정기점검"]
    assert _summary("정기점검", "", True) == ["정기점검"]
    assert _summary("직접 등록", "메모는 쓰지 않음", False) == ["직접 등록"]


def test_calendar_inspection_summary_in_report(db, eng, make_site):
    s = sched(db, eng, make_site(), "2026-12-02", memo="구글 캘린더에서 가져옴")
    db.add(CalendarEvent(id=str(uuid.uuid4()), engineer_id=eng.id, event_key="k1", target_id=s.id, state="등록"))
    db.commit()
    assert rows(db, eng)["rows"][0]["summary"] == ["정기점검"]


# ── 그 밖의 도우미 ──
def test_week_and_weekend():
    assert _week("2026-12-03") == (date(2026, 11, 30), date(2026, 12, 6))
    assert _week("2026-11-30")[0] == date(2026, 11, 30)
    assert _weekend("2026-12-05") and _weekend("2026-12-06T09:00") and not _weekend("2026-12-04")


def test_part_lines():
    raw = '[{"name": "SAS 디스크", "part_no": "01AB123", "qty": 2}, {"name": "", "part_no": "X1"}, {"name": "팬"}]'
    assert _part_lines(raw) == ["PN : 01AB123", "[ SAS 디스크 ]", "PN : X1", "[ 팬 ]"]


def test_notes_are_manual(db, eng, make_site):
    """특이사항은 자동으로 채우지 않는다 — 미해결 이슈·진행 중 장애가 있어도 빈칸 (엔지니어가 직접 씀)."""
    from database import Issue, VulnIssue
    a = make_site("가나병원")
    db.add(Issue(id="m1", site_id=a.id, engineer_id=eng.id, title="디스크 교체 대기", status="오픈"))
    db.add(Issue(id="v0", site_id=a.id, engineer_id=eng.id, title="[보안 권고] 같은 권고", status="오픈"))
    db.add(VulnIssue(engineer_id=eng.id, advisory_id="adv0", site_id=a.id, issue_id="v0"))
    db.commit()
    assert build_weekly(eng.id, MON, db)["notes"] == ""


def test_confirmed_joins_inspection_and_support(db, eng, make_site):
    """확정사항: 다음 주 같은 날·같은 고객사의 점검과 기술지원은 한 줄, 다른 날·다른 고객사는 따로."""
    a, b = make_site("가나병원"), make_site("다라병원")
    sched(db, eng, a, "2026-12-08", status="예정")
    plan(db, eng, "가나병원", "2026-12-08", status="예정", title="vCenter 패치")
    plan(db, eng, "가나병원", "2026-12-08", status="예정", title="디스크 납품", support_type="납품")
    plan(db, eng, "가나병원", "2026-12-09", status="예정", title="다른 날 작업")
    sched(db, eng, b, "2026-12-08", status="예정", extra_types="기술지원")
    lines = rows(db, eng)["confirmed"].splitlines()
    assert len(lines) == 3
    assert lines[0].startswith("1. [점검/기술지원/납품] 가나병원 : 정기점검 및 ") and lines[0].endswith(" (12/8)")
    assert "vCenter 패치" in lines[0] and "디스크 납품" in lines[0]
    assert lines[1:] == ["2. [점검/기술지원] 다라병원 : 정기점검 (12/8)", "3. [기술지원] 가나병원 : 다른 날 작업 (12/9)"]


def test_confirmed_incident_only_stays_separate(db, eng, make_site):
    """장애처리만 한 건은 같은 날 점검이 있어도 따로 한 줄."""
    sched(db, eng, make_site(), "2026-12-08", status="예정")
    new_incident(db, eng.id, "디스크 장애", site="가나병원", occurred_at="2026-12-08T10:00", status="접수", severity="보통")
    db.commit()
    assert len(rows(db, eng)["confirmed"].splitlines()) == 2


def test_digest_counts_manual_issues_only(db, eng, make_site):
    """아침 알림 '미해결 이슈 N건' 은 직접 등록한 이슈만 센다."""
    from database import Issue, VulnIssue
    from routers import notify
    s = make_site()
    db.add(Issue(id="m1", site_id=s.id, engineer_id=eng.id, title="직접", status="오픈"))
    db.add(Issue(id="v1", site_id=s.id, engineer_id=eng.id, title="[보안 권고] 자동", status="오픈"))
    db.add(VulnIssue(engineer_id=eng.id, advisory_id="a", site_id=s.id, issue_id="v1"))
    db.commit()
    _, sections = notify.build_digest(db, eng.id)
    extra = dict(sections).get("그 밖에", [])
    assert "미해결 이슈 1건" in extra


# ── 지원 내역 직접 수정 (weekly_row_edits) ──
def test_row_edit_overrides_and_resets(db, eng, make_site):
    from routers.reports import weekly_preview, save_row_edit, RowEditIn, weekly_submit, weekly_submission, WeeklyExportIn
    site = make_site()
    sched(db, eng, site, "2026-12-01", title="정기점검")
    key = rows(db, eng)["rows"][0]["key"]
    save_row_edit(eng.id, RowEditIn(start=MON, key=key, field="summary", text="- 디스크 교체\n\n• 펌웨어 업데이트 "), db)
    save_row_edit(eng.id, RowEditIn(start=MON, key=key, field="parts", text="PN : 01AB123\n[ 300GB HDD ]"), db)
    save_row_edit(eng.id, RowEditIn(start=MON, key=key, field="workers", text="  홍길동,  김철수 "), db)
    r = weekly_preview(eng.id, MON, db)["rows"][0]
    assert r["summary"] == ["디스크 교체", "펌웨어 업데이트"]
    assert r["parts"] == ["PN : 01AB123", "[ 300GB HDD ]"]
    assert r["workers"] == "홍길동, 김철수"
    assert sorted(r["edited"]) == ["parts", "summary", "workers"]
    assert r["auto"]["summary"] == ["정기점검"]
    # 제출한 내용에도 고친 값, 제출 직후는 '바뀜' 아님
    weekly_submit(eng.id, WeeklyExportIn(start=MON), db)
    assert weekly_submission(eng.id, MON, db)["changed"] is False
    # 되돌리면(text 없음) 자동 내용 → 제출 뒤 바뀜
    save_row_edit(eng.id, RowEditIn(start=MON, key=key, field="summary"), db)
    r = weekly_preview(eng.id, MON, db)["rows"][0]
    assert r["summary"] == ["정기점검"] and "summary" not in r["edited"]
    assert weekly_submission(eng.id, MON, db)["changed"] is True


def test_row_edit_body_overrides_saved(db, eng, make_site):
    """다운로드·제출 때 화면이 보낸 값(아직 자동 저장 전)이 저장값보다 앞선다, None = 자동 내용."""
    from routers.reports import _weekly_full, save_row_edit, RowEditIn, WeeklyExportIn
    site = make_site()
    sched(db, eng, site, "2026-12-01", title="정기점검")
    key = rows(db, eng)["rows"][0]["key"]
    save_row_edit(eng.id, RowEditIn(start=MON, key=key, field="summary", text="저장한 요약"), db)
    r = _weekly_full(eng.id, MON, db, WeeklyExportIn(start=MON, edits={key: {"summary": "화면 요약"}}))["rows"][0]
    assert r["summary"] == ["화면 요약"]
    r = _weekly_full(eng.id, MON, db, WeeklyExportIn(start=MON, edits={key: {"summary": None}}))["rows"][0]
    assert r["summary"] == ["정기점검"]


def test_row_edit_rejects_unknown_field(db, eng):
    from fastapi import HTTPException
    from routers.reports import save_row_edit, RowEditIn
    with pytest.raises(HTTPException):
        save_row_edit(eng.id, RowEditIn(start=MON, key="2026-12-01|x", field="counts", text="1"), db)


# ── 엑셀: '=' 로 시작하는 글·터미널 제어 문자 ──
@pytest.mark.skipif(not __import__("os").path.exists(__import__("routers.reports").reports.TEMPLATE_PATH), reason="양식 파일 없음")
def test_excel_keeps_equals_and_drops_control_chars(db, eng, make_site):
    """비고·특이사항에 '===' 나 붙여 넣은 터미널 출력(ESC)이 있어도 계산식이 되거나 500 이 나지 않는다 (개인·팀 엑셀)."""
    import io
    import openpyxl
    from routers.reports import WeeklyExportIn, _weekly_full, weekly_submit, write_weekly_xlsx
    from routers.team import _team_workbook, build_team
    sched(db, eng, make_site("가병원"), "2026-12-01")
    key = "2026-12-01|가병원"
    body = WeeklyExportIn(start=MON, notes="=특이\x1b[31m", remarks={key: "=== 재방문 ===\x1b[0m"}, edits={key: {"workers": "=홍길동"}})
    ws = openpyxl.load_workbook(io.BytesIO(write_weekly_xlsx(_weekly_full(eng.id, MON, db, body), body.notes, ""))).worksheets[0]
    assert (ws["O4"].value, ws["O4"].data_type) == ("=== 재방문 ===[0m", "s")
    assert (ws["N4"].value, ws["N4"].data_type) == ("=홍길동", "s")
    assert ws["F13"].data_type != "s" and ws["F15"].data_type == "f"           # 합계는 그대로 계산식
    weekly_submit(eng.id, body, db)
    data = build_team(MON, db)
    data["engineers"] = [{"id": eng.id, "name": eng.name, "position": "", "submitted": True, "submitted_at": "2026-12-01 10:00",
                          "totals": data["totals"], "total": 1, "notes": "=특이", "rows": 1}]
    wb = openpyxl.load_workbook(io.BytesIO(_team_workbook({**data, "notes": "=팀 특이"})))
    assert not [c.coordinate for row in wb["팀 주간보고서"].iter_rows() for c in row if c.data_type == "f"]
    assert wb.worksheets[1]["O4"].data_type == "s"


def test_incident_report_keeps_equals(db, eng, make_site):
    import types
    from routers.incidents import build_incident_workbook
    inc = types.SimpleNamespace(title="장애", site="가병원", severity="보통", device="", status="완료", occurred_at="2026-12-01T10:00",
                                recovered_at="", worker="", symptom="==== errpt ====\n\x1b[31mDISK", cause="", action="=조치", prevention="", parts="")
    ws = build_incident_workbook(inc, "테스터").active
    vals = {c.value: c.data_type for row in ws.iter_rows() for c in row if c.value}
    assert vals["=조치"] == "s" and vals["==== errpt ====\n[31mDISK"] == "s"
