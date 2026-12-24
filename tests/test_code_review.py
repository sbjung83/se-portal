"""정기 코드 리뷰(tools/code_review.py): 오늘 할 일 고르기·영역 순서·상태 저장·한도 판단·보고서 요약·도구 목록.
claude·슬랙·git 은 부르지 않는다."""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import code_review as cr  # noqa: E402

SUN, MON = date(2026, 12, 13), date(2026, 12, 14)


def test_sunday_is_area_review_in_order():
    assert SUN.weekday() == cr.AREA_WEEKDAY
    assert cr.pick_job({}, SUN, "h", []) == ("area", cr.AREAS[0])
    assert cr.pick_job({"area_idx": 3}, SUN, "h", [("a", "x")])[1][0] == cr.AREAS[3][0]
    assert cr.area_of({"area_idx": len(cr.AREAS) + 1}) == cr.AREAS[1]          # 한 바퀴 돌면 처음부터


def test_weekday_diff_only_when_new_commits():
    assert cr.pick_job({"last_commit": "h"}, MON, "h", []) is None
    assert cr.pick_job({}, MON, "h", [("a", "x")]) is None                      # 처음엔 기준점만 잡음
    many = [(f"c{i}", f"커밋 {i}") for i in range(cr.MAX_COMMITS + 5)]
    kind, got = cr.pick_job({"last_commit": "h"}, MON, "h", many)
    assert kind == "diff" and got[0][0] == "c0" and len(got) == cr.MAX_COMMITS   # 오래된 것부터, 나머지는 다음 날


def test_state_roundtrip(tmp_path):
    p = str(tmp_path / "sub" / "state.json")
    assert cr.load_state(p) == {}
    cr.save_state({"area_idx": 2, "last_commit": "abc"}, p)
    assert cr.load_state(p) == {"area_idx": 2, "last_commit": "abc"}


def test_prompts():
    p = cr.build_prompt("area", cr.AREAS[0], "2026-12-13")
    assert ".claude/rules/features/lab.md" in p and "읽기 전용" in p and "확인 전 후보" in p and "[높음|보통|낮음]" in p
    auth = cr.AREAS[cr.AREA_KEYS.index("auth")]
    assert "routers/auth.py" in cr.build_prompt("area", auth, "d")
    d = cr.build_prompt("diff", [("aaaaaaaa1", "첫"), ("bbbbbbbb2", "둘")], "d")
    assert "aaaaaaaa1~1 bbbbbbbb2" in d and "2개 커밋" in d


def test_read_only_tools():
    args = cr.claude_args("x")
    allowed = args[args.index("--allowedTools") + 1:args.index("--disallowedTools")]
    assert "Edit" not in allowed and "Write" not in allowed
    assert not any("pytest" in t or "commit" in t or "add" in t for t in allowed)
    assert {"Edit", "Write"} <= set(args[args.index("--disallowedTools") + 1:])
    assert args[args.index("--permission-mode") + 1] == "dontAsk"
    assert args[args.index("--setting-sources") + 1] == "user" and "--strict-mcp-config" in args


def test_limit_and_report_helpers():
    assert cr.is_limited({"error": True, "text": "Claude AI usage limit reached|1765"})
    assert not cr.is_limited({"error": False, "text": "usage limit 를 확인하는 코드"})      # 정상 보고서 안의 낱말
    assert not cr.is_limited({"error": True, "text": "network error"})
    rep = "# 코드 리뷰 — x\n요약: 높음 1 · 보통 0 · 낮음 0 — 확인 전 후보\n\n## 1. [높음] 남의 파일이 보임\n"
    assert cr.headline(rep).startswith("요약: 높음 1") and cr.has_high(rep)
    assert not cr.has_high("# 코드 리뷰\n요약: 발견 없음\n") and cr.headline("") == "(빈 보고서)"


