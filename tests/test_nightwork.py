"""야간·휴일 지원 보고서 (routers/nightwork.py) — 입력 창 체크 → 달별 목록·후보·총 시간 → 양식 칸."""

import pytest
from fastapi import HTTPException

import holidays_kr
from database import Entry
from routers import nightwork
from routers.entries import EntryIn, _save, get_entry


def save(db, eng, site, types, entry_id=None, **kw):
    data = EntryIn(types=types, title=kw.pop("title", "작업"), day=kw.pop("day", "2026-10-20"), site_id=site.id,
                   status=kw.pop("status", "완료"), **kw)
    return _save(db, eng.id, data, entry_id)


def test_hours_cross_midnight():
    assert nightwork.hours("18:00", "02:00") == 8
    assert nightwork.hours("22:30", "07:00") == 8.5
    assert nightwork.hours("09:00", "18:00") == 9
    assert nightwork.hours("10:00", "10:00") == 24            # 같으면 하루 꼬박
    assert nightwork.hours("18:00", "") is None
    assert nightwork.hours_text(8.0) == "8시간" and nightwork.hours_text(8.5) == "8.5시간" and nightwork.hours_text(None) == ""


def test_holidays_2026_include_new_ones():
    assert holidays_kr.holiday_name("2026-05-01") == "노동절"
    assert holidays_kr.holiday_name("2026-07-17") == "제헌절"
    assert holidays_kr.holiday_name("2026-06-03") == "전국동시지방선거일"
    assert holidays_kr.day_kind("2026-10-05") == "대체공휴일(개천절)"
    assert holidays_kr.day_kind("2026-10-24") == "토요일" and holidays_kr.day_kind("2026-10-20") == ""


def test_entry_night_saved_and_read(db, eng, make_site):
    s = make_site()
    r = save(db, eng, s, ["기술지원"], night=True, night_from="18:00", night_to="02:00")
    d = get_entry(eng.id, r["id"], db)
    assert d["night"] and (d["night_from"], d["night_to"]) == ("18:00", "02:00")
    save(db, eng, s, ["점검"], entry_id=r["id"])                    # 안 보내면(None) 그대로 — 점검으로 옮겨도 따라감
    e = db.query(Entry).one()
    assert e.night and e.night_from == "18:00"
    with pytest.raises(HTTPException):
        save(db, eng, s, ["기술지원"], entry_id=e.id, night_to="25:00")


def test_month_rows_suggest_and_total(db, eng, make_site):
    s = make_site("가나병원")
    save(db, eng, s, ["기술지원"], title="오프라인 점검", day="2026-10-20", night=True, night_from="18:00", night_to="02:00")
    save(db, eng, s, ["장애처리"], title="디스크 교체", day="2026-10-09", time="10:00", night=True, night_from="10:00", night_to="12:30")
    save(db, eng, s, ["기술지원"], title="토요일 작업", day="2026-10-24")             # 주말 — 후보
    save(db, eng, s, ["기술지원"], title="밤 작업", day="2026-10-21", time="22:00")    # 야간 시작 — 후보
    save(db, eng, s, ["기술지원"], title="평일 낮", day="2026-10-22", time="10:00")    # 후보 아님
    save(db, eng, s, ["기술지원"], title="다른 달", day="2026-11-01", night=True)
    st = nightwork.get_month(eng.id, "2026-10", db)
    assert [r["title"] for r in st["rows"]] == ["디스크 교체", "오프라인 점검"]
    assert st["rows"][0]["day_kind"] == "한글날" and st["rows"][0]["kind"] == "장애처리"
    assert st["total_hours"] == 10.5 and st["no_time"] == 0
    assert {x["title"]: x["why"] for x in st["suggest"]} == {"토요일 작업": "토요일", "밤 작업": "야간 22:00 시작"}
    assert st["rows"][1]["workers"] == "테스터"                     # 작업자가 비면 엔지니어 이름


