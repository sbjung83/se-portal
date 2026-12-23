"""AIX 테스트 VM (IBM PowerVC) — 요청 규칙과 만들기·지우기 단계. routers/testvm.py 의 목록·연장·삭제 요청·주기 작업(tick)을
같이 쓰고, 플랫폼이 'powervc' 인 VM 의 단계만 여기서 진행한다(PowerVC 호출은 vmplat/powervc.py, SSH 는 vmplat/aixssh.py).

만들기 단계 (VM 마다, tick 한 번에 한 걸음):
  pvc_deploy   PowerVC 배포 요청 — 고른 풀의 이미지(풀마다 이미지 볼륨을 그 풀 템플릿으로 복제해 등록해 둔 것)·플레이버·네트워크,
               cloud-init(호스트 이름·root 비밀번호·SSH 비밀번호 로그인). IP 는 PowerVC 네트워크가 줌. 세트 1번은 클러스터 IP 포트도 잡음
  pvc_building PowerVC 상태 ACTIVE + IP → 부팅 볼륨 크기
  booting      SSH 22 + root 비밀번호 로그인
  pvc_volumes  데이터 볼륨(VM 마다)·공유 볼륨(세트 1번이 multiattach 로 만들고 모두 붙임)을 만들어 하나씩 붙임
  aix_setup    cfgmgr → 볼륨 WWN 으로 hdisk 찾기(이름표 disk_map) → 공유 디스크 reserve_policy=no_reserve → 세트 /etc/hosts
  nim_define   (소프트웨어를 고르면) NIM 서버 /etc/hosts + VM 에서 niminit(nimsh) → NIM 서버에서 nim -o cust 를 뒤에서 실행
  software     NIM 서버의 결과 파일을 기다림 — 실패해도 VM 은 쓸 수 있게 '사용 중' + 오류 글
지우기: NIM 정리(포털이 등록한 것만 — /etc/hosts 의 '# se-portal' 표시) → 서버 삭제(이름·metadata se-portal-id 확인) →
  데이터 볼륨 삭제, 세트 1번은 다른 VM 이 다 지워진 뒤 공유 볼륨·클러스터 IP 포트 삭제(se-portal 표시 확인).
"""
import json
import re
import shlex
import uuid
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import HTTPException

import secure_store
import sshtrust
from database import LabAccount, TestVM
from vmplat import aixssh, powervc

PLATFORM = "powervc"
VIP_PENDING = "잡는 중"
NAME_OK = re.compile(r"^t-[a-z0-9-]{1,40}$")                # 셸에 넣는 VM 이름 (요청 때 검사한 것 — 한 번 더)
LPP_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,60}$")


def lpp_list(v) -> list:
    """설정의 lpp_source 칸 — 띄어 쓴 순서대로: 첫째 = 기본 설치본(파일셋 설치), 그 뒤 = 패치(update_all).
    NIM 매체 폴더 규칙: bff_packages/<제품>/<릴리스>/base_<레벨> · fp_<레벨> (2026-12-11 사용자 결정)."""
    return str(v or "").split()
FS_RE = re.compile(r"^[A-Za-z0-9_.+\-* ]{1,1000}$")

DEFAULTS = {
    "enabled": False,
    "url": "https://192.168.0.199", "account_id": "", "project": "ibm-default", "cert": "",
    "network": "TEST-VM VLAN2",
    # 이미지: 풀마다 이미지 id (풀의 이미지 = 이미지 볼륨을 그 풀 템플릿으로 복제해 등록한 것 — 기획서 12장)
    "images": [],                    # [{"key", "name", "aix"(AIX 버전 7.2 — 비면 이름에서 어림), "pools": {"SourcePool": "<id>", …}, "enabled"}]
    "pools": [{"key": "SourcePool", "name": "SourcePool", "vtype": "testvm SourcePool"},
              {"key": "DestPool", "name": "DestPool", "vtype": "testvm DestPool"}],
    "sizes": [{"key": "tiny", "name": "tiny", "flavor": "tiny", "cores": 1, "mem_gb": 4},
              {"key": "small", "name": "small", "flavor": "small", "cores": 2, "mem_gb": 8},
              {"key": "medium", "name": "medium", "flavor": "medium", "cores": 4, "mem_gb": 16}],
    "boot_min": 25, "per_user": 5, "total": 6, "set_max": 5,   # 세트 최대 5대 (12-11 사용자 결정)
    "disks": {"data_max_count": 4, "data_max_gb": 100, "data_total_gb": 200,
              "shared_max_count": 4, "shared_max_gb": 100, "shared_total_gb": 200},
    "nim": {"account_id": "", "host": "", "master": "", "master_ip": ""},
    # NIM cust 로 설치할 소프트웨어 — 줄 하나 = 제품 + 버전(같은 제품의 다른 버전은 줄을 더 둠, 키는 줄마다 달라야). lpp_source 가 비면 '매체 준비 안 됨'
    # aix = 설치되는 AIX 버전들 띄어 씀(비면 모두) — 만들 때 고른 이미지의 AIX 버전에 맞는 것만 보이고 고를 수 있음
    "software": [
        {"key": "powerha", "name": "IBM PowerHA SystemMirror", "product": "IBM PowerHA SystemMirror", "version": "", "lpp_source": "", "enabled": True,
         "filesets": "cluster.es.server cluster.es.client cluster.es.cspoc cluster.es.nfs cluster.license cluster.adt.es "
                     "cluster.man.en_US.es.data cluster.msg.en_US.es"},
        {"key": "scale", "name": "IBM Storage Scale", "product": "IBM Storage Scale", "version": "", "lpp_source": "", "enabled": True,
         "filesets": "gpfs.base gpfs.ext gpfs.gskit gpfs.msg.en_US gpfs.license.std gpfs.compression gpfs.docs.data"},
        {"key": "protector", "name": "IBM Storage Protector 클라이언트", "product": "IBM Storage Protector 클라이언트", "version": "", "lpp_source": "", "enabled": True,
         "filesets": "GSKit8.gskcrypt64.ppc.rte GSKit8.gskssl64.ppc.rte tivoli.tsm.client.api.64bit "
                     "tivoli.tsm.client.ba.64bit.base tivoli.tsm.client.ba.64bit.common tivoli.tsm.client.ba.64bit.image "
                     "tivoli.tsm.filepath.rte"},
        {"key": "openxlc", "name": "IBM XL C/C++", "product": "IBM XL C/C++", "version": "", "lpp_source": "", "enabled": True,
         "filesets": "xlCcmp.16.1.0 xlCcmp.16.1.0.lib xlCcmp.16.1.0.license xlCcmp.16.1.0.ndi xlCcmp.16.1.0.tools "
                     "xlccmp.16.1.0 xlccmp.16.1.0.lib xlccmp.16.1.0.license xlccmp.16.1.0.ndi xlC.rte xlC.aix61.rte "
                     "xlC.adt.include xlC.msg.en_US.rte libc++.rte xlmass.9.1.0 xlsmp.rte xlsmp.aix61.rte xlsmp.msg.en_US.rte"},
    ],
}