USAGE = """You are currently using your subscription to power your Claude Code usage

Current session: 17% used · 45m of 5h · resets Dec 14, 4:50am (Asia/Seoul)
Current week (all models): 43% used · day 4 of 7 · resets Dec 17, 6am (Asia/Seoul)
"""


def test_parse_usage():
    from datetime import datetime
    u = cr.parse_usage(USAGE, datetime(2026, 12, 13, 23, 0))
    assert (u["session"], u["week"]) == (17, 43)
    assert u["session_reset"] == datetime(2026, 12, 14, 4, 50) and u["week_reset"] == datetime(2026, 12, 17, 6, 0)
    nx = cr.parse_usage("Current week (all models): 5% used · resets Jan 3, 6pm", datetime(2026, 12, 30, 1, 0))
    assert nx["week_reset"] == datetime(2027, 1, 3, 18, 0)                         # 해 넘김
    assert cr.parse_usage("뭔가 다른 글", datetime(2026, 12, 1))["week"] is None


def test_full_step():
    from datetime import datetime
    wr = datetime(2026, 12, 17, 6, 0)
    base = {"session": 20, "session_reset": datetime(2026, 12, 17, 1, 0), "week": 40, "week_reset": wr}
    assert cr.full_step(base, datetime(2026, 12, 16, 23, 0)) == "go"
    assert cr.full_step({**base, "week": 96}, datetime(2026, 12, 16, 23, 0))[0] == "stop"
    wait = cr.full_step({**base, "session": 90}, datetime(2026, 12, 16, 23, 0))
    assert wait[0] == "wait" and wait[1] == datetime(2026, 12, 17, 1, 2)
    late = {**base, "session": 90, "session_reset": datetime(2026, 12, 17, 5, 40)}
    assert cr.full_step(late, datetime(2026, 12, 17, 2, 0))[0] == "stop"           # 기다리면 마감 넘음
    assert cr.full_step(base, datetime(2026, 12, 17, 5, 31))[0] == "stop"          # 초기화 30분 전부터 새로 시작 안 함
    assert cr.full_step({**base, "week": None}, datetime(2026, 12, 16, 23, 0)) == ("stop", "사용량을 읽지 못함")


def test_run_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(cr, "OUT_DIR", str(tmp_path))
    first = cr.run_lock()
    assert first is not None and cr.run_lock() is None                          # 한 번에 하나
    first.close()
    again = cr.run_lock()
    assert again is not None
    again.close()


def test_full_review_moves_on_after_failed_area(monkeypatch):
    """한 영역이 실패해도 다음 영역으로 — 예전에는 차례를 안 넘겨 같은 영역을 최대 14번 다시 돌림. 다음 주는 실패한 영역부터."""
    from datetime import datetime, timedelta
    state = {"full_idx": 2}
    seen = []
    monkeypatch.setattr(cr, "load_state", lambda *a: state)
    monkeypatch.setattr(cr, "save_state", lambda s, *a: None)
    monkeypatch.setattr(cr, "read_usage", lambda: {"session": 1, "week": 1, "session_reset": None,
                                                   "week_reset": datetime.now() + timedelta(days=3)})
    monkeypatch.setattr(cr, "full_step", lambda u, now: "go")
    monkeypatch.setattr(cr, "slack_say", lambda *a, **k: "t")
    monkeypatch.setattr(cr, "write_log", lambda **k: None)
    monkeypatch.setattr(cr, "remember", lambda *a: None)
    def one(kind, area, today, thread=None, tag=""):
        seen.append(area[0])
        ok = area[0] != cr.AREA_KEYS[3]                                  # 네 번째 영역만 실패
        return {"ok": ok, "limited": False, "report": "요약: 높음 0 · 보통 0 · 낮음 0"}
    monkeypatch.setattr(cr, "review_one", one)
    cr.full_review(False)
    assert len(seen) == len(cr.AREAS) and len(set(seen)) == len(cr.AREAS)   # 모든 영역을 한 번씩
    assert state["full_idx"] == 3                                           # 다음 주는 실패한 영역부터
