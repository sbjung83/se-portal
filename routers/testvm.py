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
import functools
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
from sqlalchemy import text
from sqlalchemy.orm import Session

import secure_store
import testvm_aix as aix
from database import (Engineer, LabAccessLog, LabAccount, LabConn, LabServer, SessionLocal, TestVM,
                      TestVMSettings, get_db)
from routers.auth import get_current_user, require_admin
from vmplat import aixssh, powervc, proxmox

router = APIRouter(prefix="/api/engineers/{eng_id}/testvms", tags=["testvm"])

ADDED = "세트에 추가"                                  # add_to_set 으로 더한 VM 의 via 끝
ACTIVE = ("만드는 중", "사용 중", "삭제 중")        # 한도·IP·이름을 차지하는 상태
LAB_GROUP = "테스트 VM"
TAG = "se-portal"
QUEUE = "queue"                                     # 앞 요청이 끝나기를 기다리는 단계 (_waiting)
STEP_NAMES = {QUEUE: "순서 대기", "clone": "복제 준비", "cloning": "복제 중", "startwait": "켜기 순서 대기", "starting": "켜는 중", "booting": "부팅 중 · 접속 대기",
              "stopping": "끄는 중", "waitpeers": "세트의 다른 VM 삭제 대기", "destroying": "지우는 중", "": ""}
STEP_NAMES.update(aix.STEP_NAMES)                    # AIX(PowerVC) 단계 이름 — testvm_aix.py
STEP_LIMIT_MIN = {"clone": 5, "cloning": 10, "startwait": 20, "starting": 5, "stopping": 5, "waitpeers": 20, "destroying": 10}   # booting 은 OS 별 boot_min
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,18}[a-z0-9]$|^[a-z0-9]$")

