"""휴가원 (routers/leaves.py) — 주말·공휴일 자동 제외, 끊긴 기간 표기, 문서 채우기."""

import io
import zipfile

from database import LeaveRecord
from routers import leaves
from routers.leaves import LeaveIn


def test_work_days_skip_weekend_and_holiday():
    # 2026-12-21(월) ~ 30(수): 25 성탄절(금)·26 토·27 일 제외 → 21~24, 28~30 = 7일
    wd = leaves.work_days("2026-12-21", "2026-12-30")
    assert wd == ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30"]
    assert leaves.split_text(wd) == "12월 21~24일, 28~30일"
    assert leaves.work_days("2026-12-26", "2026-12-27") == []            # 주말뿐
    assert leaves.work_days("2026-12-22", "") == ["2026-12-22"]          # 종료일 없음 = 하루


def test_split_text_forms():
    assert leaves.split_text(leaves.work_days("2026-12-21", "2026-12-24")) == ""          # 한 묶음 — 부터·까지로 충분
    # 한 날만 따로 떨어진 묶음, 달이 바뀌는 묶음
    assert leaves.split_text(["2026-12-24", "2026-12-28"]) == "12월 24일, 28일"
    assert leaves.split_text(["2026-12-30", "2026-12-31", "2027-01-04"]) == "12월 30~31일, 1월 4일"
    assert leaves.split_text(["2026-12-24", "2026-12-31", "2027-01-01"]) == "12월 24일, 31일~1월 1일"


def test_list_gives_split_and_holidays(db, eng):
    leaves.create_leave(eng.id, LeaveIn(start_date="2026-12-21", end_date="2026-12-30", days=7), db)
    d = leaves.list_leaves(eng.id, "2026", db)
    assert d["records"][0]["split"] == "12월 21~24일, 28~30일"
    assert d["holidays"]["2026-12-25"] == "성탄절"                       # 작성 창이 같은 목록으로 일수를 셈


def _docx(paras):
    body = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{t}</w:t></w:r></w:p>" for t in paras)
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def _texts(data):
    import re
    x = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    return ["".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in re.findall(r"<w:p[ >].*?</w:p>", x, re.S)]


def test_document_period_lines():
    tpl = _docx(["2026년      월      일(    ) 부터", "2026년      월      일(    ) 까지", "(      )일간"])
    # 앞뒤가 주말(12-19 토 ~ 12-31 목, 25 성탄절·26·27 주말) → 부터·까지는 실제 처음·끝 휴가일
    r = LeaveRecord(leave_type="연차", start_date="2026-12-19", end_date="2026-12-30", days=7, reason="", apply_date="2026-12-01")
    out = _texts(leaves.build_leave_doc(tpl, r, {"name": ""}))
    assert out[0] == "2026년 12월 21일(월) 부터"
    assert out[1] == "2026년 12월 30일(수) 까지"
    assert out[2] == "( 7 )일간(12월 21~24일,28~30일)"                 # 글자만 이음 — 묶음마다 줄바꿈 표시
    x = zipfile.ZipFile(io.BytesIO(leaves.build_leave_doc(tpl, r, {"name": ""}))).read("word/document.xml").decode()
    assert ('일간</w:t><w:br/><w:t xml:space="preserve">(12월 21~24일,</w:t>'
            '<w:br/><w:t xml:space="preserve">28~30일)</w:t>') in x
    # 끊기지 않으면 일간 줄에 덧붙이지 않음
    r2 = LeaveRecord(leave_type="연차", start_date="2026-12-21", end_date="2026-12-24", days=4, reason="", apply_date="2026-12-01")
    assert _texts(leaves.build_leave_doc(tpl, r2, {"name": ""}))[2] == "( 4 )일간"


def test_document_marks_team_lead_delegation():
    """결재란: 팀장 서명 칸에만 대각선 tr2bl(글자 없음), 서비스지원본부장 칸은 그대로 — 양식과 같은 두 줄 결재 표."""
    import re
    cell = lambda t, extra="": (f'<w:tc><w:tcPr><w:tcW w:w="1000" w:type="dxa"/>{extra}<w:vAlign w:val="center"/></w:tcPr>'
                                f'<w:p><w:pPr><w:jc w:val="center"/></w:pPr>{f"<w:r><w:t>{t}</w:t></w:r>" if t else ""}</w:p></w:tc>')
    borders = '<w:tcBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/></w:tcBorders>'
    tbl = ("<w:tbl><w:tr>" + cell("결재") + cell("팀  장") + cell("서비스지원본부장", borders) + "</w:tr>"
           "<w:tr>" + cell("") + cell("") + cell("") + "</w:tr></w:tbl>")
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{tbl}</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    tpl = buf.getvalue()
    r = LeaveRecord(leave_type="연차", start_date="2026-12-21", end_date="2026-12-21", days=1, reason="", apply_date="2026-12-01")
    x = zipfile.ZipFile(io.BytesIO(leaves.build_leave_doc(tpl, r, {"name": ""}))).read("word/document.xml").decode()
    sign = re.findall(r"<w:tc>.*?</w:tc>", re.findall(r"<w:tr>.*?</w:tr>", x, re.S)[1], re.S)
    assert re.search(r"<w:tcBorders><w:tr2bl w:val=\"single\"[^>]*/></w:tcBorders><w:vAlign w:val=\"center\"/>", sign[1])   # vAlign 앞
    assert "전결" not in x
    assert "tr2bl" not in sign[0] + sign[2]


def test_doc_fill_drops_control_chars():
    """붙여 넣은 터미널 출력의 ESC 등이 있어도 결재 문서(엑셀·워드) 채우기가 멈추지 않는다."""
    import io
    import openpyxl
    from lxml import etree
    import doc_fill
    wb, buf = openpyxl.Workbook(), io.BytesIO()
    wb.save(buf)
    out = doc_fill.apply(buf.getvalue(), "xlsx", {"Sheet!A1": "\x1b[31m경고\n둘째 줄"})
    assert openpyxl.load_workbook(io.BytesIO(out)).active["A1"].value == "[31m경고\n둘째 줄"
    p = etree.Element(doc_fill.W + "p")
    doc_fill.p_set(p, "사유\x00\x0b 끝")
    assert doc_fill.p_text(p) == "사유 끝"
