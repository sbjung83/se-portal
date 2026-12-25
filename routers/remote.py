"""테스트 서버 원격 접속 (브라우저만으로 SSH · RDP).

- SSH : 포털이 asyncssh 로 대신 접속하고, 브라우저의 xterm.js 터미널과 WebSocket 으로 잇는다.
- RDP : guacd(Apache Guacamole 변환 엔진, 127.0.0.1:4822, podman 서비스 `guacd`)를 거쳐
        브라우저의 guacamole-common-js 와 WebSocket 으로 잇는다.

접속 대상·계정은 사내 테스트서버(routers/lab.py)의 LabConn/LabAccount 를 쓰고,
비밀번호는 서버 안에서만 풀어 쓴다(브라우저로 보내지 않음). 접속할 때마다 LabAccessLog 에 기록한다.
WebSocket 은 app.py 의 require_login 이 적용되지 않으므로 여기서 세션 쿠키와 Origin 을 직접 확인한다.

접속 중 감시(_watch): 1분마다 포털 로그인이 살아 있는지 다시 확인해(로그아웃·비밀번호 변경·사용 중지 시 끊김)
무효면 끊고, 키보드·마우스 입력이 30분 없으면 끊는다.
파일 주고받기(SFTP, /api/remote/ft/<토큰>/…): 열려 있는 SSH 터미널의 연결을 그대로 써서(새로 로그인하지 않음)
폴더 보기·내려받기·올리기. 토큰은 터미널이 열릴 때 만들어 브라우저에 주고, 터미널이 닫히면 없어진다.
요청마다 세션 쿠키가 그 터미널을 연 세션과 같은지 확인하고, 올리기·받기는 LabAccessLog 에 남긴다.
접속 대상 제한(blocked_target): 서버 안에서만 열린 서비스(guacd·포털 내부 포트)에 닿는 주소 — 루프백(127.x)·
컨테이너 내부망(podman 등) — 과 링크 로컬·멀티캐스트 주소로는 접속하지 않는다. 서버의 LAN IP 로 SSH 하는 것은 허용.
접속은 검사한 IP 로 한다(resolve_target). SSH 서버 키는 처음 접속 때 저장하고 다르면 로그인 전에 끊는다(sshtrust).
테스트 VM SSH 는 늘 작업을 기록한다(sshrec — 입출력 파일 + ssh_records 줄, 창의 [개선·매뉴얼 요청] = ask).
"""
import asyncio
import logging
import ipaddress
import json
import os
import posixpath
import secrets
import socket
import stat as _stat
import subprocess
import time
import uuid
from datetime import datetime
from urllib.parse import urlparse

import asyncssh
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from urllib.parse import quote

import database
import secure_store
import sshrec
import sshtrust
from database import Engineer, LabAccessLog, LabAccount, LabConn, LabServer, SessionToken, SshRecord, TestVM, User
from routers.auth import _expiry

router = APIRouter(tags=["remote"])

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUACD_HOST = os.environ.get("GUACD_HOST", "127.0.0.1")
GUACD_PORT = int(os.environ.get("GUACD_PORT", "4822"))
CONNECT_TIMEOUT = 10      # 포트 응답 대기(초)
LOGIN_TIMEOUT = 60        # SSH 로그인 완료까지(초)
PASTE_CHUNK = 256          # 붙여넣기를 나눠 보내는 크기(바이트)
PASTE_GAP = 0.02           # 나눠 보내는 사이 간격(초) — 약 12KB/초
DEFAULT_PORT = {"SSH": 22, "RDP": 3389}
IDLE_LIMIT = 30 * 60       # 입력이 없으면 끊는 시간(초)
CHECK_EVERY = 60           # 로그인 상태를 다시 확인하는 간격(초)
MSG_IDLE = "30분 동안 입력이 없어 접속을 종료했습니다. 다시 접속하려면 [다시 연결]을 눌러주세요."
MSG_LOGOUT = "포털 로그인이 끊겨(로그아웃·비밀번호 변경·사용 중지) 접속을 종료했습니다."


# ── 접속 대상 제한 ─────────────────────────────────────────────
_INNER_NETS = None
_INNER_IFACES = ("podman", "cni", "docker", "virbr", "br-", "veth")


def _inner_nets() -> list:
    """이 서버의 컨테이너·가상 내부망 대역 (podman0 10.88.0.0/16 등, 처음 한 번만 읽는다)."""
    global _INNER_NETS
    if _INNER_NETS is None:
        # podman 기본 대역은 늘 막는다 — 포털이 podman 네트워크보다 먼저 시작되면(재부팅 직후 등) 아래에서 못 읽어
        # 컨테이너(guacd) 쪽으로 접속이 열릴 수 있었음. 그 밖의 대역은 지금 있는 인터페이스에서 읽는다.
        nets = [ipaddress.ip_network("10.88.0.0/16")]
        try:
            out = subprocess.run(["ip", "-o", "addr"], capture_output=True, text=True, timeout=5).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) > 3 and parts[2] in ("inet", "inet6") and parts[1].startswith(_INNER_IFACES):
                    n = ipaddress.ip_network(parts[3], strict=False)
                    if n not in nets:
                        nets.append(n)
        except Exception:
            pass
        _INNER_NETS = nets
    return _INNER_NETS


def _bad_ip(ip) -> bool:
    if getattr(ip, "ipv4_mapped", None):            # ::ffff:10.88.0.2 → 안의 IPv4 로 검사 (리눅스는 그 IPv4 로 붙음)
        ip = ip.ipv4_mapped
    return (ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast
            or any(ip.version == n.version and ip in n for n in _inner_nets()))