DEFAULTS = {
    "enabled": True,
    "proxmox": {"url": "https://10.10.10.101:8006", "account_id": "", "node": "pve01", "pool": "testvm",
                "vmid_min": 7000, "vmid_max": 7999, "cert": "", "storage": "today_pool",
                "nodes": ""},     # nodes = VM 을 만들 노드(쉼표), 비면 켜진 노드 모두 — node 는 템플릿이 있는 노드
    "net": {"ip_from": "10.10.10.70", "ip_to": "10.10.10.90", "prefix": 24, "gateway": "10.10.10.200", "dns": "8.8.8.8"},
    "os": [
        {"key": "rocky9", "name": "Rocky Linux 9", "template": 9001, "user": "rocky", "conn": "SSH", "boot_min": 10, "min_size": "", "min_disk_gb": 20, "enabled": True},
        {"key": "ubuntu24", "name": "Ubuntu 24.04", "template": 9002, "user": "ubuntu", "conn": "SSH", "boot_min": 10, "min_size": "", "min_disk_gb": 20, "enabled": True},
        {"key": "win2022", "name": "Windows Server 2022", "template": 9004, "user": "Administrator", "conn": "RDP", "boot_min": 25, "min_size": "medium", "min_disk_gb": 60, "enabled": True},
    ],
    "sizes": [
        {"key": "small", "name": "small", "cores": 2, "mem_gb": 4, "disk_gb": 40},
        {"key": "medium", "name": "medium", "cores": 4, "mem_gb": 8, "disk_gb": 80},
    ],
    "days": 14, "extend_days": 7, "extend_max": 2,
    "per_user": 4, "total": 10, "win_per_user": 1,       # 한도 0 = 무제한
    # 남은 자원 확인(_capacity_error): 노드에 남겨 둘 메모리, 저장소에 남겨 둘 비율 — 모자라면 만들지 않음
    "capacity": {"mem_free_gb": 16, "disk_free_pct": 10},
    # 디스크: OS 디스크 크기(템플릿보다 작게는 못 줄임 → OS 별 min_disk_gb), VM 마다 데이터 디스크, 클러스터 세트의 공유 디스크.
    # Ceph(RBD)는 늘 thin — thick 선택은 Proxmox API 에 없다(기획서 12장).
    "disks": {"os_max_gb": 200, "data_max_count": 4, "data_max_gb": 100, "data_total_gb": 300,
              "shared_max_count": 6, "shared_max_gb": 100, "shared_total_gb": 300, "set_min": 2, "set_max": 3},
    # 슬랙 봇(slackbot.py): 토큰은 secure_store 로 암호화한 값만 저장, 화면에는 '저장됨'만 보여 줌
    "slack": {"enabled": False, "bot_token": "", "app_token": "", "portal_url": ""},
    # AIX 테스트 VM (PowerVC, testvm_aix.py) — 한도·크기·디스크 규칙도 따로
    "powervc": aix.DEFAULTS,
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


def gb_list(v) -> list:
    """DB 의 디스크 목록 JSON → [GB, …] (예전 VM·빈 값은 [])."""
    try:
        return [int(x) for x in json.loads(v)] if v else []
    except (ValueError, TypeError):
        return []


def os_disk_gb(tv: TestVM, cfg: dict) -> int:
    if tv.platform == aix.PLATFORM:            # AIX 는 이미지 볼륨 크기 그대로 (배포 뒤에 읽어 둠)
        return int(tv.os_disk_gb or 0)
    return int(tv.os_disk_gb or (_size(cfg, tv.size) or {}).get("disk_gb") or 0)


def disk_text(tv: TestVM, cfg: dict) -> str:
    """'OS 40G · 데이터 50+100G · 공유 1+50+50G' (화면·슬랙·사내 테스트서버 메모)."""
    out = [f"OS {os_disk_gb(tv, cfg)}G"]
    for label, v in (("데이터", tv.data_disks), ("공유", tv.shared_disks)):
        g = [x for x in gb_list(v) if x]          # 0 = 지운 공유 디스크(자리·번호만 남김)
        if g:
            out.append(f"{label} {'+'.join(map(str, g))}G")
    return " · ".join(out)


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
    """SSH 비밀번호 로그인이 실제로 되는지 (포털 웹 SSH 가 비밀번호로 접속하므로 '사용 중' 판단에 씀). 테스트에서 바꿔 끼운다.
    방금 만든 VM 의 첫 로그인이라 서버 키를 새로 저장한다(renew — 같은 IP 를 예전 VM 이 썼을 수 있음).
    이후 웹 SSH·AIX 설정 SSH 는 이 키와 같아야 붙는다(sshtrust)."""
    import asyncio
    import asyncssh
    import sshtrust

    trust = sshtrust.Trust(ip, 22, renew=True)

    async def _try():
        async with asyncssh.connect(ip, username=user, password=pw, connect_timeout=8,
                                    client_keys=None, agent_path=None, **trust.kwargs()):
            return True
    try:
        return asyncio.run(asyncio.wait_for(_try(), 12))
    except Exception:
        return False


def _pick_ip(db: Session, cfg: dict, skip=()) -> str:
    """빈 IP 하나. skip = 이번 요청에서 이미 고른 IP (세트·클러스터 IP)."""
    used = set(skip)
    for v in db.query(TestVM).filter(TestVM.status.in_(ACTIVE)).all():
        used |= {v.ip, v.vip} - {"", None}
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
def _check_os(db: Session, cfg: dict, os_key: str, size: str):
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
    return o, sz


def _gbs(v, what: str) -> list:
    try:
        return [int(x) for x in (v or [])]
    except (ValueError, TypeError):
        raise HTTPException(400, f"{what} 크기는 GB 숫자로 넣으세요") from None


def _check_disks(cfg: dict, o: dict, sz: dict, os_gb, data, shared=None):
    """→ (OS 디스크 GB, 데이터 디스크 [GB], 공유 디스크 [GB]). 오류 글은 'OS 디스크'/'데이터 디스크'/'공유 디스크'로 시작(슬랙이 칸을 고름)."""
    d = cfg["disks"]
    lo = max(10, int(o.get("min_disk_gb") or 20))
    os_gb = int(os_gb or 0) or max(lo, int(sz["disk_gb"]))
    if not lo <= os_gb <= int(d["os_max_gb"]):
        raise HTTPException(400, f"OS 디스크는 {lo}~{d['os_max_gb']}GB 로 넣으세요 ({o['name']} 템플릿보다 작게는 못 만듦)")
    out = []
    for what, key, v in (("데이터 디스크", "data", data), ("공유 디스크", "shared", shared)):
        g = _gbs(v, what)
        if len(g) > int(d[f"{key}_max_count"]):
            raise HTTPException(400, f"{what}는 {d[f'{key}_max_count']}개까지입니다")
        if any(not 1 <= x <= int(d[f"{key}_max_gb"]) for x in g):
            raise HTTPException(400, f"{what}는 하나에 1~{d[f'{key}_max_gb']}GB 입니다")
        if sum(g) > int(d[f"{key}_total_gb"]):
            raise HTTPException(400, f"{what} 합계는 {d[f'{key}_total_gb']}GB 까지입니다 (지금 {sum(g)}GB)")
        out.append(g)
    return os_gb, out[0], out[1]


def _clean_name(name: str, maxlen: int = 20) -> str:
    name = (name or "").strip().lower()
    if name.startswith("t-"):
        name = name[2:]
    if not NAME_RE.match(name) or len(name) > maxlen:
        raise HTTPException(400, f"이름은 영문 소문자·숫자·하이픈 1~{maxlen}자 (하이픈으로 시작·끝 불가)")
    return name


def _plat(v: TestVM) -> str:
    return v.platform or "proxmox"


def _check_quota(db: Session, cfg: dict, eng_id: str, names: list, rdp: bool, plat: str = "proxmox"):
    """이름은 모든 플랫폼에서 겹치면 안 되고, 한도는 플랫폼마다 따로 (AIX 한도 = 설정 powervc)."""
    every = db.query(TestVM).filter(TestVM.status.in_(ACTIVE)).all()
    taken = {v.name for v in every} | {v.group_name for v in every if v.group_name}
    for full in names:
        if full in taken:
            raise HTTPException(400, f"'{full}' 은(는) 이미 있는 이름입니다")
    lim = cfg["powervc"] if plat == aix.PLATFORM else cfg
    what = "AIX VM 은 " if plat == aix.PLATFORM else ""
    active = [v for v in every if _plat(v) == plat]
    mine = [v for v in active if v.engineer_id == eng_id]
    n = len(names)
    if lim["per_user"] and len(mine) + n > lim["per_user"]:          # 한도 0 = 무제한
        left = max(0, lim["per_user"] - len(mine))
        raise HTTPException(400, f"{what}한 사람당 {lim['per_user']}대까지입니다 — 지금 {len(mine)}대 사용 중"
                                 + (f", {left}대만 더 만들 수 있습니다" if n > 1 and left else " · 다 쓴 VM 을 지운 뒤 만드세요"))
    if rdp and cfg["win_per_user"] and sum(1 for v in mine if v.conn == "RDP") >= cfg["win_per_user"]:
        raise HTTPException(400, f"Windows 는 한 사람당 {cfg['win_per_user']}대까지입니다")
    if lim["total"] and len(active) + n > lim["total"]:
        raise HTTPException(400, f"전체 {'AIX ' if what else ''}테스트 VM 이 {lim['total']}대까지라 더 만들 수 없습니다 (지금 {len(active)}대)")


PRE_RUN = (QUEUE, "clone", "cloning", "startwait", "start")     # 아직 노드 메모리를 쓰지 않는 단계
GB = 2 ** 30


def _cand_nodes(cfg: dict, pve) -> list:
    want = [n.strip() for n in str(cfg["proxmox"].get("nodes") or "").split(",") if n.strip()]
    return [n for n in pve.nodes_online() if not want or n in want]


def _tv_disk_gb(tv: TestVM, cfg: dict) -> int:
    """이 VM 이 저장소에 잡을 크기: OS + 데이터 (+ 세트 1번은 공유 디스크 — 나중에 더한 VM 은 1번 것을 붙임)."""
    gb = int(tv.os_disk_gb or os_disk_gb(tv, cfg)) + sum(gb_list(tv.data_disks))
    if tv.group_idx == 1 and ADDED not in (tv.via or ""):
        gb += sum(gb_list(tv.shared_disks))
    return gb


def _node_room(db: Session, cfg: dict, pve, skip_id: str = "") -> dict:
    """노드별 더 켤 수 있는 메모리(GB) = 남은 메모리 − 남겨 둘 메모리 − 아직 켜지 않은 포털 VM. 노드 메모리가 안 보이면 {}."""
    cand = _cand_nodes(cfg, pve)
    free = pve.nodes_free()
    if not cand or not all(free.get(n, 0) > 0 for n in cand):
        return {}
    room = {n: free[n] / GB - int(cfg["capacity"]["mem_free_gb"]) for n in cand}
    for v in db.query(TestVM).filter(TestVM.status == "만드는 중", TestVM.step.in_(PRE_RUN), TestVM.id != skip_id).all():
        if _plat(v) != "proxmox":
            continue
        n = v.node if v.node in room else max(room, key=room.get)
        room[n] -= int((_size(cfg, v.size) or {}).get("mem_gb") or 0)
    return room


def _capacity_error(db: Session, cfg: dict, pve, specs: list, skip_id: str = "") -> str:
    """specs = [(메모리 GB, 디스크 GB)] 새로 만들 VM. 노드 메모리·저장소가 모자라면 이유 글, 넉넉하거나 못 보면 ''.
    메모리는 VM 마다 가장 여유 있는 노드에 놓아 보고, 저장소는 아직 복제하지 않은 VM 의 디스크까지 뺀다(Ceph 는 늘 thin 이지만 잡은 크기로 셈)."""
    cap = cfg["capacity"]
    room = _node_room(db, cfg, pve, skip_id)
    if room:
        for mem, _ in specs:
            n = max(room, key=room.get)
            if room[n] < mem:
                return (f"Proxmox 노드 메모리가 모자라 만들 수 없습니다 — 가장 여유 있는 노드 {n} 에 {max(0, room[n]):.0f}GB 더 쓸 수 있고"
                        f"(노드마다 {cap['mem_free_gb']}GB 는 남겨 둠) VM 은 {mem}GB 가 필요합니다 · 다 쓴 VM 을 지우거나 작은 크기로 만드세요")
            room[n] -= mem
    p = cfg["proxmox"]
    st = pve.storage_free(p["node"], p["storage"])
    if st:
        avail, total = st
        pend = sum(_tv_disk_gb(v, cfg) for v in db.query(TestVM).filter(TestVM.status == "만드는 중", TestVM.step.in_((QUEUE, "clone")),
                                                                         TestVM.id != skip_id).all() if _plat(v) == "proxmox")
        left = avail / GB - total / GB * int(cap["disk_free_pct"]) / 100 - pend
        need = sum(d for _, d in specs)
        if need > left:
            return (f"저장소 {p['storage']} 의 남은 용량이 모자라 만들 수 없습니다 — {max(0, left):.0f}GB 더 쓸 수 있고"
                    f"(전체의 {cap['disk_free_pct']}% 는 남겨 둠) 디스크는 {need}GB 가 필요합니다")
    return ""


def _capacity_pve(db: Session, cfg: dict):
    """요청 때 남은 자원을 볼 연결 — 못 만들면 None(복제 직전에 다시 확인하므로 요청은 받음)."""
    try:
        return platform(db, cfg)
    except Exception:
        return None


def _check_capacity(db: Session, cfg: dict, specs: list):
    pve = _capacity_pve(db, cfg)
    if pve is None:
        return
    try:
        err = _capacity_error(db, cfg, pve, specs)
    except proxmox.PveError:
        return
    finally:
        try:
            pve.close()
        except Exception:
            pass
    if err:
        raise HTTPException(400, err)


# VM 만들기 요청은 한 번에 하나씩 — 이름 중복·한도 검사 → 자원 확인 → IP 고르기(ping) → 저장까지 몇 초 걸리는데,
# 그 사이 다른 요청(다른 사람·슬랙)이 같은 빈 IP·이름을 골라 두 VM 이 같은 IP 로 뜰 수 있었음. AIX(testvm_aix.request)도 이 잠금.
# 한 프로세스(uvicorn 1개 + 같은 프로세스의 슬랙 봇) 기준 — 프로세스를 늘리면 DB 쪽 잠금이 필요하다.
REQUEST_LOCK = threading.RLock()


def _one_at_a_time(fn):
    @functools.wraps(fn)
    def run(*a, **kw):
        with REQUEST_LOCK:
            return fn(*a, **kw)
    return run


def _new_tv(eng_id, full, o, sz, ip, os_gb, data, memo, via, cfg, **kw) -> TestVM:
    return TestVM(id=str(uuid.uuid4()), engineer_id=eng_id, name=full, os_key=o["key"], os_name=o["name"], size=sz["key"],
                  platform="proxmox", ip=ip, username=o["user"], password=secure_store.encrypt(_password()),
                  conn=o.get("conn") or "SSH", status="만드는 중", step="clone", via=via, memo=(memo or "").strip()[:300],
                  created_at=_now(), step_at=_now(), extend_count=0, os_disk_gb=os_gb,
                  data_disks=json.dumps(data) if data else "",
                  expires_at=(date.today() + timedelta(days=int(cfg["days"]))).isoformat(), **kw)


@_one_at_a_time
def request_vm(db: Session, eng_id: str, name: str, os_key: str, size: str, memo: str = "", via: str = "포털",
               os_disk: int = 0, data_disks=None) -> TestVM:
    cfg = load_settings(db)
    o, sz = _check_os(db, cfg, os_key, size)
    full = "t-" + _clean_name(name)
    os_gb, data, _ = _check_disks(cfg, o, sz, os_disk, data_disks)
    _check_quota(db, cfg, eng_id, [full], o.get("conn") == "RDP")
    _check_capacity(db, cfg, [(int(sz["mem_gb"]), os_gb + sum(data))])
    tv = _new_tv(eng_id, full, o, sz, _pick_ip(db, cfg), os_gb, data, memo, via, cfg)
    db.add(tv)
    _log(db, eng_id, "VM 생성 요청", tv)
    db.commit()
    return tv


@_one_at_a_time
def request_set(db: Session, eng_id: str, name: str, os_key: str, size: str, count: int, shared_disks,
                os_disk: int = 0, data_disks=None, vip: bool = False, memo: str = "", via: str = "포털") -> list:
    """클러스터 세트: VM count 대(t-이름-1 …) + 모두에 붙는 공유 디스크. 1번 VM 이 공유 디스크를 만들어 갖고, 나머지는 붙여 쓴다."""
    cfg = load_settings(db)
    d = cfg["disks"]
    o, sz = _check_os(db, cfg, os_key, size)
    if o.get("conn") == "RDP":
        raise HTTPException(400, "클러스터 세트는 Linux 만 만들 수 있습니다 (Windows 장애 조치 클러스터는 공유 디스크 방식으로 시험할 수 없음)")
    count = int(count or 0)
    if not int(d["set_min"]) <= count <= int(d["set_max"]):
        raise HTTPException(400, f"세트의 VM 수는 {d['set_min']}~{d['set_max']}대입니다")
    base = _clean_name(name, 18)
    names = [f"t-{base}-{i}" for i in range(1, count + 1)]
    os_gb, data, shared = _check_disks(cfg, o, sz, os_disk, data_disks, shared_disks)
    if not shared:
        raise HTTPException(400, "공유 디스크를 1개 이상 넣으세요")
    _check_quota(db, cfg, eng_id, names, False)
    _check_capacity(db, cfg, [(int(sz["mem_gb"]), os_gb + sum(data) + (sum(shared) if i == 0 else 0)) for i in range(count)])
    if db.query(TestVM).filter(TestVM.status.in_(ACTIVE), TestVM.name == "t-" + base).count():
        raise HTTPException(400, f"'t-{base}' 은(는) 이미 있는 VM 이름이라 세트 이름으로 쓸 수 없습니다")
    ips = []
    for _ in range(count + (1 if vip else 0)):
        ips.append(_pick_ip(db, cfg, ips))
    gid, rows = str(uuid.uuid4()), []
    for i, full in enumerate(names, 1):
        tv = _new_tv(eng_id, full, o, sz, ips[i - 1], os_gb, data, memo, via, cfg, group_id=gid, group_name="t-" + base,
                     group_idx=i, shared_disks=json.dumps(shared), vip=ips[-1] if vip and i == 1 else "")
        db.add(tv)
        _log(db, eng_id, "VM 생성 요청", tv, f"{o['name']} · {sz['key']} · 세트 t-{base} {i}/{count}")
        rows.append(tv)
    db.commit()
    return rows


@_one_at_a_time
def _not_stopped(group):
    """기한이 지나 꺼 둔 세트(상태는 그대로 '사용 중', stopped_at 만 있음)는 바꾸지 않는다 — 새 VM 이 지난 기한을 받아
    다음 기한 처리 때 방금 만든 VM 까지 세트 전체가 지워졌음. 먼저 연장(연장하면 stopped_at 이 지워지고 다시 켜짐)."""
    if any(m.stopped_at for m in group):
        raise HTTPException(400, "기한이 지나 꺼 둔 세트입니다 — 먼저 기한을 연장한 뒤 다시 해주세요")


def add_to_set(db: Session, tv: TestVM, memo: str = "", via: str = "포털") -> TestVM:
    """쓰던 세트에 VM 한 대 더(t-이름-N). OS·크기·디스크·기한은 세트(1번 VM) 그대로, 공유 디스크는 1번 VM 의 볼륨을
    그대로 붙인다 → 지금까지 쓴 데이터가 그대로 보인다(새로 만들거나 지우지 않음). 실패하면 이 VM 만 정리(_fail)."""
    if not tv.group_id:
        raise HTTPException(400, "클러스터 세트의 VM 에만 추가할 수 있습니다")
    if tv.platform == aix.PLATFORM:
        raise HTTPException(400, "AIX 세트에는 아직 VM 을 더할 수 없습니다 — 새로 만드세요")
    cfg = load_settings(db)
    group = [m for m in members(db, tv) if m.status != "삭제됨"]
    owner = next((m for m in group if m.group_idx == 1), None)
    if not owner or any(m.status != "사용 중" for m in group):
        raise HTTPException(400, "세트의 VM 이 모두 '사용 중'일 때만 추가할 수 있습니다")
    _not_stopped(group)
    if len(group) >= int(cfg["disks"]["set_max"]):
        raise HTTPException(400, f"세트는 {cfg['disks']['set_max']}대까지입니다")
    try:
        vols = json.loads(owner.shared_vols or "[]")
    except ValueError:
        vols = []
    if len(vols) < len(gb_list(owner.shared_disks)):
        raise HTTPException(400, "1번 VM 의 공유 디스크 정보를 찾지 못했습니다 — 관리자 확인 필요")
    o, sz = _check_os(db, cfg, owner.os_key, owner.size)
    idx = max(m.group_idx or 0 for m in members(db, tv)) + 1
    full = f"{owner.group_name}-{idx}"
    _check_quota(db, cfg, owner.engineer_id, [full], False)
    _check_capacity(db, cfg, [(int(sz["mem_gb"]), int(owner.os_disk_gb or os_disk_gb(owner, cfg)) + sum(gb_list(owner.data_disks)))])
    new = _new_tv(owner.engineer_id, full, o, sz, _pick_ip(db, cfg), owner.os_disk_gb or os_disk_gb(owner, cfg),
                  gb_list(owner.data_disks), memo or owner.memo, f"{via} · {ADDED}", cfg, group_id=owner.group_id,
                  group_name=owner.group_name, group_idx=idx, shared_disks=owner.shared_disks, vip="")
    new.expires_at, new.extend_count = owner.expires_at, owner.extend_count or 0
    db.add(new)
    _log(db, owner.engineer_id, "VM 생성 요청", new, f"{o['name']} · {sz['key']} · 세트 {owner.group_name} 에 추가 ({idx}번)")
    db.commit()
    return new


_disk_lock = threading.Lock()


def _free_slot(conf: dict) -> str:
    for i in range(1, 31):
        if f"scsi{i}" not in conf:
            return f"scsi{i}"
    raise proxmox.PveError("빈 SCSI 자리가 없습니다")


def _hotplug(pve, node: str, vmid: int, slot: str, value: str) -> str:
    """켜진 VM 에 디스크를 붙이고(핫플러그) 붙은 볼륨 이름을 돌려준다. 재시작해야 적용되는 상태면 오류."""
    pve.configure(node, vmid, **{slot: value})
    conf = pve.config(node, vmid) or {}
    vol = str(conf.get(slot) or "").split(",")[0]
    if not vol:
        if any(p.get("key") == slot for p in pve.pending(node, vmid)):
            raise proxmox.PveError("켜진 채로 붙지 않아 '재시작 후 적용' 상태입니다 (VM hotplug 설정 확인)")
        raise proxmox.PveError("디스크를 붙였는데 VM 설정에서 찾지 못했습니다")
    return vol


def add_shared_disk(db: Session, tv: TestVM, gb, who: str = "", pve=None) -> dict:
    """pve 를 안 넘기면(포털 API·슬랙) 여기서 연결을 만들고 끝나면 닫는다 — 예전에는 httpx.Client 가 닫히지 않고 남았음."""
    own = []
    try:
        return _add_shared_disk(db, tv, gb, who, pve, _own=own)
    finally:
        for c in own:
            c.close()


def _add_shared_disk(db: Session, tv: TestVM, gb, who: str = "", pve=None, _own=None) -> dict:
    """쓰던 세트에 공유 디스크 하나 더 — 1번 VM 이 만들어 갖고(세트 삭제 때 함께 지워짐), 나머지 VM 에 같은 볼륨·serial 로 붙인다.
    VM 은 켜진 채(핫플러그), 기존 디스크·데이터는 건드리지 않는다. 다른 VM 에 붙이다 실패하면 지우지 않고 그 VM 에 오류만 남김."""
    if not tv.group_id:
        raise HTTPException(400, "클러스터 세트의 VM 에만 공유 디스크를 추가할 수 있습니다")
    if tv.platform == aix.PLATFORM:
        raise HTTPException(400, "AIX 세트의 공유 디스크는 만들 때만 정할 수 있습니다")
    cfg = load_settings(db)
    d = cfg["disks"]
    with _disk_lock:
        group = [m for m in members(db, tv) if m.status != "삭제됨"]
        owner = next((m for m in group if m.group_idx == 1), None)
        if not owner or any(m.status != "사용 중" for m in group):
            raise HTTPException(400, "세트의 VM 이 모두 '사용 중'일 때만 추가할 수 있습니다")
        _not_stopped(group)
        try:
            gb = int(gb)
        except (TypeError, ValueError):
            raise HTTPException(400, "공유 디스크 크기는 GB 숫자로 넣으세요") from None
        shared = gb_list(owner.shared_disks)
        try:
            vols = json.loads(owner.shared_vols or "[]")
        except ValueError:
            vols = []
        if len(vols) != len(shared):
            raise HTTPException(400, "1번 VM 의 공유 디스크 정보가 맞지 않습니다 — 관리자 확인 필요")
        live = [g for g in shared if g]
        if len(live) + 1 > int(d["shared_max_count"]):
            raise HTTPException(400, f"공유 디스크는 {d['shared_max_count']}개까지입니다 (지금 {len(live)}개)")
        if not 1 <= gb <= int(d["shared_max_gb"]):
            raise HTTPException(400, f"공유 디스크는 하나에 1~{d['shared_max_gb']}GB 입니다")
        if sum(shared) + gb > int(d["shared_total_gb"]):
            raise HTTPException(400, f"공유 디스크 합계는 {d['shared_total_gb']}GB 까지입니다 (지금 {sum(shared)}GB)")
        if pve is None:
            pve = platform(db, cfg)
            _own.append(pve)                  # 여기서 만든 연결은 감싼 함수가 닫음
        st = cfg["proxmox"].get("storage") or "today_pool"
        serial = f"shared{len(shared) + 1}"
        opts = f"cache=none,discard=on,iothread=1,serial={serial}"
        node = _node(pve, owner, cfg)
        try:
            slot = _free_slot(pve.config(node, int(owner.ext_id)) or {})
            vol = _hotplug(pve, node, int(owner.ext_id), slot, f"{st}:{gb},{opts}")
        except proxmox.PveError as e:
            _log(db, owner.engineer_id, "공유 디스크 추가 실패", owner, f"{gb}G · {e}"[:200])
            db.commit()
            raise HTTPException(502, f"1번 VM 에 공유 디스크를 만들지 못했습니다: {e}") from None
        owner.shared_disks, owner.shared_vols = json.dumps(shared + [gb]), json.dumps(vols + [vol])
        _log(db, owner.engineer_id, "공유 디스크 추가", owner, f"{serial} {gb}G{' · ' + who if who else ''}")
        db.commit()
        failed = []
        for m in group:
            if m.id == owner.id:
                continue
            mnode = _node(pve, m, cfg)
            try:
                slot = _free_slot(pve.config(mnode, int(m.ext_id)) or {})
                _hotplug(pve, mnode, int(m.ext_id), slot, f"{vol},{opts}")
                m.shared_disks = json.dumps(gb_list(m.shared_disks) + [gb])
                _log(db, m.engineer_id, "공유 디스크 추가", m, f"{serial} {gb}G (1번 VM 볼륨)")
            except proxmox.PveError as e:
                m.error = f"공유 디스크 {serial} 를 붙이지 못함: {e}"[:1000]
                _log(db, m.engineer_id, "공유 디스크 추가 실패", m, f"{serial} · {e}"[:200])
                failed.append(m.name)
            db.commit()
        if failed:
            raise HTTPException(502, f"{owner.name} 에 {serial} ({gb}GB) 를 만들었지만 {', '.join(failed)} 에 붙이지 못했습니다 — "
                                     "VM 은 그대로 두었습니다(관리자 확인 필요)")
        return {"serial": serial, "gb": gb, "vms": [m.name for m in group]}


def _slot_of(conf: dict, vol: str, prefix: str = "scsi") -> Optional[str]:
    for k, v in conf.items():
        if k.startswith(prefix) and str(v).split(",")[0] == vol:
            return k
    return None


def _unplug(pve, node: str, vmid: int, key: str):
    """켜진 VM 에서 디스크 줄을 뺀다(핫언플러그). 재시작해야 빠지는 상태면 오류."""
    pve.configure(node, vmid, delete=key)
    if key in (pve.config(node, vmid) or {}):
        if any(p.get("key") == key for p in pve.pending(node, vmid)):
            raise proxmox.PveError("켜진 채로 빠지지 않아 '재시작 후 적용' 상태입니다 — VM 안에서 쓰는 중인지 확인")
        raise proxmox.PveError("디스크를 빼지 못했습니다")


def remove_shared_disk(db: Session, tv: TestVM, no, who: str = "", pve=None) -> dict:
    """pve 를 안 넘기면(포털 API·슬랙) 여기서 연결을 만들고 끝나면 닫는다 — 예전에는 httpx.Client 가 닫히지 않고 남았음."""
    own = []
    try:
        return _remove_shared_disk(db, tv, no, who, pve, _own=own)
    finally:
        for c in own:
            c.close()


def _remove_shared_disk(db: Session, tv: TestVM, no, who: str = "", pve=None, _own=None) -> dict:
    """세트의 공유 디스크 shared<no> 를 지운다 — 데이터 영구 삭제. 다른 VM 에서 먼저 떼고(볼륨은 그대로),
    모두 떼어지면 1번 VM 에서 빼고 볼륨까지 지운다. 하나라도 못 떼면 볼륨은 지우지 않는다.
    남은 디스크의 번호(VM 안 이름 …_sharedN)는 바뀌지 않게 목록 자리에 0 을 남긴다."""
    if not tv.group_id:
        raise HTTPException(400, "클러스터 세트의 VM 만 공유 디스크가 있습니다")
    if tv.platform == aix.PLATFORM:
        raise HTTPException(400, "AIX 세트의 공유 디스크는 세트를 지울 때 함께 지워집니다")
    cfg = load_settings(db)
    with _disk_lock:
        group = [m for m in members(db, tv) if m.status != "삭제됨"]
        owner = next((m for m in group if m.group_idx == 1), None)
        if not owner or any(m.status != "사용 중" for m in group):
            raise HTTPException(400, "세트의 VM 이 모두 '사용 중'일 때만 지울 수 있습니다")
        _not_stopped(group)
        shared = gb_list(owner.shared_disks)
        try:
            vols = json.loads(owner.shared_vols or "[]")
            no = int(str(no).lower().replace("shared", ""))
        except (ValueError, TypeError):
            raise HTTPException(400, "지울 공유 디스크를 shared1 처럼 고르세요") from None
        if not 1 <= no <= len(shared) or not shared[no - 1] or len(vols) != len(shared) or not vols[no - 1]:
            raise HTTPException(400, f"shared{no} 라는 공유 디스크가 없습니다")
        if sum(1 for g in shared if g) <= 1:
            raise HTTPException(400, "마지막 공유 디스크는 지울 수 없습니다 — 필요 없으면 세트를 지우세요")
        if pve is None:
            pve = platform(db, cfg)
            _own.append(pve)                  # 여기서 만든 연결은 감싼 함수가 닫음
        vol, gb, serial = vols[no - 1], shared[no - 1], f"shared{no}"
        for m in group:                          # 1) 다른 VM 에서 떼기 (볼륨은 남음 — 주인이 아니라서)
            if m.id == owner.id:
                continue
            mnode = _node(pve, m, cfg)
            try:
                key = _slot_of(pve.config(mnode, int(m.ext_id)) or {}, vol)
                if key:
                    _unplug(pve, mnode, int(m.ext_id), key)
            except proxmox.PveError as e:
                m.error = f"공유 디스크 {serial} 를 떼지 못함: {e}"[:1000]
                _log(db, m.engineer_id, "공유 디스크 삭제 실패", m, f"{serial} · {e}"[:200])
                db.commit()
                raise HTTPException(502, f"{m.name} 에서 {serial} 를 떼지 못해 디스크를 지우지 않았습니다: {e}") from None
            g = gb_list(m.shared_disks)
            if len(g) >= no:
                g[no - 1] = 0
                m.shared_disks = json.dumps(g)
            _log(db, m.engineer_id, "공유 디스크 삭제", m, f"{serial} {gb}G 뗌")
            db.commit()
        node = _node(pve, owner, cfg)     # 2) 1번 VM 에서 빼고 볼륨 삭제 (빼면 unusedN 으로 남음 → 그것도 지움)
        try:
            key = _slot_of(pve.config(node, int(owner.ext_id)) or {}, vol)
            if key:
                _unplug(pve, node, int(owner.ext_id), key)
            ukey = _slot_of(pve.config(node, int(owner.ext_id)) or {}, vol, "unused")
            if ukey:
                pve.configure(node, int(owner.ext_id), delete=ukey)
        except proxmox.PveError as e:
            owner.error = f"공유 디스크 {serial} 를 지우지 못함: {e}"[:1000]
            _log(db, owner.engineer_id, "공유 디스크 삭제 실패", owner, f"{serial} · {e}"[:200])
            db.commit()
            raise HTTPException(502, f"다른 VM 에서는 뗐지만 1번 VM 에서 {serial} 를 지우지 못했습니다(관리자 확인 필요): {e}") from None
        shared[no - 1], vols[no - 1] = 0, ""
        owner.shared_disks, owner.shared_vols = json.dumps(shared), json.dumps(vols)
        _log(db, owner.engineer_id, "공유 디스크 삭제", owner, f"{serial} {gb}G 삭제{' · ' + who if who else ''}")
        db.commit()
        return {"serial": serial, "gb": gb, "vms": [m.name for m in group]}


def _detach_added(db: Session, tv: TestVM):
    """나중에 더하다 실패한 VM 은 세트에서 뗀다 — 남아 있으면 세트 연장·추가가 '모두 사용 중' 조건에 막힘."""
    if tv.group_id and _added_later(db, tv):
        tv.group_id, tv.group_idx = "", 0


def _added_later(db: Session, tv: TestVM) -> bool:
    """세트를 다 만든 뒤 add_to_set 으로 더한 VM (via 끝에 ADDED — 목록의 '포털 · 세트에 추가')."""
    return bool(tv.group_id) and (tv.via or "").endswith(ADDED)


def members(db: Session, tv: TestVM) -> list:
    """같은 세트의 VM (순번 순). 단독 VM 이면 [tv]."""
    if not tv.group_id:
        return [tv]
    return db.query(TestVM).filter(TestVM.group_id == tv.group_id).order_by(TestVM.group_idx).all()


def extend_vm(db: Session, tv: TestVM, pve=None, pvc=None) -> TestVM:
    """세트의 VM 이면 세트 전체를 같이 연장한다(기한이 같아야 함께 지워짐).
    기한이 지나 꺼 둔 VM(stopped_at)은 다시 켠다 — 켜기에 실패하면 연장하지 않는다(502)."""
    cfg = load_settings(db)
    group = [m for m in members(db, tv) if m.status != "삭제됨"]
    if any(m.status != "사용 중" for m in group):
        raise HTTPException(400, "사용 중인 VM 만 연장할 수 있습니다" + (" (세트의 VM 이 모두 사용 중이어야 함)" if tv.group_id else ""))
    if (tv.extend_count or 0) >= cfg["extend_max"]:
        raise HTTPException(400, f"연장은 {cfg['extend_max']}번까지입니다 — 더 필요하면 새로 만드세요")
    stopped = [m for m in group if m.stopped_at]
    if stopped:
        conns = {"proxmox": pve, aix.PLATFORM: pvc}
        try:
            _power(db, cfg, conns, stopped, on=True)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"꺼 둔 VM 을 다시 켜지 못해 연장하지 않았습니다: {e}")
        finally:
            for k, c in conns.items():
                if c is not None and c is not {"proxmox": pve, aix.PLATFORM: pvc}[k] and hasattr(c, "close"):
                    try:
                        c.close()
                    except Exception:  # noqa: BLE001
                        pass
    base = max(date.fromisoformat(tv.expires_at), date.today()) if tv.expires_at else date.today()
    until, n = (base + timedelta(days=int(cfg["extend_days"]))).isoformat(), (tv.extend_count or 0) + 1
    for m in group:
        m.expires_at, m.extend_count, m.expire_note = until, n, ""
        _log(db, m.engineer_id, "VM 연장", m, f"{until} 까지" + (" · 다시 켬" if m.stopped_at else ""))
        m.stopped_at = ""
        if (m.error or "").startswith(EXPIRE_ERR):
            m.error = ""
    db.commit()
    return tv


