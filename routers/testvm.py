"""테스트 VM 자동 생성 (사내 테스트서버 > '테스트 VM' 탭, 나중에 슬랙 봇도 같은 함수를 부른다).

흐름: 요청(request_vm) → test_vms 한 줄(상태 '만드는 중', 단계 'clone') → app.py 의 _testvm_loop 가 tick() 으로
단계를 하나씩 진행(복제 → 설정·디스크·시작 → 부팅 후 SSH/RDP 포트 열림) → '사용 중' + 사내 테스트서버 목록에 자동 등록.
삭제는 '삭제 중'으로 표시만 하고 tick() 이 끄고 지운다. 진행 상태가 DB 에 있으므로 포털이 재시작돼도 이어서 처리한다.

안전장치 (포털 VM 도 같은 Proxmox 클러스터에 있음 — 기획서 12-6):
  ① 전용 토큰은 풀 testvm 안만 보고 지울 수 있다(Proxmox 가 막음)
  ② VMID 는 설정 범위(7000~7999) 안만 ③ 지울 때 풀·이름·태그 se-portal·범위를 모두 다시 확인 ④ test_vms 기록이 있는 것만
비밀번호는 VM 마다 새로 만들어 secure_store 로 암호화, 화면 '비밀번호 보기'(기록 남음)로만 돌려준다.
"""
import copy
import ipaddress
import json
import re
import secrets
import socket
import string
import subprocess
import threading
import uuid
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

import secure_store
from database import (Engineer, LabAccessLog, LabAccount, LabConn, LabServer, SessionLocal, TestVM,
                      TestVMSettings, get_db)
from routers.auth import get_current_user, require_admin
from vmplat import proxmox

router = APIRouter(prefix="/api/engineers/{eng_id}/testvms", tags=["testvm"])

ACTIVE = ("만드는 중", "사용 중", "삭제 중")        # 한도·IP·이름을 차지하는 상태
LAB_GROUP = "테스트 VM"
TAG = "se-portal"
STEP_NAMES = {"clone": "복제 준비", "cloning": "복제 중", "starting": "켜는 중", "booting": "부팅 중 · 접속 대기",
              "stopping": "끄는 중", "destroying": "지우는 중", "": ""}
STEP_LIMIT_MIN = {"clone": 5, "cloning": 10, "starting": 5, "stopping": 5, "destroying": 10}   # booting 은 OS 별 boot_min
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,18}[a-z0-9]$|^[a-z0-9]$")

DEFAULTS = {
    "enabled": True,
    "proxmox": {"url": "https://10.10.10.101:8006", "account_id": "", "node": "pve01", "pool": "testvm",
                "vmid_min": 7000, "vmid_max": 7999, "cert": ""},
    "net": {"ip_from": "10.10.10.70", "ip_to": "10.10.10.90", "prefix": 24, "gateway": "10.10.10.200", "dns": "8.8.8.8"},
    "os": [
        {"key": "rocky9", "name": "Rocky Linux 9", "template": 9001, "user": "rocky", "conn": "SSH", "boot_min": 10, "min_size": "", "enabled": True},
        {"key": "ubuntu24", "name": "Ubuntu 24.04", "template": 9002, "user": "ubuntu", "conn": "SSH", "boot_min": 10, "min_size": "", "enabled": True},
        {"key": "win2022", "name": "Windows Server 2022", "template": 9003, "user": "Administrator", "conn": "RDP", "boot_min": 25, "min_size": "medium", "enabled": False},
    ],
    "sizes": [
        {"key": "small", "name": "small", "cores": 2, "mem_gb": 4, "disk_gb": 40},
        {"key": "medium", "name": "medium", "cores": 4, "mem_gb": 8, "disk_gb": 80},
    ],
    "days": 14, "extend_days": 7, "extend_max": 2,
    "per_user": 3, "total": 10, "win_per_user": 1,
}


