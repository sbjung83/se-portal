"""사내 테스트서버: 접속 가능 표시(lab/status)·파일 주고받기(remote.py /api/remote/ft).

파일 주고받기는 시험 안에서 asyncssh SSH·SFTP 서버를 127.0.0.1 에 잠깐 띄워(임시 폴더를 루트로) 실제로 주고받는다.
"""
import asyncio
import os
import socket

import asyncssh
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from database import LabAccessLog, LabConn, LabServer
from routers import lab, remote


# ── 접속 가능 표시 ──────────────────────────────────────────────
def _conn(db, eng, cid, host, port, kind="SSH", sid="s1"):
    if not db.get(LabServer, sid):
        db.add(LabServer(id=sid, engineer_id=eng.id, name="서버"))
    db.add(LabConn(id=cid, server_id=sid, kind=kind, host=host, port=port))
    db.commit()


def test_status_open_closed_and_blocked(db, eng, monkeypatch):
    lab._status_cache.clear()
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen()
    closed = socket.socket(); closed.bind(("127.0.0.1", 0)); closed_port = closed.getsockname()[1]; closed.close()
    _conn(db, eng, "open", "127.0.0.1", srv.getsockname()[1])
    _conn(db, eng, "shut", "127.0.0.1", closed_port)
    _conn(db, eng, "inner", "10.88.0.5", 22)          # 컨테이너 내부망 = 접속 금지 → 확인도 안 함
    _conn(db, eng, "web", "https://x", None, kind="웹")
    real = lab.resolve_target
    monkeypatch.setattr(lab, "resolve_target", lambda h: ("127.0.0.1", "") if h == "127.0.0.1" else real(h))
    try:
        r = asyncio.run(lab.conn_status(eng.id, db=db))
    finally:
        srv.close()
    assert r["conns"] == {"open": True, "shut": False, "inner": None}
    # 1분 안에 다시 물으면 지난 결과, fresh 면 다시 확인
    db.query(LabConn).filter(LabConn.id == "shut").delete(); db.commit()
    assert asyncio.run(lab.conn_status(eng.id, db=db))["conns"] == r["conns"]
    assert "shut" not in asyncio.run(lab.conn_status(eng.id, fresh=True, db=db))["conns"]


def test_status_only_my_conns(db, eng, monkeypatch):
    lab._status_cache.clear()
    db.add(LabServer(id="other", engineer_id="someone", name="남의 서버")); db.commit()
    db.add(LabConn(id="theirs", server_id="other", kind="SSH", host="10.10.10.5")); db.commit()
    assert asyncio.run(lab.conn_status(eng.id, db=db))["conns"] == {}


# ── 파일 주고받기 ──────────────────────────────────────────────
class _Srv(asyncssh.SSHServer):
    def begin_auth(self, username):
        return True

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        return username == "u" and password == "p"


def _req(sid="S1", body=b"", origin=None):
    headers = [(b"cookie", f"session_id={sid}".encode()), (b"host", b"portal")]
    if origin:
        headers.append((b"origin", origin.encode()))
    if body:
        headers.append((b"content-length", str(len(body)).encode()))
    sent = {"done": False}

    async def receive():
        if sent["done"]:
            return {"type": "http.disconnect"}
        sent["done"] = True
        return {"type": "http.request", "body": body, "more_body": False}
    return Request({"type": "http", "method": "POST", "path": "/", "headers": headers, "query_string": b"",
                    "client": ("10.1.1.9", 5000)}, receive)


async def _body(resp) -> bytes:
    out = b""
    async for c in resp.body_iterator:
        out += c
    return out


