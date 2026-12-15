"""app.py 주기 작업 도우미 _bg: 실패해도 루프가 멈추지 않고, 같은 오류는 한 번만 기록, 회복하면 기록."""
import asyncio
import logging

import app


def test_bg_logs_once_and_recovery(caplog):
    app._bg_err.clear()
    state = {"fail": True}

    def job():
        if state["fail"]:
            raise RuntimeError("연결 안 됨")
        return 7

    caplog.set_level(logging.INFO, logger="uvicorn.error")
    assert asyncio.run(app._bg("시험", job)) is None
    assert asyncio.run(app._bg("시험", job)) is None          # 같은 오류는 다시 기록하지 않음
    fails = [r for r in caplog.records if "실패 [시험]" in r.getMessage()]
    assert len(fails) == 1 and fails[0].exc_info
    state["fail"] = False
    assert asyncio.run(app._bg("시험", job)) == 7
    assert any("회복 [시험]" in r.getMessage() for r in caplog.records)
    assert "시험" not in app._bg_err