# ── 설정 ─────────────────────────────────────────
def load_settings(db: Session) -> dict:
    row = db.get(TestVMSettings, "main")
    cur = json.loads(row.data) if row and row.data else {}
    out = copy.deepcopy(DEFAULTS)
    for k, v in cur.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def save_settings(db: Session, data: dict):
    row = db.get(TestVMSettings, "main") or TestVMSettings(id="main")
    row.data = json.dumps(data, ensure_ascii=False)
    db.merge(row)
    db.commit()


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _ago_min(ts: str) -> float:
    try:
        return (datetime.now() - datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")).total_seconds() / 60
    except ValueError:
        return 0


def _os(cfg: dict, key: str) -> Optional[dict]:
    return next((o for o in cfg["os"] if o["key"] == key), None)


def _size(cfg: dict, key: str) -> Optional[dict]:
    return next((s for s in cfg["sizes"] if s["key"] == key), None)


def configured(cfg: dict) -> bool:
    p = cfg["proxmox"]
    return bool(cfg.get("enabled") and p.get("account_id") and p.get("cert") and p.get("url"))


def platform(db: Session, cfg: dict) -> proxmox.Proxmox:
    """설정의 Proxmox 연결 (토큰은 사내 테스트서버 계정에 암호화 저장된 것)."""
    p = cfg["proxmox"]
    acc = db.get(LabAccount, p.get("account_id") or "")
    if not acc or "!" not in (acc.username or ""):
        raise proxmox.PveError("Proxmox API 토큰 계정이 설정되지 않았습니다 (관리자 설정)")
    return proxmox.Proxmox(p["url"], acc.username, secure_store.decrypt(acc.password), p.get("cert", ""))


# ── IP ───────────────────────────────────────────
def _ip_list(cfg: dict):
    n = cfg["net"]
    a, b = ipaddress.ip_address(n["ip_from"]), ipaddress.ip_address(n["ip_to"])
    return [str(ipaddress.ip_address(i)) for i in range(int(a), int(b) + 1)]


def ip_alive(ip: str) -> bool:
    """ping 또는 ARP 에 응답하면 누가 쓰는 IP (사람이 손으로 쓴 IP 와 충돌 방지). 테스트에서 바꿔 끼운다."""
    try:
        if subprocess.run(["ping", "-c1", "-W1", ip], capture_output=True, timeout=5).returncode == 0:
            return True
        out = subprocess.run(["ip", "neigh", "show", ip], capture_output=True, text=True, timeout=5).stdout
        return "lladdr" in out and not any(w in out for w in ("FAILED", "INCOMPLETE"))
    except Exception:
        return True                    # 확인 못 하면 쓰지 않는다


def port_open(ip: str, port: int) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=2):
            return True
    except OSError:
        return False


def login_ok(ip: str, user: str, pw: str) -> bool:
    """SSH 비밀번호 로그인이 실제로 되는지 (포털 웹 SSH 가 비밀번호로 접속하므로 '사용 중' 판단에 씀). 테스트에서 바꿔 끼운다."""
    import asyncio
    import asyncssh

    async def _try():
        async with asyncssh.connect(ip, username=user, password=pw, known_hosts=None, connect_timeout=8,
                                    client_keys=None, agent_path=None):
            return True
    try:
        return asyncio.run(asyncio.wait_for(_try(), 12))
    except Exception:
        return False


def _pick_ip(db: Session, cfg: dict) -> str:
    used = {v.ip for v in db.query(TestVM).filter(TestVM.status.in_(ACTIVE)).all() if v.ip}
    for ip in _ip_list(cfg):
        if ip not in used and not ip_alive(ip):
            return ip
    raise HTTPException(400, "남은 IP 가 없습니다 (테스트 VM IP 범위를 모두 쓰는 중이거나 다른 장비가 응답함)")


def _password() -> str:
    """Windows 복잡성 규칙(대·소문자·숫자·기호)을 늘 만족하는 16자."""
    pools = [string.ascii_uppercase, string.ascii_lowercase, string.digits, "#%+=@"]
    allc = "".join(pools)
    pw = [secrets.choice(p) for p in pools] + [secrets.choice(allc) for _ in range(12)]
    secrets.SystemRandom().shuffle(pw)
    return "".join(pw)