STEP_NAMES = {"pvc_deploy": "배포 요청", "pvc_building": "배포 중 (PowerVC)", "pvc_volumes": "볼륨 붙이는 중",
              "aix_setup": "디스크 · 호스트 설정", "nim_define": "NIM 등록", "software": "소프트웨어 설치 중 (NIM)",
              "pvc_deleting": "VM 지우는 중", "pvc_vols": "볼륨 지우는 중"}
STEP_LIMIT_MIN = {"pvc_deploy": 5, "pvc_building": 40, "pvc_volumes": 20, "aix_setup": 40, "nim_define": 15,
                  "software": 120, "": 10, "pvc_deleting": 30, "pvc_vols": 60}
SW_STEPS = ("nim_define", "software")   # VM 을 다 만든 뒤 소프트웨어만 까는 단계 — 실패·시간 초과해도 VM 은 지우지 않음


def _tvm():
    from routers import testvm          # 서로 부르는 모듈이라 쓸 때 불러옴
    return testvm


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _find(items: list, key: str) -> Optional[dict]:
    return next((x for x in items if x.get("key") == key), None)


def _jl(v) -> list:
    try:
        return json.loads(v) if v else []
    except ValueError:
        return []


# ── 설정 ─────────────────────────────────────────
def configured(cfg: dict) -> bool:
    p = cfg["powervc"]
    return bool(p.get("enabled") and p.get("account_id") and p.get("cert") and p.get("url"))


def nim_ready(cfg: dict) -> bool:
    n = cfg["powervc"].get("nim") or {}
    return bool(n.get("account_id") and n.get("host") and n.get("master") and n.get("master_ip"))


def client(db, cfg: dict) -> powervc.PowerVC:
    p = cfg["powervc"]
    acc = db.get(LabAccount, p.get("account_id") or "")
    if not acc:
        raise powervc.PvcError("PowerVC 계정이 설정되지 않았습니다 (관리자 설정)")
    return powervc.PowerVC(p["url"], acc.username, secure_store.decrypt(acc.password), p.get("cert", ""), p.get("project") or "ibm-default")


def _nim(db, cfg: dict) -> tuple:
    n = cfg["powervc"]["nim"]
    acc = db.get(LabAccount, n.get("account_id") or "")
    if not acc or not nim_ready(cfg):
        raise aixssh.SshError("NIM 서버 계정이 설정되지 않았습니다 (관리자 설정)")
    return n["host"], acc.username, secure_store.decrypt(acc.password)


def _ssh(host: str, user: str, pw: str, cmd: str, timeout: float = 120, renew: bool = False) -> tuple:
    """VM·NIM 서버에 SSH 명령 한 번. 서버 키는 처음 저장한 것과 같아야 로그인한다(sshtrust — VM 은 부팅 확인
    첫 로그인 때, NIM 서버는 처음 접속·관리자 연결 시험(renew) 때 저장)."""
    return aixssh.run(host, user, pw, cmd, timeout, trust=sshtrust.Trust(host, 22, renew))


def _sw_ok(s: dict) -> bool:
    return bool(s.get("enabled") and lpp_list(s.get("lpp_source")))


_VER_TAIL = re.compile(r"^(.*?)\s+v?(\d+(?:\.\d+)+)$")


def sw_product(s: dict) -> tuple:
    """소프트웨어 줄 = 제품 + 버전 하나 (같은 제품의 다른 버전은 줄을 더 둠 — 만들 때 제품마다 버전 하나를 고름, 2026-12-14).
    예전 설정(제품·버전 칸 없음)은 이름 끝의 버전 숫자를 떼어 씀: 'IBM Storage Scale 5.0.4' → ('IBM Storage Scale', '5.0.4')."""
    prod, ver = (s.get("product") or "").strip(), (s.get("version") or "").strip()
    if not prod:
        m = _VER_TAIL.match((s.get("name") or "").strip())
        prod, ver = (m.group(1), ver or m.group(2)) if m else ((s.get("name") or s.get("key") or "").strip(), ver)
    return prod, ver


_AIX_LVL = re.compile(r"^\d\.\d$")


def image_level(i: dict) -> str:
    """이미지의 AIX 버전(예 '7.2') — 설정 칸 aix, 비면 이름에서 어림('AIX 7.2 …' 또는 '7200-05-12' → 7.2)."""
    v = str(i.get("aix") or "").strip()
    if v:
        return v
    n = i.get("name") or ""
    m = re.search(r"AIX\s*v?(\d)\.(\d)", n, re.I) or re.search(r"\b(\d)(\d)00-\d\d", n)
    return f"{m.group(1)}.{m.group(2)}" if m else ""


def sw_levels(s: dict) -> list:
    """소프트웨어 줄이 설치되는 AIX 버전들(설정 칸 aix 를 띄어 씀) — 비면 모든 버전."""
    return str(s.get("aix") or "").replace(",", " ").split()


def sw_fits(s: dict, level: str) -> bool:
    lv = sw_levels(s)
    return not lv or not level or level in lv


def sw_name(s: dict) -> str:
    prod, ver = sw_product(s)
    return f"{prod} {ver}".strip() if (s.get("product") or "").strip() else (s.get("name") or prod)


def options(cfg: dict) -> dict:
    p = cfg["powervc"]
    pools = {x["key"]: x for x in p["pools"]}
    return {"images": [{"key": i["key"], "name": i["name"], "aix": image_level(i),
                        "pools": [k for k, v in (i.get("pools") or {}).items() if v and k in pools]}
                       for i in p["images"] if i.get("enabled")],
            "pools": [{"key": x["key"], "name": x["name"]} for x in p["pools"]],
            "sizes": p["sizes"], "disks": p["disks"], "set_max": p["set_max"], "boot_min": p["boot_min"],
            "software": [{"key": s["key"], "name": sw_name(s), "product": sw_product(s)[0], "version": sw_product(s)[1],
                          "aix": sw_levels(s), "ready": _sw_ok(s) and nim_ready(cfg)} for s in p["software"]]}