def test_patch_row_and_report_fill_cells(db, eng, make_site):
    s = make_site("가나병원")
    r = save(db, eng, s, ["기술지원"], title="오프라인 점검", day="2026-10-20", worker="홍길동, 이순신",
             night=True, night_from="18:00", night_to="02:00")
    other = save(db, eng, s, ["기술지원"], title="토요일 작업", day="2026-10-24")
    nightwork.patch_row(eng.id, r["id"], nightwork.RowIn(content="오프라인 점검\n- 펌웨어 작업지원", sales="김영업"), db)
    nightwork.patch_row(eng.id, other["id"], nightwork.RowIn(night=True), db)         # 후보에서 넣기
    nightwork.put_report(eng.id, nightwork.ReportIn(month="2026-10", written="2026-11-10", remark="특이사항 없음"), db)
    st = nightwork.get_month(eng.id, "2026-10", db)
    assert len(st["rows"]) == 2 and st["no_time"] == 1 and not st["suggest"]
    ed = nightwork.build_edits(st, "S")
    assert ed["S!A2"] == "2026년 10월 야간 및 휴일 업무 지원 보고서"
    assert ed["S!A4"] == "<지원 일정 : 2026년 10월 01일 ~ 10월 31일>\n작성일 : 2026년 11월 10일"
    assert (ed["S!B9"], ed["S!C9"], ed["S!D9"]) == ("10월 20일", "화요일", "가나병원")
    assert ed["S!E9"] == " - 오프라인 점검\n - 펌웨어 작업지원"
    assert (ed["S!I9"], ed["S!J9"], ed["S!K9"], ed["S!L9"]) == ("18:00 ~ 02:00", "8시간", "홍길동, 이순신", "김영업")
    assert ed["S!E10"] == " - 토요일 작업" and ed["S!J10"] == "" and ed["S!C10"] == "토요일"
    assert ed["S!B46"] == "" and ed["S!A48"] == "특이사항 없음"      # 남는 줄은 비움
    with pytest.raises(HTTPException):
        nightwork.put_report(eng.id, nightwork.ReportIn(month="2026-10", written="11/10"), db)


def test_fill_times_from_real_records_only(db, eng, make_site):
    """빈 지원 시간만 채움: 시작 = 일정 시간(장애면 발생 시각), 끝 = 장애 복구 시각(24시간 안). 점검·기술지원의 끝은 비워 둠."""
    s = make_site()
    inc = save(db, eng, s, ["장애처리"], title="디스크 장애", day="2026-10-10", time="22:10",
               inc_recovered_at="2026-10-11T03:40", night=True)
    d = get_entry(eng.id, inc["id"], db)
    assert (d["night_from"], d["night_to"]) == ("22:10", "03:40")
    long = save(db, eng, s, ["장애처리"], title="긴 장애", day="2026-10-12", time="09:00",
                inc_recovered_at="2026-10-14T10:00", night=True)                       # 24시간 넘음 → 끝 비움
    assert get_entry(eng.id, long["id"], db)["night_to"] == ""
    own = save(db, eng, s, ["장애처리"], title="직접 넣음", day="2026-10-13", time="20:00",
               inc_recovered_at="2026-10-13T23:00", night=True, night_from="19:00", night_to="23:30")
    assert get_entry(eng.id, own["id"], db)["night_to"] == "23:30"                      # 넣은 값은 그대로
    sup = save(db, eng, s, ["기술지원"], title="토요일 작업", day="2026-10-24", time="21:00")
    nightwork.patch_row(eng.id, sup["id"], nightwork.RowIn(night=True), db)                # 후보에서 [넣기]
    row = next(r for r in nightwork.get_month(eng.id, "2026-10", db)["rows"] if r["id"] == sup["id"])
    assert (row["from"], row["to"], row["hours"]) == ("21:00", "", None)


def test_other_engineer_entry_not_found(db, eng, make_site):
    s = make_site()
    r = save(db, eng, s, ["기술지원"], night=True)
    with pytest.raises(HTTPException) as e:
        nightwork.patch_row("someone-else", r["id"], nightwork.RowIn(night=False), db)
    assert e.value.status_code == 404