# ── 규칙 (포털·슬랙 공통) ─────────────────────────
def request_vm(db: Session, eng_id: str, name: str, os_key: str, size: str, memo: str = "", via: str = "포털") -> TestVM:
    cfg = load_settings(db)
    if not configured(cfg):
        raise HTTPException(400, "테스트 VM 기능이 아직 설정되지 않았습니다 (관리자 설정)")
    o = _os(cfg, os_key)
    if not o or not o.get("enabled"):
        raise HTTPException(400, "고를 수 없는 OS 입니다")
    sz = _size(cfg, size)
    if not sz:
        raise HTTPException(400, "고를 수 없는 크기입니다")
    keys = [s["key"] for s in cfg["sizes"]]
    if o.get("min_size") in keys and keys.index(size) < keys.index(o["min_size"]):
        raise HTTPException(400, f"{o['name']} 은(는) {o['min_size']} 이상만 고를 수 있습니다")
    name = (name or "").strip().lower()
    if name.startswith("t-"):
        name = name[2:]
    if not NAME_RE.match(name):
        raise HTTPException(400, "이름은 영문 소문자·숫자·하이픈 1~20자 (하이픈으로 시작·끝 불가)")
    full = "t-" + name
    active = db.query(TestVM).filter(TestVM.status.in_(ACTIVE)).all()
    if any(v.name == full for v in active):
        raise HTTPException(400, f"'{full}' 은(는) 이미 있는 이름입니다")
    mine = [v for v in active if v.engineer_id == eng_id]
    if len(mine) >= cfg["per_user"]:
        raise HTTPException(400, f"한 사람당 {cfg['per_user']}대까지입니다 — 다 쓴 VM 을 지운 뒤 만드세요")
    if o.get("conn") == "RDP" and sum(1 for v in mine if v.conn == "RDP") >= cfg["win_per_user"]:
        raise HTTPException(400, f"Windows 는 한 사람당 {cfg['win_per_user']}대까지입니다")
    if len(active) >= cfg["total"]:
        raise HTTPException(400, f"전체 테스트 VM 이 {cfg['total']}대로 가득 찼습니다")
    ip = _pick_ip(db, cfg)
    tv = TestVM(id=str(uuid.uuid4()), engineer_id=eng_id, name=full, os_key=o["key"], os_name=o["name"], size=sz["key"],
                platform="proxmox", ip=ip, username=o["user"], password=secure_store.encrypt(_password()),
                conn=o.get("conn") or "SSH", status="만드는 중", step="clone", via=via, memo=(memo or "").strip()[:300],
                created_at=_now(), step_at=_now(), extend_count=0,
                expires_at=(date.today() + timedelta(days=int(cfg["days"]))).isoformat())
    db.add(tv)
    _log(db, eng_id, "VM 생성 요청", tv)
    db.commit()
    return tv


def extend_vm(db: Session, tv: TestVM) -> TestVM:
    cfg = load_settings(db)
    if tv.status != "사용 중":
        raise HTTPException(400, "사용 중인 VM 만 연장할 수 있습니다")
    if (tv.extend_count or 0) >= cfg["extend_max"]:
        raise HTTPException(400, f"연장은 {cfg['extend_max']}번까지입니다 — 더 필요하면 새로 만드세요")
    base = max(date.fromisoformat(tv.expires_at), date.today()) if tv.expires_at else date.today()
    tv.expires_at = (base + timedelta(days=int(cfg["extend_days"]))).isoformat()
    tv.extend_count = (tv.extend_count or 0) + 1
    _log(db, tv.engineer_id, "VM 연장", tv, f"{tv.expires_at} 까지")
    db.commit()
    return tv


def delete_vm(db: Session, tv: TestVM, who: str = "") -> TestVM:
    if tv.status == "만드는 중":
        raise HTTPException(400, "만드는 중에는 지울 수 없습니다 — 끝난 뒤(또는 실패 뒤) 지우세요")
    if tv.status in ("삭제 중", "삭제됨"):
        return tv
    if not tv.ext_id:                       # 플랫폼에 만들어진 것이 없음 (실패 정리 끝)
        tv.status, tv.step, tv.deleted_at = "삭제됨", "", _now()
        _drop_lab(db, tv)
    else:
        tv.status, tv.step, tv.step_at = "삭제 중", "", _now()
    _log(db, tv.engineer_id, "VM 삭제", tv, who)
    db.commit()
    return tv