def test_file_transfer(db, eng, tmp_path):
    root = tmp_path / "root"
    (root / "home").mkdir(parents=True)
    (root / "home" / "a.log").write_bytes(b"hello")
    (root / "home" / "sub").mkdir()

    async def main():
        key = asyncssh.generate_private_key("ssh-ed25519")
        server = await asyncssh.listen("127.0.0.1", 0, server_factory=_Srv, server_host_keys=[key],
                                       sftp_factory=lambda chan: asyncssh.SFTPServer(chan, chroot=str(root).encode()))
        port = server.sockets[0].getsockname()[1]
        conn = await asyncssh.connect("127.0.0.1", port, username="u", password="p", known_hosts=None,
                                      client_keys=None, agent_path=None, config=None)
        state = {"last": 0, "kick": ""}
        remote._FT["tok"] = {"conn": conn, "sftp": None, "sid": "S1", "eng": eng.id, "state": state, "server": "시험 서버",
                             "username": "u", "host": f"127.0.0.1:{port}", "lock": asyncio.Lock()}
        try:
            # 목록: 폴더 먼저
            r = await remote.ft_list("tok", _req(), path="/home")
            assert r["path"] == "/home" and [x["name"] for x in r["items"]] == ["sub", "a.log"]
            assert r["items"][0]["dir"] and r["items"][1]["size"] == 5 and r["parent"] == "/"
            assert state["last"] > 0                                  # 파일 작업도 입력으로 침
            # 받기
            resp = await remote.ft_download("tok", "/home/a.log", _req())
            assert await _body(resp) == b"hello" and "a.log" in resp.headers["content-disposition"]
            with pytest.raises(HTTPException) as e:
                await remote.ft_download("tok", "/home/sub", _req())
            assert e.value.status_code == 400
            with pytest.raises(HTTPException) as e:
                await remote.ft_download("tok", "/home/none", _req())
            assert e.value.status_code == 404
            # 올리기: 새 파일 → 같은 이름은 409 → 덮어쓰기
            await remote.ft_upload("tok", _req(body=b"new data", origin="https://portal"), dir="/home", name="b.txt")
            assert (root / "home" / "b.txt").read_bytes() == b"new data"
            with pytest.raises(HTTPException) as e:
                await remote.ft_upload("tok", _req(body=b"x"), dir="/home", name="b.txt")
            assert e.value.status_code == 409
            await remote.ft_upload("tok", _req(body=b"changed"), dir="/home", name="b.txt", overwrite=True)
            assert (root / "home" / "b.txt").read_bytes() == b"changed"
            assert not [n for n in os.listdir(root / "home") if "se-portal" in n]     # 임시 파일이 남지 않음
            for bad in ("../x", "", ".."):
                with pytest.raises(HTTPException) as e:
                    await remote.ft_upload("tok", _req(body=b"x"), dir="/home", name=bad)
                assert e.value.status_code == 400
            # 다른 사이트에서 온 쓰기 / 다른 로그인 / 없는 토큰
            with pytest.raises(HTTPException) as e:
                await remote.ft_upload("tok", _req(body=b"x", origin="https://evil"), dir="/home", name="c")
            assert e.value.status_code == 403
            with pytest.raises(HTTPException) as e:
                await remote.ft_list("tok", _req(sid="OTHER"), path="/home")
            assert e.value.status_code == 403
            with pytest.raises(HTTPException) as e:
                await remote.ft_list("nope", _req(), path="/")
            assert e.value.status_code == 404
        finally:
            remote._FT.pop("tok", None)
            conn.close()
            server.close()

    asyncio.run(main())
    logs = {(r.kind, r.target, r.result) for r in db.query(LabAccessLog).all()}
    assert ("파일 받기", "/home/a.log", "5B") in logs
    assert ("파일 올리기", "/home/b.txt", "8B") in logs and ("파일 올리기", "/home/b.txt", "7B") in logs
    assert not any(k == "파일 올리기" and res.startswith("실패") and "409" in res for k, _, res in logs)