def test_download_fills_template(db, eng, make_site, tmp_path, monkeypatch):
    import asyncio
    import io
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()                     # 진짜 양식(data/doc_templates, git 제외) 대신 같은 칸 위치의 작은 양식
    ws = wb.active
    ws.title = "야간및휴일지원"
    ws["J4"], ws["A9"], ws["B9"] = "팀장", 1, "예시"
    ws.freeze_panes = "A9"                       # 진짜 양식처럼 8행까지 틀 고정 + 아래 칸이 13행까지 스크롤된 채 저장
    ws.sheet_view.pane.topLeftCell = "A13"
    path = tmp_path / "night_work.xlsx"
    wb.save(path)
    monkeypatch.setattr(nightwork, "TEMPLATE_PATH", str(path))
    s = make_site("가나병원")
    save(db, eng, s, ["기술지원"], title="오프라인 점검", day="2026-10-20", night=True, night_from="18:00", night_to="02:00")
    res = nightwork.download(eng.id, "2026-10", db)

    async def _read():
        return b"".join([c async for c in res.body_iterator])
    ws = openpyxl.load_workbook(io.BytesIO(asyncio.run(_read()))).active
    assert ws["A2"].value == "2026년 10월 야간 및 휴일 업무 지원 보고서"
    assert (ws["B9"].value, ws["D9"].value, ws["J9"].value) == ("10월 20일", "가나병원", "8시간")
    assert ws["A9"].value == 1 and ws["J4"].value == "팀장"            # 순번·결재란은 양식 그대로
    assert ws.sheet_view.pane.topLeftCell == "A9"                     # 엑셀이 첫 줄(9행)부터 보이게 열림 — 13행이면 빈 문서처럼 보였음


# ── 공휴일 목록 주 1회 갱신 (holidays_kr.refresh) ──────────────
ICS = """BEGIN:VCALENDAR\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20271225\r
SUMMARY:크리스마스\r
DESCRIPTION:공휴일\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20270503\r
SUMMARY:쉬는 날 노동절\r
DESCRIPTION:공휴일\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20270508\r
SUMMARY:어버이날\r
DESCRIPTION:기념일\\n기념일을 숨기려면 Google Calendar 설정 > 대한민국의 \r
 휴일로 이동하세요\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20280101\r
SUMMARY:새해첫날\r
DESCRIPTION:공휴일\r
END:VEVENT\r
END:VCALENDAR\r
"""


def test_parse_ics_only_public_holidays():
    got = holidays_kr.parse_ics(ICS)
    assert got == {"2027-12-25": "성탄절", "2027-05-03": "대체공휴일(노동절)", "2028-01-01": "신정"}   # 기념일(어버이날) 제외


def test_refresh_merges_and_keeps_builtin(monkeypatch):
    from datetime import datetime
    many = ICS.replace("END:VCALENDAR", "".join(          # 30개 미만은 잘못 받은 것으로 버리므로 채움
        f"BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:2030{m:02d}{d:02d}\r\nSUMMARY:시험{m}{d}\r\nDESCRIPTION:공휴일\r\nEND:VEVENT\r\n"
        for m in range(1, 4) for d in range(1, 11)) + "END:VCALENDAR")
    now = datetime(2026, 12, 20, 9, 0)
    assert holidays_kr.refresh_due(now)                                    # 받은 적 없음
    res = holidays_kr.refresh(fetch=lambda: many, now=now)
    assert "2027-05-03 대체공휴일(노동절)" in res["added"]
    assert holidays_kr.holiday_name("2027-05-03") == "대체공휴일(노동절)"   # BUILTIN 에 없던 날이 더해짐
    assert holidays_kr.holiday_name("2026-06-03") == "전국동시지방선거일"   # 받은 목록에 없어도 BUILTIN 은 남음
    assert holidays_kr.holiday_name("2027-12-25") == "성탄절"
    assert not holidays_kr.refresh_due(datetime(2026, 12, 26, 9, 0))      # 7일 안
    assert holidays_kr.refresh_due(datetime(2026, 12, 27, 9, 0))
    # 다시 시작해도(load) 받은 목록이 남음
    holidays_kr._merge({}); holidays_kr.load()
    assert holidays_kr.holiday_name("2027-05-03") == "대체공휴일(노동절)"


def test_refresh_failure_keeps_last_list():
    from datetime import datetime
    holidays_kr._merge({"2031-01-02": "예전"})
    with pytest.raises(ValueError):
        holidays_kr.refresh(fetch=lambda: ICS, now=datetime(2026, 12, 20, 9, 0))   # 3개뿐 → 버림
    assert holidays_kr.holiday_name("2031-01-02") == "예전"                    # 합친 목록 그대로
    assert not holidays_kr.refresh_due(datetime(2026, 12, 20, 12, 0))          # 실패 뒤 6시간은 다시 안 함
    assert holidays_kr.refresh_due(datetime(2026, 12, 20, 15, 1))


# ── 팀장에게 제출 · 말일까지 안 하면 다음 달 1일 00시 자동 제출 ──
def _user(db, eng, **kw):
    import uuid
    from database import User
    db.add(User(id=str(uuid.uuid4()), username=kw.pop("username", "u-" + eng.id[:6]), password="x",
                engineer_id=eng.id, approved=True, **kw))
    db.commit()


