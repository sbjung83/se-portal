"""슬랙 /claude 연결(tools/claude_bridge.py): 명령 해석·허용 사용자·승인·도구 목록·결과 나누기·소유자 되돌리기.
슬랙·claude 는 부르지 않는다 (가짜 web)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import claude_bridge as cb  # noqa: E402


@pytest.fixture(autouse=True)
def _clean(tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "LOG_FILE", str(tmp_path / "log.jsonl"))
    cb._state.update(job=None, proc=None, last_session="", pending={})
    yield


class FakeWeb:
    def __init__(self):
        self.sent = []

    def conversations_open(self, users):
        return {"channel": {"id": "D1"}}

    def chat_postMessage(self, channel, text, thread_ts=None, blocks=None):
        self.sent.append({"text": text, "thread": thread_ts, "blocks": blocks})
        return {"ts": str(len(self.sent))}


def test_parse():
    assert cb.parse("")["cmd"] == "help"
    assert cb.parse("상태")["cmd"] == "status" and cb.parse("중지")["cmd"] == "stop" and cb.parse("재시작")["cmd"] == "restart"
    assert cb.parse("로그 봐줘") == {"cmd": "run", "edit": False, "resume": False, "prompt": "로그 봐줘"}
    assert cb.parse("수정 이어서 고쳐") == {"cmd": "run", "edit": True, "resume": True, "prompt": "고쳐"}
    assert cb.parse("재시작 왜 느려")["cmd"] == "run"          # 한 낱말일 때만 명령
    assert cb.parse("수정")["cmd"] == "help"


def test_tools_read_vs_edit():
    r = cb.claude_args("x", edit=False)
    e = cb.claude_args("x", edit=True, resume="sid")
    allowed = lambda a: a[a.index("--allowedTools") + 1:a.index("--disallowedTools")]
    assert "Edit" not in allowed(r) and "Write" not in allowed(r) and "Bash(git commit:*)" not in allowed(r)
    assert "Edit" in allowed(e) and "Bash(git commit:*)" in allowed(e)
    for a in (r, e):
        assert a[a.index("--permission-mode") + 1] == "dontAsk"      # 목록에 없으면 묻지 않고 거부
        assert a[a.index("--setting-sources") + 1] == "user" and "--strict-mcp-config" in a   # 저장소 설정·MCP 를 읽지 않음
        deny = a[a.index("--disallowedTools") + 1:]
        assert {"Bash(git push:*)", "Bash(systemctl restart:*)", "Bash(sudo:*)", "Bash(rm:*)"} <= set(deny)
        assert not any(x.startswith("Bash(git push") or x == "Bash" for x in allowed(a))
    assert e[-2:] == ["--resume", "sid"] and "--resume" not in r


def test_only_allowed_user_and_edit_needs_approval(monkeypatch):
    web = FakeWeb()
    br = cb.Bridge(web, "UADMIN")
    started = []
    monkeypatch.setattr(cb.Bridge, "run_job", lambda self, c: started.append(c))
    assert "허용된 사용자" in br.command("UOTHER", "로그 봐줘")
    assert "허용된 사용자" in br.action("UOTHER", "claude_ok_run", "x")
    assert "읽기 작업을 시작" in br.command("UADMIN", "로그 봐줘")       # 읽기 = 바로, 즉시 답
    import time; time.sleep(0.05)
    assert started and started[0]["edit"] is False
    started.clear()
    assert "[실행] 버튼" in br.command("UADMIN", "수정 README 고쳐")     # 수정 = 승인 버튼만, 즉시 답
    time.sleep(0.05)
    assert not started and web.sent[-1]["blocks"][1]["type"] == "actions"
    jid = web.sent[-1]["blocks"][1]["elements"][0]["value"]
    assert br.action("UADMIN", "claude_ok_run", jid) == "시작합니다."
    time.sleep(0.05)
    assert started and started[0]["edit"] is True
    assert "만료" in br.action("UADMIN", "claude_ok_run", jid)       # 두 번 못 누름
    assert "이어서 할 대화가 없습니다" in br.command("UADMIN", "이어서 계속")
    log = [json.loads(x) for x in open(cb.LOG_FILE, encoding="utf-8")]
    assert {"denied_user", "denied_action", "command", "approve"} <= {x["event"] for x in log}


def test_restart_refused_with_open_sessions(monkeypatch):
    web = FakeWeb()
    br = cb.Bridge(web, "U1")
    monkeypatch.setattr(cb, "open_remote_sessions", lambda: ["t-tsm(SSH)"])
    called = []
    monkeypatch.setattr(cb.subprocess, "run", lambda *a, **k: called.append(a))
    br.restart({})
    assert not called and "t-tsm" in web.sent[-1]["text"]


def test_chunks_and_summarize():
    text = "\n".join(f"줄 {i} " + "가" * 50 for i in range(300))
    parts = cb.chunks(text, 1000)
    assert "".join(parts) == text + "" or "".join(parts) == text
    assert all(len(p) <= 1000 for p in parts)
    assert cb.chunks("x" * 2500, 1000) == ["x" * 1000, "x" * 1000, "x" * 500]
    out = json.dumps({"result": "끝", "session_id": "s1", "total_cost_usd": 0.1,
                      "permission_denials": [{"tool_name": "Bash", "tool_input": {"command": "git push"}}]})
    s = cb.summarize(out, 0)
    assert s["text"] == "끝" and s["session"] == "s1" and s["denied"] == ["Bash: git push"]
    assert cb.summarize("엉망", 1)["error"] is True


def test_fix_owner(tmp_path, monkeypatch):
    f = tmp_path / "a.py"; f.write_text("x")
    g = tmp_path / "b.py"; g.write_text("y")
    chowned = []
    monkeypatch.setattr(cb.os, "chown", lambda p, u, gid: chowned.append(os.path.basename(p)))
    real_stat = os.stat
    monkeypatch.setattr(cb.os, "stat", lambda p: type("S", (), {"st_uid": 0 if p.endswith("a.py") else 984})() if str(p).startswith(str(tmp_path)) else real_stat(p))
    monkeypatch.setattr(cb.pwd, "getpwnam", lambda n: type("P", (), {"pw_uid": 984, "pw_gid": 983})())
    assert cb.fix_owner({"a.py", "b.py", "없음.py"}, root=str(tmp_path)) == ["a.py"] and chowned == ["a.py"]


def test_read_job_denied_edit_offers_button(monkeypatch):
    """읽기 작업이 커밋·수정에 막히면 '수정 모드로 이어서' 버튼 → 누르면 같은 대화(resume)를 수정 모드로."""
    assert cb.needs_edit(["Bash: git add README.md"]) and cb.needs_edit(["Edit"])
    assert not cb.needs_edit(["Bash: touch x"]) and not cb.needs_edit([])
    assert "읽기 모드" in " ".join(cb.claude_args("x", False)) and "수정 모드" in " ".join(cb.claude_args("x", True))
    assert f"Bash(git -C {cb.ROOT} commit:*)" in cb.claude_args("x", True)
    out = json.dumps({"result": "커밋하려면 수정 권한이 필요합니다", "session_id": "s9",
                      "permission_denials": [{"tool_name": "Bash", "tool_input": {"command": "git add README.md"}}]})

    class P:
        pid, returncode = 1, 0
        def communicate(self, timeout=None): return out, ""
    monkeypatch.setattr(cb.subprocess, "Popen", lambda *a, **k: P())
    web = FakeWeb()
    br = cb.Bridge(web, "U1")
    br.run_job(cb.parse("커밋해줘"))
    last = web.sent[-1]
    assert last["blocks"] and last["thread"]                      # 결과 스레드 안에 버튼
    jid = last["blocks"][1]["elements"][0]["value"]
    started = []
    monkeypatch.setattr(cb.Bridge, "run_job", lambda self, c: started.append(c))
    assert br.action("U1", "claude_ok_run", jid) == "시작합니다."
    import time; time.sleep(0.05)
    assert started[0]["edit"] and started[0]["resume"] and cb._state["last_session"] == "s9"


def test_slack_failure_at_start_does_not_lock(monkeypatch):
    """시작 알림에서 슬랙이 실패해도 작업 잠금이 풀린다 — 예전에는 이후 모든 /claude 가 '다른 작업이 진행 중'."""
    class Down(FakeWeb):
        def chat_postMessage(self, *a, **k): raise RuntimeError("slack down")
    monkeypatch.setattr(cb.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("실행하면 안 됨")))
    br = cb.Bridge(Down(), "U1")
    br.run_job(cb.parse("상태 알려줘"))
    assert cb._state["job"] is None


def test_read_git_goes_through_git_ro():
    """읽기 모드 git 은 appuser 로 낮춰 도는 git-ro 래퍼만 — 그냥 git log/show(--output=파일 로 root 쓰기)·git config 쓰기는 허용 안 함."""
    from tools import code_review as cr
    for tools in (cb.READ_TOOLS, cr.READ_TOOLS):
        assert f"Bash({cb.GIT_RO}:*)" in tools
        assert not [t for t in tools if t.startswith("Bash(git ")]
    assert not [t for t in cb.EDIT_TOOLS if "config" in t]
