"""포털 전체 코드 리뷰(2026-12-25)에서 고친 것 — 같은 문제가 다시 생기지 않는지 확인."""
import io
import uuid

import pytest
from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from pypdf import PdfReader, PdfWriter

import database
from database import Device, Entry


# ── 주간보고서 엑셀: 줄 앞 공백이 칸보다 넓어도 끝남 (예전에는 무한 루프로 포털 전체가 멈춤) ──
def test_wrap_terminates_with_huge_indent():
    from routers import reports
    assert reports._wrap("abc", -846, 20) == ["a", "b", "c"]
    out = reports._hang_text(" " * 300 + "- 특이사항 한 줄입니다", 200, 20)
    assert "특이사항" in out.replace("\n", "")


# ── 엑셀 공통: 제어 문자 제거 + '=' 로 시작하는 글자는 계산식이 아닌 글자 ──
def test_xl_cell_text_and_control_chars():
    from routers.sites import xl_cell
    ws = Workbook().active
    c = xl_cell(ws, 1, 1, '=HYPERLINK("http://e/","a")\x1b[0m\x0b')
    assert c.data_type == "s" and "\x1b" not in c.value and "\x0b" not in c.value
    assert xl_cell(ws, 1, 2, 3).value == 3


def test_site_excel_export_keeps_formula_text(db, eng, make_site):
    from routers import sites
    s = make_site("가나병원")
    db.add(Device(id="d1", site_id=s.id, name="DB01", memo="=HYPERLINK(\"http://e\",\"x\")", os="\x1b[31mRHEL 9"))
    db.commit()
    resp = sites.export_sites(eng.id, db=db)
    wb = load_workbook(io.BytesIO(_body(resp)))
    cells = [c for row in wb["장비"].iter_rows() for c in row if isinstance(c.value, str)]
    memo = next(c for c in cells if "HYPERLINK" in c.value)
    assert memo.data_type == "s" and any(c.value == "[31mRHEL 9" for c in cells)


def _body(resp):
    import asyncio

    async def read():
        return b"".join([c async for c in resp.body_iterator])
    return asyncio.run(read())


def test_device_import_same_new_device_twice(db, eng, make_site):
    from routers import sites
    s = make_site("가나병원")
    wb = Workbook()
    ws = wb.active
    ws.append(["관리번호", "장비명 *", "S/N"])
    ws.append(["", "새서버", "ABC123"])
    ws.append(["", "새서버-2", "abc123"])                  # 같은 S/N
    ws.append(["", "스위치", ""])
    ws.append(["", "스위치", ""])                          # S/N 없이 같은 이름
    r = sites._import_devices(s, ws, db, apply=True)
    assert r["added"] == 2 and len(r["errors"]) == 2
    assert db.query(Device).filter(Device.site_id == s.id).count() == 2


# ── 작업계획서 엑셀: 붙여 넣은 터미널 색 코드가 있어도 500 이 아님 ──
def test_work_plan_excel_with_ansi(db, eng):
    from routers import technotes
    wp = database.new_workplan(db, eng.id, "작업", work_date="2026-12-20", site="가나")
    wp.e.mop_content = '[{"task":"확인","detail":"\\u001b[01;34mdir\\u001b[0m\\u0000","time":"5분"}]'
    db.commit()
    wb = technotes._build_work_plan_workbook(wp, eng.name)
    wb.save(io.BytesIO())                                  # 예전: IllegalCharacterError → 500


# ── 장애 붙이기·떼기: 퍼콜·야간 표시가 사라지지 않음 ──
def test_attach_detach_keeps_percall_and_night(db, eng, make_site):
    s = make_site("가나병원")
    sch = database.new_schedule(db, eng.id, s.id, "정기점검", "2026-12-20")
    sch.e.percall = True
    inc = database.new_incident(db, eng.id, "디스크 장애", entry=sch.e, occurred_at="2026-12-20T10:00")
    db.commit()
    left = database.detach_incident(db, inc)
    db.commit()
    assert left.e.percall is True

    alone = database.new_incident(db, eng.id, "야간 장애", site="가나병원", occurred_at="2026-12-21T22:00")
    alone.e.night, alone.e.night_from = True, "22:00"
    sch2 = database.new_schedule(db, eng.id, s.id, "점검2", "2026-12-21")
    db.commit()
    got = database.attach_incident(db, alone, sch2)
    db.commit()
    assert got.e.night is True and got.e.night_from == "22:00"


# ── 테스트 VM: 기한이 지나 꺼 둔 세트는 바꾸지 않음 ──
def test_stopped_set_refuses_changes():
    from routers import testvm

    class M:
        def __init__(self, stopped): self.stopped_at = stopped
    testvm._not_stopped([M(""), M("")])
    with pytest.raises(HTTPException) as e:
        testvm._not_stopped([M(""), M("2026-12-24 09:00")])
    assert "연장" in e.value.detail


# ── 점검표 NAS: 하위 경로 설치 + 합친 조각을 다시 넣지 않음 ──
def test_nas_subpath_root():
    from routers.checkscan import NasDav
    n = NasDav("https://nas.example/nextcloud/", "kim", "pw")
    assert n.root_path == "/nextcloud/remote.php/dav/files/kim"
    n.close() if hasattr(n, "close") else None


def _pdf(width):
    w = PdfWriter()
    w.add_blank_page(width=width, height=200)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def test_merge_skips_pieces_already_merged():
    from routers import checkscan as cs
    from tests.test_checkscan import FakeNas
    nas = FakeNas()
    folder = "가나병원/2026/12월/"
    nas.files[folder + "가나병원_12월_점검표_1.pdf"] = _pdf(201)
    nas.files[folder + "가나병원_12월_점검표_2.pdf"] = _pdf(202)
    p3 = _pdf(203)
    nas.files[folder + "가나병원_12월_점검표_3.pdf"] = p3
    real_delete = nas.delete

    def flaky(parts):                                     # _3 지우기만 실패
        if parts[-1].endswith("_3.pdf"):
            raise RuntimeError("시간 초과")
        real_delete(parts)
    nas.delete = flaky
    with pytest.raises(RuntimeError):
        cs.merge_month(nas, "가나병원", "2026-12")
    nas.delete = real_delete
    nas.files[folder + "가나병원_12월_점검표_4.pdf"] = _pdf(204)
    cs.merge_month(nas, "가나병원", "2026-12")             # 남은 _3 은 다시 넣지 않음
    target = folder + "가나병원_12월_점검표.pdf"
    assert list(nas.files) == [target]
    assert len(PdfReader(io.BytesIO(nas.files[target])).pages) == 4


# ── 프로젝트 장비 등록: 같은 이름·S/N 없는 두 줄은 두 대 ──
# (tests/test_projects.py test_register_matching_rules 에서 확인)


# ── 재고: 반납 한도는 test_inventory.py test_review_fixes ──