# ── 기한 (expire_check — app.py _testvm_loop 가 EXPIRE_EVERY_MIN 마다) ──────────
# 기한 날까지 사용 → 기한 3일 전·당일 알림(슬랙 DM·대시보드·아침 알림) → 기한 다음 날 9시 끔 → 끈 다음 날 9시 삭제.
# 세트는 세트 전체가 함께. 꺼 둔 동안 연장하면 다시 켠다(extend_vm). 9시 전에는 아무것도 하지 않는다(밤에 갑자기 꺼지지 않게).
EXPIRE_HOUR = 9
NOTE_DAYS = 3
EXPIRE_EVERY_MIN = 10
EXPIRE_ERR = "기한 처리:"            # 끄기 실패 등 기한 처리 오류 글의 머리 (연장하면 지움)
_expire_last = {"at": None}


def days_left(tv: TestVM, today: date = None) -> Optional[int]:
    if not tv.expires_at or tv.status != "사용 중":
        return None
    return (date.fromisoformat(tv.expires_at) - (today or date.today())).days


def delete_day(tv: TestVM) -> str:
    """꺼 둔 VM 이 지워질 날 (끈 다음 날 EXPIRE_HOUR 시)."""
    if not tv.stopped_at:
        return ""
    return (date.fromisoformat(tv.stopped_at[:10]) + timedelta(days=1)).isoformat()


