"""이슈 문서 (routers/issuedocs.py): 올리기·보기(워드 → 안전한 HTML)·검색·배지·후속 조치, 입력 id 가 바뀌거나 없어질 때."""
import io
import os
import uuid
import zipfile

import pytest
from fastapi import HTTPException
from starlette.datastructures import UploadFile

import database
from database import Entry, EntryFile
from routers import issuedocs as idoc


def _docx(paragraphs, table=None) -> bytes:
    """mammoth 가 읽는 가장 작은 워드 파일."""
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = ""
    for style, text in paragraphs:
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        body += f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r></w:p>"
    if table:
        rows = "".join("<w:tr>" + "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in r) + "</w:tr>" for r in table)
        body += f"<w:tbl>{rows}</w:tbl>"
    styles = (f'<w:styles {W}><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
              f'<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/></w:style>'
              f'<w:style w:type="paragraph" w:styleId="Code"><w:name w:val="Code"/></w:style></w:styles>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("word/styles.xml", styles)
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {W}><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "UPLOAD_ROOT", str(tmp_path))
    return tmp_path


def _up(db, eng, entry_id, name, data):
    return idoc.upload_entry_file(eng.id, entry_id, UploadFile(file=io.BytesIO(data), filename=name), db)


def _entry(db, eng, site, **kw):
    s = database.new_schedule(db, eng.id, site.id, kw.pop("title", "정기점검"), kw.pop("day", "2026-12-10"))
    for k, v in kw.items():
        setattr(s.e, k, v)
    db.commit()
    return s.e


def test_upload_view_search_and_links(db, eng, make_site):
    site = make_site("가나병원")
    e = _entry(db, eng, site, support="기술지원", inc_id="inc-1", inc_title="패치 중 서비스 지연")
    data = _docx([("Heading1", "정기점검 및 OS 업그레이드 이슈"), ("Heading2", "이슈 1. 재부팅 후 multipath 경로 누락"),
                  ("", "원인: 드라이버 버전 불일치"),
                  ("Code", "lspath -l hdisk1"), ("Code", "cfgmgr")], table=[["항목", "내용"], ["조치", "드라이버 재설치"]])
    d = _up(db, eng, "inc-1", "이슈정리.docx", data)            # 장애 id 로 올려도 그 입력에 붙는다
    assert d["entry_id"] == e.id and d["viewable"] and not d["follow_up"]
    f = db.query(EntryFile).one()
    assert "multipath" in f.text and os.path.isfile(database.entry_file_path(eng.id, f.stored_name))

    v = idoc.view_issue_doc(eng.id, d["id"], db)
    assert v["kind"] == "html" and "<h1>" in v["html"] and "<table>" in v["html"] and "드라이버 재설치" in v["html"]
    assert "<pre>lspath -l hdisk1\ncfgmgr</pre>" in v["html"]          # 워드 명령어 스타일 → 한 상자
    assert v["site_name"] == "가나병원" and v["types"] == ["점검", "기술지원", "장애처리"]

    assert [x["filename"] for x in idoc.list_entry_files(eng.id, e.id, db)] == ["이슈정리.docx"]
    hits = idoc.list_issue_docs(eng.id, "multipath 드라이버", False, db)
    assert len(hits) == 1 and "multipath" in hits[0]["hit"]
    assert idoc.list_issue_docs(eng.id, "없는말", False, db) == []
    assert len(idoc.list_issue_docs(eng.id, "가나병원", False, db)) == 1          # 사이트 이름으로도

    links = idoc.issue_doc_links(eng.id, db)["ids"]
    assert links[e.id] == {"n": 1, "follow": 0} and links["inc-1"] == {"n": 1, "follow": 0}

    idoc.update_issue_doc(eng.id, d["id"], idoc.DocUpdate(follow_up=True, follow_note="  벤더 케이스 회신 대기 "), db)
    assert idoc.follow_count(db, eng.id) == (1, "2026-12-10")
    assert idoc.issue_doc_links(eng.id, db)["ids"][e.id]["follow"] == 1
    assert [x["id"] for x in idoc.list_issue_docs(eng.id, "회신", True, db)] == [d["id"]]

    idoc.delete_issue_doc(eng.id, d["id"], db)
    assert db.query(EntryFile).count() == 0 and not os.listdir(os.path.join(database.UPLOAD_ROOT, eng.id, "entries"))


def test_upload_rules_and_owner(db, eng, make_site):
    e = _entry(db, eng, make_site())
    with pytest.raises(HTTPException) as x:
        _up(db, eng, e.id, "run.exe", b"MZ")
    assert x.value.status_code == 400
    with pytest.raises(HTTPException):
        _up(db, eng, e.id, "empty.txt", b"")
    with pytest.raises(HTTPException) as x:
        _up(db, eng, "no-such-entry", "a.txt", b"x")
    assert x.value.status_code == 404
    d = _up(db, eng, e.id, "로그.txt", "에러 메시지 ORA-00600".encode("cp949"))
    assert idoc.view_issue_doc(eng.id, d["id"], db)["text"] == "에러 메시지 ORA-00600"     # cp949 텍스트도
    hwp = _up(db, eng, e.id, "보고서.hwp", b"HWP")
    v = idoc.view_issue_doc(eng.id, hwp["id"], db)
    assert v["kind"] == "none" and "PDF" in v["reason"] and not hwp["viewable"]
    pdf = _up(db, eng, e.id, "a.pdf", b"%PDF-1.4")
    assert idoc.view_issue_doc(eng.id, pdf["id"], db)["kind"] == "pdf"
    other = database.Engineer(id=str(uuid.uuid4()), name="남")
    db.add(other); db.commit()
    for fn in (lambda: idoc.view_issue_doc(other.id, d["id"], db), lambda: idoc.delete_issue_doc(other.id, d["id"], db)):
        with pytest.raises(HTTPException) as x:
            fn()
        assert x.value.status_code == 404
    assert idoc.list_issue_docs(other.id, "", False, db) == []


def test_safe_html_strips_active_content():
    raw = ('<h1 onclick="x()">제목</h1><script>alert(1)</script><p style="color:red">본문 <a href="javascript:alert(1)">나쁨</a> '
           '<a href="https://ex.com">좋음</a></p><img src="data:image/svg+xml;base64,AAAA"><img src="data:image/png;base64,AAAA" onerror="x()">'
           '<iframe src="https://ex.com"></iframe><table><tr><td colspan="2" onmouseover="y()">칸</td></tr></table><font>글꼴</font>')
    out = idoc.safe_html(raw)
    for bad in ("script", "onclick", "onerror", "onmouseover", "javascript:", "svg", "iframe", "style=", "<font"):
        assert bad not in out, bad
    assert '<a href="https://ex.com" target="_blank" rel="noopener noreferrer">좋음</a>' in out
    assert '<img src="data:image/png;base64,AAAA">' in out and 'colspan="2"' in out and "글꼴" in out and ">나쁨<" in out
    assert idoc.safe_html("앞 글자<p>문단</p>").startswith("앞 글자")


def test_files_follow_entry_id_changes_and_prune(db, eng, make_site):
    site = make_site()
    e = _entry(db, eng, site)
    d = _up(db, eng, e.id, "a.txt", b"issue")
    database.rekey(db, e, "wp-new")                          # 점검 ↔ 기술지원 으로 구분이 바뀌어 id 가 바뀜
    db.commit()
    assert db.get(EntryFile, d["id"]).entry_id == "wp-new"

    # 장애처리만 한 건을 일정에 붙이면 그 문서도 일정으로
    inc = Entry(id="inc-9", engineer_id=eng.id, day="2026-12-10", title="장애", inc_id="inc-9", site_id=site.id)
    db.add(inc); db.commit()
    d2 = _up(db, eng, "inc-9", "b.txt", b"inc issue")
    database.attach_incident(db, database.Incident(inc), e)
    db.commit()
    assert db.get(EntryFile, d2["id"]).entry_id == "wp-new"

    # 입력이 없어지면 시작할 때 파일과 함께 정리
    path = database.entry_file_path(eng.id, db.get(EntryFile, d["id"]).stored_name)
    db.delete(e); db.commit()
    database._prune_entry_files()
    db.expire_all()
    assert db.query(EntryFile).count() == 0 and not os.path.exists(path)


def test_dashboard_todo_has_follow_up(db, eng, make_site):
    from routers import dashboard
    e = _entry(db, eng, make_site())
    d = _up(db, eng, e.id, "a.txt", b"x")
    keys = lambda: [t["key"] for t in dashboard._todo(db, eng.id, [], "2026-12-10")]
    assert "issue_follow" not in keys()
    idoc.update_issue_doc(eng.id, d["id"], idoc.DocUpdate(follow_up=True), db)
    t = next(t for t in dashboard._todo(db, eng.id, [], "2026-12-10") if t["key"] == "issue_follow")
    assert t["count"] == 1 and t["go"] == "work-issues" and t["arg"] == "follow"


def test_docx_view_keeps_column_widths_and_code_style(tmp_path):
    """워드 보기: 원본 표 열 너비(gridCol)·고정폭 글꼴 문단 스타일·가운데 정렬 스타일을 살린다 (2026-12-15)."""
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    doc = f'''<?xml version="1.0" encoding="UTF-8"?><w:document {W}><w:body>
      <w:p><w:pPr><w:pStyle w:val="T"/></w:pPr><w:r><w:t>작업계획서</w:t></w:r></w:p>
      <w:p><w:pPr><w:pStyle w:val="S"/></w:pPr><w:r><w:t>부제목</w:t></w:r></w:p>
      <w:tbl><w:tblGrid><w:gridCol w:w="1000"/><w:gridCol w:w="3000"/></w:tblGrid>
        <w:tr><w:tc><w:p><w:r><w:t>A-1</w:t></w:r></w:p></w:tc>
              <w:tc><w:p><w:pPr><w:pStyle w:val="CC"/></w:pPr><w:r><w:t>q db f=d</w:t></w:r></w:p>
                    <w:p><w:pPr><w:pStyle w:val="CC"/></w:pPr><w:r><w:t>q log f=d</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
      </w:body></w:document>'''
    styles = f'''<?xml version="1.0" encoding="UTF-8"?><w:styles {W}>
      <w:style w:type="paragraph" w:styleId="T"><w:name w:val="Title"/><w:pPr><w:jc w:val="center"/></w:pPr></w:style>
      <w:style w:type="paragraph" w:styleId="S"><w:name w:val="Subtitle"/><w:pPr><w:jc w:val="center"/></w:pPr></w:style>
      <w:style w:type="paragraph" w:styleId="CC"><w:name w:val="Cell Code"/><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/></w:rPr></w:style>
    </w:styles>'''
    p = tmp_path / "plan.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="r2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("word/document.xml", doc)
        z.writestr("word/styles.xml", styles)
    h = idoc.docx_html(str(p))
    assert '<col style="width:25.0%">' in h and '<col style="width:75.0%">' in h and 'class="idoc-fixed"' in h
    assert "<pre>q db f=d\nq log f=d</pre>" in h                        # 이어진 명령어 문단 = 한 상자
    assert '<p class="idoc-title">작업계획서</p>' in h and '<p class="idoc-center">부제목</p>' in h
    # 표 개수가 원본과 다르면 손대지 않음, 허용하지 않은 class 는 지움
    assert idoc._apply_widths("<table><tr><td>a</td></tr></table>", []) == "<table><tr><td>a</td></tr></table>"
    assert "evil" not in idoc.safe_html('<p class="evil">x</p>')


def _fake_pdf(monkeypatch, calls):
    import docpdf

    def conv(src, dst):
        calls.append(src)
        open(dst, "wb").write(b"%PDF-1.4 fake")
        return True
    monkeypatch.setattr(docpdf, "to_pdf", conv)


def test_word_view_uses_pdf_copy(db, eng, make_site, monkeypatch):
    """워드는 올릴 때 PDF 사본을 만들고 보기 창은 그것을 보여 준다. 못 만들면 HTML 보기, 실패는 한 번만 시도."""
    import docpdf
    e = _entry(db, eng, make_site("가나병원"))
    calls = []
    _fake_pdf(monkeypatch, calls)
    d = _up(db, eng, e.id, "계획.docx", _docx([("", "1. 백업")]))
    pdf, fail = database.entry_file_extras(eng.id, db.get(EntryFile, d["id"]).stored_name)
    assert len(calls) == 1 and os.path.isfile(pdf)
    v = idoc.view_issue_doc(eng.id, d["id"], db)
    assert v["kind"] == "pdf" and v["pdf_view"] and len(calls) == 1          # 이미 있으면 다시 안 바꿈
    assert idoc.issue_doc_pdf(eng.id, d["id"], db).path == pdf
    # 변환이 안 되는 서버: HTML 로 보이고, 실패 표시가 남아 다시 시도하지 않음
    monkeypatch.setattr(docpdf, "to_pdf", lambda s, t: calls.append("x") or False)
    d2 = _up(db, eng, e.id, "계획2.docx", _docx([("", "2. 패치")]))
    assert idoc.view_issue_doc(eng.id, d2["id"], db)["kind"] == "html"
    idoc.view_issue_doc(eng.id, d2["id"], db)
    assert calls.count("x") == 1
    with pytest.raises(HTTPException):
        idoc.issue_doc_pdf(eng.id, d2["id"], db)
    # 지우면 사본도
    idoc.delete_issue_doc(eng.id, d["id"], db)
    assert not os.path.exists(pdf)


def test_replace_file_keeps_row(db, eng, make_site, monkeypatch):
    """파일 바꾸기: 같은 줄(종류·후속 조치)을 두고 파일·이름·본문·PDF 사본만 새것으로, 예전 파일은 지움."""
    e = _entry(db, eng, make_site("가나병원"))
    calls = []
    _fake_pdf(monkeypatch, calls)
    d = idoc.upload_entry_file(eng.id, e.id, UploadFile(file=io.BytesIO(_docx([("", "옛 절차")])), filename="계획_v1.docx"), db, kind="mop")
    f = db.get(EntryFile, d["id"])
    f.follow_up, f.follow_note = True, "메모"
    db.commit()
    old = f.stored_name
    old_paths = [database.entry_file_path(eng.id, old), database.entry_file_extras(eng.id, old)[0]]
    r = idoc.replace_issue_doc(eng.id, d["id"], UploadFile(file=io.BytesIO(_docx([("", "새 절차")])), filename="계획_v2.docx"), db)
    f = db.get(EntryFile, d["id"])
    assert r["id"] == d["id"] and r["filename"] == "계획_v2.docx" and r["doc_kind"] == "mop"
    assert f.follow_up and f.follow_note == "메모" and "새 절차" in f.text and f.stored_name != old
    assert not any(os.path.exists(p) for p in old_paths)
    assert os.path.isfile(database.entry_file_extras(eng.id, f.stored_name)[0]) and len(calls) == 2
    assert db.query(EntryFile).count() == 1
    with pytest.raises(HTTPException):                                        # 형식 검사는 올리기와 같음
        idoc.replace_issue_doc(eng.id, d["id"], UploadFile(file=io.BytesIO(b"x"), filename="a.exe"), db)