def _log(db: Session, eng_id: str, kind: str, tv: TestVM, result: str = ""):
    db.add(LabAccessLog(id=str(uuid.uuid4()), engineer_id=eng_id, server_name=tv.name, kind=kind,
                        target=tv.ip or "", username=tv.username or "", client_ip="", started_at=_now(), ended_at="",
                        result=result or f"{tv.os_name} · {tv.size}"))


# ── 사내 테스트서버 목록에 자동 등록 ───────────────
def _register_lab(db: Session, tv: TestVM):
    srv = LabServer(id=str(uuid.uuid4()), engineer_id=tv.engineer_id, group_name=LAB_GROUP, name=tv.name, os=tv.os_name,
                    address=tv.ip, memo=f"포털이 만든 테스트 VM · 기한 {tv.expires_at} (테스트 VM 탭에서 연장·삭제)", order_idx=0)
    acc = LabAccount(id=str(uuid.uuid4()), label="", username=tv.username, password=tv.password, order_idx=0)
    srv.accounts = [acc]
    srv.conns = [LabConn(id=str(uuid.uuid4()), kind=tv.conn, label="", host=tv.ip, port=None, account_id=acc.id, order_idx=0)]
    db.add(srv)
    tv.lab_server_id = srv.id


def _drop_lab(db: Session, tv: TestVM):
    if tv.lab_server_id:
        s = db.query(LabServer).filter(LabServer.id == tv.lab_server_id, LabServer.engineer_id == tv.engineer_id).first()
        if s:
            db.delete(s)
        tv.lab_server_id = ""


# ── 진행 (app.py _testvm_loop 가 몇 초마다) ───────────
_tick_lock = threading.Lock()


def has_work(db: Session) -> bool:
    return db.query(TestVM).filter(TestVM.status.in_(("만드는 중", "삭제 중"))).count() > 0


def tick(db: Session = None, pve=None):
    """진행 중인 VM 마다 한 단계씩. 한 VM 의 오류는 그 VM 만 실패로 두고 계속."""
    if not _tick_lock.acquire(blocking=False):
        return
    own = db is None
    db = db or SessionLocal()
    try:
        jobs = db.query(TestVM).filter(TestVM.status.in_(("만드는 중", "삭제 중"))).all()
        if not jobs:
            return
        cfg = load_settings(db)
        try:
            pve = pve or platform(db, cfg)
        except Exception as e:
            for tv in jobs:
                if _ago_min(tv.step_at) > 30:
                    _fail(db, tv, f"Proxmox 연결 안 됨: {e}")
            db.commit()
            return
        for tv in jobs:
            try:
                (_step_create if tv.status == "만드는 중" else _step_delete)(db, tv, cfg, pve)
            except proxmox.PveError as e:
                _fail(db, tv, str(e))
            except Exception as e:  # noqa: BLE001 — 한 VM 오류가 다른 VM 진행을 막지 않게
                _fail(db, tv, f"{type(e).__name__}: {e}")
            db.commit()
    finally:
        if own:
            db.close()
        _tick_lock.release()


def _set(tv: TestVM, step: str, task: str = ""):
    tv.step, tv.task, tv.step_at = step, task, _now()


def _fail(db: Session, tv: TestVM, msg: str):
    """만들기 실패 → 플랫폼에 만들어진 것이 있으면 지우러 감(끝나면 상태 '실패'). 삭제 실패 → '실패'로 멈춤(사람이 확인)."""
    if tv.status == "삭제 중":
        tv.status, tv.error = "실패", f"삭제 실패: {msg}"[:1000]
        _log(db, tv.engineer_id, "VM 삭제 실패", tv, msg[:200])
        return
    tv.error = msg[:1000]
    _log(db, tv.engineer_id, "VM 생성 실패", tv, msg[:200])
    if tv.ext_id:
        tv.status = "삭제 중"
        _set(tv, "")
    else:
        tv.status = "실패"
        _set(tv, "")