# ── 요청 ─────────────────────────────────────────
def _check_disks(p: dict, data, shared) -> tuple:
    d, tvm, out = p["disks"], _tvm(), []
    for what, key, v in (("데이터 디스크", "data", data), ("공유 디스크", "shared", shared)):
        g = tvm._gbs(v, what)
        if len(g) > int(d[f"{key}_max_count"]):
            raise HTTPException(400, f"{what}는 {d[f'{key}_max_count']}개까지입니다")
        if any(not 1 <= x <= int(d[f"{key}_max_gb"]) for x in g):
            raise HTTPException(400, f"{what}는 하나에 1~{d[f'{key}_max_gb']}GB 입니다")
        if sum(g) > int(d[f"{key}_total_gb"]):
            raise HTTPException(400, f"{what} 합계는 {d[f'{key}_total_gb']}GB 까지입니다 (지금 {sum(g)}GB)")
        out.append(g)
    return out[0], out[1]


def request(*a, **kw) -> list:
    """AIX VM 만들기 요청 — 규칙은 _request. Proxmox 요청과 같은 잠금(routers/testvm.py REQUEST_LOCK)으로 한 번에 하나씩
    (이름은 모든 플랫폼에서 겹치면 안 되고, 검사~저장 사이에 다른 요청이 같은 이름·한도를 쓰지 않게)."""
    with _tvm().REQUEST_LOCK:
        return _request(*a, **kw)


def _request(db, eng_id: str, name: str, image: str, pool: str, size: str, count: int = 1, data_disks=None,
             shared_disks=None, software=None, vip: bool = False, memo: str = "", via: str = "포털") -> list:
    """AIX VM 1~set_max(기본 5)대. 2대 이상이면 세트(t-이름-1 …) — 연장·삭제는 세트 전체, 공유 디스크는 1번 VM 이 만들어 모두에 붙음."""
    tvm = _tvm()
    cfg = tvm.load_settings(db)
    p = cfg["powervc"]
    if not configured(cfg):
        raise HTTPException(400, "AIX 테스트 VM 기능이 아직 설정되지 않았습니다 (관리자 설정)")
    img = _find(p["images"], image)
    if not img or not img.get("enabled"):
        raise HTTPException(400, "고를 수 없는 AIX 이미지입니다")
    pl = _find(p["pools"], pool)
    if not pl:
        raise HTTPException(400, "고를 수 없는 스토리지 풀입니다")
    if not (img.get("pools") or {}).get(pool):
        raise HTTPException(400, f"{img['name']} 은(는) {pl['name']} 풀에 준비된 이미지가 없습니다")
    sz = _find(p["sizes"], size)
    if not sz:
        raise HTTPException(400, "고를 수 없는 크기입니다")
    try:
        count = int(count or 1)
    except (TypeError, ValueError):
        count = 0
    if not 1 <= count <= int(p["set_max"]):
        raise HTTPException(400, f"VM 수는 1~{p['set_max']}대입니다")
    sw, prods = [], {}
    for k in software or []:
        s = _find(p["software"], k)
        if not s:
            raise HTTPException(400, "고를 수 없는 소프트웨어입니다")
        if not _sw_ok(s) or not nim_ready(cfg):
            raise HTTPException(400, f"{sw_name(s)} 은(는) NIM 설치 매체가 아직 준비되지 않았습니다")
        lvl = image_level(img)
        if not sw_fits(s, lvl):
            raise HTTPException(400, f"{sw_name(s)} 은(는) AIX {lvl} 에 설치할 수 없는 버전입니다 (설치 가능: AIX {', '.join(sw_levels(s))})")
        prod = sw_product(s)[0]
        if prods.get(prod, k) != k:
            raise HTTPException(400, f"{prod} 은(는) 버전 하나만 고를 수 있습니다")
        prods[prod] = k
        if k not in sw:
            sw.append(k)
    data, shared = _check_disks(p, data_disks, shared_disks)
    if (shared or vip) and count < 2:
        raise HTTPException(400, "공유 디스크·클러스터 IP 는 VM 2대 이상일 때만 넣을 수 있습니다")
    base = tvm._clean_name(name, 18 if count > 1 else 20)
    names = [f"t-{base}"] if count == 1 else [f"t-{base}-{i}" for i in range(1, count + 1)]
    tvm._check_quota(db, cfg, eng_id, names, False, plat=PLATFORM)
    if count > 1 and db.query(TestVM).filter(TestVM.status.in_(tvm.ACTIVE), TestVM.name == "t-" + base).count():
        raise HTTPException(400, f"'t-{base}' 은(는) 이미 있는 VM 이름이라 세트 이름으로 쓸 수 없습니다")
    gid, rows = (str(uuid.uuid4()) if count > 1 else ""), []
    for i, full in enumerate(names, 1):
        tv = TestVM(id=str(uuid.uuid4()), engineer_id=eng_id, name=full, os_key=img["key"], os_name=img["name"], size=sz["key"],
                    platform=PLATFORM, ip="", username="root", password=secure_store.encrypt(tvm._password()), conn="SSH",
                    status="만드는 중", step="pvc_deploy", via=via, memo=(memo or "").strip()[:300], created_at=_now(),
                    step_at=_now(), extend_count=0, os_disk_gb=0, data_disks=json.dumps(data) if data else "",
                    shared_disks=json.dumps(shared) if shared else "", pool=pool, software=json.dumps(sw) if sw else "",
                    group_id=gid, group_name=("t-" + base) if gid else "", group_idx=i if gid else 0,
                    vip=VIP_PENDING if vip and i == 1 else "",
                    expires_at=(date.today() + timedelta(days=int(cfg["days"]))).isoformat())
        db.add(tv)
        tvm._log(db, eng_id, "VM 생성 요청", tv, f"{img['name']} · {sz['key']} · {pl['name']}"
                 + (f" · 세트 t-{base} {i}/{count}" if gid else "") + (f" · {', '.join(sw)}" if sw else ""))
        rows.append(tv)
    db.commit()
    return rows


def software_names(cfg: dict, tv: TestVM) -> list:
    return [sw_name(_find(cfg["powervc"]["software"], k) or {"name": k}) for k in _jl(tv.software)]