def blocked_target(host: str, resolve: bool = True):
    """막아야 하는 접속 대상이면 사유를, 괜찮으면 None. resolve=True 면 이름을 풀어 실제 IP 까지 본다.
    실제로 접속할 때는 resolve_target 을 쓴다(검사한 IP 로 붙어야 검사와 접속 사이에 DNS 답이 바뀌어도 안전)."""
    h = (host or "").strip().strip("[]").lower()
    if h in ("localhost", "localhost.localdomain") or h.endswith(".localhost"):
        return "포털 서버 자신(localhost)으로는 접속할 수 없습니다"
    try:
        if _bad_ip(ipaddress.ip_address(h)):
            return "서버 내부 주소(127.x·컨테이너 내부망)나 특수 주소(169.254.x 등)로는 접속할 수 없습니다"
        return None
    except ValueError:
        pass
    if resolve:
        try:
            for a in socket.getaddrinfo(h, None):
                if _bad_ip(ipaddress.ip_address(a[4][0].split("%")[0])):
                    return f"'{host}' 이(가) 서버 내부 주소나 특수 주소를 가리켜 접속할 수 없습니다"
        except socket.gaierror:
            pass                                    # 이름을 못 풀면 실제 접속 단계에서 실패로 알린다
    return None


NO_DNS = "이름을 찾을 수 없습니다"


