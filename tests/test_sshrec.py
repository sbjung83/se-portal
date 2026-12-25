"""테스트 VM SSH 작업 기록 (sshrec.py · routers/remote.py ssh_ws · routers/lab.py /logs/{id}/record).

기록(입출력·비밀번호 가리기·한도) → 명령 타임라인(프롬프트·탭 완성·전체 화면·프로그램 물음·Ctrl+C) →
실제 SSH 중계에서 테스트 VM 만 기록·[개선·매뉴얼 요청] 저장 → 본인만 보기·받기 → 1년 지난 기록 정리.
"""
import asyncio
import json
import os
import types
from datetime import datetime, timedelta

import asyncssh
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException, WebSocketDisconnect

import secure_store
import sshrec
from database import (LabAccessLog, LabAccount, LabConn, LabServer, SessionToken, SshRecord, TestVM, User)
from routers import lab, remote

PROMPT = "[root@t-r ~]# "


@pytest.fixture(autouse=True)
def _rec_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(sshrec, "REC_DIR", str(tmp_path / "rec"))


def _session(path):
    """ls(탭 완성) · 빈 Enter · sudo 비밀번호 · vi(전체 화면) · dnf 물음 · Ctrl+C."""
    r = sshrec.Recorder(path, 80, 24, "t-rocky")
    o, i = (lambda s: r.out(s.encode())), (lambda s: r.inp(s.encode()))
    o("Last login\r\n" + PROMPT)
    for a, b in (("l", "l"), ("s", "s"), (" /tm", " /tm"), ("\t", "p/")):
        i(a); o(b)
    i("\r"); o("\r\na.txt  b.log\r\n" + PROMPT)
    i("\r"); o("\r\n" + PROMPT)
    i("sudo -i"); o("sudo -i"); i("\r"); o("\r\n[sudo] password for u: ")
    i("Secr3t!"); i("\r"); o("\r\n" + PROMPT)
    i("vi /etc/hosts"); o("vi /etc/hosts"); i("\r")
    o("\r\n\x1b[?1049h\x1b[H\x1b[2J127.0.0.1 localhost\r\n~\r\n"); i("dd"); i(":wq\r"); o("\x1b[?1049l" + PROMPT)
    i("dnf install x"); o("dnf install x"); i("\r"); o("\r\nIs this ok [y/N]: "); i("y"); o("y"); i("\r")
    o("\r\nComplete!\r\n" + PROMPT)
    i("sleep 9"); o("sleep 9"); i("\r"); o("\r\n"); i("\x03"); o("^C\r\n" + PROMPT)
    r.close()
    return r


def test_record_masks_password_and_reads_timeline(tmp_path):
    p = str(tmp_path / "a.cast")
    _session(p)
    raw = open(p, encoding="utf-8").read()
    assert "Secr3t" not in raw and '"*******"' in raw              # 비밀번호 물음에 친 글자는 *
    head, events = sshrec.read_events(p)
    assert head["version"] == 2 and head["width"] == 80 and {k for _, k, _ in events} == {"o", "i"}
    got = [(x["kind"], x["cmd"], x["out"], x["full"], x["intr"]) for x in sshrec.timeline(p)["items"]]
    assert got == [
        ("cmd", "ls /tmp/", ["a.txt  b.log"], False, False),       # 탭 완성은 화면에 보인 대로
        ("cmd", "sudo -i", [], False, False),                        # 빈 Enter 는 명령으로 치지 않음
        ("secret", "(비밀번호 입력)", [], False, False),
        ("cmd", "vi /etc/hosts", [], True, False),                   # vi 안의 Enter·:wq 는 명령 아님
        ("cmd", "dnf install x", [], False, False),
        ("answer", "y", ["Complete!"], False, False),                # 프로그램 물음에 한 대답
        ("cmd", "sleep 9", ["^C"], False, True),
    ]
    text = sshrec.as_text(p)
    assert "$ ls /tmp/" in text and "    a.txt  b.log" in text and "> y  [Is this ok [y/N]:]" in text