def test_overwrite_upload_never_loses_both_files(db, eng, tmp_path, monkeypatch):
    """덮어쓰기는 posix-rename 한 번으로 바꿔치기(시험 서버 asyncssh 도 지원). 지원하지 않는 서버에서 '지우기 → 이름 바꾸기'의
    이름 바꾸기가 실패하면, 원래 파일은 이미 없으니 올린 임시 파일은 남긴다(전에는 그것까지 지워 둘 다 없어졌음)."""
    root = tmp_path / "root"
    (root / "home").mkdir(parents=True)
    (root / "home" / "a.txt").write_bytes(b"old")
    (root / "home" / "b.txt").write_bytes(b"old")

    async def main():
        key = asyncssh.generate_private_key("ssh-ed25519")
        server = await asyncssh.listen("127.0.0.1", 0, server_factory=_Srv, server_host_keys=[key],
                                       sftp_factory=lambda chan: asyncssh.SFTPServer(chan, chroot=str(root).encode()))
        port = server.sockets[0].getsockname()[1]
        conn = await asyncssh.connect("127.0.0.1", port, username="u", password="p", known_hosts=None,
                                      client_keys=None, agent_path=None, config=None)
        remote._FT["tok"] = {"conn": conn, "sftp": None, "sid": "S1", "eng": eng.id, "state": {"last": 0, "kick": ""},
                             "server": "시험 서버", "username": "u", "host": f"127.0.0.1:{port}", "lock": asyncio.Lock()}
        try:
            renamed = []
            real = asyncssh.SFTPClient.posix_rename

            async def spy(self, a, b):
                renamed.append(b)
                return await real(self, a, b)
            monkeypatch.setattr(asyncssh.SFTPClient, "posix_rename", spy)
            await remote.ft_upload("tok", _req(body=b"new-a"), dir="/home", name="a.txt", overwrite=True)
            assert renamed == ["/home/a.txt"]

            async def unsupported(self, a, b):
                raise asyncssh.SFTPOpUnsupported("posix-rename 없음")

            async def broken(self, a, b):
                raise asyncssh.SFTPFailure("connection lost")
            monkeypatch.setattr(asyncssh.SFTPClient, "posix_rename", unsupported)
            monkeypatch.setattr(asyncssh.SFTPClient, "rename", broken)
            with pytest.raises(HTTPException) as e:
                await remote.ft_upload("tok", _req(body=b"new-b"), dir="/home", name="b.txt", overwrite=True)
            assert "남아 있습니다" in e.value.detail
        finally:
            remote._FT.pop("tok", None)
            conn.close()
            server.close()

    asyncio.run(main())
    assert (root / "home" / "a.txt").read_bytes() == b"new-a"
    left = [n for n in os.listdir(root / "home") if "se-portal" in n]
    assert len(left) == 1 and left[0].startswith(".b.txt.") and (root / "home" / left[0]).read_bytes() == b"new-b"


def test_blocked_target_ipv4_mapped():
    """IPv6 안에 IPv4 를 넣은 표기(::ffff:a.b.c.d)도 안의 IPv4 로 검사 — 컨테이너 내부망·루프백 모두 막힘."""
    assert remote.blocked_target("::ffff:10.88.0.2", resolve=False)
    assert remote.blocked_target("[::ffff:10.88.0.2]", resolve=False)
    assert remote.blocked_target("::ffff:127.0.0.1", resolve=False)
    assert remote.blocked_target("::ffff:10.10.10.5", resolve=False) is None       # 보통 사내 주소는 그대로 허용


def test_resolve_target_connects_to_checked_ip(monkeypatch):
    """이름은 한 번만 풀어 검사하고 그 IP 를 돌려준다 — 접속은 그 IP 로(DNS 재바인딩: 검사 뒤 다시 풀 때 127.0.0.1 이 나와도 안 닿음)."""
    answers = iter([["10.10.10.7"], ["127.0.0.1"]])

    def fake_gai(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in next(answers)]
    monkeypatch.setattr(remote.socket, "getaddrinfo", fake_gai)
    assert remote.resolve_target("srv.example") == ("10.10.10.7", "")
    assert remote.resolve_target("srv.example")[0] == ""                          # 두 번째 답(127.0.0.1)은 거부
    assert remote.resolve_target("10.10.10.8") == ("10.10.10.8", "")               # IP 는 풀지 않음
    assert remote.resolve_target("localhost")[0] == ""

    def no_dns(*a, **kw):
        raise socket.gaierror("x")
    monkeypatch.setattr(remote.socket, "getaddrinfo", no_dns)
    addr, why = remote.resolve_target("none.example")
    assert addr == "" and remote.NO_DNS in why