def _units(db: Session) -> list:
    """기한을 함께 쓰는 묶음 — 세트는 사용 중인 VM 전부(첫째 = 번호가 가장 앞), 단독은 한 대."""
    rows = (db.query(TestVM).filter(TestVM.status == "사용 중", TestVM.expires_at != "", TestVM.expires_at.isnot(None))
            .order_by(TestVM.group_idx).all())
    units = {}
    for tv in rows:
        units.setdefault(tv.group_id or tv.id, []).append(tv)
    return list(units.values())


def _power(db: Session, cfg: dict, conns: dict, vms: list, on: bool):
    """VM 켜기·끄기 (기한 처리). 지울 때와 같은 안전 확인(풀·이름·태그·VMID / PowerVC metadata)이 맞아야 한다.
    플랫폼에 이미 없는 VM 은 건너뜀. 연결은 conns 에 만들어 두고 같이 씀."""
    for tv in vms:
        plat = _plat(tv)
        if conns.get(plat) is None:
            conns[plat] = aix.client(db, cfg) if plat == aix.PLATFORM else platform(db, cfg)
        con = conns[plat]
        if plat == aix.PLATFORM:
            srv = con.server(tv.ext_id) if tv.ext_id else None
            if not srv:
                continue
            why = aix._safe_server(tv, srv)
            if why:
                raise powervc.PvcError(f"{tv.name} 안전 확인에 걸림: {why}")
            (con.start if on else con.stop)(tv.ext_id)
        else:
            vm = con.vm(int(tv.ext_id)) if (tv.ext_id or "").isdigit() else None
            if not vm:
                continue
            why = _safe_target(cfg, tv, vm)
            if why:
                raise proxmox.PveError(f"{tv.name} 안전 확인에 걸림: {why}")
            node = vm.get("node") or tv.node or cfg["proxmox"]["node"]
            running = vm.get("status") == "running"
            if on and not running:
                con.start(node, int(tv.ext_id))
            elif not on and running:
                con.stop(node, int(tv.ext_id))


def expire_check(db: Session = None, pve=None, pvc=None, now: datetime = None) -> list:
    """기한 처리 한 번. 알릴 일 [(묶음 첫 VM id, 'd3' | 'd0' | 'stopped' | 'deleted')] — 슬랙 DM 은 slackbot.notify_expire.
    주기 작업(db 없이 부름)은 EXPIRE_EVERY_MIN 분에 한 번만 돈다."""
    own = db is None
    now = now or datetime.now()
    if own:
        if _expire_last["at"] and (now - _expire_last["at"]).total_seconds() < EXPIRE_EVERY_MIN * 60:
            return []
        _expire_last["at"] = now
    if now.hour < EXPIRE_HOUR:
        return []
    db = db or SessionLocal()
    conns = {"proxmox": pve, aix.PLATFORM: pvc}
    today, events = now.date(), []
    try:
        cfg = load_settings(db)
        for unit in _units(db):
            head = unit[0]
            left = days_left(head, today)
            if left is None:
                continue
            if head.stopped_at:
                if head.stopped_at[:10] < today.isoformat():          # 끈 다음 날 → 삭제
                    try:
                        delete_vm(db, head, "기한 지남 — 자동 삭제")
                        events.append((head.id, "deleted"))
                    except HTTPException:                             # 세트에 아직 만드는 중인 VM 이 있음 → 다음에
                        pass
                continue
            if left < 0:                                              # 기한 다음 날 → 끄기
                try:
                    _power(db, cfg, conns, unit, on=False)
                except Exception as e:  # noqa: BLE001 — 다음 확인 때 다시 (오류는 VM 줄에 보임)
                    msg = f"{EXPIRE_ERR} 끄기 실패 — {e}"[:1000]
                    for m in unit:
                        if m.error != msg:
                            m.error = msg
                            _log(db, m.engineer_id, "VM 정지 실패", m, str(e)[:200])
                    db.commit()
                    continue
                stamp = now.strftime("%Y-%m-%d %H:%M:%S")
                for m in unit:
                    m.stopped_at, m.expire_note = stamp, "stopped"
                    if (m.error or "").startswith(EXPIRE_ERR):
                        m.error = ""
                    _log(db, m.engineer_id, "VM 정지", m, f"기한 {m.expires_at} 지남 — {delete_day(m)} {EXPIRE_HOUR}시 삭제")
                events.append((head.id, "stopped"))
            elif left == 0 and head.expire_note in ("", "d3"):
                for m in unit:
                    m.expire_note = "d0"
                events.append((head.id, "d0"))
            elif 0 < left <= NOTE_DAYS and not head.expire_note:
                for m in unit:
                    m.expire_note = "d3"
                events.append((head.id, "d3"))
            db.commit()
        return events
    finally:
        for c in conns.values():
            if own and c is not None and hasattr(c, "close"):
                try:
                    c.close()
                except Exception:  # noqa: BLE001
                    pass
        if own:
            db.close()