def _timed_out(tv: TestVM, cfg: dict) -> bool:
    if tv.step == "booting":
        o = _os(cfg, tv.os_key) or {}
        return _ago_min(tv.step_at) > int(o.get("boot_min") or 10)
    return _ago_min(tv.step_at) > STEP_LIMIT_MIN.get(tv.step, 10)


def _task_done(pve, tv: TestVM, what: str) -> bool:
    done, ok, msg = pve.task(tv.task)
    if done and not ok:
        raise proxmox.PveError(f"{what} 실패: {msg}")
    return done


def _vmid_free(db: Session, cfg: dict, pve) -> int:
    p = cfg["proxmox"]
    taken = {int(v["vmid"]) for v in pve.vms()}
    taken |= {int(v.ext_id) for v in db.query(TestVM).filter(TestVM.status.in_(ACTIVE)).all() if (v.ext_id or "").isdigit()}
    for n in range(int(p["vmid_min"]), int(p["vmid_max"]) + 1):
        if n not in taken:
            return n
    raise proxmox.PveError("남은 VM 번호가 없습니다")


def _step_create(db: Session, tv: TestVM, cfg: dict, pve):
    p, o, sz = cfg["proxmox"], _os(cfg, tv.os_key), _size(cfg, tv.size)
    if not o or not sz:
        raise proxmox.PveError("설정에서 OS·크기가 없어졌습니다")
    if _timed_out(tv, cfg):
        raise proxmox.PveError(f"'{STEP_NAMES.get(tv.step, tv.step)}' 단계가 시간 안에 끝나지 않았습니다")
    node = tv.node or p["node"]
    if tv.step == "clone":
        vmid = _vmid_free(db, cfg, pve)
        upid = pve.clone(p["node"], int(o["template"]), vmid, tv.name, p["pool"])
        tv.ext_id, tv.node = str(vmid), p["node"]
        _set(tv, "cloning", upid)
    elif tv.step == "cloning":
        if not _task_done(pve, tv, "복제"):
            return
        n = cfg["net"]
        pve.configure(node, int(tv.ext_id), ciuser=tv.username, cipassword=secure_store.decrypt(tv.password),
                      ipconfig0=f"ip={tv.ip}/{n['prefix']},gw={n['gateway']}", nameserver=n["dns"],
                      cores=int(sz["cores"]), memory=int(sz["mem_gb"]) * 1024, tags=TAG, ciupgrade=0,
                      description=f"SE Portal 테스트 VM · {tv.created_at[:10]} · 기한 {tv.expires_at}")
        pve.resize(node, int(tv.ext_id), "scsi0", f"{int(sz['disk_gb'])}G")
        _set(tv, "starting", pve.start(node, int(tv.ext_id)))
    elif tv.step == "starting":
        if _task_done(pve, tv, "시작"):
            _set(tv, "booting")
    elif tv.step == "booting":
        # Linux 는 포트만으로 부족하다(cloud-init 이 비밀번호·sshd 설정을 끝내기 전에 22 가 먼저 열림) → 실제 로그인까지 확인
        if tv.conn == "RDP":
            ready = port_open(tv.ip, 3389)
        else:
            ready = port_open(tv.ip, 22) and login_ok(tv.ip, tv.username, secure_store.decrypt(tv.password))
            if not ready and port_open(tv.ip, 22):
                tv.error = "SSH 는 열렸지만 비밀번호 로그인이 아직 안 됩니다 (cloud-init 진행 중이거나 템플릿 설정 문제)"
        if ready:
            tv.status, tv.ready_at, tv.error = "사용 중", _now(), ""
            _set(tv, "")
            _register_lab(db, tv)
            _log(db, tv.engineer_id, "VM 생성", tv)