class _KeySrv(_Srv):
    """비밀번호를 받았는지 기록 — 서버 키가 다르면 비밀번호를 보내기 전에 끊어야 함."""
    got = []

    def validate_password(self, username, password):
        _KeySrv.got.append(password)
        return super().validate_password(username, password)


def test_ssh_host_key_trust_on_first_use(db, tmp_path):
    """처음 접속 = 키 저장, 다음은 같은 키만, 다르면 비밀번호를 보내지 않고 끊음 → 화면에서 받아들인 지문만 바꿔 저장, renew 는 늘 새로."""
    import sshtrust
    from database import SshHostKey

    async def connect(port, trust):
        c = await asyncssh.connect("127.0.0.1", port, username="u", password="p", client_keys=None,
                                   agent_path=None, config=None, **trust.kwargs())
        c.close()

    async def main():
        ka, kb = asyncssh.generate_private_key("ssh-ed25519"), asyncssh.generate_private_key("ssh-ed25519")
        sa = await asyncssh.listen("127.0.0.1", 0, server_factory=_KeySrv, server_host_keys=[ka])
        sb = await asyncssh.listen("127.0.0.1", 0, server_factory=_KeySrv, server_host_keys=[kb])
        pa, pb = sa.sockets[0].getsockname()[1], sb.sockets[0].getsockname()[1]
        fa, fb = sshtrust.fingerprint(ka), sshtrust.fingerprint(kb)
        try:
            t = sshtrust.Trust("127.0.0.1", pa)
            await connect(pa, t)                                                     # 처음 → 저장
            assert sshtrust.fingerprint(sshtrust.load("127.0.0.1", pa)) == fa and not t.replaced
            await connect(pa, sshtrust.Trust("127.0.0.1", pa))                       # 같은 키 → 통과
            # B 서버 자리에 A 키가 저장돼 있음 = 서버 키가 바뀐 것
            sshtrust.save("127.0.0.1", pb, ka.convert_to_public())
            _KeySrv.got.clear()
            t = sshtrust.Trust("127.0.0.1", pb)
            with pytest.raises(asyncssh.HostKeyNotVerifiable):
                await connect(pb, t)
            assert t.changed() and fa in t.message() and fb in t.message() and _KeySrv.got == []
            assert sshtrust.fingerprint(sshtrust.load("127.0.0.1", pb)) == fa        # 저장된 키는 그대로
            with pytest.raises(asyncssh.HostKeyNotVerifiable):                       # 다른 지문을 받아들여도 안 됨
                await connect(pb, sshtrust.Trust("127.0.0.1", pb, accept=fa))
            t = sshtrust.Trust("127.0.0.1", pb, accept=fb)                           # [새 키로 접속]
            await connect(pb, t)
            assert t.replaced == fa and sshtrust.fingerprint(sshtrust.load("127.0.0.1", pb)) == fb
            # renew(방금 만든 테스트 VM 첫 로그인) = 저장된 키와 달라도 새로 저장
            sshtrust.save("127.0.0.1", pb, ka.convert_to_public())
            await connect(pb, sshtrust.Trust("127.0.0.1", pb, renew=True))
            assert sshtrust.fingerprint(sshtrust.load("127.0.0.1", pb)) == fb
        finally:
            sa.close(); sb.close()

    asyncio.run(main())
    assert db.query(SshHostKey).count() == 2


