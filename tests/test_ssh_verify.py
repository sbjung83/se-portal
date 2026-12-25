"""테스트 VM SSH 작업 분석 4단계 — 개선안을 새 테스트 VM 에서 확인 (sshverify.py · lab API · root 판정 mode judge).
VM 만들기는 testvm 의 시험 설정(Proxmox 안 붙음), 명령 실행은 가짜 runner 또는 흉내 asyncssh 서버."""
import asyncio
import json
import os
import sys
from datetime import date

import asyncssh
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

import secure_store
import sshrec
import sshverify
from database import LabAccessLog, LabAccount, LabServer, SshRecord, TestVM
from routers import lab, testvm

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import ssh_analyze as sa  # noqa: E402

LID = "11111111-2222-4333-8444-666666666666"
PLAN = {"note": "확인", "steps": [
    {"title": "저장소 확인", "item": 1, "cmd": "dnf info httpd", "expect": "Available", "timeout": 60},
    {"title": "설치", "item": 0, "cmd": "dnf -y install httpd", "expect": "Complete", "timeout": 600}]}
JUDGE = {"summary": "맞음", "items": [{"item": 1, "status": "확인됨", "evidence": "S1 Available", "fix": ""}],
         "flow": [{"title": "확인", "commands": "dnf info httpd", "check": "Available"}], "notes": []}


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch, db, eng):
    monkeypatch.setattr(sshrec, "REC_DIR", str(tmp_path / "rec"))
    monkeypatch.setattr(sa, "ANA_DIR", str(tmp_path / "rec" / "analysis"))
    monkeypatch.setattr(sa, "STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(sa, "LOG_FILE", str(tmp_path / "sshana.jsonl"))
    monkeypatch.setattr(secure_store, "_fernet", Fernet(Fernet.generate_key()))
    for k, v in {"ip_alive": lambda ip: False, "port_open": lambda ip, port: True, "login_ok": lambda ip, u, p: True,
                 "_capacity_pve": lambda db, cfg: None}.items():
        monkeypatch.setattr(testvm, k, v)
    db.add_all([LabServer(id="srv1", engineer_id=eng.id, group_name="Proxmox", name="PVE01"),
                LabAccount(id="tok1", server_id="srv1", username="t@pve!x", password=secure_store.encrypt("s"))])
    db.commit()
    c = testvm.load_settings(db)
    c["proxmox"].update(account_id="tok1", cert="PEM")
    testvm.save_settings(db, c)


def _setup(db, eng, plan=PLAN):
    """원래 테스트 VM + 끝난 접속 기록 + 2·3·4단계(계획)까지 끝난 분석 결과."""
    rel = sshrec.rel_path(LID, "2026-12-23 10:00:00")
    r = sshrec.Recorder(sshrec.abs_path(rel), 80, 24)
    r.out(b"# "); r.inp(b"dnf -y install httpd"); r.out(b"dnf -y install httpd"); r.inp(b"\r"); r.out(b"\r\nComplete!\r\n# ")
    r.close()
    db.add(TestVM(id="vm0", engineer_id=eng.id, name="t-orig", os_key="rocky9", os_name="Rocky Linux 9", size="small",
                  platform="proxmox", conn="SSH", status="사용 중", ip="10.0.0.5", username="rocky"))
    db.add(LabAccessLog(id=LID, engineer_id=eng.id, server_name="t-orig", kind="SSH", username="rocky",
                        started_at="2026-12-23 10:00:00", ended_at="2026-12-23 10:10:00", result="정상 종료"))
    db.add(SshRecord(log_id=LID, engineer_id=eng.id, vm_id="vm0", path=rel, started_at="2026-12-23 10:00:00", ask="요청"))
    db.commit()
    os.makedirs(sshrec.ana_dir(), exist_ok=True)
    sshrec._atomic_write(os.path.join(sshrec.ana_dir(), LID + ".json"), {
        "ok": True, "at": "2026-12-23 10:12:00", "data": {"title": "httpd 설치"},
        "improve": {"verdict": "개선할 점 있음", "items": [{"title": "저장소 확인"}], "flow": []}, "plan": plan, "plan_at": "2026-12-23 10:13:00"})


def _fake_runner(results):
    async def run(ip, user, pw, steps, on_step):
        for i, (st, out) in enumerate(results):
            on_step(i, {"status": "실행 중"})
            on_step(i, {"status": st, "exit": 0 if st == "성공" else 1, "out": out, "secs": 1.0})
    return run


def test_verify_flow_vm_run_judge(db, eng):
    """[테스트 VM 으로 확인] → 같은 OS·크기 VM(기한 오늘, 한도에 넣음) → 사용 중이 되면 실행 → 판정 요청 → root 판정 → 완료."""
    _setup(db, eng)
    d = lab.verify_record(eng.id, LID, db=db)["verify"]
    tv = db.get(TestVM, d["vm_id"])
    assert d["state"] == "VM 만드는 중" and tv.os_key == "rocky9" and tv.size == "small" and tv.via == "작업 확인"
    assert tv.expires_at == date.today().isoformat() and tv.name.startswith("t-chk-") and [s["n"] for s in d["steps"]] == [1, 2]
    with pytest.raises(HTTPException) as e:                       # 진행 중엔 다시 확인·다시 분석 안 됨
        lab.verify_record(eng.id, LID, db=db)
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        lab.analyze_record(eng.id, LID, part="improve", db=db)
    assert e.value.status_code == 409

    run = _fake_runner([("성공", "httpd.x86_64 Available"), ("실패", "Error: no match")])
    assert sshverify.tick(db, runner=run) == 0                    # 아직 만드는 중
    tv.status = "사용 중"; db.commit()
    assert sshverify.tick(db, runner=run) == 1
    v = lab.get_record_analysis(eng.id, LID, db=db)["verify"]
    assert v["state"] == "판정 대기" and [s["status"] for s in v["steps"]] == ["성공", "실패"]
    q = json.load(open(os.path.join(sshrec.ana_dir(), "queue", LID + ".json"), encoding="utf-8"))
    assert q["mode"] == "judge" and "[S2] 설치" in q["run_text"] and "Error: no match" in q["run_text"] and q["prev"]["plan"] == PLAN
    log = db.query(LabAccessLog).filter(LabAccessLog.kind == "작업 확인 실행").one()
    assert log.result == "2단계 중 1단계 성공" and log.server_name == tv.name

    seen = []
    sa.run_once(runner=lambda p, sc, c: seen.append(sc) or {"ok": True, "data": JUDGE, "limited": False, "cost": 0.1})
    assert seen == [sa.JUDGE_SCHEMA]
    a = lab.get_record_analysis(eng.id, LID, db=db)
    assert a["verify"]["state"] == "완료" and a["result"]["judge"]["items"][0]["status"] == "확인됨"
    assert a["result"]["plan"] == PLAN and a["result"]["improve"]["verdict"] == "개선할 점 있음"   # 앞 결과는 그대로

    # 5단계: 매뉴얼 (판정이 있어야) → 기술 노트 초안
    MAN = {"title": "nginx 설치 절차", "category": "OS/서버구축", "tags": ["nginx", "Rocky 9"], "body": "## 개요\n...", "unverified": ["S2 설치"]}
    lab.analyze_record(eng.id, LID, part="manual", db=db)
    q = json.load(open(os.path.join(sshrec.ana_dir(), "queue", LID + ".json"), encoding="utf-8"))
    assert q["mode"] == "manual" and q["prev"]["judge"] == JUDGE
    seen.clear()
    during = []          # 매뉴얼을 만드는 동안에도 확인은 '완료' (예전에는 '판정 중'으로 되돌아가 결과 표가 사라졌음)
    sa.run_once(runner=lambda p, sc, c: during.append(sshverify.state(LID)["state"]) or seen.append((p, sc))
                or {"ok": True, "data": MAN, "limited": False, "cost": 0.1})
    assert during == ["완료"]
    assert [x[1] for x in seen] == [sa.MANUAL_SCHEMA] and "S1 Available" in seen[0][0] and "OS: Rocky Linux 9" in seen[0][0]
    a = lab.get_record_analysis(eng.id, LID, db=db)
    assert a["result"]["manual"] == MAN and a["result"]["judge"] == JUDGE and a["verify"]["state"] == "완료"
    assert sa.MANUAL_SCHEMA["properties"]["category"]["enum"] == list(__import__("routers.technotes", fromlist=["x"]).TN_CATEGORIES)

    lab.analyze_record(eng.id, LID, part="plan", db=db)            # 계획을 다시 만들면 지난 확인·매뉴얼은 지움
    assert sshverify.state(LID) == {}
    sa.run_once(runner=lambda p, sc, c: {"ok": True, "data": PLAN, "limited": False, "cost": 0})
    assert "manual" not in sshrec.ana_state(LID)["result"]
    with pytest.raises(HTTPException) as e:                        # 판정이 없으면 매뉴얼 안 됨
        lab.analyze_record(eng.id, LID, part="manual", db=db)
    assert "테스트 VM 확인이 끝나야" in e.value.detail


def test_verify_refusals(db, eng):
    _setup(db, eng, plan={"note": "", "steps": []})
    with pytest.raises(HTTPException) as e:
        lab.verify_record(eng.id, LID, db=db)
    assert "확인 계획이 없습니다" in e.value.detail
    rdp = db.get(TestVM, "vm0"); rdp.conn = "RDP"; db.commit()           # Windows(RDP) 작업은 확인 못 함
    sshrec._atomic_write(os.path.join(sshrec.ana_dir(), LID + ".json"), {"ok": True, "data": {}, "improve": {}, "plan": PLAN})
    with pytest.raises(HTTPException) as e:
        lab.verify_record(eng.id, LID, db=db)
    assert "SSH 로 접속하는" in e.value.detail
    rdp.conn = "SSH"; db.commit()
    c = testvm.load_settings(db); c["per_user"] = 1; testvm.save_settings(db, c)     # 원래 VM 1대로 한도 참
    with pytest.raises(HTTPException) as e:
        lab.verify_record(eng.id, LID, db=db)
    assert "까지입니다" in e.value.detail and sshverify.state(LID) == {}
    with pytest.raises(HTTPException):
        lab.verify_record("someone", LID, db=db)


def test_verify_aix(db, eng):
    """AIX(PowerVC) 작업: 같은 이미지·풀·크기·소프트웨어·데이터 디스크로 AIX 확인용 VM 한 대(세트는 안 만듦),
    명령은 root 로 bash/ksh93(sudo 없음), 확인 계획·매뉴얼 프롬프트에 AIX 규칙과 확인용 VM 설명."""
    db.add_all([LabServer(id="pvcs", engineer_id=eng.id, group_name="IBM Power", name="PowerVC"),
                LabAccount(id="pvc1", server_id="pvcs", username="root", password=secure_store.encrypt("x")),
                LabServer(id="nims", engineer_id=eng.id, group_name="IBM Power", name="NIM"),
                LabAccount(id="nim1", server_id="nims", username="root", password=secure_store.encrypt("y"))])
    c = testvm.load_settings(db)
    p = c["powervc"]
    p.update(enabled=True, account_id="pvc1", cert="PEM",
             images=[{"key": "aix72512", "name": "AIX 7.2 TL5 SP12", "pools": {"SourcePool": "img-src"}, "enabled": True}],
             nim={"account_id": "nim1", "host": "10.0.0.9", "master": "nim", "master_ip": "10.0.0.9"})
    p["software"][0]["lpp_source"] = "powerha_7_2_7"
    sw = p["software"][0]["key"]
    testvm.save_settings(db, c)
    _setup(db, eng)
    vm = db.get(TestVM, "vm0")
    vm.platform, vm.os_key, vm.os_name, vm.pool, vm.username = "powervc", "aix72512", "AIX 7.2 TL5 SP12", "SourcePool", "root"
    vm.software, vm.data_disks, vm.shared_disks, vm.group_id = json.dumps([sw]), "[20]", "[10]", "g1"
    db.commit()

    d = lab.verify_record(eng.id, LID, db=db)["verify"]
    tv = db.get(TestVM, d["vm_id"])
    assert d["platform"] == "powervc" and tv.platform == "powervc" and tv.os_key == "aix72512" and tv.pool == "SourcePool"
    assert json.loads(tv.software) == [sw] and json.loads(tv.data_disks) == [20] and not tv.shared_disks and not tv.group_id
    assert tv.name.startswith("t-chk-") and tv.username == "root" and tv.expires_at == date.today().isoformat() and tv.via == "작업 확인"

    got = {}

    async def run(ip, user, pw, steps, on_step, **kw):
        got.update(kw)
        for i in range(len(steps)):
            on_step(i, {"status": "성공", "exit": 0, "out": "ok", "secs": 1.0})
    tv.status = "사용 중"; db.commit()
    assert sshverify.tick(db, runner=run) == 1
    assert got["wrap"] is sshverify.aix_cmd
    q = json.load(open(os.path.join(sshrec.ana_dir(), "queue", LID + ".json"), encoding="utf-8"))
    assert "ksh93" in q["run_text"] and "sudo" not in q["run_text"]
    m = q["meta"]
    assert m["platform"] == "powervc" and "sudo 없음" in m["verify_env"] and sw in m["verify_env"] and "20GB" in m["verify_env"]
    assert "한 대뿐" in m["verify_env"]
    pp = sa.plan_prompt({"meta": m, "text": "기록"}, {"data": {}, "improve": {}})
    assert sa.AIX_NOTE in pp and m["verify_env"] in pp
    assert sa.AIX_NOTE not in sa.plan_prompt({"meta": {"os": "Rocky Linux 9", "platform": "proxmox"}, "text": ""}, {"data": {}, "improve": {}})
    mp = sa.manual_prompt({"meta": m, "text": ""}, {"data": {}, "improve": {}, "judge": {}})
    assert "sudo 를 붙이지 않음" in mp
    c_ = sshverify.aix_cmd("lsvg -l rootvg | grep 'hd6'")
    assert not c_.startswith("sudo") and "ksh93" in c_ and "LANG=C " in c_ and "</dev/null 2>&1" in c_


def test_restart_mid_run_and_failed_vm(db, eng):
    _setup(db, eng)
    d = lab.verify_record(eng.id, LID, db=db)["verify"]
    d["state"] = "실행 중"; sshverify.save(LID, d)
    sshverify.tick(db, runner=_fake_runner([]))
    assert sshverify.state(LID)["state"] == "실패" and "재시작" in sshverify.state(LID)["error"]
    d["state"] = "VM 만드는 중"; sshverify.save(LID, d)
    tv = db.get(TestVM, d["vm_id"]); tv.status, tv.error = "실패", "부팅 시간 초과"; db.commit()
    sshverify.tick(db, runner=_fake_runner([]))
    assert "부팅 시간 초과" in sshverify.state(LID)["error"]


class _Srv(asyncssh.SSHServer):
    def begin_auth(self, u):
        return True

    def password_auth_supported(self):
        return True

    def validate_password(self, u, p):
        return p == "pw"


async def _proc(proc):
    c = proc.command
    if "sleep" in c:
        await asyncio.sleep(5)
    proc.stdout.write("ran: " + c.split("bash -c ", 1)[1][:40] + "\n")
    proc.exit(3 if "false" in c else 0)


def test_run_steps_over_real_ssh():
    """실제 SSH: sudo -n 으로 감싼 명령, 종료 코드, 시간 초과는 멈추고 다음 단계로."""
    steps = [{"cmd": "echo hi", "timeout": 10}, {"cmd": "false", "timeout": 10}, {"cmd": "sleep 30", "timeout": 1},
             {"cmd": "echo after", "timeout": 10}]
    got = {}

    async def main():
        key = asyncssh.generate_private_key("ssh-ed25519")
        srv = await asyncssh.listen("127.0.0.1", 0, server_factory=_Srv, server_host_keys=[key], process_factory=_proc)
        port = srv.sockets[0].getsockname()[1]
        try:
            await sshverify._run_steps("127.0.0.1", "u", "pw", steps, lambda i, u: got.setdefault(i, {}).update(u), port=port)
        finally:
            srv.close()
    asyncio.run(main())
    assert [got[i]["status"] for i in range(4)] == ["성공", "실패", "시간 초과", "성공"]
    assert got[1]["exit"] == 3 and "ran: 'echo hi'" in got[0]["out"] and "1초 안에" in got[2]["out"]
    assert sshverify.remote_cmd("a 'b'").startswith("sudo -n env ") and "</dev/null 2>&1" in sshverify.remote_cmd("x")


def _ran(db, eng):
    """명령까지 다 돌아 '판정 대기'인 상태."""
    _setup(db, eng)
    d = lab.verify_record(eng.id, LID, db=db)["verify"]
    db.get(TestVM, d["vm_id"]).status = "사용 중"; db.commit()
    sshverify.tick(db, runner=_fake_runner([("성공", "ok"), ("성공", "Complete!")]))
    assert sshverify.state(LID)["state"] == "판정 대기"


def test_rejudge_after_limit(db, eng):
    """판정이 사용 한도로 실패 → [판정 다시]는 VM 을 새로 만들지 않고 지난 실행 결과로 판정만."""
    _ran(db, eng)
    sa.run_once(runner=lambda p, sc, c: {"ok": False, "data": None, "limited": True, "cost": 0, "error": "limit"})
    v = sshverify.state(LID)
    assert v["state"] == "실패" and "판정하지 못했습니다" in v["error"] and v["can_rejudge"]
    vms = db.query(TestVM).count()
    v = lab.rejudge_record(eng.id, LID, db=db)["verify"]
    assert v["state"] == "판정 대기" and not v["can_rejudge"] and db.query(TestVM).count() == vms
    q = json.load(open(os.path.join(sshrec.ana_dir(), "queue", LID + ".json"), encoding="utf-8"))
    assert q["mode"] == "judge" and "[S2] 설치" in q["run_text"] and "Complete!" in q["run_text"]
    with pytest.raises(HTTPException):                             # 기다리는 중엔 또 못 함
        lab.rejudge_record(eng.id, LID, db=db)
    os.remove(os.path.join(sa.ANA_DIR, "status.json"))             # 한도 쉼 풀기
    sa.run_once(runner=lambda p, sc, c: {"ok": True, "data": JUDGE, "limited": False, "cost": 0})
    assert sshverify.state(LID)["state"] == "완료"


def test_judge_wait_has_way_out(db, eng):
    """'판정 대기'가 영원히 막히지 않음: 요청이 사라지면 / 2시간 넘게 시작 안 되면 실패 + [판정 다시]. 한도로 쉬는 중이면 기다림."""
    from datetime import datetime, timedelta
    _ran(db, eng)
    assert not lab.get_record_analysis(eng.id, LID, db=db)["verify"]["can_rejudge"]
    late = datetime.now() + timedelta(seconds=sshverify.JUDGE_WAIT + 60)
    v = sshverify.state(LID, now=late)
    assert v["state"] == "실패" and "2시간" in v["error"] and v["can_rejudge"]
    sshrec._atomic_write(os.path.join(sshrec.ana_dir(), "status.json"), {"limited_until": (late + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")})
    assert sshverify.state(LID, now=late)["state"] == "판정 대기"
    os.remove(os.path.join(sshrec.ana_dir(), "queue", LID + ".json"))
    v = sshverify.state(LID)
    assert v["state"] == "실패" and "사라졌습니다" in v["error"] and v["can_rejudge"]
    lab.analyze_record(eng.id, LID, part="plan", db=db)            # 이제 막히지 않음 (예전에는 409)


def test_connect_fail_cannot_rejudge(db, eng):
    _setup(db, eng)
    d = lab.verify_record(eng.id, LID, db=db)["verify"]
    db.get(TestVM, d["vm_id"]).status = "사용 중"; db.commit()

    async def boom(*a):
        raise OSError("연결 거부")
    sshverify.tick(db, runner=boom)
    v = sshverify.state(LID)
    assert v["state"] == "실패" and not v["can_rejudge"]
    with pytest.raises(HTTPException):
        lab.rejudge_record(eng.id, LID, db=db)


def test_restart_finishes_open_records(db, eng):
    """포털 재시작: 열려 있던 SSH 작업 기록의 크기를 채우고, [개선·매뉴얼 요청]을 눌러 둔 접속은 분석을 요청."""
    from routers import remote
    ids = ["11111111-2222-4333-8444-77777777777" + c for c in "ab"]
    for lid, ask in zip(ids, ("요청", "")):
        rel = sshrec.rel_path(lid, "2026-12-23 11:00:00")
        rc = sshrec.Recorder(sshrec.abs_path(rel), 80, 24)
        rc.out(b"# "); rc.inp(b"uptime"); rc.out(b"uptime"); rc.inp(b"\r"); rc.out(b"\r\n up 3 days\r\n# ")
        db.add(LabAccessLog(id=lid, engineer_id=eng.id, server_name="t-orig", kind="SSH", username="rocky",
                            started_at="2026-12-23 11:00:00", result="접속 중"))
        db.add(SshRecord(log_id=lid, engineer_id=eng.id, path=rel, started_at="2026-12-23 11:00:00", ask=ask))
    db.commit()
    remote.close_stale_logs()
    db.expire_all()
    a, b = (db.get(SshRecord, i) for i in ids)
    assert a.size > 0 and b.size > 0 and db.get(LabAccessLog, ids[0]).result == "종료 (서비스 재시작)"
    assert sshrec.ana_state(ids[0])["state"] == "대기" and sshrec.ana_state(ids[1])["state"] == ""


def test_progress_and_done_notice(db, eng):
    """진행 한 줄(접속 기록 배지)과 끝날 때만 슬랙 DM — 같은 결과로 두 번 안 보냄, 도는 중엔 안 보냄, 예전 결과는 조용히 기록만."""
    from datetime import datetime, timedelta
    _setup(db, eng)
    log = db.get(LabAccessLog, LID)
    a = lab._ana(LID)
    assert a["prog"] == {"text": "확인 계획 나옴", "cls": "b-green", "busy": False}
    assert lab._log_dict(log, recs={LID: db.get(SshRecord, LID)})["rec"]["prog"]["text"] == "확인 계획 나옴"
    assert sshverify.progress({}, live=True, ask=True) == {}              # 접속 중에 요청하면 바로 분석 — 진행 그대로
    assert sshverify.progress({"state": "대기"}, live=True, ask=True)["text"] == "분석 대기 (1분 안에 시작)"
    assert sshverify.progress({}, live=True, ask=False) == {}
    run = {"state": "분석 중", "step": "개선안", "since": "2026-12-24 08:00:00"}
    assert sshverify.progress(run, now=datetime(2026, 12, 24, 8, 3))["text"] == "분석 중 · 더 나은 방법 (3분째)"
    assert sshverify.progress({"state": "", "verify": {"state": "실행 중", "steps": [{"status": "성공"}, {"status": "실행 중"}]}})["text"] == "확인 실행 중 1/2"

    sent = []
    send = lambda db_, eid, text: sent.append((eid, text)) or True
    assert sshverify.notify_tick(db, send=send) == 1                  # 막 끝난 결과 → 한 번
    assert sent[0][0] == eng.id and "확인 계획 나옴" in sent[0][1] and "httpd 설치" in sent[0][1] and "확인 계획 2단계" in sent[0][1]
    assert sshverify.notify_tick(db, send=send) == 0                  # 같은 결과로 다시 안 보냄

    lab.verify_record(eng.id, LID, db=db)                             # 확인 시작(도는 중) → 안 보냄
    assert sshverify.notify_tick(db, send=send) == 0 and len(sent) == 1
    d = sshverify.load(LID); d["state"], d["error"] = "실패", "확인용 VM 을 만들지 못했습니다"; sshverify.save(LID, d)
    assert sshverify.notify_tick(db, send=send) == 1 and "확인 실패" in sent[-1][1] and "만들지 못했습니다" in sent[-1][1]

    assert sshverify.notify_tick(db, send=lambda *x: None) == 0       # 봇 미연결이면 기록 안 하고 다음에 다시
    os.remove(os.path.join(sshrec.ana_dir(), LID + ".notified"))      # 알림 기록이 없는데 결과가 오래됨(기능 넣기 전) → 안 보냄
    assert sshverify.notify_tick(db, send=send, now=datetime.now() + timedelta(hours=1)) == 0
    assert os.path.exists(os.path.join(sshrec.ana_dir(), LID + ".notified"))


def test_dm_engineer(db, eng):
    import slackbot
    from database import User
    class Web:
        def __init__(s): s.sent = []
        def chat_postMessage(s, **k): s.sent.append(k)
    w = Web()
    assert slackbot.dm_engineer(db, eng.id, "x", web=w) is False      # 슬랙 멤버 ID 없음
    db.add(User(id="u1", username="u1", password="x", engineer_id=eng.id, approved=True, slack_id="U123")); db.commit()
    assert slackbot.dm_engineer(db, eng.id, "끝", web=w) is True and w.sent == [{"channel": "U123", "text": "끝"}]