def test_record_limit(tmp_path, monkeypatch):
    """세션 하나 한도(MAX_BYTES)를 넘으면 그 뒤는 쓰지 않고 표시만 남김 (큰 파일 cat 으로 디스크를 채우지 않게)."""
    monkeypatch.setattr(sshrec, "MAX_BYTES", 2000)
    p = str(tmp_path / "b.cast")
    r = sshrec.Recorder(p, 80, 24)
    for _ in range(100):
        r.out(b"x" * 100)
    r.close()
    assert r.full and os.path.getsize(p) < 2300 and sshrec.timeline(p)["truncated"]


def test_paths_stay_in_record_dir():
    assert sshrec.rel_path("abc", "2026-12-23 10:00:00") == "2026-12/abc.cast"
    with pytest.raises(ValueError):
        sshrec.abs_path("../../data/portal.db")


# ── 실제 SSH 중계 (ssh_ws) ─────────────────────────────────────
class _Srv(asyncssh.SSHServer):
    def begin_auth(self, username):
        return True

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        return password == "p"


async def _shell(proc):
    """흉내 셸: 명령을 되돌려 보이고 'out:명령' 을 찍음, sudo -i 는 비밀번호를 물음(화면에 안 보임)."""
    if proc.command:                                        # _remote_os 의 uname -s
        proc.stdout.write("Linux\n"); proc.exit(0); return
    proc.stdout.write(PROMPT)
    buf, pw = "", False
    while True:
        try:
            ch = await proc.stdin.read(1)
        except asyncssh.TerminalSizeChanged:              # 창 크기 바꿈 (진짜 셸은 SIGWINCH 로 받음)
            continue
        if not ch:
            break
        if ch != "\r":
            buf += ch
            if not pw:
                proc.stdout.write(ch)
            continue
        line, buf = buf, ""
        proc.stdout.write("\r\n")
        if pw:
            pw = False
        elif line == "sudo -i":
            proc.stdout.write("[sudo] password for u: "); pw = True; continue
        elif line:
            proc.stdout.write(f"out:{line}\r\n")
        proc.stdout.write(PROMPT)
    proc.exit(0)


class _WS:
    """ssh_ws 가 쓰는 만큼만 흉내 낸 WebSocket."""
    BYE = object()

    def __init__(self):
        self.headers = {"host": "portal", "origin": "https://portal"}
        self.cookies = {"session_id": "S1"}
        self.client = types.SimpleNamespace(host="10.1.1.9")
        self.q, self.sent, self.out = asyncio.Queue(), [], b""

    async def accept(self, subprotocol=None):
        pass

    async def send_text(self, t):
        self.sent.append(json.loads(t))

    async def send_bytes(self, b):
        self.out += b

    async def receive_text(self):
        m = await self.q.get()
        if m is _WS.BYE:
            raise WebSocketDisconnect()
        return json.dumps(m)

    async def close(self):
        pass


@pytest.fixture
def ssh_setup(db, eng, monkeypatch):
    monkeypatch.setattr(secure_store, "_fernet", Fernet(Fernet.generate_key()))
    monkeypatch.setattr(remote, "resolve_target", lambda h: ("127.0.0.1", ""))   # 시험 서버는 루프백
    db.add(User(id="u1", username="tester", password="x", engineer_id=eng.id, approved=True))
    db.add(SessionToken(id="S1", user_id="u1", engineer_id=eng.id, expires_at=datetime.utcnow() + timedelta(hours=1)))
    for sid in ("vm-srv", "plain-srv"):
        db.add(LabServer(id=sid, engineer_id=eng.id, name=sid))
        db.add(LabAccount(id=f"{sid}-a", server_id=sid, username="u", password=secure_store.encrypt("p")))
    db.add(TestVM(id="vm1", engineer_id=eng.id, name="t-rocky", lab_server_id="vm-srv"))
    db.commit()

    def conns(port):
        for sid in ("vm-srv", "plain-srv"):
            db.add(LabConn(id=sid + "-c", server_id=sid, kind="SSH", host="127.0.0.1", port=port, account_id=f"{sid}-a"))
        db.commit()
    return conns


_HOST_KEY = asyncssh.generate_private_key("ssh-ed25519")     # 같은 서버 = 같은 키 (다르면 sshtrust 가 막음)