def lab_memo(tv: TestVM, cfg: dict) -> str:
    tvm = _tvm()
    out = [f"포털이 만든 AIX 테스트 VM (PowerVC · 풀 {tv.pool})", tvm.disk_text(tv, cfg)]
    if tv.disk_map:
        out.append(f"디스크 {tv.disk_map}")
    if tv.group_id:
        out.append(f"세트 {tv.group_name} {tv.group_idx}번")
    if tv.vip and tv.vip != VIP_PENDING:
        out.append(f"클러스터 IP {tv.vip}")
    sw = software_names(cfg, tv)
    if sw:
        out.append("설치 " + ", ".join(sw))
    return " · ".join(out) + f" · 기한 {tv.expires_at} (테스트 VM 탭에서 연장·삭제)"


# ── 만들기 단계 ───────────────────────────────────
def _timed_out(tv: TestVM, p: dict) -> bool:
    lim = int(p.get("boot_min") or 25) if tv.step == "booting" else STEP_LIMIT_MIN.get(tv.step, 10)
    return _tvm()._ago_min(tv.step_at) > lim


def _set(tv: TestVM, step: str):
    tv.step, tv.task, tv.step_at = step, "", _now()


def _by_name(items: list, name: str, what: str) -> str:
    x = next((i for i in items if i.get("name") == name), None)
    if not x:
        raise powervc.PvcError(f"PowerVC 에 {what} '{name}' 이(가) 없습니다 (관리자 설정 확인)")
    return x["id"]


def step_create(db, tv: TestVM, cfg: dict, pvc):
    p = cfg["powervc"]
    if _timed_out(tv, p):
        if tv.step in SW_STEPS:
            # VM 은 다 만들었고 소프트웨어만 남음 → 지우지 않고 '사용 중' + 오류 글 (기능 문서 규칙.
            # 전에는 세트 5대를 한 NIM 서버에서 설치하다 120분을 넘기면 다 만든 세트를 통째로 지웠음)
            tv.error = (f"소프트웨어 설치 결과를 {STEP_LIMIT_MIN[tv.step]}분 안에 확인하지 못했습니다 — VM 은 쓸 수 있음. "
                        f"NIM 서버 /tmp/se-portal/{tv.name}.log 확인")
            _ready(db, tv)
            return
        raise powervc.PvcError(f"'{STEP_NAMES.get(tv.step, tv.step)}' 단계가 시간 안에 끝나지 않았습니다")
    tvm = _tvm()
    if tv.step == "pvc_deploy":
        img = _find(p["images"], tv.os_key) or {}
        iid = (img.get("pools") or {}).get(tv.pool)
        sz = _find(p["sizes"], tv.size)
        if not iid or not sz:
            raise powervc.PvcError("설정에서 이미지·크기가 없어졌습니다")
        net = _by_name(pvc.networks(), p["network"], "네트워크")
        sid = pvc.create_server(tv.name, iid, _by_name(pvc.flavors(), sz["flavor"], "플레이버"), net,
                                powervc.user_data(tv.name, secure_store.decrypt(tv.password)),
                                {"se-portal": "1", "se-portal-id": tv.id})
        tv.ext_id = sid
        _set(tv, "pvc_building")
        db.commit()
        if tv.vip == VIP_PENDING:
            tv.vip = pvc.create_port(net, f"{tv.group_name}-vip")[1]
    elif tv.step == "pvc_building":
        srv = pvc.server(tv.ext_id)
        if not srv:
            raise powervc.PvcError("PowerVC 에서 VM 이 사라졌습니다")
        if srv.get("status") == "ERROR":
            raise powervc.PvcError("PowerVC 배포 실패: " + str((srv.get("fault") or {}).get("message") or "")[:300])
        ip = powervc.server_ip(srv, p["network"])
        if srv.get("status") != "ACTIVE" or not ip:
            ts = srv.get("OS-EXT-STS:task_state") or ""
            tv.error = f"PowerVC {srv.get('status')}{' · ' + ts if ts else ''} — 이미지 복사·LPAR 만들기에 몇 분 걸립니다"
            return
        tv.ip, tv.node, tv.error = ip, srv.get("OS-EXT-SRV-ATTR:host") or "", ""
        boot = (srv.get("os-extended-volumes:volumes_attached") or [{}])[0].get("id")
        bv = pvc.volume(boot) if boot else None
        tv.os_disk_gb = int((bv or {}).get("size") or 0)
        _set(tv, "booting")
    elif tv.step == "booting":
        pw = secure_store.decrypt(tv.password)
        if tvm.port_open(tv.ip, 22) and tvm.login_ok(tv.ip, tv.username, pw):
            tv.error = ""
            _set(tv, "pvc_volumes")
        elif tvm.port_open(tv.ip, 22):
            tv.error = "SSH 는 열렸지만 비밀번호 로그인이 아직 안 됩니다 (cloud-init 진행 중)"
    elif tv.step == "pvc_volumes":
        if _volumes(db, tv, cfg, pvc):
            tv.error = ""
            _set(tv, "aix_setup")
    elif tv.step == "aix_setup":
        if _setup(db, tv, cfg, pvc):
            if _jl(tv.software):
                _set(tv, "nim_define")
            else:
                _ready(db, tv)
    elif tv.step == "nim_define":
        try:
            _nim_define(db, tv, cfg)
        except aixssh.SshError as e:            # 연결이 잠깐 안 됨 → 다음 확인 때 다시 (시간 제한 안에서)
            tv.error = f"NIM 등록 다시 시도 — {str(e)[:200]}"
            return
        except powervc.PvcError as e:           # niminit 실패·이름 겹침 등 → VM 은 그대로 쓰게 둠
            tv.error = f"소프트웨어를 설치하지 못했습니다 — VM 은 쓸 수 있음. {str(e)[:300]}"
            _ready(db, tv)
            return
        tv.error = ""
        _set(tv, "software")
    elif tv.step == "software":
        if _nim_poll(db, tv, cfg):
            _ready(db, tv)


def _ready(db, tv: TestVM):
    tvm = _tvm()
    tv.status, tv.ready_at = "사용 중", _now()
    _set(tv, "")
    tvm._register_lab(db, tv)
    tvm._log(db, tv.engineer_id, "VM 생성", tv, tv.error[:200] if tv.error else "")


def _owner(db, tv: TestVM) -> Optional[TestVM]:
    return next((m for m in _tvm().members(db, tv) if m.group_idx == 1), None)


def _vtype(pvc, cfg: dict, tv: TestVM) -> str:
    pl = _find(cfg["powervc"]["pools"], tv.pool)
    if not pl:
        raise powervc.PvcError(f"설정에서 풀 {tv.pool} 이(가) 없어졌습니다")
    return _by_name(pvc.volume_types(), pl["vtype"], "스토리지 템플릿")