def expiring(db: Session, eng_id: str, today: date = None) -> list:
    """내 VM 중 기한이 NOTE_DAYS 일 안이거나 지난 것(꺼 둔 것 포함) — 대시보드 '확인할 것'·아침 알림.
    [{name, expires_at, left, stopped, delete_on}] 묶음(세트)마다 한 줄, 기한 순."""
    out = []
    for unit in _units(db):
        head = unit[0]
        if head.engineer_id != eng_id:
            continue
        left = days_left(head, today)
        if left is None or left > NOTE_DAYS:
            continue
        out.append({"name": f"세트 {head.group_name}" if head.group_id else head.name, "expires_at": head.expires_at,
                    "left": left, "stopped": bool(head.stopped_at), "delete_on": delete_day(head), "aix": _plat(head) == aix.PLATFORM})
    return sorted(out, key=lambda x: x["left"])


def expire_text(x: dict) -> str:
    """expiring 한 줄 → 사람이 읽는 글 (대시보드·아침 알림)."""
    if x["stopped"]:
        return f"{x['name']} — 기한 지나 꺼 둠, {x['delete_on'][5:].replace('-', '/')} {EXPIRE_HOUR}시 삭제 (연장하면 다시 켜짐)"
    if x["left"] < 0:
        return f"{x['name']} — 기한 {x['expires_at'][5:].replace('-', '/')} 지남, 곧 꺼짐"
    if x["left"] == 0:
        return f"{x['name']} — 오늘 기한, 내일 {EXPIRE_HOUR}시 꺼짐"
    return f"{x['name']} — 기한 D-{x['left']} ({x['expires_at'][5:].replace('-', '/')})"


def delete_vm(db: Session, tv: TestVM, who: str = "") -> TestVM:
    """세트의 VM 이면 세트 전체를 지운다(공유 디스크는 1번 VM 이 갖고 있어 1번을 마지막에 — _step_delete)."""
    group = members(db, tv)
    if any(m.status == "만드는 중" for m in group):
        raise HTTPException(400, ("세트의 VM 이 아직 만드는 중입니다" if tv.group_id else "만드는 중에는 지울 수 없습니다")
                            + " — 끝난 뒤(또는 실패 뒤) 지우세요")
    for m in group:
        if m.status in ("삭제 중", "삭제됨"):
            continue
        if not m.ext_id or (m.status == "실패" and m.deleted_at):
            # 플랫폼에 만들어진 것이 없음 / 만들다 실패해 정리까지 끝난 줄 → 목록에서 지우기만
            # (전에는 정리를 다시 돌고 끝나면 또 '실패'가 되어 지워지지 않았음 — 2026-12-11)
            m.status, m.step, m.deleted_at = "삭제됨", "", _now()
            _drop_lab(db, m)
        else:
            m.status, m.step, m.step_at = "삭제 중", "", _now()
        _log(db, m.engineer_id, "VM 삭제", m, who)
    db.commit()
    return tv


def _log(db: Session, eng_id: str, kind: str, tv: TestVM, result: str = ""):
    db.add(LabAccessLog(id=str(uuid.uuid4()), engineer_id=eng_id, server_name=tv.name, kind=kind,
                        target=tv.ip or "", username=tv.username or "", client_ip="", started_at=_now(), ended_at="",
                        result=result or f"{tv.os_name} · {tv.size}"))


# ── 사내 테스트서버 목록에 자동 등록 ───────────────
def _register_lab(db: Session, tv: TestVM):
    cfg = load_settings(db)
    extra = f" · 세트 {tv.group_name} {tv.group_idx}번" if tv.group_id else ""
    extra += f" · 클러스터 IP {tv.vip}" if tv.vip else ""
    memo = (aix.lab_memo(tv, cfg) if tv.platform == aix.PLATFORM
            else f"포털이 만든 테스트 VM · {disk_text(tv, cfg)}{extra} · 기한 {tv.expires_at} (테스트 VM 탭에서 연장·삭제)")
    srv = LabServer(id=str(uuid.uuid4()), engineer_id=tv.engineer_id, group_name=LAB_GROUP, name=tv.name, os=tv.os_name,
                    address=tv.ip, order_idx=0, memo=memo)
    acc = LabAccount(id=str(uuid.uuid4()), label="", username=tv.username, password=tv.password, order_idx=0)
    srv.accounts = [acc]
    srv.conns = [LabConn(id=str(uuid.uuid4()), kind=tv.conn, label="", host=tv.ip, port=None, account_id=acc.id, order_idx=0)]
    db.add(srv)
    tv.lab_server_id = srv.id


def _login_accounts(db: Session, vms: list) -> dict:
    """{VM id: 접속 버튼이 쓰는 LabAccount}. 처음에는 tv.username/password 와 같고, 접속 계정을 바꾸면 이쪽만 바뀐다."""
    by_srv = {v.lab_server_id: v for v in vms if v.lab_server_id}
    if not by_srv:
        return {}
    rows = (db.query(LabConn.server_id, LabAccount).join(LabServer, LabServer.id == LabConn.server_id)
            .join(LabAccount, (LabAccount.id == LabConn.account_id) & (LabAccount.server_id == LabServer.id))
            .filter(LabServer.id.in_(list(by_srv))).order_by(LabConn.order_idx.desc()).all())
    return {by_srv[sid].id: acc for sid, acc in rows}      # 접속이 여럿이면 첫째(order_idx 가 가장 앞)


def set_login(db: Session, tv: TestVM, username: str = "", password: Optional[str] = None, reset: bool = False) -> LabAccount:
    """접속 버튼(웹 SSH/RDP)이 쓰는 계정을 바꾼다. VM 안의 계정·비밀번호는 바꾸지 않는다.
    tv.username/password(만들 때 정한 계정)는 그대로 둔다 — 그 비밀번호는 포털에만 있어 되돌릴 때 필요."""
    if tv.status != "사용 중":
        raise HTTPException(400, "사용 중인 VM 만 접속 계정을 바꿀 수 있습니다")
    acc = _login_accounts(db, [tv]).get(tv.id)
    if not acc:
        raise HTTPException(400, "이 VM 의 접속 정보를 찾을 수 없습니다")
    if reset:
        acc.username, acc.password = tv.username, tv.password
    else:
        username = (username or "").strip()
        if not username or len(username) > 100 or any(ord(c) < 32 for c in username):
            raise HTTPException(400, "계정을 1~100자로 넣으세요 (도메인 계정은 도메인\\계정)")
        if username.startswith("\\") or username.endswith("\\"):
            raise HTTPException(400, "도메인 계정은 도메인\\계정 형식으로 넣으세요")
        if not password and username != acc.username:      # 예전 계정의 비밀번호를 다른 계정에 쓰면 계정이 잠길 수 있음
            raise HTTPException(400, "계정을 바꿀 때는 그 계정의 비밀번호도 넣으세요")
        acc.username = username
        if password:
            acc.password = secure_store.encrypt(password)
    _log(db, tv.engineer_id, "접속 계정 변경", tv, f"{acc.username}{' (처음 계정으로 되돌림)' if reset else ''}")
    db.commit()
    return acc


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


def tick(db: Session = None, pve=None, pvc=None):
    """진행 중인 VM 마다 한 단계씩. 한 VM 의 오류는 그 VM 만 실패로 두고 계속.
    플랫폼 연결(Proxmox / PowerVC)은 그 플랫폼 VM 이 있을 때만 만들고, 연결이 30분 넘게 안 되면 그 VM 을 실패로."""
    if not _tick_lock.acquire(blocking=False):
        return
    own = db is None
    db = db or SessionLocal()
    conns = {"proxmox": pve, aix.PLATFORM: pvc}
    try:
        jobs = db.query(TestVM).filter(TestVM.status.in_(("만드는 중", "삭제 중"))).all()
        if not jobs:
            return
        cfg = load_settings(db)
        for plat in {_plat(tv) for tv in jobs}:          # 연결부터 — 연결이 안 되는 플랫폼의 요청은 줄을 막지 않게(_waiting)
            if conns.get(plat) is None:
                try:
                    conns[plat] = aix.client(db, cfg) if plat == aix.PLATFORM else platform(db, cfg)
                except Exception as e:  # noqa: BLE001
                    conns[plat] = e
        wait = _waiting(db, jobs, down={k for k, c in conns.items() if isinstance(c, Exception)})
        for tv in jobs:
            if tv.id in wait:                   # 앞 요청을 다 만들 때까지 시작하지 않음 (이유는 오류 칸 = 화면·슬랙에 보임)
                if tv.step != QUEUE or tv.error != wait[tv.id]:
                    tv.error = wait[tv.id]
                    if tv.step != QUEUE:
                        _set(tv, QUEUE)
                    db.commit()
                continue
            if tv.status == "만드는 중" and tv.step == QUEUE:   # 차례가 옴 → 첫 단계부터
                tv.error = ""
                _set(tv, "pvc_deploy" if _plat(tv) == aix.PLATFORM else "clone")
            plat = _plat(tv)
            con = conns[plat]
            if isinstance(con, Exception):
                if _ago_min(tv.step_at) > 30:
                    _fail(db, tv, f"{'PowerVC' if plat == aix.PLATFORM else 'Proxmox'} 연결 안 됨: {con}")
                    db.commit()
                continue
            try:
                if plat == aix.PLATFORM:
                    (aix.step_create if tv.status == "만드는 중" else aix.step_delete)(db, tv, cfg, con)
                else:
                    (_step_create if tv.status == "만드는 중" else _step_delete)(db, tv, cfg, con)
            except (proxmox.PveError, powervc.PvcError, aixssh.SshError) as e:
                _fail(db, tv, str(e))
            except Exception as e:  # noqa: BLE001 — 한 VM 오류가 다른 VM 진행을 막지 않게
                _fail(db, tv, f"{type(e).__name__}: {e}")
            db.commit()
    finally:
        for c in conns.values():
            if own and c is not None and not isinstance(c, Exception) and hasattr(c, "close"):
                try:
                    c.close()
                except Exception:  # noqa: BLE001
                    pass
        if own:
            db.close()
        _tick_lock.release()


SW_QUEUE_MIN = 30          # AIX 소프트웨어 설치가 이만큼 지나면 다음 요청을 시작(설치 결과는 계속 기다림 — 사용자 결정 12-23)


def _started(tv: TestVM) -> bool:
    """플랫폼에 무엇이든 만들기 시작한 VM (복제·배포 요청을 보냄)."""
    return bool(tv.ext_id) or tv.step not in (QUEUE, "clone", "pvc_deploy")