def _safe_target(cfg: dict, tv: TestVM, vm: dict) -> Optional[str]:
    """지워도 되는지 — 안 되면 이유. 풀·이름·태그·VMID 범위가 모두 맞아야 한다."""
    p = cfg["proxmox"]
    vmid = int(vm["vmid"])
    if not (int(p["vmid_min"]) <= vmid <= int(p["vmid_max"])):
        return f"VM 번호 {vmid} 가 테스트 VM 범위 밖"
    if vm.get("pool") != p["pool"]:
        return f"풀이 {p['pool']} 가 아님"
    if vm.get("name") != tv.name:
        return f"이름이 다름 ({vm.get('name')})"
    if tv.ready_at and TAG not in (vm.get("tags") or "").split(";"):   # 설정 전에 실패한 VM 은 태그가 아직 없음
        return f"태그 {TAG} 없음"
    if vm.get("template"):
        return "템플릿"
    return None


def _step_delete(db: Session, tv: TestVM, cfg: dict, pve):
    if _timed_out(tv, cfg):
        raise proxmox.PveError(f"'{STEP_NAMES.get(tv.step, tv.step)}' 단계가 시간 안에 끝나지 않았습니다")
    node = tv.node or cfg["proxmox"]["node"]
    if tv.step in ("", "stopping"):
        if tv.step == "stopping" and not _task_done(pve, tv, "끄기"):
            return
        vm = pve.vm(int(tv.ext_id)) if (tv.ext_id or "").isdigit() else None
        if vm is None:                         # 이미 없음 (복제 전 실패·사람이 지움)
            return _finish_delete(db, tv)
        why = _safe_target(cfg, tv, vm)
        if why:
            raise proxmox.PveError(f"안전 확인에 걸려 지우지 않음: {why}")
        if vm.get("status") == "running":
            if tv.step == "stopping":          # 끄기 작업은 끝났는데 아직 켜져 있음 → 다음 tick 에 다시 확인
                return
            _set(tv, "stopping", pve.stop(node, int(tv.ext_id)))
            return
        _set(tv, "destroying", pve.destroy(node, int(tv.ext_id)))
    elif tv.step == "destroying":
        if _task_done(pve, tv, "삭제"):
            _finish_delete(db, tv)


def _finish_delete(db: Session, tv: TestVM):
    failed = bool(tv.error) and not tv.ready_at        # 만들다 실패해 정리한 것
    tv.status = "실패" if failed else "삭제됨"
    tv.deleted_at = _now()
    _set(tv, "")
    _drop_lab(db, tv)
    if not failed:
        _log(db, tv.engineer_id, "VM 삭제 완료", tv)


# ── API ──────────────────────────────────────────
class VMIn(BaseModel):
    name: str
    os_key: str
    size: str
    memo: str = ""


def _vm_dict(tv: TestVM, owner: str = ""):
    left = None
    if tv.expires_at and tv.status == "사용 중":
        left = (date.fromisoformat(tv.expires_at) - date.today()).days
    return {"id": tv.id, "name": tv.name, "os_key": tv.os_key, "os_name": tv.os_name, "size": tv.size, "ip": tv.ip,
            "username": tv.username, "conn": tv.conn, "status": tv.status, "step": tv.step,
            "step_name": STEP_NAMES.get(tv.step or "", tv.step), "error": tv.error or "", "via": tv.via, "memo": tv.memo or "",
            "created_at": tv.created_at, "ready_at": tv.ready_at, "expires_at": tv.expires_at, "days_left": left,
            "extend_count": tv.extend_count or 0, "deleted_at": tv.deleted_at, "ext_id": tv.ext_id,
            "lab_server_id": tv.lab_server_id, "engineer_id": tv.engineer_id, "owner": owner}


def _get_vm(db: Session, vid: str, user: dict) -> TestVM:
    tv = db.get(TestVM, vid)
    if not tv or (tv.engineer_id != user["engineer_id"] and not user.get("is_admin")):
        raise HTTPException(404, "테스트 VM 을 찾을 수 없습니다")
    return tv