def _want_vols(db, tv: TestVM) -> Optional[tuple]:
    """→ (공유 볼륨 id, 데이터 볼륨 id). 세트 2·3번인데 1번이 공유 볼륨을 아직 다 못 만들었으면 None."""
    shared = [g for g in _tvm().gb_list(tv.shared_disks)]
    sv = []
    if shared:
        owner = tv if tv.group_idx == 1 else _owner(db, tv)
        if not owner or owner.status not in ("만드는 중", "사용 중"):
            raise powervc.PvcError("세트의 1번 VM 이 없어 공유 디스크를 붙일 수 없습니다")
        sv = _jl(owner.shared_vols)
        if len(sv) < len(shared):
            return None
    return sv, _jl(tv.data_vols)


def _volumes(db, tv: TestVM, cfg: dict, pvc) -> bool:
    """볼륨을 만들고 하나씩 붙인다 — 모두 이 VM 에 붙으면 True."""
    tvm = _tvm()
    data, shared = tvm.gb_list(tv.data_disks), tvm.gb_list(tv.shared_disks)
    if not data and not shared:
        return True
    meta = {"se-portal": "1", "se-portal-vm": tv.id}
    dv = _jl(tv.data_vols)
    if len(dv) < len(data):
        vt = _vtype(pvc, cfg, tv)
        while len(dv) < len(data):
            j = len(dv) + 1
            dv.append(pvc.create_volume(f"{tv.name}-data{j}", data[j - 1], vt, meta))
            tv.data_vols = json.dumps(dv)
            db.commit()
    if shared and tv.group_idx == 1:
        sv = _jl(tv.shared_vols)
        if len(sv) < len(shared):
            vt = _vtype(pvc, cfg, tv)
            while len(sv) < len(shared):
                i = len(sv) + 1
                sv.append(pvc.create_volume(f"{tv.group_name}-shared{i}", shared[i - 1], vt,
                                            dict(meta, **{"se-portal-set": tv.group_id}), multiattach=True))
                tv.shared_vols = json.dumps(sv)
                db.commit()
    want = _want_vols(db, tv)
    if want is None:
        tv.error = "1번 VM 이 공유 디스크를 만드는 중 — 기다리는 중"
        return False
    ids = want[0] + want[1]
    srv = pvc.server(tv.ext_id) or {}
    attached = {a.get("id") for a in srv.get("os-extended-volumes:volumes_attached") or []}
    for vid in ids:
        if vid in attached:
            continue
        v = pvc.volume(vid)
        if not v:
            raise powervc.PvcError(f"볼륨 {vid[:8]} 이(가) PowerVC 에 없습니다")
        st = v.get("status")
        if st == "error":
            raise powervc.PvcError(f"볼륨 {v.get('name')} 을(를) 만들지 못했습니다")
        if any(a.get("server_id") == tv.ext_id for a in v.get("attachments") or []):
            tv.error = f"{v.get('name')} 붙이는 중"
            return False
        if st == "available" or (st == "in-use" and v.get("multiattach")):
            pvc.attach(tv.ext_id, vid)
            tv.error = f"{v.get('name')} 붙이는 중"
            return False                      # 한 번에 하나 (공유 볼륨은 다른 VM 과 겹치지 않게)
        tv.error = f"{v.get('name')} 준비 중 ({st})"
        return False
    return True


def _hosts_cmd(lines: list, tag: str = "") -> str:
    """/etc/hosts 에 'IP 이름' 줄이 없으면 붙이는 명령 (이름은 t-… / 설정 값 — 따옴표로 감쌈)."""
    out, mark = [], ("# se-portal" if tag else "")
    for ip, name in lines:
        pat = shlex.quote(f"[[:space:]]{name}[[:space:]]*{mark}$")
        fmt = shlex.quote("%s\t%s" + ("\t" + mark if mark else "") + "\n")
        out.append(f"grep -q {pat} /etc/hosts || printf {fmt} {shlex.quote(ip)} {shlex.quote(name)} >> /etc/hosts")
    return "; ".join(out)


def _setup(db, tv: TestVM, cfg: dict, pvc) -> bool:
    """VM 안: cfgmgr → WWN 으로 hdisk 찾기 → 공유 디스크 no_reserve → 세트 이름 /etc/hosts. 다 되면 True."""
    tvm = _tvm()
    if not NAME_OK.match(tv.name):
        raise powervc.PvcError("VM 이름이 규칙에 맞지 않습니다")
    hosts = [(tv.ip, tv.name)]          # 자기 이름 — 없으면 nimsh 가 자기 주소를 못 찾고 멈춤(2026-12-11 단독 VM)
    if tv.group_id:
        group = [m for m in tvm.members(db, tv) if m.status in ("만드는 중", "사용 중")]
        if any(not m.ip for m in group):
            tv.error = "세트의 다른 VM IP 를 기다리는 중"
            return False
        hosts = [(m.ip, m.name) for m in group]   # 자기 이름 포함
        owner = _owner(db, tv)
        if owner and owner.vip and owner.vip != VIP_PENDING:
            hosts.append((owner.vip, f"{tv.group_name}-vip"))
    if _jl(tv.software):
        n = cfg["powervc"]["nim"]
        hosts.append((n["master_ip"], n["master"]))
    want = _want_vols(db, tv) or ([], [])
    label = {}
    for i, vid in enumerate(want[0], 1):
        label[vid] = f"shared{i}"
    for j, vid in enumerate(want[1], 1):
        label[vid] = f"data{j}"
    wwn = {}
    for vid in label:
        w = str(((pvc.volume(vid) or {}).get("metadata") or {}).get("volume_wwn") or "").upper()
        if not re.fullmatch(r"[0-9A-F]{16,40}", w):
            raise powervc.PvcError(f"볼륨 {label[vid]} 의 WWN 을 PowerVC 에서 읽지 못했습니다")
        wwn[vid] = w
    cmd = "cfgmgr >/dev/null 2>&1; for d in $(lsdev -Cc disk -F name); do echo \"D $d $(lsattr -El $d -a unique_id -F value 2>/dev/null)\"; done"
    if hosts:
        cmd += "; " + _hosts_cmd(hosts)
    try:
        rc, out = _ssh(tv.ip, tv.username, secure_store.decrypt(tv.password), cmd, 300)
    except aixssh.SshError as e:
        tv.error = str(e)[:300]
        return False
    found = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "D":
            for vid, w in wwn.items():
                if w in parts[2].upper():
                    found[vid] = parts[1]
    missing = [label[v] for v in wwn if v not in found]
    if missing:
        tv.error = f"VM 안에서 {', '.join(missing)} 디스크를 아직 못 찾음 (cfgmgr 다시 시도)"
        return False
    sh = [found[v] for v in want[0]]
    if sh:
        cmd = "; ".join(f"chdev -l {shlex.quote(h)} -a reserve_policy=no_reserve" for h in sh)
        try:
            rc, out = _ssh(tv.ip, tv.username, secure_store.decrypt(tv.password), cmd, 120)
        except aixssh.SshError as e:
            tv.error = str(e)[:300]
            return False
        if rc != 0:
            raise powervc.PvcError(f"공유 디스크 reserve_policy 를 바꾸지 못했습니다: {out.strip()[-200:]}")
    tv.disk_map = " ".join(f"{found[v]}={label[v]}" for v in label)
    tv.error = ""
    return True