def _waiting(db: Session, jobs: list, down=()) -> dict:
    """만들기 순서 — 먼저 들어온 요청(단독 VM 하나 / 세트 하나 / 세트에 더한 VM 하나)을 다 만든 뒤 다음 요청을 시작한다.
    Proxmox·AIX 구분 없이 한 줄로 선다: 한 번에 여럿을 만들면 AIX 의 긴 SSH 작업(디스크 설정·NIM 등록)이 진행 처리를 붙잡는 동안
    Proxmox VM 이 '시간 초과'로 지워졌고, 노드·저장소·NIM 서버도 한꺼번에 몰렸다.
    이미 시작한 요청은 끝까지 진행(재시작 전부터 여럿이 진행 중이어도 그대로). down = 지금 연결이 안 되는 플랫폼 —
    그 요청은 줄을 막지도 기다리지도 않고 예전처럼 30분 뒤 실패(tick). 돌려줌 = {기다릴 VM id: 이유 글}."""
    units = {}
    for tv in jobs:
        if tv.status == "만드는 중" and _plat(tv) not in down:
            key = tv.group_id if tv.group_id and not _added_later(db, tv) else tv.id
            units.setdefault(key, []).append(tv)
    # 들어온 순서 = 표의 줄 번호(rowid) — created_at 은 초 단위라 같은 초의 두 요청을 가르지 못함
    seq = dict(db.execute(text("SELECT id, rowid FROM test_vms WHERE status = '만드는 중'")).all())
    order = sorted(units.values(), key=lambda vs: min(seq.get(v.id, 0) for v in vs))
    running = [u for u in order if any(_started(v) for v in u)]
    # AIX 소프트웨어 설치(NIM, 최대 120분)는 SW_QUEUE_MIN 까지만 줄을 막는다 — 그 뒤로는 설치 결과를 기다리면서 다음 요청을 시작
    blocking = [u for u in running if any(v.status == "만드는 중" and _started(v)
                                          and not (v.step == "software" and _ago_min(v.step_at) >= SW_QUEUE_MIN) for v in u)]
    rest = [u for u in order if not any(u is r for r in running)]
    head = blocking[0] if blocking else (rest[0] if rest else None)
    if head is None:
        return {}
    h = head[0]
    what = h.group_name if h.group_id and not _added_later(db, h) else h.name
    who = db.query(Engineer.name).filter(Engineer.id == h.engineer_id).scalar() or ""
    sw = [v for v in head if v.status == "만드는 중"]
    sw = sw if sw and all(v.step == "software" for v in sw) else []     # 모두 설치만 남았으면 시작까지 남은 분
    until = (f"소프트웨어 설치 중 — 약 {max(1, round(SW_QUEUE_MIN - min(_ago_min(v.step_at) for v in sw)))}분 뒤 시작" if sw
             else "을(를) 다 만든 뒤 시작")
    out, n = {}, 0
    for u in rest:
        if u is head:
            continue
        n += 1
        for v in u:
            out[v.id] = f"앞 요청 {what}({who}) {until} · 대기 {n}번째"
    return out


def wait_note(db: Session, tv: TestVM) -> str:
    """방금 요청한 VM 이 앞 요청을 기다려야 하면 그 이유 글(요청 응답·슬랙 답에 씀), 바로 시작하면 ''."""
    return _waiting(db, db.query(TestVM).filter(TestVM.status == "만드는 중").all()).get(tv.id, "")


def _set(tv: TestVM, step: str, task: str = ""):
    tv.step, tv.task, tv.step_at = step, task, _now()


def _fail(db: Session, tv: TestVM, msg: str, cascade: bool = True):
    """만들기 실패 → 플랫폼에 만들어진 것이 있으면 지우러 감(끝나면 상태 '실패'). 삭제 실패 → '실패'로 멈춤(사람이 확인).
    세트는 하나라도 만들기에 실패하면 나머지도 함께 정리한다(반쪽 클러스터는 쓸 수 없음)."""
    if tv.status == "삭제 중":
        tv.status, tv.error = "실패", f"삭제 실패: {msg}"[:1000]
        _log(db, tv.engineer_id, "VM 삭제 실패", tv, msg[:200])
        return
    tv.error = msg[:1000]
    _log(db, tv.engineer_id, "VM 생성 실패", tv, msg[:200])
    tv.status = "삭제 중" if tv.ext_id else "실패"
    _set(tv, "")
    if tv.status == "실패":
        _detach_added(db, tv)
    if cascade and tv.group_id and not _added_later(db, tv):   # 나중에 더한 VM 은 그것만 정리(쓰던 세트·데이터는 그대로)
        for m in members(db, tv):
            if m.id != tv.id and m.status in ("만드는 중", "사용 중"):
                # 다 만든 VM 도 세트 실패로 정리 → 끝나면 '실패'(create_failed 가 SET_FAIL 글로 앎).
                # ready_at 은 그대로 둔다 — 비우면 _safe_target 이 다 만든 VM 의 태그 확인을 건너뛰었음
                _fail(db, m, f"세트의 {tv.name} {SET_FAIL}: {msg}", cascade=False)


SET_FAIL = "이(가) 실패해 함께 정리"


def create_failed(tv: TestVM) -> bool:
    """만들다 실패해 정리하는 VM 인지 (끝나면 '실패' + 오류 글 유지) — 다 만들기 전에 실패했거나, 세트의 다른 VM 실패로 함께 정리.
    Proxmox(_finish_delete)·AIX(step_delete) 공통."""
    return not tv.ready_at or SET_FAIL in (tv.error or "")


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
    # 토큰에는 풀 안 VM 만 보임 — 풀 밖 VM 이 범위 안 번호를 쓰면 매번 그 번호를 골라 clone 이 'already exists' 로 실패했음.
    # 고른 번호를 클러스터에 물어 확인(가짜 Proxmox 처럼 id_free 가 없으면 건너뜀)
    check = getattr(pve, "id_free", None)
    for n in range(int(p["vmid_min"]), int(p["vmid_max"]) + 1):
        if n not in taken and (check is None or check(n)):
            return n
    raise proxmox.PveError("남은 VM 번호가 없습니다")


def _pick_node(db: Session, tv: TestVM, cfg: dict, pve) -> str:
    """만들 노드 고르기: 설정 '만들 노드'(비면 켜진 노드 모두) 중
    (노드 메모리가 보이면 여유가 VM 메모리보다 큰 노드만) ① 같은 세트 VM 이 적은 노드(세트는 노드를 나눠야 노드 장애 시험이 됨) ② 남은 메모리가 많은 노드(토큰이 노드 메모리를 못 보면 건너뜀)
    ③ 포털 테스트 VM 메모리 합이 적은 노드 ④ 이름 순. 노드 목록을 못 읽으면 템플릿 노드."""
    p = cfg["proxmox"]
    want = [n.strip() for n in str(p.get("nodes") or "").split(",") if n.strip()]
    online = pve.nodes_online()
    cand = [n for n in online if not want or n in want]
    if not cand:
        if want and online:
            raise proxmox.PveError(f"VM 을 만들 노드({', '.join(want)})가 모두 꺼져 있습니다")
        return p["node"]
    free = pve.nodes_free()
    if not all(free.get(n, 0) > 0 for n in cand):
        free = {}
    room = _node_room(db, cfg, pve, tv.id)
    mem = int((_size(cfg, tv.size) or {}).get("mem_gb") or 0)
    if room and any(room.get(n, 0) >= mem for n in cand):     # 메모리가 남는 노드만 (세트라도 모자란 노드에 두지 않음)
        cand = [n for n in cand if room.get(n, 0) >= mem]
    load, same = dict.fromkeys(cand, 0), dict.fromkeys(cand, 0)
    for v in db.query(TestVM).filter(TestVM.status.in_(ACTIVE), TestVM.id != tv.id).all():
        if v.node in load:
            sz = _size(cfg, v.size) or {}
            load[v.node] += int(sz.get("mem_gb") or 0)
            if tv.group_id and v.group_id == tv.group_id:
                same[v.node] += 1
    return min(cand, key=lambda n: (same[n], -free.get(n, 0), load[n], n))


def _node(pve, tv: TestVM, cfg: dict) -> str:
    """VM 이 지금 있는 노드 (사람이 옮겼을 수 있어 클러스터에서 다시 확인, 못 찾으면 기록값)."""
    try:
        vm = pve.vm(int(tv.ext_id)) if (tv.ext_id or "").isdigit() else None
    except proxmox.PveError:
        vm = None
    if vm and vm.get("node") and vm["node"] != tv.node:
        tv.node = vm["node"]
    return tv.node or cfg["proxmox"]["node"]


def _step_create(db: Session, tv: TestVM, cfg: dict, pve):
    p, o, sz = cfg["proxmox"], _os(cfg, tv.os_key), _size(cfg, tv.size)
    if not o or not sz:
        raise proxmox.PveError("설정에서 OS·크기가 없어졌습니다")
    if _timed_out(tv, cfg):
        raise proxmox.PveError(f"'{STEP_NAMES.get(tv.step, tv.step)}' 단계가 시간 안에 끝나지 않았습니다")
    node = tv.node or p["node"]
    if tv.step == "clone":
        err = _capacity_error(db, cfg, pve, [(int(sz["mem_gb"]), _tv_disk_gb(tv, cfg))], skip_id=tv.id)
        if err:                                # 요청 뒤 다른 VM 이 자원을 썼으면 여기서 멈춤
            raise proxmox.PveError(err)
        vmid = _vmid_free(db, cfg, pve)
        target = _pick_node(db, tv, cfg, pve)
        upid = pve.clone(p["node"], int(o["template"]), vmid, tv.name, p["pool"], target=target)
        tv.ext_id, tv.node = str(vmid), target
        _set(tv, "cloning", upid)
    elif tv.step == "cloning":
        if not _task_done(pve, tv, "복제"):
            return
        disks = _disk_params(db, tv, p)
        if disks is None:                      # 세트의 2·3번: 1번 VM 이 공유 디스크를 만들 때까지 기다림
            return
        n = cfg["net"]
        desc = f"SE Portal 테스트 VM · {tv.created_at[:10]} · 기한 {tv.expires_at}"
        if tv.group_id:
            desc += f" · 세트 {tv.group_name} {tv.group_idx}번" + (" (공유 디스크 주인 — 마지막에 삭제)" if tv.group_idx == 1 else "")
        pve.configure(node, int(tv.ext_id), ciuser=tv.username, cipassword=secure_store.decrypt(tv.password),
                      ipconfig0=f"ip={tv.ip}/{n['prefix']},gw={n['gateway']}", nameserver=n["dns"],
                      cores=int(sz["cores"]), memory=int(sz["mem_gb"]) * 1024, tags=TAG, ciupgrade=0,
                      description=desc, **disks)
        shared = gb_list(tv.shared_disks)
        if tv.group_idx == 1 and shared:       # 만든 공유 디스크의 볼륨 이름 → 나머지 VM 이 붙임
            conf = pve.config(node, int(tv.ext_id)) or {}
            vols = [str(conf.get(f"scsi{i}") or "").split(",")[0] for i in range(1, len(shared) + 1)]
            if not all(vols):
                raise proxmox.PveError("공유 디스크를 만들었는데 VM 설정에서 찾지 못했습니다")
            tv.shared_vols = json.dumps(vols)
        pve.resize(node, int(tv.ext_id), "scsi0", f"{os_disk_gb(tv, cfg)}G")
        _set(tv, "startwait")
        _start_in_turn(db, tv, node, pve)
    elif tv.step == "startwait":
        _start_in_turn(db, tv, node, pve)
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