@router.get("")
def list_vms(eng_id: str, all: bool = False, done: bool = False, db: Session = Depends(get_db),
             user: dict = Depends(get_current_user)):
    cfg = load_settings(db)
    q = db.query(TestVM)
    if not (all and user.get("is_admin")):
        q = q.filter(TestVM.engineer_id == eng_id)
    if not done:
        q = q.filter(TestVM.status != "삭제됨")
    rows = q.order_by(TestVM.created_at.desc()).limit(200).all()
    names = {e.id: e.name for e in db.query(Engineer).all()}
    active = db.query(TestVM).filter(TestVM.status.in_(ACTIVE)).all()
    return {"configured": configured(cfg),
            "vms": [_vm_dict(v, names.get(v.engineer_id, "")) for v in rows],
            "options": {"os": [{k: o[k] for k in ("key", "name", "conn", "min_size")} for o in cfg["os"] if o.get("enabled")],
                        "sizes": cfg["sizes"], "days": cfg["days"], "extend_days": cfg["extend_days"], "extend_max": cfg["extend_max"]},
            "quota": {"mine": sum(1 for v in active if v.engineer_id == eng_id), "per_user": cfg["per_user"],
                      "used": len(active), "total": cfg["total"], "win_per_user": cfg["win_per_user"]}}


@router.post("")
def create_vm(eng_id: str, data: VMIn, db: Session = Depends(get_db)):
    tv = request_vm(db, eng_id, data.name, data.os_key, data.size, data.memo, "포털")
    return _vm_dict(tv)