def test_submit_snapshot_changed_and_late(db, eng, make_site):
    from datetime import datetime
    s = make_site()
    r = save(db, eng, s, ["기술지원"], day="2026-12-05", night=True, night_from="18:00", night_to="22:00")
    info = nightwork.submit(db, eng.id, "2026-12", now=datetime(2026, 12, 30, 10, 0))
    assert info["submitted"] and not info["auto"] and not info["late"] and not info["changed"]
    st = nightwork.get_month(eng.id, "2026-12", db)
    assert st["submission"]["submitted_at"] == "2026-12-30 10:00" and st["deadline"] == "2026-12-31"
    # 제출 뒤 시간을 고치면 '제출 후 바뀜', 사본(팀장이 보는 것)은 그대로
    nightwork.patch_row(eng.id, r["id"], nightwork.RowIn(t_to="23:00"), db)
    assert nightwork.get_month(eng.id, "2026-12", db)["submission"]["changed"]
    snap = __import__("json").loads(nightwork._sub(db, eng.id, "2026-12").data)
    assert snap["rows"][0]["to"] == "22:00" and snap["written"] == "2026-12-30"
    # 마감(말일) 뒤 다시 제출 = 덮어씀 + 마감 후 제출
    info = nightwork.submit(db, eng.id, "2026-12", now=datetime(2027, 1, 2, 9, 0))
    assert info["late"] and not info["changed"]
    assert db.query(nightwork.NightSubmission).count() == 1


def test_auto_submit_next_month_first(db, eng, make_site):
    """1일 00시부터 지난달 미제출 엔지니어만 자동 제출 (작성일 = 말일), 이미 제출한 사람·AUTO_FROM 이전 달은 건드리지 않음."""
    from datetime import datetime
    import uuid
    from database import Engineer
    _user(db, eng)
    other = Engineer(id=str(uuid.uuid4()), name="다른사람"); db.add(other); db.commit()
    _user(db, other, username="other")
    save(db, eng, make_site(), ["점검"], day="2026-12-26", night=True, night_from="09:00", night_to="13:00")
    nightwork.submit(db, other.id, "2026-12", now=datetime(2026, 12, 31, 17, 0))
    assert nightwork.auto_submit_due(datetime(2026, 12, 31, 23, 59)) == []      # 아직 12월 — 11월은 AUTO_FROM 전
    assert nightwork.auto_submit_due(datetime(2027, 1, 1, 0, 0)) == ["테스터 2026-12"]
    db.expire_all()
    sub = nightwork._sub(db, eng.id, "2026-12")
    assert sub.auto and sub.submitted_at == "2027-01-01 00:00"
    assert __import__("json").loads(sub.data)["written"] == "2026-12-31"
    assert not nightwork._sub(db, other.id, "2026-12").auto                     # 직접 제출한 사람은 그대로
    assert nightwork.auto_submit_due(datetime(2027, 1, 1, 0, 1)) == []          # 두 번 하지 않음


def test_auto_submit_one_failure_does_not_stop_others(db, eng, monkeypatch):
    """한 사람 자동 제출이 실패해도 뒷사람은 제출하고, 실패는 모아서 올린다(_bg 로그). 다음 분에는 실패한 사람만 다시."""
    from datetime import datetime
    import uuid
    from database import Engineer
    other = Engineer(id=str(uuid.uuid4()), name="다른사람"); db.add(other); db.commit()
    _user(db, eng); _user(db, other, username="other")
    real = nightwork.submit

    def flaky(db_, eid, ym, **kw):
        if eid == eng.id:
            raise ValueError("시험 실패")
        return real(db_, eid, ym, **kw)
    monkeypatch.setattr(nightwork, "submit", flaky)
    with pytest.raises(RuntimeError) as ei:
        nightwork.auto_submit_due(datetime(2027, 1, 1, 0, 0))
    assert "테스터: ValueError: 시험 실패" in str(ei.value) and "다른사람 2026-12" in str(ei.value)
    db.expire_all()
    assert nightwork._sub(db, other.id, "2026-12").auto and not nightwork._sub(db, eng.id, "2026-12")
    monkeypatch.setattr(nightwork, "submit", real)
    assert nightwork.auto_submit_due(datetime(2027, 1, 1, 0, 1)) == ["테스터 2026-12"]


