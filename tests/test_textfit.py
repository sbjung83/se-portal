"""엑셀 칸 줄 나눔 (reports._hang_text · technotes._fit) — 글자가 빠지거나 겹치면 안 된다."""
import json

import pytest

from routers.reports import _hang_text, _text_px, _wrap
from routers.technotes import _fit, _avail, _mop_rows, _XL_WIDTHS

squash = lambda s: "".join(str(s).split())

SAMPLES = [
    "   - 150GB * 2EA nimadmvg1 / nimadmvg2 볼륨 확인",                       # 2026-12-05 '확인' 겹침 버그
    "# 임대장비 NIM 서버 구성 확인\n   - 150GB * 2EA 볼륨 확인\n# 작업전 설치",
    "- " + "가나다라마바사 " * 40,
    "1. 첫째 줄이 아주 길어서 칸을 넘어가는 경우 " * 6,
    "/usr/lib/vmware-vmafd/bin/vecs-cli entry list --store MACHINE_SSL_CERT --text | grep -i \"not after\"",
    "띄어쓰기없이아주긴한글문장" * 20,
    "chage -l root                      # root 비밀번호 만료",
    "\n\n빈 줄 다음\n\n",
]


@pytest.mark.parametrize("text", SAMPLES)
@pytest.mark.parametrize("avail", [120, 300, 800])
def test_hang_text_keeps_every_character(text, avail):
    assert squash(_hang_text(text, avail, 10)) == squash(text)


@pytest.mark.parametrize("text", SAMPLES)
def test_hang_text_lines_fit(text):
    for line in _hang_text(text, 300, 10).split("\n"):
        assert _text_px(line.rstrip(), 10) <= 300 or " " not in line.strip()


def test_hang_text_keeps_leading_indent():
    out = _hang_text("   - 150GB * 2EA 볼륨 확인", 800, 10)
    assert out == "   - 150GB * 2EA 볼륨 확인"


def test_hang_text_indents_continuation_after_bullet():
    out = _hang_text("- " + "가나다 " * 30, 200, 10).split("\n")
    assert out[0].startswith("- ") and len(out) > 1
    assert all(l.startswith(" ") and not l.lstrip().startswith("-") for l in out[1:])


def test_wrap_long_word_split_by_char():
    parts = _wrap("가" * 50, 100, 10)
    assert "".join(parts) == "가" * 50 and len(parts) > 1


@pytest.mark.parametrize("text", SAMPLES)
@pytest.mark.parametrize("cols", ["B", "CD", "CDEF", "F"])
def test_fit_keeps_every_character(text, cols):
    assert squash(_fit(text, cols)) == squash(text)


def test_fit_empty_passthrough():
    assert _fit("", "C") == "" and _fit(None, "C") is None


def test_avail_grows_with_columns():
    assert _avail("CDEF") > _avail("C") > 0


def test_mop_rows_json_and_legacy():
    js = json.dumps([{"task": "백업", "detail": "cmd", "time": "10분", "worker": "", "note": ""},
                     {"task": "", "detail": "", "time": "", "worker": "", "note": ""}])
    assert _mop_rows(js) == [["백업", "cmd", "10분", "", ""]]                  # 빈 줄은 뺌
    assert _mop_rows("작업 # 상세 # 5분 # 홍 # 비고 # 추가") == [["작업", "상세", "5분", "홍", "비고 # 추가"]]
    assert _mop_rows("") == []