@router.post("/{vid}/extend")
def extend(eng_id: str, vid: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return _vm_dict(extend_vm(db, _get_vm(db, vid, user)))


@router.delete("/{vid}")
def delete(eng_id: str, vid: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    tv = _get_vm(db, vid, user)
    who = "" if tv.engineer_id == user["engineer_id"] else f"관리자 {user.get('username', '')}"
    return _vm_dict(delete_vm(db, tv, who))


@router.get("/{vid}/password")
def password(eng_id: str, vid: str, request: Request, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    tv = _get_vm(db, vid, user)
    if tv.status != "사용 중":
        raise HTTPException(400, "사용 중인 VM 만 볼 수 있습니다")
    db.add(LabAccessLog(id=str(uuid.uuid4()), engineer_id=user["engineer_id"], server_name=tv.name, kind="비밀번호 보기",
                        target=tv.ip, username=tv.username, client_ip=request.client.host if request.client else "",
                        started_at=_now(), ended_at="", result="테스트 VM"))
    db.commit()
    return {"password": secure_store.decrypt(tv.password)}


# ── 관리자 설정 ───────────────────────────────────
class SettingsIn(BaseModel):
    data: dict


def _token_accounts(db: Session, eng_id: str):
    rows = (db.query(LabAccount, LabServer).join(LabServer, LabServer.id == LabAccount.server_id)
            .filter(LabServer.engineer_id == eng_id).all())
    return [{"id": a.id, "label": f"{s.name} · {a.username}"} for a, s in rows if "!" in (a.username or "")]


@router.get("/settings")
def get_settings(eng_id: str, db: Session = Depends(get_db), user: dict = Depends(require_admin)):
    cfg = load_settings(db)
    pem = cfg["proxmox"].get("cert") or ""
    return {"data": cfg, "accounts": _token_accounts(db, eng_id),
            "fingerprint": proxmox.cert_fingerprint(pem) if pem else "", "configured": configured(cfg)}


def _clean_settings(d: dict, cur: dict) -> dict:
    out = copy.deepcopy(cur)
    try:
        if "enabled" in d:
            out["enabled"] = bool(d["enabled"])
        p = d.get("proxmox") or {}
        for k in ("url", "account_id", "node", "pool"):
            if k in p:
                out["proxmox"][k] = str(p[k]).strip()
        if not out["proxmox"]["url"].startswith("https://"):
            raise ValueError("Proxmox 주소는 https:// 로 시작해야 합니다")
        n = d.get("net") or {}
        for k in ("ip_from", "ip_to", "gateway", "dns"):
            if k in n:
                out["net"][k] = str(ipaddress.ip_address(str(n[k]).strip()))
        if "prefix" in n:
            out["net"]["prefix"] = int(n["prefix"])
        net = ipaddress.ip_network(f"{out['net']['gateway']}/{out['net']['prefix']}", strict=False)
        a, b = ipaddress.ip_address(out["net"]["ip_from"]), ipaddress.ip_address(out["net"]["ip_to"])
        if a not in net or b not in net or int(b) < int(a) or int(b) - int(a) > 254:
            raise ValueError("IP 범위는 게이트웨이와 같은 망 안에서 시작 ≤ 끝 이어야 합니다")
        if "os" in d:
            oss = []
            for o in d["os"]:
                key = str(o.get("key", "")).strip()
                if not re.match(r"^[a-z0-9]{2,20}$", key):
                    raise ValueError("OS 키는 영문 소문자·숫자 2~20자")
                oss.append({"key": key, "name": str(o.get("name") or key).strip(), "template": int(o["template"]),
                            "user": str(o.get("user") or "").strip() or "admin", "conn": "RDP" if o.get("conn") == "RDP" else "SSH",
                            "boot_min": max(3, min(60, int(o.get("boot_min") or 10))), "min_size": str(o.get("min_size") or ""),
                            "enabled": bool(o.get("enabled"))})
            if len({o["key"] for o in oss}) != len(oss):
                raise ValueError("OS 키가 겹칩니다")
            out["os"] = oss
        if "sizes" in d:
            out["sizes"] = [{"key": str(s["key"]).strip(), "name": str(s.get("name") or s["key"]).strip(),
                             "cores": max(1, min(32, int(s["cores"]))), "mem_gb": max(1, min(128, int(s["mem_gb"]))),
                             "disk_gb": max(10, min(500, int(s["disk_gb"])))} for s in d["sizes"]]
        for k, lo, hi in (("days", 1, 90), ("extend_days", 1, 30), ("extend_max", 0, 10), ("per_user", 1, 20),
                          ("total", 1, 100), ("win_per_user", 0, 10)):
            if k in d:
                out[k] = max(lo, min(hi, int(d[k])))
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(400, f"설정 값 오류: {e}")
    return out


@router.put("/settings")
def put_settings(eng_id: str, body: SettingsIn, db: Session = Depends(get_db), user: dict = Depends(require_admin)):
    cfg = _clean_settings(body.data, load_settings(db))
    if cfg["proxmox"].get("account_id") and not any(a["id"] == cfg["proxmox"]["account_id"] for a in _token_accounts(db, eng_id)):
        raise HTTPException(400, "토큰 계정은 내 사내 테스트서버에 등록된 API 토큰(이름에 ! 가 있는 계정)만 고를 수 있습니다")
    save_settings(db, cfg)
    return get_settings(eng_id, db, user)


@router.post("/settings/test")
def test_settings(eng_id: str, db: Session = Depends(get_db), user: dict = Depends(require_admin)):
    """연결 시험: 지금 노드 인증서를 받아 저장(지문 표시) → 그 인증서로 토큰 연결 → 버전·보이는 VM·템플릿."""
    cfg = load_settings(db)
    try:
        cfg["proxmox"]["cert"] = proxmox.fetch_cert(cfg["proxmox"]["url"])
        pve = platform(db, cfg)
        ver = pve.version()
        vms = pve.vms()
        pve.close()
    except (proxmox.PveError, OSError) as e:
        raise HTTPException(400, f"연결 실패: {e}")
    save_settings(db, cfg)
    tpls = {int(v["vmid"]): v.get("name", "") for v in vms if v.get("template")}
    return {"version": ver.get("version", ""), "fingerprint": proxmox.cert_fingerprint(cfg["proxmox"]["cert"]),
            "templates": [{"vmid": k, "name": v} for k, v in sorted(tpls.items())],
            "pool_vms": sum(1 for v in vms if v.get("pool") == cfg["proxmox"]["pool"] and not v.get("template")),
            "missing": [o["name"] for o in cfg["os"] if o.get("enabled") and int(o["template"]) not in tpls]}