def _start_in_turn(db: Session, tv: TestVM, node: str, pve):
    """세트는 한 대씩 켠다 — 앞 번호 VM 이 아직 켜지기 전(복제·켜기 대기·켜는 중)이면 기다린다.
    같은 초에 두 대를 켜면 Proxmox 가 systemd scope 완료 신호를 못 받고 시작 작업이 멈춘 일이 있었다(2026-12-08 t-ha-test)."""
    if tv.group_id:
        before = [m for m in members(db, tv) if (m.group_idx or 0) < (tv.group_idx or 0) and m.status == "만드는 중"
                  and m.step in ("clone", "cloning", "startwait", "starting")]
        if before:
            tv.error = f"{before[0].name} 이(가) 켜진 뒤에 켭니다 — 기다리는 중"
            return
    tv.error = ""
    _set(tv, "starting", pve.start(node, int(tv.ext_id)))


def _disk_params(db: Session, tv: TestVM, p: dict) -> Optional[dict]:
    """추가 디스크 설정 → {"scsi1": …}. scsi1~ 공유 디스크(세트 모든 VM 에서 같은 번호·serial), 그 뒤 데이터 디스크.
    새 디스크는 '저장소:GB'(Proxmox 가 만듦, Ceph 라 thin), 공유 디스크는 1번 VM 의 볼륨을 그대로 붙인다(cache=none).
    세트의 2·3번인데 1번이 아직 공유 디스크를 못 만들었으면 None(기다림)."""
    st = p.get("storage") or "today_pool"
    shared, out = gb_list(tv.shared_disks), {}
    if shared and tv.group_idx != 1:
        owner = next((m for m in members(db, tv) if m.group_idx == 1), None)
        if not owner or owner.status not in ("만드는 중", "사용 중"):
            raise proxmox.PveError("세트의 1번 VM 이 없어 공유 디스크를 붙일 수 없습니다")
        try:
            vols = json.loads(owner.shared_vols or "[]")
        except ValueError:
            vols = []
        if len(vols) < len(shared):
            tv.error = "1번 VM 이 공유 디스크를 만드는 중 — 기다리는 중"
            return None
        tv.error = ""
        for i, vol in enumerate(vols[:len(shared)], 1):
            if shared[i - 1] and vol:             # 지운 공유 디스크는 건너뜀 — 남은 디스크 번호(serial)는 그대로
                out[f"scsi{i}"] = f"{vol},cache=none,discard=on,iothread=1,serial=shared{i}"
    else:
        for i, gb in enumerate(shared, 1):
            out[f"scsi{i}"] = f"{st}:{gb},cache=none,discard=on,iothread=1,serial=shared{i}"
    for j, gb in enumerate(gb_list(tv.data_disks), 1):
        out[f"scsi{len(shared) + j}"] = f"{st}:{gb},discard=on,iothread=1,serial=data{j}"
    return out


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
    if tv.step in ("", "stopping", "waitpeers"):
        if tv.step == "stopping" and not _task_done(pve, tv, "끄기"):
            return
        vm = pve.vm(int(tv.ext_id)) if (tv.ext_id or "").isdigit() else None
        if vm is None:                         # 이미 없음 (복제 전 실패·사람이 지움)
            return _finish_delete(db, tv)
        why = _safe_target(cfg, tv, vm)
        if why:
            raise proxmox.PveError(f"안전 확인에 걸려 지우지 않음: {why}")
        if vm.get("node") and vm["node"] != node:    # 사람이 다른 노드로 옮긴 VM
            node = tv.node = vm["node"]
        if vm.get("status") == "running":
            if tv.step == "stopping":          # 끄기 작업은 끝났는데 아직 켜져 있음 → 다음 tick 에 다시 확인
                return
            _set(tv, "stopping", pve.stop(node, int(tv.ext_id)))
            return
        if tv.group_idx == 1 and tv.shared_vols:
            # 공유 디스크 주인: 다른 VM 이 다 지워진 뒤에 지운다 (Proxmox 는 VM 을 지울 때 그 VM 번호의 디스크만 지움 →
            # 2·3번을 먼저 지워도 공유 디스크는 남고, 1번을 지울 때 함께 지워진다)
            peers = [m for m in members(db, tv) if m.id != tv.id]
            if any(m.status == "실패" and (m.error or "").startswith("삭제 실패") for m in peers):
                raise proxmox.PveError("세트의 다른 VM 삭제가 실패해 공유 디스크를 지우지 않았습니다 — 관리자 확인 필요")
            if any(m.status in ("삭제 중", "만드는 중", "사용 중") for m in peers):
                if tv.step != "waitpeers":
                    _set(tv, "waitpeers")
                return
        _set(tv, "destroying", pve.destroy(node, int(tv.ext_id)))
    elif tv.step == "destroying":
        if _task_done(pve, tv, "삭제"):
            _finish_delete(db, tv)


def _finish_delete(db: Session, tv: TestVM):
    failed = bool(tv.error) and create_failed(tv)      # 만들다 실패해 정리한 것
    tv.status = "실패" if failed else "삭제됨"
    tv.deleted_at = _now()
    if failed:
        _detach_added(db, tv)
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
    os_disk_gb: int = 0                 # 0 = 크기의 기본값
    data_disks: list = []               # [GB, …] VM 마다
    count: int = 1                      # 2 이상 = 클러스터 세트
    shared_disks: list = []             # 세트 공유 디스크 [GB, …]
    vip: bool = False                   # 세트: 클러스터 가상 IP 하나 더 잡아 둠


def _vm_dict(tv: TestVM, owner: str = "", acc: Optional[LabAccount] = None):
    left = None
    if tv.expires_at and tv.status == "사용 중":
        left = (date.fromisoformat(tv.expires_at) - date.today()).days
    return {"id": tv.id, "name": tv.name, "os_key": tv.os_key, "os_name": tv.os_name, "size": tv.size, "ip": tv.ip,
            "username": tv.username, "conn": tv.conn, "status": tv.status, "step": tv.step,
            # login = 접속 버튼이 쓰는 계정, login_changed = 만들 때 정한 계정과 다름(처음에는 암호문까지 같음)
            "login": acc.username if acc else tv.username,
            "login_changed": bool(acc and (acc.username != tv.username or acc.password != tv.password)),
            "step_name": STEP_NAMES.get(tv.step or "", tv.step), "error": tv.error or "", "via": tv.via, "memo": tv.memo or "",
            "created_at": tv.created_at, "ready_at": tv.ready_at, "expires_at": tv.expires_at, "days_left": left,
            "extend_count": tv.extend_count or 0, "deleted_at": tv.deleted_at, "ext_id": tv.ext_id,
            "lab_server_id": tv.lab_server_id, "engineer_id": tv.engineer_id, "owner": owner,
            "os_disk_gb": tv.os_disk_gb or 0, "data_disks": gb_list(tv.data_disks), "shared_disks": gb_list(tv.shared_disks),
            "group_id": tv.group_id or "", "group_name": tv.group_name or "", "group_idx": tv.group_idx or 0, "vip": tv.vip or "",
            "node": tv.node or "", "platform": _plat(tv), "pool": tv.pool or "", "software": aix._jl(tv.software),
            "disk_map": tv.disk_map or "", "stopped_at": tv.stopped_at or "", "delete_on": delete_day(tv),
            "expire_hour": EXPIRE_HOUR}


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
    rows = q.order_by(TestVM.created_at.desc(), TestVM.group_idx).limit(200).all()
    names = {e.id: e.name for e in db.query(Engineer).all()}
    active = db.query(TestVM).filter(TestVM.status.in_(ACTIVE)).all()
    logins = _login_accounts(db, rows)
    import slackbot
    team = (slackbot.STATUS.get("error") or "").split(" · ")[0] if slackbot.STATUS.get("state") == "연결됨" else ""
    return {"configured": configured(cfg), "slack": {"on": bool(team), "team": team},     # 사용법 탭의 워크스페이스 이름
            "vms": [_vm_dict(v, names.get(v.engineer_id, ""), logins.get(v.id)) for v in rows],
            "options": {"os": [{**{k: o[k] for k in ("key", "name", "conn", "min_size")}, "min_disk_gb": o.get("min_disk_gb", 20)}
                               for o in cfg["os"] if o.get("enabled")],
                        "sizes": cfg["sizes"], "days": cfg["days"], "extend_days": cfg["extend_days"], "extend_max": cfg["extend_max"],
                        "disks": cfg["disks"]},
            "quota": {"mine": sum(1 for v in active if v.engineer_id == eng_id and _plat(v) == "proxmox"), "per_user": cfg["per_user"],
                      "used": sum(1 for v in active if _plat(v) == "proxmox"), "total": cfg["total"], "win_per_user": cfg["win_per_user"]},
            # AIX 탭 (PowerVC) — 설정·고를 것·한도가 따로
            "aix": {"configured": aix.configured(cfg), "options": {**aix.options(cfg), "days": cfg["days"],
                                                                   "extend_days": cfg["extend_days"], "extend_max": cfg["extend_max"]},
                    "quota": {"mine": sum(1 for v in active if v.engineer_id == eng_id and _plat(v) == aix.PLATFORM),
                              "per_user": cfg["powervc"]["per_user"], "used": sum(1 for v in active if _plat(v) == aix.PLATFORM),
                              "total": cfg["powervc"]["total"]}}}


@router.post("")
def create_vm(eng_id: str, data: VMIn, db: Session = Depends(get_db)):
    if data.count > 1:
        rows = request_set(db, eng_id, data.name, data.os_key, data.size, data.count, data.shared_disks,
                           data.os_disk_gb, data.data_disks, data.vip, data.memo, "포털")
        return {**_vm_dict(rows[0]), "set": [{"name": t.name, "ip": t.ip} for t in rows], "wait": wait_note(db, rows[0])}
    tv = request_vm(db, eng_id, data.name, data.os_key, data.size, data.memo, "포털", data.os_disk_gb, data.data_disks)
    return {**_vm_dict(tv), "wait": wait_note(db, tv)}


class AixIn(BaseModel):
    name: str
    image: str
    pool: str
    size: str
    count: int = 1                      # 2~3 = 세트 (t-이름-1 …)
    data_disks: list = []               # [GB, …] VM 마다
    shared_disks: list = []             # 세트 공유 디스크 [GB, …] (multiattach, no_reserve)
    software: list = []                 # NIM 으로 설치할 소프트웨어 키
    vip: bool = False                   # 세트: 클러스터 서비스 IP 하나 잡아 둠
    memo: str = ""


@router.post("/aix")
def create_aix(eng_id: str, data: AixIn, db: Session = Depends(get_db)):
    rows = aix.request(db, eng_id, data.name, data.image, data.pool, data.size, data.count, data.data_disks,
                       data.shared_disks, data.software, data.vip, data.memo, "포털")
    return {**_vm_dict(rows[0]), "set": [{"name": t.name} for t in rows], "wait": wait_note(db, rows[0])}


