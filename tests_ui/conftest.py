"""화면 점검 실패 기록 — 환경 변수 UI_FAIL_DIR 가 있을 때만(CI), 실패한 시험의 그 순간 화면을 <UI_FAIL_DIR>/<시험 이름>.png 로 남긴다.
CI(.github/workflows/ci.yml)가 이 폴더를 결과물로 올리고, 실패 내용은 알림(annotation)으로 남긴다. 서버에서 돌릴 때는 아무것도 안 함."""
import os
import re

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    rep = (yield).get_result()
    out = os.environ.get("UI_FAIL_DIR")
    if not out or rep.when != "call" or not rep.failed:
        return
    pg = item.funcargs.get("page")
    if pg is None:
        return
    try:
        os.makedirs(out, exist_ok=True)
        pg.screenshot(path=os.path.join(out, re.sub(r"[^\w.-]", "_", item.name) + ".png"), full_page=True)
    except Exception as e:  # noqa: BLE001 — 캡처 실패가 시험 결과를 바꾸지 않게
        print(f"실패 화면 캡처 못 함: {e}")