# ── NIM ───────────────────────────────────────────
def _nim_master_cleanup(name: str) -> str:
    """NIM 서버에서 포털이 등록한 클라이언트(/etc/hosts 에 '# se-portal' 표시가 있는 이름)만 지우는 명령."""
    q = shlex.quote(name)
    pat = shlex.quote(f"[[:space:]]{name}[[:space:]]*# se-portal$")
    return (f"if grep -q {pat} /etc/hosts; then "
            f"if lsnim -l {q} >/dev/null 2>&1; then nim -o reset -a force=yes {q}; nim -o deallocate -a subclass=all {q}; "
            f"nim -o remove {q}; fi; grep -v {pat} /etc/hosts > /tmp/se-portal-hosts.$$ && cat /tmp/se-portal-hosts.$$ > /etc/hosts; "
            f"rm -f /tmp/se-portal-hosts.$$; fi; rm -f /tmp/se-portal/{name}.sh /tmp/se-portal/{name}.rc")


def _nim_define(db, tv: TestVM, cfg: dict):
    """NIM 서버에 이 VM 이름을 알리고(/etc/hosts), VM 에서 niminit 으로 등록 → NIM 서버에서 nim -o cust 를 뒤에서 실행."""
    if not NAME_OK.match(tv.name):
        raise powervc.PvcError("VM 이름이 규칙에 맞지 않습니다")
    p = cfg["powervc"]
    n = p["nim"]
    host, user, pw = _nim(db, cfg)
    name, q = tv.name, shlex.quote(tv.name)
    # 1) NIM 서버: 같은 이름이 있으면 — 포털이 등록한 것만 지우고, 아니면 멈춤
    rc, out = _ssh(host, user, pw, f"{_nim_master_cleanup(name)}; if lsnim -l {q} >/dev/null 2>&1; then echo EXISTS; "
                                         f"else {_hosts_cmd([(tv.ip, name)], tag='se-portal')}; fi", 180)
    if "EXISTS" in out:
        raise powervc.PvcError(f"NIM 서버에 '{name}' 이(가) 이미 있습니다 (포털이 등록한 것이 아님 — 관리자 확인)")
    # 2) VM: niminit (연결 방식 nimsh — NIM 서버의 기존 클라이언트와 같음). 이미지에 NIM master 파일셋이 있으면
    #    niminit 이 'NIM master 에서는 못 함'(0042-376)으로 거부하므로 먼저 지운다 (2026-12-11 AIX 7.2.5.12 이미지)
    #    AIX 7.3 TL4 의 niminit 은 기본으로 SSL(암호 인증)로 등록해 SSL 을 안 쓰는 NIM 서버에서
    #    '(sending to master) Error 0' 으로 실패 → 사용법에 -C(암호 인증 끔)가 있는 niminit 에만 붙임 (2026-12-18)
    vcmd = ("if lslpp -l bos.sysmgt.nim.master >/dev/null 2>&1; then installp -ug bos.sysmgt.nim.master bos.sysmgt.nim.spot "
            ">/tmp/se-portal-nimmaster.log 2>&1; fi; " + _hosts_cmd([(n["master_ip"], n["master"])]) + "; "
            f"pif=$(netstat -in | awk -v ip={shlex.quote(tv.ip)} '$4==ip {{print $1; exit}}'); "
            "nossl=$(niminit 2>&1 | grep -q 'Disable cryptographic' && echo -C); "
            f"niminit -a name={q} -a master={shlex.quote(n['master'])} -a pif_name=${{pif:-en0}} -a connect=nimsh "
            f"-a platform=chrp -a netboot_kernel=64 -a cable_type1=N/A $nossl")
    rc, out = _ssh(tv.ip, tv.username, secure_store.decrypt(tv.password), vcmd, 300)
    if rc != 0:
        raise powervc.PvcError(f"NIM 등록(niminit) 실패: {out.strip()[-300:]}")
    # 3) NIM 서버: 소프트웨어마다 nim -o cust — 끝나면 결과 코드 파일
    lines = ["rc=0"]
    for k in _jl(tv.software):
        s = _find(p["software"], k)
        lpps = lpp_list(s.get("lpp_source")) if s else []
        if not lpps or not all(LPP_RE.match(x) for x in lpps) or not FS_RE.match(s.get("filesets") or "all"):
            raise powervc.PvcError(f"소프트웨어 '{k}' 설정이 맞지 않습니다 (관리자 설정)")
        for i, lpp in enumerate(lpps):
            lines.append(f"echo '== {sw_name(s)} ({lpp})'")
            what = (f"-a filesets={shlex.quote(s.get('filesets') or 'all')}" if i == 0
                    else "-a fixes=update_all")          # 패치: 깔린 파일셋을 그 매체의 레벨로
            lines.append(f"nim -o cust -a lpp_source={lpp} {what} "
                         f"-a installp_flags=agXY -a accept_licenses=yes -a async=no {q} || rc=1")
    lines.append(f"nim -o deallocate -a subclass=all {q} >/dev/null 2>&1")
    lines.append(f"echo $rc > /tmp/se-portal/{name}.rc")
    script = "\n".join(lines)
    rc, out = _ssh(host, user, pw,
                         f"mkdir -p /tmp/se-portal; rm -f /tmp/se-portal/{name}.rc; cat > /tmp/se-portal/{name}.sh <<'SEPORTAL_EOF'\n"
                         f"{script}\nSEPORTAL_EOF\n"
                         f"nohup sh /tmp/se-portal/{name}.sh > /tmp/se-portal/{name}.log 2>&1 < /dev/null &", 60)
    if rc != 0:
        raise powervc.PvcError(f"NIM 설치 시작 실패: {out.strip()[-300:]}")
    tv.error = ""