def test_aixssh_refuses_changed_host_key(db):
    """AIX·NIM SSH(vmplat/aixssh)도 서버 키가 바뀌면 비밀번호를 보내지 않고 SshError(두 지문 안내)."""
    import sshtrust
    from vmplat import aixssh
    ka, kb = asyncssh.generate_private_key("ssh-ed25519"), asyncssh.generate_private_key("ssh-ed25519")
    loop = asyncio.new_event_loop()
    srv = loop.run_until_complete(asyncssh.listen("127.0.0.1", 0, server_factory=_KeySrv, server_host_keys=[kb]))
    port = srv.sockets[0].getsockname()[1]
    import threading
    th = threading.Thread(target=loop.run_forever, daemon=True); th.start()
    try:
        sshtrust.save("127.0.0.1", port, ka.convert_to_public())
        _KeySrv.got.clear()
        with pytest.raises(aixssh.SshError) as e:
            aixssh.run("127.0.0.1", "u", "p", "true", 10, trust=sshtrust.Trust("127.0.0.1", port), port=port)
        assert "서버 키" in str(e.value) and _KeySrv.got == []
    finally:
        loop.call_soon_threadsafe(srv.close); loop.call_soon_threadsafe(loop.stop); th.join(5)


def test_file_transfer_growing_file_and_overwrite_keeps_mode(db, eng, tmp_path):
    """① 받는 도중 커지는 파일 = 받기 시작할 때 크기만큼만 보냄(Content-Length 와 맞음), 기록은 다 보낸 뒤
    ② 덮어 올리기는 원래 파일 권한을 유지, 링크를 덮으면 링크는 두고 가리키는 파일을 바꿈."""
    root = tmp_path / "root"
    (root / "home").mkdir(parents=True)
    log = root / "home" / "grow.log"
    log.write_bytes(b"12345")
    run = root / "home" / "run.sh"
    run.write_bytes(b"echo old\n")
    os.chmod(run, 0o750)
    (root / "home" / "real.conf").write_bytes(b"old")
    os.symlink("real.conf", root / "home" / "link.conf")

    async def main():
        key = asyncssh.generate_private_key("ssh-ed25519")
        server = await asyncssh.listen("127.0.0.1", 0, server_factory=_Srv, server_host_keys=[key],
                                       sftp_factory=lambda chan: asyncssh.SFTPServer(chan, chroot=str(root).encode()))
        port = server.sockets[0].getsockname()[1]
        conn = await asyncssh.connect("127.0.0.1", port, username="u", password="p", known_hosts=None,
                                      client_keys=None, agent_path=None, config=None)
        remote._FT["tok"] = {"conn": conn, "sftp": None, "sid": "S1", "eng": eng.id, "state": {"last": 0, "kick": ""},
                             "server": "시험 서버", "username": "u", "host": f"127.0.0.1:{port}", "lock": asyncio.Lock()}
        try:
            resp = await remote.ft_download("tok", "/home/grow.log", _req())
            assert db.query(LabAccessLog).filter_by(kind="파일 받기").count() == 0        # 아직 안 보냄 → 기록 없음
            with open(log, "ab") as f:                                                  # 받기 사이에 로그가 쌓임
                f.write(b"67890" * 1000)
            got = await _body(resp)
            assert resp.headers["content-length"] == "5" and got == b"12345"
            await remote.ft_upload("tok", _req(body=b"echo new\n"), dir="/home", name="run.sh", overwrite=True)
            await remote.ft_upload("tok", _req(body=b"new"), dir="/home", name="link.conf", overwrite=True)
        finally:
            remote._FT.pop("tok", None)
            conn.close()
            server.close()

    asyncio.run(main())
    assert run.read_bytes() == b"echo new\n" and (os.stat(run).st_mode & 0o777) == 0o750
    assert os.path.islink(root / "home" / "link.conf") and (root / "home" / "real.conf").read_bytes() == b"new"
    assert not [n for n in os.listdir(root / "home") if "se-portal" in n]
    logs = {(r.kind, r.target, r.result) for r in db.query(LabAccessLog).all()}
    assert ("파일 받기", "/home/grow.log", "5B") in logs
