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