def _nim_poll(db, tv: TestVM, cfg: dict) -> bool:
    host, user, pw = _nim(db, cfg)
    try:
        rc, out = _ssh(host, user, pw, f"cat /tmp/se-portal/{tv.name}.rc 2>/dev/null; echo '=='; "
                                             f"tail -5 /tmp/se-portal/{tv.name}.log 2>/dev/null", 60)
    except aixssh.SshError as e:
        tv.error = str(e)[:300]
        return False
    code, _, tail = out.partition("==")
    code = code.strip()
    if not code:
        last = [x.strip() for x in tail.strip().splitlines() if x.strip()]
        tv.error = f"설치 중 — {last[-1][:120]}" if last else ""
        return False
    tv.error = "" if code == "0" else (f"소프트웨어 설치 일부 실패 — VM 은 쓸 수 있음. NIM 서버 /tmp/se-portal/{tv.name}.log 확인")
    return True


# ── 지우기 단계 ───────────────────────────────────
def _safe_server(tv: TestVM, srv: dict) -> Optional[str]:
    md = srv.get("metadata") or {}
    if srv.get("name") != tv.name:
        return f"이름이 다름 ({srv.get('name')})"
    if md.get("se-portal") != "1" or md.get("se-portal-id") != tv.id:
        return "포털이 만든 표시(metadata se-portal-id)가 없음"
    return None


def step_delete(db, tv: TestVM, cfg: dict, pvc):
    p = cfg["powervc"]
    if _timed_out(tv, p):
        raise powervc.PvcError(f"'{STEP_NAMES.get(tv.step, tv.step) or '삭제 시작'}' 단계가 시간 안에 끝나지 않았습니다")
    tvm = _tvm()
    if tv.step in ("", "stopping", "waitpeers", "destroying"):
        if _jl(tv.software) and NAME_OK.match(tv.name) and nim_ready(cfg):
            try:
                host, user, pw = _nim(db, cfg)
                _ssh(host, user, pw, _nim_master_cleanup(tv.name), 180)
            except aixssh.SshError as e:              # NIM 정리 실패는 VM 삭제를 막지 않음 (기록만)
                tvm._log(db, tv.engineer_id, "NIM 정리 실패", tv, str(e)[:200])
        srv = pvc.server(tv.ext_id) if tv.ext_id else None
        if srv:
            why = _safe_server(tv, srv)
            if why:
                raise powervc.PvcError(f"안전 확인에 걸려 지우지 않음: {why}")
            pvc.delete_server(tv.ext_id)
        _set(tv, "pvc_deleting")
    elif tv.step == "pvc_deleting":
        srv = pvc.server(tv.ext_id) if tv.ext_id else None
        if srv and srv.get("status") != "DELETED":
            if srv.get("status") == "ERROR" and not srv.get("OS-EXT-STS:task_state"):
                pvc.delete_server(tv.ext_id)          # 오류 상태로 남은 것 — 다시 요청
            return
        _set(tv, "pvc_vols")
    elif tv.step == "pvc_vols":
        ids = _jl(tv.data_vols)
        if tv.group_idx == 1 and (_jl(tv.shared_vols) or tv.vip):
            peers = [m for m in tvm.members(db, tv) if m.id != tv.id]
            if any(m.status == "실패" and (m.error or "").startswith("삭제 실패") for m in peers):
                raise powervc.PvcError("세트의 다른 VM 삭제가 실패해 공유 디스크를 지우지 않았습니다 — 관리자 확인 필요")
            if any(m.status in ("삭제 중", "만드는 중", "사용 중") for m in peers):
                if not tvm.create_failed(tv):         # 만들다 실패한 VM 은 실패 이유를 남겨 둠
                    tv.error = "세트의 다른 VM 이 지워지기를 기다리는 중 (공유 디스크는 마지막에)"
                return
            ids = ids + _jl(tv.shared_vols)
        left = 0
        for vid in ids:
            v = pvc.volume(vid)
            if not v:
                continue
            md = v.get("metadata") or {}
            if md.get("se-portal") != "1" or md.get("se-portal-vm") != tv.id:
                raise powervc.PvcError(f"볼륨 {v.get('name')} 에 포털 표시가 없어 지우지 않음 — 관리자 확인")
            left += 1
            if v.get("status") in ("available", "error"):
                pvc.delete_volume(vid)
            elif v.get("status") == "in-use" and not v.get("attachments"):
                pvc.delete_volume(vid)
        if left:
            if not tvm.create_failed(tv):
                tv.error = f"볼륨 {left}개 지우는 중"
            return
        if tv.group_idx == 1 and tv.group_name:
            for port in pvc.ports(f"{tv.group_name}-vip"):
                if not port.get("device_owner") and port.get("name") == f"{tv.group_name}-vip":
                    pvc.delete_port(port["id"])
        tv.error = tv.error if tvm.create_failed(tv) else ""
        tvm._finish_delete(db, tv)