@router.post("/{vid}/add")
def add_vm(eng_id: str, vid: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    tv = add_to_set(db, _get_vm(db, vid, user))
    return {**_vm_dict(tv), "wait": wait_note(db, tv)}


class DiskIn(BaseModel):
    gb: int


@router.delete("/{vid}/shared-disk/{no}")
def shared_disk_remove(eng_id: str, vid: str, no: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    tv = _get_vm(db, vid, user)
    who = "" if tv.engineer_id == user["engineer_id"] else f"관리자 {user.get('username', '')}"
    return remove_shared_disk(db, tv, no, who)


@router.post("/{vid}/shared-disk")
def shared_disk(eng_id: str, vid: str, data: DiskIn, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    tv = _get_vm(db, vid, user)
    who = "" if tv.engineer_id == user["engineer_id"] else f"관리자 {user.get('username', '')}"
    return add_shared_disk(db, tv, data.gb, who)


@router.post("/{vid}/extend")
def extend(eng_id: str, vid: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return _vm_dict(extend_vm(db, _get_vm(db, vid, user)))


@router.delete("/{vid}")
def delete(eng_id: str, vid: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    tv = _get_vm(db, vid, user)
    who = "" if tv.engineer_id == user["engineer_id"] else f"관리자 {user.get('username', '')}"
    return _vm_dict(delete_vm(db, tv, who))


class LoginIn(BaseModel):
    username: str = ""
    password: Optional[str] = None      # 비우면 지금 비밀번호 그대로 (계정이 같을 때만)
    reset: bool = False                 # 만들 때 정한 계정으로 되돌림


@router.put("/{vid}/login")
def change_login(eng_id: str, vid: str, data: LoginIn, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    tv = _get_vm(db, vid, user)
    if tv.engineer_id != user["engineer_id"]:       # 접속 버튼은 만든 사람만 쓰므로 관리자도 남의 것은 바꾸지 않음
        raise HTTPException(403, "VM 을 만든 사람만 접속 계정을 바꿀 수 있습니다")
    return _vm_dict(tv, "", set_login(db, tv, data.username, data.password, data.reset))


@router.get("/{vid}/password")
def password(eng_id: str, vid: str, request: Request, first: bool = False, db: Session = Depends(get_db),
             user: dict = Depends(get_current_user)):
    """접속 계정의 비밀번호. first=1 이면 만들 때 정한 계정의 비밀번호(접속 계정을 바꿔도 남아 있음)."""
    tv = _get_vm(db, vid, user)
    if tv.status != "사용 중":
        raise HTTPException(400, "사용 중인 VM 만 볼 수 있습니다")
    src = (None if first else _login_accounts(db, [tv]).get(tv.id)) or tv
    db.add(LabAccessLog(id=str(uuid.uuid4()), engineer_id=user["engineer_id"], server_name=tv.name, kind="비밀번호 보기",
                        target=tv.ip, username=src.username, client_ip=request.client.host if request.client else "",
                        started_at=_now(), ended_at="", result="테스트 VM"))
    db.commit()
    return {"password": secure_store.decrypt(src.password)}


# ── 관리자 설정 ───────────────────────────────────
class SettingsIn(BaseModel):
    data: dict


def _all_accounts(db: Session, eng_id: str):
    """PowerVC·NIM 계정으로 고를 수 있는 것 = 관리자 본인의 사내 테스트서버 계정 (비밀번호는 거기 암호화 저장)."""
    rows = (db.query(LabAccount, LabServer).join(LabServer, LabServer.id == LabAccount.server_id)
            .filter(LabServer.engineer_id == eng_id).order_by(LabServer.name).all())
    return [{"id": a.id, "label": f"{s.name} · {a.username}"} for a, s in rows if "!" not in (a.username or "")]


def _token_accounts(db: Session, eng_id: str):
    rows = (db.query(LabAccount, LabServer).join(LabServer, LabServer.id == LabAccount.server_id)
            .filter(LabServer.engineer_id == eng_id).all())
    return [{"id": a.id, "label": f"{s.name} · {a.username}"} for a, s in rows if "!" in (a.username or "")]


def _fp(pem: str) -> str:
    try:
        return proxmox.cert_fingerprint(pem) if pem else ""
    except (ValueError, TypeError):            # 저장된 값이 인증서가 아님 — 연결 시험을 다시 하면 바뀜
        return ""


@router.get("/settings")
def get_settings(eng_id: str, db: Session = Depends(get_db), user: dict = Depends(require_admin)):
    import slackbot
    cfg = load_settings(db)
    pem = cfg["proxmox"].get("cert") or ""
    sl = cfg["slack"]
    cfg["slack"] = {"enabled": bool(sl.get("enabled")), "portal_url": sl.get("portal_url", ""),
                    "bot_set": bool(sl.get("bot_token")), "app_set": bool(sl.get("app_token"))}   # 토큰은 내려주지 않음
    ppem = cfg["powervc"].get("cert") or ""
    return {"data": cfg, "accounts": _token_accounts(db, eng_id), "slack_status": dict(slackbot.STATUS),
            "fingerprint": _fp(pem), "configured": configured(cfg),
            "aix": {"accounts": _all_accounts(db, eng_id), "fingerprint": _fp(ppem),
                    "configured": aix.configured(cfg)}}


def _clean_settings(d: dict, cur: dict) -> dict:
    out = copy.deepcopy(cur)
    try:
        if "enabled" in d:
            out["enabled"] = bool(d["enabled"])
        p = d.get("proxmox") or {}
        for k in ("url", "account_id", "node", "pool", "storage", "nodes"):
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
                            "min_disk_gb": max(10, min(500, int(o.get("min_disk_gb") or 20))),
                            "enabled": bool(o.get("enabled"))})
            if len({o["key"] for o in oss}) != len(oss):
                raise ValueError("OS 키가 겹칩니다")
            out["os"] = oss
        if "sizes" in d:
            out["sizes"] = [{"key": str(s["key"]).strip(), "name": str(s.get("name") or s["key"]).strip(),
                             "cores": max(1, min(32, int(s["cores"]))), "mem_gb": max(1, min(128, int(s["mem_gb"]))),
                             "disk_gb": max(10, min(500, int(s["disk_gb"])))} for s in d["sizes"]]
        dk = d.get("disks") or {}
        for k, lo, hi in (("os_max_gb", 20, 1000), ("data_max_count", 0, 8), ("data_max_gb", 1, 1000), ("data_total_gb", 1, 4000),
                          ("shared_max_count", 1, 8), ("shared_max_gb", 1, 1000), ("shared_total_gb", 1, 4000),
                          ("set_min", 2, 4), ("set_max", 2, 4)):
            if k in dk:
                out["disks"][k] = max(lo, min(hi, int(dk[k])))
        if out["disks"]["set_max"] < out["disks"]["set_min"]:
            raise ValueError("세트 VM 수는 최소 ≤ 최대")
        sl = d.get("slack") or {}
        if "enabled" in sl:
            out["slack"]["enabled"] = bool(sl["enabled"])
        if "portal_url" in sl:
            u = str(sl["portal_url"] or "").strip().rstrip("/")
            if u and not re.fullmatch(r"https://[A-Za-z0-9.\-]+(:\d+)?", u):
                raise ValueError("포털 주소는 https://주소 형식 (예: https://portal.example.com)")
            out["slack"]["portal_url"] = u
        for k, pre in (("bot_token", "xoxb-"), ("app_token", "xapp-")):
            v = str(sl.get(k) or "").strip()          # 빈 값 = 그대로 둠
            if v:
                if not v.startswith(pre) or len(v) > 300 or re.search(r"\s", v):
                    raise ValueError(f"{'봇' if k == 'bot_token' else '앱'} 토큰은 {pre} 로 시작해야 합니다")
                out["slack"][k] = secure_store.encrypt(v)
            if sl.get(k + "_clear"):
                out["slack"][k] = ""
        if "powervc" in d:
            out["powervc"] = aix.clean_settings(d["powervc"] or {}, out["powervc"])
        for k, lo, hi in (("days", 1, 90), ("extend_days", 1, 30), ("extend_max", 0, 10), ("per_user", 0, 20),
                          ("total", 0, 100), ("win_per_user", 0, 10)):            # 한도 0 = 무제한
            if k in d:
                out[k] = max(lo, min(hi, int(d[k])))
        if "capacity" in d:
            c = d["capacity"] or {}
            for k, lo, hi in (("mem_free_gb", 0, 512), ("disk_free_pct", 0, 90)):
                if k in c:
                    out["capacity"][k] = max(lo, min(hi, int(c[k])))
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(400, f"설정 값 오류: {e}")
    return out


@router.put("/settings")
def put_settings(eng_id: str, body: SettingsIn, db: Session = Depends(get_db), user: dict = Depends(require_admin)):
    cur = load_settings(db)
    cfg = _clean_settings(body.data, cur)
    # 계정은 새로 고를 때만 '내 계정'인지 본다 — 다른 관리자가 골라 둔 계정은 그대로 두고 다른 칸만 저장할 수 있게
    # (화면 목록에는 내 계정만 있어 예전에는 빈 값으로 저장돼 VM 만들기·기한 처리가 멈췄음)
    pacc = cfg["proxmox"].get("account_id")
    if pacc and pacc != cur["proxmox"].get("account_id") and not any(a["id"] == pacc for a in _token_accounts(db, eng_id)):
        raise HTTPException(400, "토큰 계정은 내 테스트 서버 목록에 등록된 API 토큰(이름에 ! 가 있는 계정)만 고를 수 있습니다")
    mine = {a["id"] for a in _all_accounts(db, eng_id)}
    for what, acc, old in (("PowerVC", cfg["powervc"].get("account_id"), cur["powervc"].get("account_id")),
                           ("NIM", cfg["powervc"]["nim"].get("account_id"), cur["powervc"]["nim"].get("account_id"))):
        if acc and acc != old and acc not in mine:
            raise HTTPException(400, f"{what} 계정은 내 테스트 서버 목록에 등록된 계정만 고를 수 있습니다")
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


@router.post("/settings/aix-test")
def aix_test(eng_id: str, db: Session = Depends(get_db), user: dict = Depends(require_admin)):
    """PowerVC 연결 시험: 인증서를 받아 저장(지문) → 로그인 → 이미지·플레이버·네트워크·템플릿 + NIM lpp_source 목록."""
    cfg = load_settings(db)
    try:
        r = aix.test_settings(db, cfg)
    except (powervc.PvcError, OSError) as e:
        raise HTTPException(400, f"연결 실패: {e}")
    save_settings(db, cfg)
    return r


@router.post("/settings/slack-test")
def slack_test(eng_id: str, db: Session = Depends(get_db), user: dict = Depends(require_admin)):
    """저장된 봇 토큰으로 슬랙에 붙어 보고(auth.test), 바로 연결을 다시 맞춘다."""
    import slackbot
    bot, app = slackbot.tokens(load_settings(db))
    if not bot or not app:
        raise HTTPException(400, "봇 토큰(xoxb-)과 앱 토큰(xapp-)을 먼저 저장하세요")
    try:
        who = slackbot.check_token(bot)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"슬랙 연결 실패: {e}")
    import os
    if os.environ.get("SE_PORTAL_NO_BG") != "1":
        threading.Thread(target=slackbot.ensure_running, daemon=True).start()
    return {"ok": True, "who": who}