def test_submit_race_hits_unique_index(db, eng, monkeypatch):
    """같은 순간 다른 제출이 먼저 넣은 경우(조회 땐 없었는데 넣을 때 있음): 2건이 되지 않고,
    직접 제출은 그 줄을 덮어쓰고 자동 제출은 사람이 낸 것을 덮지 않는다."""
    from datetime import datetime
    nightwork.submit(db, eng.id, "2026-12", now=datetime(2026, 12, 31, 23, 59))     # 먼저 들어간 직접 제출
    real_sub, calls = nightwork._sub, []

    def first_miss(db_, eid, ym):                   # 첫 조회만 '없음' — 경합을 흉내
        calls.append(1)
        return None if len(calls) == 1 else real_sub(db_, eid, ym)
    monkeypatch.setattr(nightwork, "_sub", first_miss)
    info = nightwork.submit(db, eng.id, "2026-12", auto=True, now=datetime(2027, 1, 1, 0, 0))
    assert not info["auto"] and info["submitted_at"] == "2026-12-31 23:59"          # 자동이 졌음 — 사람 것 그대로
    calls.clear()
    info = nightwork.submit(db, eng.id, "2026-12", now=datetime(2027, 1, 2, 9, 0))
    assert info["submitted_at"] == "2027-01-02 09:00"                                 # 직접 제출은 덮어씀
    assert db.query(nightwork.NightSubmission).count() == 1


def test_holiday_merge_swaps_whole_dict():
    """_merge 는 새 dict 로 바꿔 끼운다 — 읽던 쪽이 들고 있던 dict 는 비거나 바뀌지 않음(경합 없음), 날짜 순."""
    before = holidays_kr.HOLIDAYS
    n = len(before)
    holidays_kr._merge({"2031-01-02": "시험", "2030-12-31": "시험2"})
    assert len(before) == n and "2031-01-02" not in before
    assert holidays_kr.holiday_name("2031-01-02") == "시험"
    keys = list(holidays_kr.HOLIDAYS)
    assert keys == sorted(keys) and holidays_kr.month_holidays("2030-12") == {"2030-12-31": "시험2"}


def test_team_view_and_xlsx_from_snapshot(db, eng, make_site, monkeypatch):
    from datetime import datetime
    from routers import team
    _user(db, eng)
    save(db, eng, make_site(), ["기술지원"], day="2026-12-05", night=True, night_from="18:00", night_to="02:00")
    d = team.team_nightwork("2026-12", db)
    assert d["submitted"] == 0 and d["rows"] == [] and not d["engineers"][0]["submitted"]
    nightwork.submit(db, eng.id, "2026-12", now=datetime(2026, 12, 20, 9, 0))
    d = team.team_nightwork("2026-12", db)
    e = d["engineers"][0]
    assert d["submitted"] == 1 and e["count"] == 1 and e["total_hours"] == 8 and d["total_hours"] == 8
    assert d["rows"][0]["engineer"] == "테스터" and d["rows"][0]["hours_text"] == "8시간"
    with pytest.raises(HTTPException):
        team.team_nightwork_xlsx("2026-12", "없는사람", db)
    got = {}
    monkeypatch.setattr(nightwork, "xlsx_response", lambda st: got.update(st) or "ok")
    assert team.team_nightwork_xlsx("2026-12", eng.id, db) == "ok"
    assert got["name"] == "테스터" and got["written"] == "2026-12-20" and len(got["rows"]) == 1


def test_digest_reminds_before_deadline(db, eng):
    """아침 알림: 말일 3일 전부터, 팀장이 있고 아직 제출 안 했을 때만 마감 안내."""
    from datetime import datetime
    from routers.notify import build_digest
    has = lambda now: any(t.startswith("야간·휴일 지원 보고서") for t, _ in build_digest(db, eng.id, now)[1])
    assert not has(datetime(2026, 12, 29, 8, 0))                    # 팀장 없음
    _user(db, eng, is_lead=True)
    assert not has(datetime(2026, 12, 28, 8, 0))                    # 말일 3일 전 아님
    assert has(datetime(2026, 12, 29, 8, 0)) and has(datetime(2026, 12, 31, 8, 0))
    nightwork.submit(db, eng.id, "2026-12", now=datetime(2026, 12, 30, 9, 0))
    assert not has(datetime(2026, 12, 31, 8, 0))