# ── 관리자 설정 ───────────────────────────────────
def clean_settings(d: dict, cur: dict) -> dict:
    """화면에서 보낸 powervc 설정 → 정리된 값 (ValueError = 400)."""
    out = json.loads(json.dumps(cur))
    for k in ("url", "account_id", "project", "network"):
        if k in d:
            out[k] = str(d[k] or "").strip()
    if "enabled" in d:
        out["enabled"] = bool(d["enabled"])
    if out["url"] and not re.fullmatch(r"https://[A-Za-z0-9.\-]+(:\d+)?", out["url"].rstrip("/")):
        raise ValueError("PowerVC 주소는 https://주소 형식")
    for k, lo, hi in (("boot_min", 5, 120), ("per_user", 0, 20), ("total", 0, 100), ("set_max", 1, 5)):      # 한도 0 = 무제한
        if k in d:
            out[k] = max(lo, min(hi, int(d[k])))
    if "pools" in d:
        out["pools"] = [{"key": str(x["key"]).strip(), "name": str(x.get("name") or x["key"]).strip(),
                         "vtype": str(x.get("vtype") or "").strip()} for x in d["pools"]]
        if any(not re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", x["key"]) or not x["vtype"] for x in out["pools"]):
            raise ValueError("풀 키는 영문·숫자 1~40자, 스토리지 템플릿 이름 필수")
    keys = {x["key"] for x in out["pools"]}
    if "images" in d:
        out["images"] = []
        for x in d["images"]:
            key = str(x.get("key") or "").strip()
            if not re.fullmatch(r"[a-z0-9]{2,20}", key):
                raise ValueError("이미지 키는 영문 소문자·숫자 2~20자")
            pools = {k: str(v).strip() for k, v in (x.get("pools") or {}).items() if k in keys and str(v or "").strip()}
            if any(not re.fullmatch(r"[0-9a-f\-]{36}", v) for v in pools.values()):
                raise ValueError("이미지 id 는 PowerVC 이미지 id(36자)")
            lvl = str(x.get("aix") or "").strip()
            if lvl and not _AIX_LVL.match(lvl):
                raise ValueError("이미지의 AIX 버전은 7.2 처럼 씀")
            out["images"].append({"key": key, "name": str(x.get("name") or key).strip(), "aix": lvl, "pools": pools,
                                  "enabled": bool(x.get("enabled"))})
        if len({x["key"] for x in out["images"]}) != len(out["images"]):
            raise ValueError("이미지 키가 겹칩니다")
    if "sizes" in d:
        out["sizes"] = [{"key": str(s["key"]).strip(), "name": str(s.get("name") or s["key"]).strip(),
                         "flavor": str(s.get("flavor") or s["key"]).strip(),
                         "cores": max(1, min(64, int(s["cores"]))), "mem_gb": max(1, min(512, int(s["mem_gb"])))} for s in d["sizes"]]
    dk = d.get("disks") or {}
    for k, lo, hi in (("data_max_count", 0, 8), ("data_max_gb", 1, 2000), ("data_total_gb", 1, 8000),
                      ("shared_max_count", 0, 8), ("shared_max_gb", 1, 2000), ("shared_total_gb", 1, 8000)):
        if k in dk:
            out["disks"][k] = max(lo, min(hi, int(dk[k])))
    n = d.get("nim") or {}
    for k in ("account_id", "host", "master", "master_ip"):
        if k in n:
            out["nim"][k] = str(n[k] or "").strip()
    if out["nim"]["master"] and not re.fullmatch(r"[A-Za-z0-9_.\-]{1,60}", out["nim"]["master"]):
        raise ValueError("NIM 서버 이름(NIM 의 master 호스트 이름)은 영문·숫자·._- 만")
    for k in ("host", "master_ip"):
        if out["nim"][k]:
            import ipaddress
            out["nim"][k] = str(ipaddress.ip_address(out["nim"][k]))
    if "software" in d:
        sw = []
        for s in d["software"]:
            key = str(s.get("key") or "").strip()
            lpp, fs = " ".join(lpp_list(s.get("lpp_source"))), str(s.get("filesets") or "all").strip()
            if not re.fullmatch(r"[a-z0-9]{2,20}", key):
                raise ValueError("소프트웨어 키는 영문 소문자·숫자 2~20자")
            if not all(LPP_RE.match(x) for x in lpp.split()) or len(lpp.split()) > 5:
                raise ValueError("lpp_source 이름은 영문·숫자·._- 만 (기본 → 패치 순서로 띄어 써서 5개까지)")
            if not FS_RE.match(fs):
                raise ValueError("파일셋은 영문·숫자·._+-* 와 띄어쓰기만")
            prod, ver = sw_product(s)
            if not prod:
                raise ValueError(f"소프트웨어 '{key}' 의 제품 이름을 쓰세요")
            if ver and not re.fullmatch(r"[A-Za-z0-9._\-]{1,20}", ver):
                raise ValueError("버전은 영문·숫자·._- 만 (예 5.0.4.4)")
            lv = sw_levels(s)
            if any(not _AIX_LVL.match(x) for x in lv):
                raise ValueError("소프트웨어의 AIX 버전은 7.1 7.2 처럼 띄어 씀 (비우면 모든 버전)")
            sw.append({"key": key, "name": f"{prod} {ver}".strip(), "product": prod, "version": ver, "aix": " ".join(lv), "lpp_source": lpp,
                       "filesets": fs, "enabled": bool(s.get("enabled"))})
        if len({x["key"] for x in sw}) != len(sw):
            raise ValueError("소프트웨어 키가 겹칩니다 — 버전마다 다른 키를 쓰세요")
        out["software"] = sw
    return out


def test_settings(db, cfg: dict) -> dict:
    """연결 시험: 인증서를 받아 저장 → 로그인 → 이미지·플레이버·네트워크·스토리지 템플릿, NIM 의 lpp_source."""
    p = cfg["powervc"]
    p["cert"] = powervc.fetch_cert(p["url"].rstrip("/") + ":5000" if p["url"].count(":") < 2 else p["url"])
    pvc = client(db, cfg)
    try:
        images = [{"id": i["id"], "name": i.get("name", "")} for i in pvc.images() if i.get("status") == "active"]
        flavors = [f["name"] for f in pvc.flavors()]
        nets = [x["name"] for x in pvc.networks()]
        vtypes = [x["name"] for x in pvc.volume_types()]
    finally:
        pvc.close()
    missing = []
    if p["network"] not in nets:
        missing.append(f"네트워크 {p['network']}")
    missing += [f"스토리지 템플릿 {x['vtype']}" for x in p["pools"] if x["vtype"] not in vtypes]
    missing += [f"플레이버 {s['flavor']}" for s in p["sizes"] if s["flavor"] not in flavors]
    ids = {i["id"] for i in images}
    missing += [f"이미지 {i['name']} ({k})" for i in p["images"] for k, v in (i.get("pools") or {}).items() if v not in ids]
    lpp, nim_err = [], ""
    if nim_ready(cfg):
        try:
            host, user, pw = _nim(db, cfg)
            rc, out = _ssh(host, user, pw, "lsnim -t lpp_source", 60, renew=True)   # 서버 키도 새로 받음(인증서처럼)
            lpp = [x.split()[0] for x in out.splitlines() if x.strip()]
        except aixssh.SshError as e:
            nim_err = str(e)[:200]
        missing += [f"lpp_source {x}" for s in p["software"] for x in lpp_list(s.get("lpp_source")) if lpp and x not in lpp]
    return {"fingerprint": powervc.cert_fingerprint(p["cert"]), "images": images, "flavors": flavors, "networks": nets,
            "vtypes": vtypes, "lpp_sources": lpp, "nim_error": nim_err, "missing": missing}
