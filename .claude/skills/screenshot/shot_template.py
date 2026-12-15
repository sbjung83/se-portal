# 화면 캡처 견본 — 스크래치패드에 복사해 고쳐 쓴다 (저장소의 tests_ui fixture 를 빌림, 운영 데이터 없음)
import os
import sys

sys.path.insert(0, "/opt/se-portal")
from tests_ui.test_screens import *  # noqa: F401,F403  (page·server 등 fixture)
from tests_ui.test_screens import _settle

OUT = os.path.dirname(os.path.abspath(__file__))     # 이 파일이 있는 폴더에 PNG 저장


def test_zz_shot(page):
    page.set_viewport_size({"width": 1400, "height": 900})
    for name in ("schedule-mgmt", "work-plan"):          # 찍을 화면
        page.evaluate("p => _navTo(p)", name)
        _settle(page)
        page.screenshot(path=os.path.join(OUT, f"shot-{name}.png"))
    # 창 예: page.evaluate("id => openEntry(id)", page.info["entry"]); _settle(page); page.screenshot(...)
