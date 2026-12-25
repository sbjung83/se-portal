"""테스트 VM SSH 작업 분석 2단계 — 포털 쪽 요청(sshrec.queue_analysis·ana_state·API)과 root 쪽 처리(tools/ssh_analyze.py).
Claude 는 부르지 않는다(runner 를 바꿔 끼움)."""
import json
import os
import sys
from datetime import datetime

import pytest
from fastapi import HTTPException

import sshrec
from database import LabAccessLog, SshRecord, TestVM
from routers import lab

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import ssh_analyze as sa  # noqa: E402

LID = "11111111-2222-4333-8444-555555555555"
PROMPT = "[root@t-r ~]# "
IMP = {"verdict": "개선할 점 있음", "overview": "설치 전 확인을 넣는다.",
       "items": [{"title": "설치 전 저장소 확인", "category": "확인·검증", "now": "바로 설치", "cmds": [1], "better": "dnf info 로 먼저",
                  "commands": "dnf info httpd", "why": "실패를 줄임", "risk": "", "verify": "dnf info httpd → Available", "confidence": "높음"}],
       "flow": [{"title": "확인", "commands": "dnf info httpd", "check": "Available"}]}
PLAN = {"note": "새 VM 에서 저장소 확인", "steps": [{"title": "확인", "item": 1, "cmd": "dnf info httpd", "expect": "Available", "timeout": 60}]}
OUT = lambda sc: {"ok": True, "data": GOOD if sc is sa.SCHEMA else IMP if sc is sa.IMPROVE_SCHEMA else PLAN,
                  "limited": False, "cost": 0.03}
GOOD = {"title": "httpd 설치", "summary": "웹서버를 설치하고 켰다.", "result": "성공", "result_reason": "#2 active",
        "steps": [{"title": "설치", "detail": "dnf", "cmds": [1], "status": "성공"}],
        "changes": [{"kind": "패키지", "target": "httpd", "detail": "설치", "cmds": [1]}], "problems": [], "unclear": []}


