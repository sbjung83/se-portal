"""세부 작업계획을 문서로 (2026-12-15): entries.plan_mode · entry_files.kind=mop
— 저장·읽기, 이슈 문서와 나누기(목록·검색·배지·후속 조치), To Do 'MOP 미작성', 작업계획서 엑셀."""
import io

import pytest
from fastapi import HTTPException
from starlette.datastructures import UploadFile

import database
from database import Entry
from routers import issuedocs as idoc
from routers import todos
from routers.entries import EntryIn, _save, get_entry
from routers.technotes import _build_work_plan_workbook


@pytest.fixture(autouse=True)
def _uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "UPLOAD_ROOT", str(tmp_path))


def _up(db, eng, entry_id, name, kind="issue"):
    return idoc.upload_entry_file(eng.id, entry_id, UploadFile(file=io.BytesIO(b"step 1\nstep 2\n"), filename=name), db, kind=kind)


def _save_plan(db, eng, site, entry_id=None, **kw):
    data = EntryIn(types=["기술지원"], title=kw.pop("title", "패치"), day=kw.pop("day", "2026-12-16"), site_id=site.id, **kw)
    return _save(db, eng.id, data, entry_id)


def test_plan_mode_saved_and_validated(db, eng, make_site):
    a = make_site("가나병원")
    r = _save_plan(db, eng, a, plan_mode="doc", prerequisites="예전에 적은 준비")
    e = db.get(Entry, r["id"])
    assert e.plan_mode == "doc" and e.prerequisites == "예전에 적은 준비"      # 직접 입력 내용은 지우지 않고 둠
    assert get_entry(eng.id, r["id"], db)["plan_mode"] == "doc"
    _save_plan(db, eng, a, entry_id=r["id"], plan_mode="")                    # 다시 직접 입력
    assert db.get(Entry, r["id"]).plan_mode == ""
    with pytest.raises(HTTPException) as ex:
        _save_plan(db, eng, a, plan_mode="xls")
    assert ex.value.status_code == 400


def test_check_with_doc_mode_keeps_plan(db, eng, make_site):
    """점검도 '문서 첨부'만 골라 두면 세부 작업계획(has_plan)이 남는다."""
    a = make_site("가나병원")
    data = EntryIn(types=["점검"], title="정기점검", day="2026-12-16", site_id=a.id, plan_mode="doc")
    r = _save(db, eng.id, data, None)
    e = db.get(Entry, r["id"])
    assert e.has_plan and e.plan_mode == "doc"


def test_mop_docs_kept_apart_from_issue_docs(db, eng, make_site):
    a = make_site("가나병원")
    r = _save_plan(db, eng, a, plan_mode="doc")
    m = _up(db, eng, r["id"], "작업계획서.txt", kind="mop")
    i = _up(db, eng, r["id"], "이슈.txt")
    assert m["doc_kind"] == "mop" and i["doc_kind"] == "issue"
    assert [d["filename"] for d in idoc.list_entry_files(eng.id, r["id"], db, kind="mop")] == ["작업계획서.txt"]
    assert [d["filename"] for d in idoc.list_entry_files(eng.id, r["id"], db)] == ["이슈.txt"]
    # 작업 이슈 모아 보기·검색·배지는 이슈 문서만
    assert [d["filename"] for d in idoc.list_issue_docs(eng.id, q="step", follow=False, db=db)] == ["이슈.txt"]
    assert idoc.issue_doc_links(eng.id, db)["ids"][r["id"]]["n"] == 1
    # 보기는 같은 API — 종류를 알려 줌
    assert idoc.view_issue_doc(eng.id, m["id"], db)["doc_kind"] == "mop"
    with pytest.raises(HTTPException):
        _up(db, eng, r["id"], "x.txt", kind="etc")
    assert idoc.mop_doc_names(db, eng.id, r["id"]) == ["작업계획서.txt"]


def test_todo_mop_counts_attached_doc(db, eng, make_site):
    a = make_site("가나병원")
    database.new_workplan(db, eng.id, "문서로 냄", "2026-12-16", site="가나병원", id="wp-doc", plan_mode="doc")
    database.new_workplan(db, eng.id, "문서 방식인데 아직 없음", "2026-12-16", site="가나병원", id="wp-nodoc", plan_mode="doc",
                          mop_content='[{"task":"예전 줄","detail":"","time":"","worker":""}]')   # 숨겨 둔 예전 줄은 세지 않음
    database.new_workplan(db, eng.id, "직접 입력", "2026-12-16", site="가나병원", id="wp-direct",
                          mop_content='[{"task":"백업","detail":"","time":"","worker":""}]')
    db.commit()
    _up(db, eng, "wp-doc", "계획.txt", kind="mop")
    k = {t["key"] for t in todos.compute(db, eng.id, "2026-12-14")}
    assert "mop:wp-nodoc" in k
    assert not {"mop:wp-doc", "mop:wp-direct"} & k


def test_excel_points_to_attached_doc(db, eng, make_site):
    p = database.new_workplan(db, eng.id, "패치", "2026-12-16T10:00", site="가나병원", id="wp-x", plan_mode="doc",
                              prerequisites="숨긴 준비", mop_content='[{"task":"숨긴 줄","detail":"","time":"","worker":""}]')
    db.commit()
    ws = _build_work_plan_workbook(p, "엔지니어", ["작업계획서_v2.docx"]).active
    text = "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert "작업계획서_v2.docx" in text and "첨부한 작업계획 문서 참조" in text
    assert "숨긴 줄" not in text and "숨긴 준비" not in text
    # 직접 입력이면 예전처럼 MOP 표
    p.plan_mode = ""
    ws = _build_work_plan_workbook(p, "엔지니어", []).active
    text = "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert "숨긴 줄" in text and "작업계획서_v2.docx" not in text


def test_excel_keeps_lines_starting_with_equals(db, eng, make_site):
    """'=' 로 시작하는 줄(CLI 출력 '=====' 등)은 계산식이 아닌 글자로 — 계산식이면 엑셀이 복구 안내 후 빈칸으로 만들었음."""
    import io
    from openpyxl import load_workbook
    p = database.new_workplan(db, eng.id, "패치", "2026-12-16T10:00", site="가나병원", id="wp-eq",
                              mop_content='[{"task":"=== 확인 ===","detail":"=SUM(A1)","time":"","worker":""}]')
    db.commit()
    buf = io.BytesIO(); _build_work_plan_workbook(p, "엔지니어", []).save(buf)
    ws = load_workbook(io.BytesIO(buf.getvalue())).active
    cells = [c for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert {c.value for c in cells} >= {"=== 확인 ===", "=SUM(A1)"} and all(c.data_type == "s" for c in cells)