def _run(conn_id, port, script):
    async def main():
        srv = await asyncssh.listen("127.0.0.1", port[0], server_factory=_Srv, server_host_keys=[_HOST_KEY],
                                    process_factory=_shell, line_editor=False)
        ws = _WS()

        async def drive():
            for _ in range(200):
                if any(m.get("t") in ("ready", "error") for m in ws.sent):
                    break
                await asyncio.sleep(0.02)
            for m in script:
                await ws.q.put(m)
                await asyncio.sleep(0.15)                   # 화면이 따라오게 (프롬프트를 읽어야 명령을 가름)
            await ws.q.put(_WS.BYE)
        try:
            await asyncio.gather(remote.ssh_ws(ws, conn_id, cols=80, rows=24), drive())
        finally:
            srv.close()
        return ws
    return asyncio.run(main())


def _free_port():
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def test_ssh_ws_records_test_vm_only_and_saves_request(db, eng, ssh_setup):
    port = _free_port()
    ssh_setup(port)
    typ = lambda s: {"t": "i", "d": s}
    ws = _run("vm-srv-c", [port], [typ("ls"), typ("\r"), typ("sudo -i"), typ("\r"), typ("Secr3t"), typ("\r"),
                                   {"t": "ask"}, {"t": "r", "c": 100, "r": 30}, typ("pwd"), typ("\r")])
    ready = next(m for m in ws.sent if m["t"] == "ready")
    assert ready["rec"] is True and ready["rec_err"] == ""
    assert {"t": "ask", "on": True, "msg": ""} in ws.sent
    rec = db.query(SshRecord).one()
    db.refresh(rec)
    log = db.get(LabAccessLog, rec.log_id)
    assert rec.vm_id == "vm1" and rec.ask == "요청" and rec.asked_at and rec.size > 0 and log.result == "정상 종료"
    assert sshrec.ana_state(rec.log_id)["state"] == "대기"           # 누른 순간 분석 대기열에 (창을 닫기 전)
    q = json.load(open(os.path.join(sshrec.ana_dir(), "queue", rec.log_id + ".json"), encoding="utf-8"))
    assert q["meta"]["ended"].endswith("(접속 중 요청)") and "$ ls" in q["text"] and "Secr3t" not in q["text"]
    assert "pwd" not in q["text"]                                     # 누른 뒤 작업은 안 들어감, 끝날 때 다시 요청하지 않음
    raw = open(sshrec.abs_path(rec.path), encoding="utf-8").read()
    assert "Secr3t" not in raw and '"100x30"' in raw
    # 화면에서 보기 (본인만)
    items = lab.get_record(eng.id, rec.log_id, db=db)["items"]
    assert [(x["kind"], x["cmd"], x["out"]) for x in items][:3] == [
        ("cmd", "ls", ["out:ls"]), ("cmd", "sudo -i", []), ("secret", "(비밀번호 입력)", [])]
    row = next(r for r in lab.list_logs(eng.id, db=db) if r["id"] == rec.log_id)
    assert row["rec"]["ask"] == "요청" and row["rec"]["size"] == rec.size
    body = lab.get_record_file(eng.id, rec.log_id, fmt="text", db=db).body.decode()
    assert "$ ls" in body and "    out:ls" in body
    with pytest.raises(HTTPException) as e:
        lab.get_record("someone-else", rec.log_id, db=db)
    assert e.value.status_code == 404

    # 테스트 VM 이 아닌 서버는 기록하지 않음
    ws = _run("plain-srv-c", [port], [typ("ls"), typ("\r")])
    assert next(m for m in ws.sent if m["t"] == "ready")["rec"] is False
    assert db.query(SshRecord).count() == 1
    assert all(r["rec"] is None for r in lab.list_logs(eng.id, db=db) if r["id"] != rec.log_id)


def test_prune_removes_old_records(db, eng):
    os.makedirs(os.path.join(sshrec.REC_DIR, "2025-01"))
    for lid, when in (("old", "2025-01-05 10:00:00"), ("new", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))):
        rel = sshrec.rel_path(lid, when)
        os.makedirs(os.path.dirname(sshrec.abs_path(rel)), exist_ok=True)
        open(sshrec.abs_path(rel), "w").write("{}\n")
        db.add(SshRecord(log_id=lid, engineer_id=eng.id, path=rel, started_at=when))
    db.commit()
    assert sshrec.prune(db, datetime.now()) == 1
    assert [r.log_id for r in db.query(SshRecord).all()] == ["new"]
    assert not os.path.exists(sshrec.abs_path("2025-01/old.cast"))