def resolve_target(host: str) -> tuple:
    """→ (접속할 IP, '') 또는 ('', 사유). 이름이면 한 번만 풀어 검사하고 그 IP 를 돌려준다 —
    이름으로 다시 접속하면 그 사이 DNS 답이 바뀌어(DNS 재바인딩) 막아 둔 127.0.0.1 등에 닿을 수 있었음."""
    why = blocked_target(host, resolve=False)
    if why:
        return "", why
    h = (host or "").strip().strip("[]")
    try:
        return str(ipaddress.ip_address(h)), ""
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(h, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        infos = []
    ips = [ipaddress.ip_address(a[4][0].split("%")[0]) for a in infos]
    if not ips:
        return "", f"'{host}' {NO_DNS} (DNS 확인)"
    if any(_bad_ip(ip) for ip in ips):
        return "", f"'{host}' 이(가) 서버 내부 주소나 특수 주소를 가리켜 접속할 수 없습니다"
    return str(ips[0]), ""

# 오래된 장비(네트워크 장비·구형 OS)도 붙도록 기본 알고리즘 뒤에 예전 방식을 덧붙인다.
_LEGACY = dict(
    kex_algs="+diffie-hellman-group14-sha1,diffie-hellman-group-exchange-sha1,diffie-hellman-group1-sha1",
    encryption_algs="+aes128-cbc,aes192-cbc,aes256-cbc,3des-cbc",
    server_host_key_algs="+ssh-rsa,ssh-dss",
    mac_algs="+hmac-sha1",
)


@router.get("/remote", include_in_schema=False)
def remote_page():
    """원격 접속 화면(껍데기). 실제 접속은 아래 WebSocket 에서 로그인·소유를 확인한다."""
    return FileResponse(os.path.join(BASE_DIR, "templates", "remote.html"), media_type="text/html",
                        headers={"Cache-Control": "no-store"})


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _client_ip(ws: WebSocket) -> str:
    fwd = ws.headers.get("x-real-ip") or (ws.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    return fwd or (ws.client.host if ws.client else "")


def _prepare(ws: WebSocket, conn_id: str, kind: str):
    """로그인·소유 확인 후 접속에 필요한 값을 돌려준다. 실패하면 (None, 사유)."""
    origin = ws.headers.get("origin")
    if origin and urlparse(origin).netloc != ws.headers.get("host"):
        return None, "허용되지 않은 접근입니다"
    sid = ws.cookies.get("session_id")
    db = database.SessionLocal()
    try:
        sess = db.query(SessionToken).filter(SessionToken.id == sid).first() if sid else None
        if not _session_valid(db, sess):
            return None, "로그인이 필요합니다"
        row = (db.query(LabConn, LabServer).join(LabServer, LabConn.server_id == LabServer.id)
               .filter(LabConn.id == conn_id, LabServer.engineer_id == sess.engineer_id).first())
        if not row:
            return None, "접속 대상을 찾을 수 없습니다"
        conn, srv = row
        if conn.kind != kind:
            return None, "접속 방식이 맞지 않습니다"
        addr, why = resolve_target(conn.host)
        if why:
            return None, why
        acc = (db.query(LabAccount).filter(LabAccount.id == conn.account_id, LabAccount.server_id == srv.id).first()
               if conn.account_id else None)
        if not acc:
            return None, "접속에 쓸 계정이 지정되지 않았습니다. 서버 수정 창에서 계정을 골라주세요"
        try:
            password = secure_store.decrypt(acc.password)
        except ValueError:
            return None, "저장된 비밀번호를 풀 수 없습니다 (data/secret.key 확인)"
        port = conn.port or DEFAULT_PORT[kind]
        log = LabAccessLog(id=str(uuid.uuid4()), engineer_id=sess.engineer_id,
                           server_name=srv.name + (f" ({conn.label})" if conn.label else ""), kind=kind,
                           target=f"{conn.host}:{port}", username=acc.username, client_ip=_client_ip(ws),
                           started_at=_now(), result="접속 중")
        db.add(log); db.commit()
        # 테스트 VM(포털이 만든 VM 의 테스트서버 줄)으로 가는 SSH 는 작업 기록 대상 (sshrec)
        vm = (db.query(TestVM).filter(TestVM.lab_server_id == srv.id, TestVM.engineer_id == sess.engineer_id).first()
              if kind == "SSH" else None)
        return {"host": conn.host, "addr": addr, "port": port, "username": acc.username, "password": password,
                "log_id": log.id, "sid": sess.id, "eng": sess.engineer_id, "server": log.server_name,
                "client_ip": log.client_ip, "started": log.started_at, "vm_id": vm.id if vm else ""}, ""
    finally:
        db.close()


def _session_valid(db, sess) -> bool:
    """세션이 살아 있고, 계정이 승인된 상태이며, 엔지니어 정보가 있는지."""
    if not sess or _expiry(sess) <= datetime.utcnow():
        return False
    user = db.query(User).filter(User.id == sess.user_id).first()
    if not user or user.approved is False:
        return False
    return db.query(Engineer).filter(Engineer.id == sess.engineer_id).first() is not None


def _still_logged_in(sid: str) -> bool:
    db = database.SessionLocal()
    try:
        return _session_valid(db, db.query(SessionToken).filter(SessionToken.id == sid).first())
    except Exception:
        return True                                 # DB 일시 오류로 작업 중인 창을 끊지는 않는다
    finally:
        db.close()


async def _watch(sid: str, state: dict) -> str:
    """접속을 끊어야 할 사유가 생기면 그 사유(기록용)를 돌려준다. state["last"] = 마지막 입력 시각."""
    next_check = time.monotonic() + CHECK_EVERY
    while True:
        await asyncio.sleep(5)
        now = time.monotonic()
        if now - state["last"] >= IDLE_LIMIT:
            state["kick"] = MSG_IDLE
            return "종료 (30분 무입력)"
        if now >= next_check:
            next_check = now + CHECK_EVERY
            if not await asyncio.to_thread(_still_logged_in, sid):
                state["kick"] = MSG_LOGOUT
                return "종료 (포털 로그인 끊김)"


def _log_key_change(info: dict, trust):
    """[새 키로 접속]으로 서버 키를 바꿔 저장한 일을 기록 (누가·언제·예전 → 새 지문)."""
    db = database.SessionLocal()
    try:
        db.add(LabAccessLog(id=str(uuid.uuid4()), engineer_id=info["eng"], server_name=info["server"], kind="서버 키 변경",
                            target=f"{info['addr']}:{info['port']}", username=info["username"], client_ip=info.get("client_ip", ""),
                            started_at=_now(), ended_at=_now(),
                            result=f"{trust.replaced} → {sshtrust.fingerprint(trust.seen)}"[:200]))
        db.commit()
    finally:
        db.close()


def _finish(log_id: str, result: str):
    db = database.SessionLocal()
    try:
        log = db.query(LabAccessLog).filter(LabAccessLog.id == log_id).first()
        if log:
            log.ended_at = _now()
            log.result = result[:200]
            db.commit()
    finally:
        db.close()


def _rec_start(info: dict, cols: int, rows: int):
    """작업 기록 시작 → (Recorder, '') 또는 (None, 사유). 기록을 못 해도 접속은 그대로 연다(화면에 사유가 보임)."""
    rel = sshrec.rel_path(info["log_id"], info.get("started", ""))
    try:
        rec = sshrec.Recorder(sshrec.abs_path(rel), cols, rows,
                              title=f"{info['server']} {info['username']}@{info['host']} {info.get('started', '')}")
    except OSError as e:
        return None, f"작업 기록을 시작하지 못했습니다 ({e.strerror or e})"
    db = database.SessionLocal()
    try:
        db.add(SshRecord(log_id=info["log_id"], engineer_id=info["eng"], vm_id=info["vm_id"], path=rel,
                         started_at=info.get("started", "")))
        db.commit()
    except Exception as e:
        # DB 에 못 넣으면(database is locked 등) 기록만 포기하고 접속은 연다 — 예전에는 예외가 ssh_ws 밖으로 나가 접속이 끊겼음
        db.rollback()
        rec.close()
        try: os.remove(sshrec.abs_path(rel))           # 줄이 없는 기록 파일은 어디서도 안 보이므로 지움
        except OSError: pass
        return None, f"작업 기록을 시작하지 못했습니다 (DB: {type(e).__name__})"
    finally:
        db.close()
    return rec, ""


def _rec_end(log_id: str, rec):
    """기록 마무리. [개선·매뉴얼 요청]을 눌러 둔 접속이면 작업 분석(2단계) 요청 파일을 놓는다(sshrec.queue_for)."""
    size = rec.close()
    db = database.SessionLocal()
    try:
        r = db.query(SshRecord).filter(SshRecord.log_id == log_id).first()
        if r:
            r.size, r.truncated = size, rec.full
            db.commit()
            _rec_queue(db, r)
    finally:
        db.close()


def _rec_queue(db, r):
    """[개선·매뉴얼 요청]을 눌렀는데 아직 분석 요청이 안 된 기록이면(누를 때 실패 등) 접속이 끝날 때 다시 요청
    — 실패해도 접속 마무리는 계속(로그만). 누를 때 이미 요청했으면(대기·분석 중·결과 있음) 그대로 둔다."""
    if r.ask != "요청" or sshrec.ana_state(r.log_id)["state"]:
        return
    try:
        why = sshrec.queue_for(db, r)
    except Exception:
        logging.getLogger("uvicorn.error").exception("작업 분석 요청 실패 [%s]", r.log_id)
    else:
        if why:
            logging.getLogger("uvicorn.error").warning("작업 분석 요청 안 됨 [%s]: %s", r.log_id, why)


def _rec_ask(log_id: str) -> str:
    """[개선·매뉴얼 요청] — 창을 닫지 않아도 누른 순간까지의 기록으로 바로 분석을 요청한다(기록 파일은 줄마다 바로 써서
    거기까지 온전함, 요청 파일에 그때의 명령·결과를 담음 → 그 뒤에 친 명령은 안 들어감). → '' 또는 안 된 이유."""
    db = database.SessionLocal()
    try:
        r = db.query(SshRecord).filter(SshRecord.log_id == log_id).first()
        if not r:
            return "작업 기록을 찾을 수 없습니다"
        if sshrec.ana_state(log_id)["state"] in ("대기", "분석 중"):
            return "이미 분석을 기다리거나 분석 중입니다"
        import sshverify      # 확인(4단계) 중에 다시 요청하면 queue_for(mode='all') 가 분석·개선안·확인 결과를 지웠음 (lab.analyze_record 와 같은 규칙)
        if sshverify.busy(log_id):
            return "테스트 VM 확인이 진행 중입니다 — 끝난 뒤 다시 요청해 주세요"
        r.ask, r.asked_at = "요청", _now()
        db.commit()
        try:
            return sshrec.queue_for(db, r)
        except Exception:
            logging.getLogger("uvicorn.error").exception("작업 분석 요청 실패 [%s]", log_id)
            return "분석 요청에 실패했습니다 — 창을 닫으면 다시 요청합니다"
    finally:
        db.close()


def close_stale_logs():
    """서비스가 내려가며 닫지 못한 기록 정리 (app.py 시작 시 호출).
    SSH 작업 기록도 마무리한다 — 재시작 때는 _rec_end 가 돌지 못해 크기가 0 으로 남고, [개선·매뉴얼 요청]을 눌러 둔
    접속의 분석이 시작되지 않았음. 기록 파일은 줄마다 바로 써서 거기까지는 온전하다."""
    db = database.SessionLocal()
    try:
        logs = db.query(LabAccessLog).filter(LabAccessLog.result == "접속 중").all()
        for log in logs:
            log.ended_at = log.ended_at or _now()
            log.result = "종료 (서비스 재시작)"
        db.commit()
        recs = db.query(SshRecord).filter(SshRecord.log_id.in_([x.id for x in logs])).all() if logs else []
        for r in recs:
            try:
                r.size = os.path.getsize(sshrec.abs_path(r.path))
            except (OSError, ValueError):
                continue                                   # 기록 파일이 없음 — 분석할 것도 없음
            r.truncated = r.size >= sshrec.MAX_BYTES
            db.commit()
            if not sshrec.ana_state(r.log_id)["state"]:
                _rec_queue(db, r)
    finally:
        db.close()


async def _refuse(ws: WebSocket, msg: str, guac: bool = False):
    """연결은 받아 준 뒤 사유를 알리고 닫는다 (브라우저는 거절된 WebSocket 의 사유를 읽지 못한다)."""
    await ws.accept(subprotocol="guacamole" if guac else None)
    try:
        if guac:
            await ws.send_text(_ins("error", msg, "769"))
        else:
            await ws.send_text(json.dumps({"t": "error", "msg": msg}, ensure_ascii=False))
        await ws.close()
    except Exception:
        pass


async def _remote_os(conn) -> str:
    """접속한 서버의 OS 이름(uname -s). 명령 실행을 막은 장비(스위치 등)·시간 초과는 '' — 터미널은 그대로 연다."""
    try:
        r = await asyncio.wait_for(conn.run("uname -s", check=False), 5)
        out = r.stdout if isinstance(r.stdout, str) else (r.stdout or b"").decode("utf-8", "replace")
        return out.strip().split("\n")[0][:20]
    except Exception:                           # noqa: BLE001
        return ""


def _ssh_error(e: Exception) -> str:
    if isinstance(e, asyncssh.PermissionDenied):
        return "로그인 거부 (계정·비밀번호 확인)"
    if isinstance(e, (asyncio.TimeoutError, TimeoutError)):
        return "응답 없음 (시간 초과)"
    if isinstance(e, asyncssh.ConnectionLost):
        return "로그인 도중 서버가 연결을 끊음 (계정 잠김·접속 제한 가능)"
    if isinstance(e, ConnectionRefusedError):
        return "연결 거부 (SSH 포트가 닫혀 있음)"
    if isinstance(e, OSError):
        return f"연결 실패 ({e.strerror or e})"
    return f"연결 실패 ({type(e).__name__}: {e})"


def _erase_char(os_name: str) -> int:
    """접속할 때 맞출 지우기 키. 브라우저 터미널의 백스페이스는 보통 DEL(0x7f)을 보내므로 DEL 로 맞춘다
    (PuTTY·OpenSSH 와 같은 방식). AIX 는 terminfo(xterm-256color 포함)의 백스페이스(kbs)가 ^H 라
    DEL 이면 smitty 등 curses 화면에서 지워지지 않는다 → ^H 로 맞추고 브라우저도 ^H 를 보낸다(remote.html)."""
    return 0x08 if os_name == "AIX" else 0x7f


# ── SSH ────────────────────────────────────────────────────────
@router.websocket("/api/remote/{conn_id}/ssh")
async def ssh_ws(ws: WebSocket, conn_id: str, cols: int = 120, rows: int = 32, accept: str = ""):
    """accept = 화면에서 받아들이기로 한 새 서버 키 지문 (서버 키가 바뀌었다는 안내 뒤 [새 키로 접속])."""
    info, err = await asyncio.to_thread(_prepare, ws, conn_id, "SSH")
    if not info:
        return await _refuse(ws, err)
    await ws.accept()
    cols, rows = max(20, min(cols, 500)), max(5, min(rows, 200))
    result = "정상 종료"
    conn = None
    ft_token = ""
    rec = None                  # 작업 기록 (테스트 VM 만, sshrec)
    try:
        trust = await asyncio.to_thread(sshtrust.Trust, info["addr"], info["port"], False, accept)
        try:
            # 연결(포트 응답)은 짧게, 로그인은 넉넉히 기다린다 — 비밀번호가 틀리면 일부러 20초쯤 끄는 장비(vCenter 등)가 있어
            # 한꺼번에 짧게 끊으면 '로그인 거부'가 '응답 없음'으로 잘못 보인다.
            # 접속은 _prepare 가 검사한 IP 로, 서버 키는 처음 저장한 것과 같아야 로그인한다(sshtrust).
            conn = await asyncio.wait_for(asyncssh.connect(
                info["addr"], port=info["port"], username=info["username"], password=info["password"],
                client_keys=None, agent_path=None, config=None,
                connect_timeout=CONNECT_TIMEOUT, login_timeout=LOGIN_TIMEOUT,
                keepalive_interval=30, **trust.kwargs(), **_LEGACY), CONNECT_TIMEOUT + LOGIN_TIMEOUT + 5)
            if trust.replaced:
                await asyncio.to_thread(_log_key_change, info, trust)
            # AIX 는 smitty 가 명령 실행 중에 대체 화면에서 나와(rmcup) 결과를 찍으므로, xterm.js 가 대체 화면을 쓰면
            # 예전 셸 화면 위에 덮어써져 엉망이 된다 → 브라우저에 OS 를 알려 AIX 면 대체 화면 전환을 무시하게 한다.
            os_name = await _remote_os(conn)
            proc = await conn.create_process(term_type="xterm-256color", term_size=(cols, rows),
                                             term_modes={asyncssh.PTY_VERASE: _erase_char(os_name)},
                                             encoding=None, stderr=asyncssh.STDOUT)
        except Exception as e:
            if isinstance(e, asyncssh.HostKeyNotVerifiable) and trust.changed():
                result = "실패: 서버 키가 저장된 것과 다름 (" + sshtrust.fingerprint(trust.seen) + ")"
                await ws.send_text(json.dumps({"t": "error", "msg": trust.message(),
                                               "hostkey": sshtrust.fingerprint(trust.seen)}, ensure_ascii=False))
                return
            result = "실패: " + _ssh_error(e)
            await ws.send_text(json.dumps({"t": "error", "msg": _ssh_error(e)}, ensure_ascii=False))
            return
        state = {"last": time.monotonic(), "kick": ""}
        ft_token = secrets.token_urlsafe(24)
        _FT[ft_token] = {"conn": conn, "sftp": None, "sid": info["sid"], "eng": info["eng"], "state": state,
                         "server": info["server"], "username": info["username"], "host": f"{info['host']}:{info['port']}",
                         "lock": asyncio.Lock()}
        rec_err = ""
        if info["vm_id"]:
            rec, rec_err = await asyncio.to_thread(_rec_start, info, cols, rows)
        await ws.send_text(json.dumps({"t": "ready", "os": os_name, "ft": ft_token,
                                       "rec": bool(rec), "rec_err": rec_err}, ensure_ascii=False))

        async def pump_out():
            while True:
                data = await proc.stdout.read(65536)
                if not data:
                    return
                if rec:
                    rec.out(data)
                await ws.send_bytes(data)

        async def pump_in():
            while True:
                m = json.loads(await ws.receive_text())
                if m.get("t") == "i":
                    state["last"] = time.monotonic()
                    data = str(m.get("d", "")).encode("utf-8")
                    if rec:
                        rec.inp(data)
                    # 긴 붙여넣기를 한꺼번에 보내면 AIX 등은 터미널 입력 버퍼가 넘쳐 뒷부분을 버린다.
                    # 조금씩 나눠 사이를 두고 보낸다 (키 입력처럼 짧은 것은 그대로 바로 보냄).
                    for k in range(0, len(data), PASTE_CHUNK):
                        if k:
                            await asyncio.sleep(PASTE_GAP)
                        proc.stdin.write(data[k:k + PASTE_CHUNK])
                elif m.get("t") == "r":
                    c, r = max(20, min(int(m["c"]), 500)), max(5, min(int(m["r"]), 200))
                    proc.change_terminal_size(c, r)
                    if rec:
                        rec.resize(c, r)
                elif m.get("t") == "ask" and rec:     # [개선·매뉴얼 요청] — 바로 분석 시작(누른 순간까지)
                    why = await asyncio.to_thread(_rec_ask, info["log_id"])
                    await ws.send_text(json.dumps({"t": "ask", "on": not why, "msg": why}, ensure_ascii=False))

        watcher = asyncio.create_task(_watch(info["sid"], state))
        tasks = [asyncio.create_task(pump_out()), asyncio.create_task(pump_in()), watcher]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for t in done:
            e = t.exception()
            if t is watcher and not e:
                result = t.result()
            elif e and not isinstance(e, WebSocketDisconnect):
                result = f"종료 ({type(e).__name__})"
        try:
            await ws.send_text(json.dumps({"t": "kicked", "msg": state["kick"]} if state["kick"] else {"t": "closed"},
                                          ensure_ascii=False))
        except Exception:
            pass
    finally:
        ft = _FT.pop(ft_token, None) if ft_token else None
        if ft and ft["sftp"]:
            ft["sftp"].exit()
        if conn:
            conn.close()
        await asyncio.to_thread(_finish, info["log_id"], result)
        if rec:                                  # _finish 뒤 — 분석 요청에 끝난 시각이 들어가게
            await asyncio.to_thread(_rec_end, info["log_id"], rec)
        try:
            await ws.close()
        except Exception:
            pass


# ── 파일 주고받기 (SFTP — 열려 있는 SSH 터미널의 연결을 같이 씀) ──────────────
_FT = {}                    # 토큰 → {conn, sftp, sid, eng, state, server, username, host, lock}
FT_MAX_UP = 20 * 1024 ** 3      # 올리기 한도 20GB (nginx location /api/remote/ft/ 의 client_max_body_size 20G 와 같게)
FT_MAX_LIST = 2000              # 폴더 목록 최대 줄 수
FT_CHUNK = 256 * 1024


def _ft_entry(request: Request, token: str, write: bool = False) -> dict:
    """토큰의 터미널 연결. 세션 쿠키가 그 터미널을 연 세션과 같아야 하고, 쓰기 요청은 Origin 도 같아야 한다."""
    ft = _FT.get(token)
    if not ft:
        raise HTTPException(404, "터미널 연결이 끊겼습니다. 터미널을 다시 연결한 뒤 해주세요")
    if request.cookies.get("session_id") != ft["sid"]:
        raise HTTPException(403, "이 터미널을 연 로그인이 아닙니다")
    origin = request.headers.get("origin")
    if write and origin and urlparse(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "허용되지 않은 접근입니다")
    ft["state"]["last"] = time.monotonic()          # 파일 작업도 '입력'으로 친다 (30분 무입력 끊김)
    return ft


async def _ft_sftp(ft: dict):
    if ft["sftp"] is None:
        async with ft["lock"]:
            if ft["sftp"] is None:
                try:
                    ft["sftp"] = await asyncio.wait_for(ft["conn"].start_sftp_client(), 15)
                except Exception as e:              # noqa: BLE001
                    raise HTTPException(400, f"이 서버는 파일 주고받기(SFTP)를 쓸 수 없습니다 ({type(e).__name__}: {e})")
    return ft["sftp"]


def _ft_error(e: Exception, path: str) -> HTTPException:
    if isinstance(e, HTTPException):
        return e
    if isinstance(e, asyncssh.SFTPNoSuchFile):
        return HTTPException(404, f"없는 경로입니다: {path}")
    if isinstance(e, asyncssh.SFTPPermissionDenied):
        return HTTPException(403, f"권한이 없습니다: {path}")
    if isinstance(e, asyncssh.SFTPError):
        return HTTPException(400, f"{path}: {e.reason or e}")
    return HTTPException(400, f"{path}: {type(e).__name__} {e}")


def _ft_log(ft: dict, kind: str, path: str, result: str, client_ip: str):
    db = database.SessionLocal()
    try:
        db.add(LabAccessLog(id=str(uuid.uuid4()), engineer_id=ft["eng"], server_name=ft["server"], kind=kind,
                            target=path[:500], username=ft["username"], client_ip=client_ip, started_at=_now(),
                            ended_at=_now(), result=result[:200]))
        db.commit()
    finally:
        db.close()


def _req_ip(request: Request) -> str:
    fwd = request.headers.get("x-real-ip") or (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    return fwd or (request.client.host if request.client else "")


def _size_text(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return str(n)


@router.get("/api/remote/ft/{token}/list")
async def ft_list(token: str, request: Request, path: str = ""):
    """폴더 목록. path 가 비면 로그인한 계정의 홈 폴더. 폴더 먼저, 이름 순."""
    ft = _ft_entry(request, token)
    sftp = await _ft_sftp(ft)
    try:
        real = await sftp.realpath(path or ".")
        items = []
        async for e in sftp.scandir(real):
            if e.filename in (".", ".."):
                continue
            a = e.attrs
            is_link = a.type == asyncssh.FILEXFER_TYPE_SYMLINK or (a.permissions is not None and _stat.S_ISLNK(a.permissions))
            is_dir = a.type == asyncssh.FILEXFER_TYPE_DIRECTORY or (a.permissions is not None and _stat.S_ISDIR(a.permissions))
            if is_link:                                 # 링크는 가리키는 곳이 폴더인지 확인
                try:
                    t = await sftp.stat(posixpath.join(real, e.filename))
                    is_dir = t.type == asyncssh.FILEXFER_TYPE_DIRECTORY or (t.permissions is not None and _stat.S_ISDIR(t.permissions))
                except (asyncssh.SFTPError, OSError):
                    pass
            items.append({"name": e.filename, "dir": bool(is_dir), "link": bool(is_link), "size": a.size or 0,
                          "mtime": datetime.fromtimestamp(a.mtime).strftime("%Y-%m-%d %H:%M") if a.mtime else ""})
            if len(items) >= FT_MAX_LIST:
                break
    except Exception as e:                          # noqa: BLE001
        raise _ft_error(e, path or "~")
    items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return {"path": real, "parent": posixpath.dirname(real.rstrip("/")) or "/" if real != "/" else "",
            "items": items, "more": len(items) >= FT_MAX_LIST}


@router.get("/api/remote/ft/{token}/download")
async def ft_download(token: str, path: str, request: Request):
    ft = _ft_entry(request, token)
    sftp = await _ft_sftp(ft)
    try:
        a = await sftp.stat(path)
        if a.type == asyncssh.FILEXFER_TYPE_DIRECTORY or (a.permissions is not None and _stat.S_ISDIR(a.permissions)):
            raise HTTPException(400, "폴더는 내려받을 수 없습니다 (tar 로 묶은 뒤 받으세요)")
        f = await sftp.open(path, "rb")
    except Exception as e:                          # noqa: BLE001
        raise _ft_error(e, path)
    size, ip = a.size or 0, _req_ip(request)

    async def body():
        # 받기를 누른 때의 크기(Content-Length)만큼만 보냄 — 받는 사이에 커지는 로그도 그 시점까지는 온전히.
        # 기록은 다 보낸 뒤(끊기면 '중단 · 보낸 양 / 전체').
        sent, whole = 0, False
        try:
            while True:
                want = FT_CHUNK if not size else min(FT_CHUNK, size - sent)
                if want <= 0:
                    whole = True
                    return
                chunk = await f.read(want)
                if not chunk:
                    whole = not size or sent >= size
                    return
                sent += len(chunk)
                ft["state"]["last"] = time.monotonic()
                yield chunk
        finally:
            await f.close()
            res = _size_text(sent) if whole else f"중단 · {_size_text(sent)} / {_size_text(size)}"
            try:
                await asyncio.to_thread(_ft_log, ft, "파일 받기", path, res, ip)
            except BaseException:                   # noqa: BLE001  연결이 끊겨 취소된 경우 기록만 못 함
                pass

    name = posixpath.basename(path) or "download"
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "Cache-Control": "no-store"}
    if size:
        headers["Content-Length"] = str(size)
    return StreamingResponse(body(), media_type="application/octet-stream", headers=headers)


class _KeepTmp(Exception):
    """원래 파일을 지운 뒤 이름 바꾸기가 실패함 — 임시 파일이 유일한 사본이라 지우지 않는다."""


async def _ft_replace(sftp, tmp: str, target: str, overwrite: bool):
    """다 받은 임시 파일을 target 으로. 덮어쓰기는 가능하면 한 번에 바꿔치기(posix-rename — OpenSSH 확장)라
    중간에 끊겨도 원래 파일이나 새 파일 중 하나는 남는다. 확장이 없는 서버만 '지우고 → 이름 바꾸기'(실패하면 임시 파일을 남김)."""
    if not (overwrite and await sftp.exists(target)):
        await sftp.rename(tmp, target)
        return
    try:
        await sftp.posix_rename(tmp, target)
        return
    except asyncssh.SFTPOpUnsupported:
        pass
    await sftp.remove(target)
    try:
        await sftp.rename(tmp, target)
    except Exception as e:                          # noqa: BLE001
        raise _KeepTmp(f"원래 파일을 지운 뒤 새 파일 이름을 바꾸지 못했습니다 — 올린 내용은 {tmp} 에 남아 있습니다 ({e})")


@router.post("/api/remote/ft/{token}/upload")
async def ft_upload(token: str, request: Request, dir: str, name: str, overwrite: bool = False):
    """요청 본문(파일 그대로)을 dir/name 에 올린다. 임시 이름으로 다 받은 뒤 바꿔 끊겨도 반쪽 파일이 남지 않게.
    같은 이름이 있으면 overwrite 일 때만 바꿈(아니면 409)."""
    ft = _ft_entry(request, token, write=True)
    name = (name or "").strip()
    if not name or name in (".", "..") or "/" in name or "\x00" in name or len(name) > 255:
        raise HTTPException(400, "파일 이름이 올바르지 않습니다")
    size = int(request.headers.get("content-length") or 0)
    if size > FT_MAX_UP:
        raise HTTPException(413, f"한 번에 {FT_MAX_UP // 1024 ** 3}GB 까지 올릴 수 있습니다")
    sftp = await _ft_sftp(ft)
    target = posixpath.join(dir or ".", name)
    tmp = posixpath.join(dir or ".", f".{name}.se-portal-{secrets.token_hex(4)}")
    old = None                                      # 덮어쓸 원래 파일의 권한·소유자 (새 파일에 옮김)
    try:
        if await sftp.exists(target):
            if not overwrite:
                raise HTTPException(409, f"'{name}' 이(가) 이미 있습니다")
            if await sftp.isdir(target):
                raise HTTPException(400, f"'{name}' 은(는) 폴더입니다")
            if await sftp.islink(target):           # 링크는 두고 가리키는 파일을 바꿈 (scp 와 같게)
                target = await sftp.realpath(target)
                tmp = posixpath.join(posixpath.dirname(target), f".{name}.se-portal-{secrets.token_hex(4)}")
            old = await sftp.stat(target)
        got = 0
        async with sftp.open(tmp, "wb") as f:
            async for chunk in request.stream():
                got += len(chunk)
                if got > FT_MAX_UP:
                    raise HTTPException(413, f"한 번에 {FT_MAX_UP // 1024 ** 3}GB 까지 올릴 수 있습니다")
                await f.write(chunk)
                ft["state"]["last"] = time.monotonic()
        if old is not None:
            # 소유자 먼저, 권한은 나중 — 리눅스는 chown 할 때 setuid/setgid 비트를 지우므로 순서가 반대면 그 비트가 빠졌음
            if old.uid is not None and old.gid is not None:
                try:
                    await sftp.chown(tmp, old.uid, old.gid)
                except Exception:                   # noqa: BLE001  root 가 아니면 남의 소유로는 못 바꿈 — 권한만 유지
                    pass
            if old.permissions is not None:
                await sftp.chmod(tmp, old.permissions & 0o7777)
        await _ft_replace(sftp, tmp, target, overwrite)
    except Exception as e:                          # noqa: BLE001
        if not isinstance(e, _KeepTmp):             # 원래 파일이 이미 없어졌으면 올린 임시 파일은 남김(내용을 건질 수 있게)
            try:
                if await sftp.exists(tmp):
                    await sftp.remove(tmp)
            except Exception:                       # noqa: BLE001
                pass
        if getattr(e, "status_code", 0) != 409:     # 같은 이름 확인은 기록하지 않음 (덮어쓸지 묻고 다시 옴)
            await asyncio.to_thread(_ft_log, ft, "파일 올리기", target, f"실패: {getattr(e, 'detail', e)}"[:200], _req_ip(request))
        raise _ft_error(e, target)
    await asyncio.to_thread(_ft_log, ft, "파일 올리기", target, _size_text(got), _req_ip(request))
    return {"ok": True, "path": target, "size": got}


# ── RDP (guacd) ────────────────────────────────────────────────
def _ins(*elements) -> str:
    """Guacamole 명령 한 줄: '길이.값,길이.값;' (길이는 글자 수)."""
    return ",".join(f"{len(str(e))}.{e}" for e in elements) + ";"


_GUAC_CODES = {"769": "로그인 거부 (계정·비밀번호 확인)", "771": "원격 접속 권한 없음", "519": "서버에 닿지 않음",
               "514": "응답 없음 (시간 초과)", "521": "같은 계정의 다른 접속으로 끊김", "522": "서버가 세션을 종료함"}


def _guac_error(ins: str) -> str:
    """'5.error,<길이>.<메시지>,<길이>.<코드>;' 에서 기록용 사유를 뽑는다."""
    parts, i = [], 0
    try:
        while i < len(ins) and len(parts) < 3:
            dot = ins.index(".", i)
            j = dot + 1 + int(ins[i:dot])
            parts.append(ins[dot + 1:j])
            i = j + 1
    except ValueError:
        pass
    msg = parts[1] if len(parts) > 1 else ""
    code = parts[2] if len(parts) > 2 else ""
    return _GUAC_CODES.get(code) or (f"{msg} [{code}]" if msg else f"오류 [{code}]")


class _InsReader:
    """guacd 에서 오는 바이트를 '완성된 명령' 단위 문자열로 잘라 준다 (브라우저는 잘린 명령을 못 읽는다)."""

    def __init__(self, reader: asyncio.StreamReader):
        self.reader = reader
        self.buf = ""
        import codecs
        self.dec = codecs.getincrementaldecoder("utf-8")()

    def _complete_end(self) -> int:
        """buf 안에서 마지막으로 완성된 명령의 끝 위치(없으면 0)."""
        i, end, n = 0, 0, len(self.buf)
        while i < n:
            dot = self.buf.find(".", i)
            if dot < 0:
                break
            j = dot + 1 + int(self.buf[i:dot])
            if j >= n:
                break
            if self.buf[j] == ";":
                end = j + 1
            i = j + 1
        return end

    async def read(self) -> str:
        """완성된 명령 1개 이상을 이어 붙인 문자열. 연결이 끊기면 ''."""
        while True:
            end = self._complete_end()
            if end:
                out, self.buf = self.buf[:end], self.buf[end:]
                return out
            data = await self.reader.read(65536)
            if not data:
                return ""
            self.buf += self.dec.decode(data)

    async def read_one(self) -> list:
        """명령 1개를 [opcode, 인자...] 로."""
        while True:
            i, parts, n = 0, [], len(self.buf)
            while i < n:
                dot = self.buf.find(".", i)
                if dot < 0:
                    break
                j = dot + 1 + int(self.buf[i:dot])
                if j >= n:
                    break
                parts.append(self.buf[dot + 1:j])
                if self.buf[j] == ";":
                    self.buf = self.buf[j + 1:]
                    return parts
                i = j + 1
            data = await self.reader.read(65536)
            if not data:
                return []
            self.buf += self.dec.decode(data)


def _rdp_args(names: list, info: dict, w: int, h: int, dpi: int) -> list:
    vals = {
        "hostname": info.get("addr") or info["host"], "port": str(info["port"]),     # _prepare 가 검사한 IP 로
        "username": info["username"], "password": info["password"],
        "width": str(w), "height": str(h), "dpi": str(dpi),
        "security": "any", "ignore-cert": "true",
        "resize-method": "display-update",
        "disable-audio": "true",            # 소리는 끈다 (서버 부하·대역폭)
        "color-depth": "16",
        "enable-font-smoothing": "true",
    }
    domain = ""
    user = info["username"]
    if "\\" in user:                        # DOMAIN\user 형태
        domain, user = user.split("\\", 1)
        vals["username"], vals["domain"] = user, domain
    return [n if n.startswith("VERSION_") else vals.get(n, "") for n in names]


@router.websocket("/api/remote/{conn_id}/rdp")
async def rdp_ws(ws: WebSocket, conn_id: str, w: int = 1280, h: int = 720, dpi: int = 96):
    info, err = await asyncio.to_thread(_prepare, ws, conn_id, "RDP")
    if not info:
        return await _refuse(ws, err, guac=True)
    await ws.accept(subprotocol="guacamole")
    w, h, dpi = max(640, min(w, 3840)), max(480, min(h, 2160)), max(72, min(dpi, 192))
    result = "정상 종료"
    writer = None
    try:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(GUACD_HOST, GUACD_PORT), 5)
        except Exception:
            result = "실패: guacd 서비스에 연결할 수 없음"
            await ws.send_text(_ins("error", "원격 화면 엔진(guacd)에 연결할 수 없습니다. 서버에서 systemctl status guacd 를 확인해주세요", "512"))
            return
        ins = _InsReader(reader)
        writer.write(_ins("select", "rdp").encode())
        args = await asyncio.wait_for(ins.read_one(), 10)
        if not args or args[0] != "args":
            result = "실패: guacd 응답 이상"
            await ws.send_text(_ins("error", "원격 화면 엔진(guacd) 응답이 올바르지 않습니다", "512"))
            return
        writer.write((_ins("size", w, h, dpi) + _ins("audio") + _ins("video")
                      + _ins("image", "image/png", "image/jpeg", "image/webp")
                      + _ins("connect", *_rdp_args(args[1:], info, w, h, dpi))).encode("utf-8"))
        await writer.drain()
        await ws.send_text(_ins("", str(uuid.uuid4())))      # 터널 식별자 (브라우저 라이브러리가 기다림)

        state = {"error": "", "last": time.monotonic(), "kick": ""}

        async def pump_out():
            while True:
                chunk = await ins.read()
                if not chunk:
                    return
                if not state["error"] and "5.error," in chunk:
                    state["error"] = _guac_error(chunk[chunk.find("5.error,"):])
                await ws.send_text(chunk)

        async def pump_in():
            while True:
                msg = await ws.receive_text()
                if msg.startswith("0.,"):                     # 터널 내부 명령(ping)은 그대로 돌려준다
                    await ws.send_text(msg)
                    continue
                if "3.key," in msg or "5.mouse," in msg:      # 화면 갱신 응답(sync)은 입력으로 치지 않는다
                    state["last"] = time.monotonic()
                writer.write(msg.encode("utf-8"))
                await writer.drain()

        watcher = asyncio.create_task(_watch(info["sid"], state))
        tasks = [asyncio.create_task(pump_out()), asyncio.create_task(pump_in()), watcher]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for t in done:
            e = t.exception()
            if t is watcher and not e:
                result = t.result()
            elif e and not isinstance(e, WebSocketDisconnect):
                result = f"종료 ({type(e).__name__})"
        if state["error"]:
            result = "실패: " + state["error"]
        elif state["kick"]:
            try:
                await ws.send_text(_ins("error", state["kick"], "522"))
            except Exception:
                pass
    finally:
        if writer:
            try:
                writer.write(_ins("disconnect").encode())
                writer.close()
            except Exception:
                pass
        await asyncio.to_thread(_finish, info["log_id"], result)
        try:
            await ws.close()
        except Exception:
            pass