@pytest.fixture(autouse=True)
def _dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(sshrec, "REC_DIR", str(tmp_path / "rec"))
    monkeypatch.setattr(sa, "ANA_DIR", str(tmp_path / "rec" / "analysis"))
    monkeypatch.setattr(sa, "STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(sa, "LOG_FILE", str(tmp_path / "sshana.jsonl"))


def _cast(rel, cmds=True):
    r = sshrec.Recorder(sshrec.abs_path(rel), 80, 24, "t-r")
    r.out(PROMPT.encode())
    if cmds:
        for c, o in (("dnf -y install httpd", "Complete!"), ("systemctl is-active httpd", "active")):
            r.inp(c.encode()); r.out(c.encode()); r.inp(b"\r"); r.out(f"\r\n{o}\r\n{PROMPT}".encode())
    r.close()


def _record(db, eng, ended=True, cmds=True):
    rel = sshrec.rel_path(LID, "2026-12-23 10:00:00")
    _cast(rel, cmds)
    db.add(LabAccessLog(id=LID, engineer_id=eng.id, server_name="t-r", kind="SSH", target="10.0.0.5:22", username="root",
                        started_at="2026-12-23 10:00:00", ended_at="2026-12-23 10:20:00" if ended else "",
                        result="정상 종료" if ended else "접속 중"))
    db.add(TestVM(id="vm1", engineer_id=eng.id, name="t-r", os_name="Rocky Linux 9.9"))
    db.add(SshRecord(log_id=LID, engineer_id=eng.id, vm_id="vm1", path=rel, started_at="2026-12-23 10:00:00"))
    db.commit()


def test_request_then_root_analyzes(db, eng):
    """[분석 요청] → 요청 파일(명령 #번호·OS 머리) → root 처리 → 결과 → 화면 상태 '완료', 다시 요청 = 예전 결과 지우고 대기."""
    _record(db, eng)
    assert lab.analyze_record(eng.id, LID, db=db)["state"] == "대기"
    assert db.get(SshRecord, LID).ask == "요청"
    req = json.load(open(os.path.join(sshrec.ana_dir(), "queue", LID + ".json"), encoding="utf-8"))
    assert "OS: Rocky Linux 9.9" in req["text"] and "#1 [+00:00] $ dnf -y install httpd" in req["text"] and "    active" in req["text"]
    with pytest.raises(HTTPException) as e:                       # 기다리는 중에 또 요청
        lab.analyze_record(eng.id, LID, db=db)
    assert e.value.status_code == 409

    seen = []

    def runner(prompt, schema, cwd):                              # 2단계 → 3단계 순서로 불림
        seen.append((prompt, schema))
        return OUT(schema)
    r = sa.run_once(runner=runner)
    assert r["done"] == 1 and [x[1] for x in seen] == [sa.SCHEMA, sa.IMPROVE_SCHEMA, sa.PLAN_SCHEMA]
    assert seen[0][0].startswith(sa.PROMPT) and "dnf -y install httpd" in seen[0][0]
    assert "httpd 설치" in seen[1][0] and "dnf -y install httpd" in seen[1][0]        # 개선안에는 분석 결과와 기록을 함께
    assert not os.path.exists(os.path.join(sshrec.ana_dir(), "queue", LID + ".json"))
    st = lab.get_record(eng.id, LID, db=db)["ana"]
    assert st["state"] == "완료" and st["result"]["data"]["title"] == "httpd 설치" and st["result"]["improve"]["items"][0]["commands"] == "dnf info httpd"
    assert st["result"]["api_usd_est"] == 0.09 and st["result"]["plan"]["steps"][0]["cmd"] == "dnf info httpd"
    assert "OS: Rocky Linux 9.9" in seen[2][0] and "설치 전 저장소 확인" in seen[2][0]          # 계획에는 OS·개선안

    # 개선안만 다시: 분석은 그대로 보이고(대기 중에도) 3단계만 불림
    assert lab.analyze_record(eng.id, LID, part="improve", db=db)["state"] == "대기"
    st = sshrec.ana_state(LID)
    assert st["state"] == "대기" and st["result"]["data"]["title"] == "httpd 설치"
    seen.clear()
    sa.run_once(runner=runner)
    assert [x[1] for x in seen] == [sa.IMPROVE_SCHEMA, sa.PLAN_SCHEMA] and sshrec.ana_state(LID)["result"]["improve"]["verdict"] == "개선할 점 있음"
    # 확인 계획만 다시
    lab.analyze_record(eng.id, LID, part="plan", db=db)
    seen.clear()
    sa.run_once(runner=runner)
    assert [x[1] for x in seen] == [sa.PLAN_SCHEMA] and sshrec.ana_state(LID)["result"]["improve"]["items"]
    assert next(x for x in lab.list_logs(eng.id, db=db) if x["id"] == LID)["rec"]["ana"] == "완료"
    lab.analyze_record(eng.id, LID, db=db)                       # 다시 분석
    assert sshrec.ana_state(LID) == {"state": "대기", "step": "", "since": "", "result": None, "limited_until": ""}
    with pytest.raises(HTTPException):                           # 남의 기록
        lab.analyze_record("someone", LID, db=db)


def test_live_session_analyzes_now_and_empty_record_skips_claude(db, eng):
    _record(db, eng, ended=False)
    assert lab.analyze_record(eng.id, LID, db=db)["state"] == "대기"   # 접속 중이어도 지금까지의 기록으로 바로
    req = json.load(open(os.path.join(sshrec.ana_dir(), "queue", LID + ".json"), encoding="utf-8"))
    assert "(접속 중 요청)" in req["meta"]["ended"] and "dnf -y install httpd" in req["text"]
    os.remove(os.path.join(sshrec.ana_dir(), "queue", LID + ".json"))
    os.remove(sshrec.abs_path(db.get(SshRecord, LID).path))
    _cast(db.get(SshRecord, LID).path, cmds=False)
    assert sshrec.queue_for(db, db.get(SshRecord, LID)) == ""
    st = sshrec.ana_state(LID)
    assert st["state"] == "실패" and "명령이 없어" in st["result"]["error"]


def test_limit_pauses_and_keeps_request(db, eng):
    _record(db, eng)
    lab.analyze_record(eng.id, LID, db=db)
    now = lambda: datetime(2026, 12, 23, 12, 0, 0)
    r = sa.run_once(runner=lambda p, sc, c: {"ok": False, "error": "You've hit your limit", "limited": True, "cost": 0}, now=now)
    assert r["limited"] and sshrec.ana_state(LID)["state"] == "대기"
    called = []
    r = sa.run_once(runner=lambda p, sc, c: called.append(1), now=lambda: datetime(2026, 12, 23, 12, 10, 0))
    assert "사용 한도" in r["skipped"] and not called
    r = sa.run_once(runner=lambda p, sc, c: {"ok": False, "error": "분석 시간 초과", "limited": False, "cost": 0},
                    now=lambda: datetime(2026, 12, 23, 12, 31, 0))
    assert r["failed"] == 1 and sshrec.ana_state(LID)["result"]["error"] == "분석 시간 초과"


def test_improve_limit_keeps_analysis(db, eng):
    """3단계에서만 한도 → 분석 결과는 저장·요청은 지움·한도 쉼, 화면은 [개선안 다시 만들기] 안내. 분석 전엔 개선안만 요청 못 함."""
    _record(db, eng)
    with pytest.raises(HTTPException) as e:
        lab.analyze_record(eng.id, LID, part="improve", db=db)
    assert e.value.status_code == 400
    lab.analyze_record(eng.id, LID, db=db)
    r = sa.run_once(runner=lambda p, sc, c: {"ok": True, "data": GOOD, "limited": False, "cost": 0} if sc is sa.SCHEMA
                    else {"ok": False, "error": "hit your limit", "limited": True, "cost": 0})
    st = sshrec.ana_state(LID)
    assert r["limited"] and r["done"] == 1 and st["state"] == "완료" and st["limited_until"]
    assert "improve" not in st["result"] and "plan" not in st["result"] and "한도" in st["result"]["improve_error"]


def test_running_step_shown(db, eng):
    _record(db, eng)
    lab.analyze_record(eng.id, LID, db=db)
    steps = []
    sa.run_once(runner=lambda p, sc, c: steps.append(sshrec.ana_state(LID)["step"]) or OUT(sc))
    assert steps == ["분석", "개선안", "확인 계획"] and sshrec.ana_state(LID)["step"] == ""


def test_root_side_refuses_links(tmp_path):
    """폴더가 링크면 아무것도 안 함, 요청 파일이 링크면 읽지 않고 실패로 기록(root 가 다른 파일을 읽어 넘기지 않게)."""
    secret = tmp_path / "secret.txt"
    secret.write_text('{"text": "root 만 읽는 내용"}')
    real = tmp_path / "elsewhere"
    (real / "queue").mkdir(parents=True)
    os.makedirs(os.path.dirname(sa.ANA_DIR), exist_ok=True)
    os.symlink(real, sa.ANA_DIR)
    assert "열 수 없음" in sa.run_once(runner=lambda p, sc, c: pytest.fail("불리면 안 됨"))["skipped"]
    os.remove(sa.ANA_DIR)
    os.makedirs(os.path.join(sa.ANA_DIR, "queue"))
    os.symlink(secret, os.path.join(sa.ANA_DIR, "queue", LID + ".json"))
    r = sa.run_once(runner=lambda p, sc, c: pytest.fail("불리면 안 됨"))
    assert r["failed"] == 1
    res = json.load(open(os.path.join(sa.ANA_DIR, LID + ".json"), encoding="utf-8"))
    assert not res["ok"] and "root 만" not in json.dumps(res, ensure_ascii=False)
    os.makedirs(os.path.join(sa.ANA_DIR, "queue"), exist_ok=True)
    open(os.path.join(sa.ANA_DIR, "queue", "notes.json"), "w").write("{}")   # uuid 이름이 아니면 무시
    assert sa.run_once(runner=lambda p, sc, c: pytest.fail("불리면 안 됨")) == {"done": 0, "failed": 0, "limited": False, "skipped": ""}


def test_parse_claude_output():
    ok = json.dumps({"is_error": False, "result": "{}", "structured_output": GOOD, "total_cost_usd": 0.05})
    assert sa.parse(ok, 0) == {"ok": True, "data": GOOD, "limited": False, "cost": 0.05}
    lim = sa.parse(json.dumps({"is_error": True, "result": "Claude AI usage limit reached|1798000000"}), 1)
    assert not lim["ok"] and lim["limited"]
    assert not sa.parse("garbage", 1)["ok"]
    args = sa.claude_args(sa.IMPROVE_SCHEMA)
    assert args[args.index("--tools") + 1] == "" and "--setting-sources" in args
    assert json.loads(args[args.index("--json-schema") + 1]) == sa.IMPROVE_SCHEMA
    assert "--allowedTools" not in args


def test_transcript_shrinks_outputs_not_commands(tmp_path, monkeypatch):
    monkeypatch.setattr(sshrec, "ANA_MAX_CHARS", 400)
    p = str(tmp_path / "x.cast")
    r = sshrec.Recorder(p, 80, 24)
    r.out(PROMPT.encode())
    for i in range(3):
        c = f"seq {i}00"
        r.inp(c.encode()); r.out(c.encode()); r.inp(b"\r")
        r.out(("\r\n" + "\r\n".join(str(n) for n in range(40)) + "\r\n" + PROMPT).encode())
    r.close()
    t = sshrec.transcript(p)
    assert len(t) <= 400 and all(f"$ seq {i}00" in t for i in range(3))
