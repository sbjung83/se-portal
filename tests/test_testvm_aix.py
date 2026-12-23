"""AIX 테스트 VM (testvm_aix.py, PowerVC) — 가짜 PowerVC·가짜 SSH 로 요청 규칙·단계 진행·삭제 안전장치를 확인한다.

실제 PowerVC·NIM·VM 에는 붙지 않는다(client 대신 FakePvc 를 tick 에 넘기고 aixssh.run 을 바꿔 끼움).
"""
import copy
import json
from datetime import datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

import secure_store
import testvm_aix as aix
from database import LabAccessLog, LabAccount, LabServer, TestVM
from routers import testvm

NIM_HOST = "192.168.0.194"


class FakePvc:
    def __init__(self):
        self.servers, self.vols, self.ports_, self.calls, self.n = {}, {}, [], [], 0

    def close(self):
        pass

    def networks(self):
        return [{"name": "TEST-VM VLAN2", "id": "net1"}]

    def flavors(self):
        return [{"name": n, "id": "f-" + n} for n in ("tiny", "small", "medium")]

    def volume_types(self):
        return [{"name": "testvm SourcePool", "id": "vt-src"}, {"name": "testvm DestPool", "id": "vt-dst"}]

    def create_server(self, name, image, flavor, network, user_data, metadata, fixed_ip=""):
        self.n += 1
        sid, boot = f"srv-{self.n}", f"boot-{self.n}"
        self.vols[boot] = {"id": boot, "name": name + " boot", "size": 146, "status": "in-use", "metadata": {},
                           "attachments": [{"server_id": sid}], "multiattach": False}
        self.servers[sid] = {"id": sid, "name": name, "status": "BUILD", "metadata": dict(metadata), "addresses": {},
                             "image": image, "flavor": flavor, "user_data": user_data,
                             "os-extended-volumes:volumes_attached": [{"id": boot}]}
        self.calls.append(("create_server", name, image, flavor))
        return sid

    def activate(self, status="ACTIVE"):
        for i, s in enumerate(self.servers.values()):
            if s["status"] == "BUILD":
                s["status"] = status
                if status == "ACTIVE":
                    s["addresses"] = {"TEST-VM VLAN2": [{"addr": f"10.10.10.{30 + int(s['id'].split('-')[1])}", "version": 4}]}
                else:
                    s["fault"] = {"message": "No valid host"}

    def server(self, sid):
        return copy.deepcopy(self.servers.get(sid))

    def volume(self, vid):
        return copy.deepcopy(self.vols.get(vid))

    def create_volume(self, name, gb, vtype, metadata, multiattach=False):
        vid = f"vol-{len(self.vols) + 1}"
        self.vols[vid] = {"id": vid, "name": name, "size": gb, "status": "available", "volume_type": vtype, "multiattach": multiattach,
                          "metadata": dict(metadata, volume_wwn=f"6005076802830A0850000000000{len(self.vols):05X}"), "attachments": []}
        self.calls.append(("create_volume", name, gb, vtype, multiattach))
        return vid

    def attach(self, sid, vid):
        v = self.vols[vid]
        assert v["status"] == "available" or v["multiattach"]
        v["attachments"].append({"server_id": sid})
        v["status"] = "in-use"
        self.servers[sid]["os-extended-volumes:volumes_attached"].append({"id": vid})
        self.calls.append(("attach", sid, vid))

    def stop(self, sid):
        self.calls.append(("stop", sid))
        self.servers[sid]["status"] = "SHUTOFF"

    def start(self, sid):
        self.calls.append(("start", sid))
        self.servers[sid]["status"] = "ACTIVE"

    def delete_server(self, sid):
        self.calls.append(("delete_server", sid))
        self.servers.pop(sid, None)
        for vid in list(self.vols):
            v = self.vols[vid]
            v["attachments"] = [a for a in v["attachments"] if a["server_id"] != sid]
            if vid.startswith("boot-") and not v["attachments"]:
                del self.vols[vid]
            elif not v["attachments"]:
                v["status"] = "available"

    def delete_volume(self, vid):
        assert not self.vols[vid]["attachments"], "붙어 있는 볼륨을 지움"
        self.calls.append(("delete_volume", self.vols[vid]["name"]))
        del self.vols[vid]

    def create_port(self, network, name):
        self.ports_.append({"id": f"port-{len(self.ports_) + 1}", "name": name, "device_owner": "", "ip": "10.10.10.49"})
        return self.ports_[-1]["id"], "10.10.10.49"

    def ports(self, name):
        return [p for p in self.ports_ if p["name"] == name]

    def delete_port(self, pid):
        self.calls.append(("delete_port", pid))
        self.ports_ = [p for p in self.ports_ if p["id"] != pid]


class FakeSsh:
    """VM·NIM 서버 SSH 흉내 — 명령을 기록하고, 디스크 목록은 가짜 PowerVC 에 붙은 볼륨으로 답한다."""
    def __init__(self, pvc):
        self.pvc, self.cmds, self.cust_done, self.cust_rc = pvc, [], False, "0"

    def __call__(self, host, user, pw, cmd, timeout=120, trust=None):
        assert trust is not None and trust.host == host              # 서버 키 확인 없이 붙지 않음(sshtrust)
        self.cmds.append((host, cmd))
        if host == NIM_HOST:
            if ".rc 2>/dev/null" in cmd:
                return 0, (f"{self.cust_rc}\n==\nInstallation Summary\n" if self.cust_done else "\n==\ninstalling cluster.es.server\n")
            return 0, ""
        if "lsdev -Cc disk" in cmd:
            srv = next(s for s in self.pvc.servers.values() if any(a["addr"] == host for al in s["addresses"].values() for a in al))
            out = []
            for i, a in enumerate(srv["os-extended-volumes:volumes_attached"]):
                w = (self.pvc.vols[a["id"]]["metadata"].get("volume_wwn") or "600507680000BOOT").upper()
                out.append(f"D hdisk{i} 3321360{w}04214503IBMfcp")
            return 0, "\n".join(out)
        return 0, ""


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(secure_store, "_fernet", Fernet(Fernet.generate_key()))
    monkeypatch.setattr(testvm, "ip_alive", lambda ip: False)
    monkeypatch.setattr(testvm, "port_open", lambda ip, port: True)
    monkeypatch.setattr(testvm, "login_ok", lambda ip, user, pw: True)


@pytest.fixture
def pvc():
    return FakePvc()


@pytest.fixture
def ssh(monkeypatch, pvc):
    s = FakeSsh(pvc)
    monkeypatch.setattr(aix.aixssh, "run", s)
    return s


@pytest.fixture
def cfg(db, eng):
    """PowerVC·NIM 계정과 인증서·이미지(SourcePool 만)·PowerHA 매체가 설정된 상태."""
    db.add_all([LabServer(id="pvcs", engineer_id=eng.id, group_name="IBM Power", name="PowerVC"),
                LabAccount(id="pvc1", server_id="pvcs", username="root", password=secure_store.encrypt("x")),
                LabServer(id="nims", engineer_id=eng.id, group_name="IBM Power", name="NIM"),
                LabAccount(id="nim1", server_id="nims", username="root", password=secure_store.encrypt("y"))])
    db.commit()
    c = testvm.load_settings(db)
    p = c["powervc"]
    p.update(enabled=True, account_id="pvc1", cert="PEM",
             images=[{"key": "aix72512", "name": "AIX 7.2 TL5 SP12", "pools": {"SourcePool": "img-src"}, "enabled": True}],
             nim={"account_id": "nim1", "host": NIM_HOST, "master": "nimserver_bk", "master_ip": "10.10.10.188"})
    p["software"][0]["lpp_source"] = "powerha_7_2_7"
    testvm.save_settings(db, c)
    return c


def _run(db, pvc, n=30, activate=True):
    for _ in range(n):
        if activate:
            pvc.activate()
        testvm.tick(db, pvc=pvc)


def test_request_rules(db, eng, cfg):
    def req(**kw):
        a = dict(name="aix", image="aix72512", pool="SourcePool", size="small")
        a.update(kw)
        return aix.request(db, eng.id, **a)

    for kw, msg in ((dict(image="nope"), "이미지"), (dict(pool="DestPool"), "DestPool 풀에 준비된 이미지"),
                    (dict(size="huge"), "크기"), (dict(count=6), "1~5"), (dict(shared_disks=[10]), "2대 이상"),
                    (dict(vip=True), "2대 이상"), (dict(software=["scale"]), "매체"), (dict(name="Bad_Name"), "이름은"),
                    (dict(data_disks=[500]), "데이터 디스크는 하나에")):
        with pytest.raises(HTTPException) as e:
            req(**kw)
        assert msg in e.value.detail, (kw, e.value.detail)
    rows = req(count=2, shared_disks=[10], data_disks=[5], software=["powerha"], vip=True)
    assert [r.name for r in rows] == ["t-aix-1", "t-aix-2"] and rows[0].vip == aix.VIP_PENDING and not rows[1].vip
    assert all(r.platform == "powervc" and r.username == "root" and r.step == "pvc_deploy" and r.ip == "" for r in rows)
    with pytest.raises(HTTPException) as e:                   # 한도: AIX 5대 (2대 사용 중 + 4대 요청)
        req(name="more", count=4)
    assert "AIX VM 은 한 사람당 5대" in e.value.detail
    with pytest.raises(HTTPException) as e:                   # 이름은 플랫폼과 상관없이 겹치면 안 됨
        req(name="aix-1")
    assert "이미 있는 이름" in e.value.detail
    # Proxmox 한도에는 AIX VM 이 들어가지 않는다
    q = testvm.list_vms(eng.id, db=db, user={"engineer_id": eng.id})
    assert q["quota"]["mine"] == 0 and q["aix"]["quota"]["mine"] == 2
    assert [s["key"] for s in q["aix"]["options"]["software"] if s["ready"]] == ["powerha"]
    assert q["aix"]["options"]["images"][0]["pools"] == ["SourcePool"]


def test_set_of_five(db, eng, cfg):
    """VM 수 최대 5대 (12-11) — 세트 이름 t-이름-1…5, 1인 한도도 5대."""
    rows = aix.request(db, eng.id, "five", "aix72512", "SourcePool", "tiny", count=5, shared_disks=[10])
    assert [r.name for r in rows] == [f"t-five-{i}" for i in range(1, 6)]
    with pytest.raises(HTTPException) as e:                     # 6대째는 1인 한도
        aix.request(db, eng.id, "more", "aix72512", "SourcePool", "tiny")
    assert e.value.status_code == 400


def test_set_create_volumes_nim_and_delete(db, eng, cfg, pvc, ssh):
    rows = aix.request(db, eng.id, "ha", "aix72512", "SourcePool", "small", 2, [5], [10, 20], ["powerha"], True)
    one, two = rows
    _run(db, pvc, 14)
    db.refresh(one); db.refresh(two)
    assert one.step == "software" and two.step == "software", (one.step, one.error, two.step, two.error)
    # 배포: 이미지·플레이버·cloud-init(호스트 이름·비밀번호)·포털 표시
    s1 = pvc.servers[one.ext_id]
    assert s1["image"] == "img-src" and s1["flavor"] == "f-small" and s1["metadata"] == {"se-portal": "1", "se-portal-id": one.id}
    assert "hostname: t-ha-1" in s1["user_data"] and secure_store.decrypt(one.password) in s1["user_data"]
    assert one.vip == "10.10.10.49" and one.os_disk_gb == 146 and one.ip and two.ip
    # 볼륨: 공유는 1번이 multiattach 로 한 번만, 데이터는 VM 마다, 모두 SourcePool 템플릿
    made = [c for c in pvc.calls if c[0] == "create_volume"]
    assert sorted((c[1], c[4]) for c in made) == [("t-ha-1-data1", False), ("t-ha-2-data1", False),
                                                  ("t-ha-shared1", True), ("t-ha-shared2", True)]
    assert {c[3] for c in made} == {"vt-src"}
    shared = json.loads(one.shared_vols)
    assert all({a["server_id"] for a in pvc.vols[v]["attachments"]} == {one.ext_id, two.ext_id} for v in shared)
    # VM 안: hdisk 이름표, 공유 디스크만 no_reserve, 세트 /etc/hosts
    assert one.disk_map == "hdisk1=shared1 hdisk2=shared2 hdisk3=data1"
    chdev = [c for h, c in ssh.cmds if h == one.ip and "chdev" in c]
    assert chdev == ["chdev -l hdisk1 -a reserve_policy=no_reserve; chdev -l hdisk2 -a reserve_policy=no_reserve"]
    setup = next(c for h, c in ssh.cmds if h == one.ip and "lsdev -Cc disk" in c)
    assert all(x in setup for x in ("t-ha-1", "t-ha-2", "t-ha-vip", "nimserver_bk", "10.10.10.49"))
    # NIM: 서버 /etc/hosts 에 표시와 함께 → VM niminit → 서버에서 nim -o cust (뒤에서)
    nimc = [c for h, c in ssh.cmds if h == NIM_HOST]
    assert any("# se-portal" in c and "t-ha-1" in c for c in nimc)
    assert any("niminit -a name=t-ha-1" in c and "connect=nimsh" in c and "installp -ug bos.sysmgt.nim.master" in c
               for h, c in ssh.cmds if h == one.ip)
    # AIX 7.3 TL4 niminit 은 기본이 SSL 등록 — 사용법에 -C 가 있으면 붙임 (SSL 을 안 쓰는 NIM 서버)
    assert any("Disable cryptographic' && echo -C" in c and c.rstrip().endswith("$nossl")
               for h, c in ssh.cmds if h == one.ip and "niminit -a" in c)
    cust = next(c for c in nimc if "nim -o cust" in c and "t-ha-1.sh" in c)
    assert "lpp_source=powerha_7_2_7" in cust and "cluster.es.server" in cust and "nohup" in cust
    assert "fixes=update_all" not in cust                       # 패치 매체가 없으면 기본만
    # 설치가 끝나면 사용 중 + 사내 테스트서버 등록 (root, SSH)
    ssh.cust_done = True
    _run(db, pvc, 2)
    db.refresh(one); db.refresh(two)
    assert one.status == two.status == "사용 중" and not one.error
    srv = db.query(LabServer).filter(LabServer.id == one.lab_server_id).one()
    assert srv.accounts[0].username == "root" and srv.conns[0].kind == "SSH" and "hdisk1=shared1" in srv.memo
    assert "IBM PowerHA SystemMirror" in srv.memo and "풀 SourcePool" in srv.memo

    # 삭제: 세트 전체 — 서버 → 데이터 볼륨, 1번은 2번이 지워진 뒤 공유 볼륨·클러스터 IP
    testvm.delete_vm(db, one)
    _run(db, pvc, 10, activate=False)
    db.refresh(one); db.refresh(two)
    assert one.status == two.status == "삭제됨", (one.error, two.error)
    assert not pvc.servers and not pvc.vols and not pvc.ports_
    order = [c[1] for c in pvc.calls if c[0] == "delete_volume"]
    assert order.index("t-ha-2-data1") < order.index("t-ha-shared1")
    assert any("nim -o remove" in c and "t-ha-2" in c for h, c in ssh.cmds if h == NIM_HOST)
    assert db.query(LabServer).filter(LabServer.group_name == "테스트 VM").count() == 0


def test_software_failure_still_usable(db, eng, cfg, pvc, ssh):
    tv = aix.request(db, eng.id, "one", "aix72512", "SourcePool", "tiny", software=["powerha"])[0]
    ssh.cust_done, ssh.cust_rc = True, "1"
    _run(db, pvc, 8)
    db.refresh(tv)
    assert tv.status == "사용 중" and "소프트웨어 설치 일부 실패" in tv.error and tv.disk_map == ""
    # 단독 VM 도 자기 이름을 VM /etc/hosts 에 (없으면 nimsh 가 멈춤)
    assert any(f"{tv.ip} t-one >> /etc/hosts" in c for h, c in ssh.cmds if h == tv.ip)


def test_nim_trouble_keeps_finished_vm(db, eng, cfg, pvc, ssh, monkeypatch):
    """NIM 단계: 연결이 잠깐 안 되면 다시 시도, 설치가 시간을 넘기면 VM 은 지우지 않고 '사용 중' + 오류 글
    (전에는 둘 다 '만들기 실패'로 다 만든 VM·세트를 지웠음)."""
    tv = aix.request(db, eng.id, "one", "aix72512", "SourcePool", "tiny", software=["powerha"])[0]
    left = {"n": 2}

    def flaky(host, user, pw, cmd, timeout=120, **kw):
        if host == NIM_HOST and "lsnim -l" in cmd and left["n"]:
            left["n"] -= 1
            raise aix.aixssh.SshError("Connection reset")
        return ssh(host, user, pw, cmd, timeout, **kw)
    monkeypatch.setattr(aix.aixssh, "run", flaky)
    seen = []
    for _ in range(30):
        pvc.activate()
        testvm.tick(db, pvc=pvc)
        db.refresh(tv)
        seen.append(tv.error)
    assert left["n"] == 0 and any("NIM 등록 다시 시도" in e for e in seen)
    assert (tv.status, tv.step) == ("만드는 중", "software")
    tv.step_at = "2026-01-01 00:00:00"                       # 설치가 120분을 넘김
    db.commit()
    testvm.tick(db, pvc=pvc)
    db.refresh(tv)
    assert tv.status == "사용 중" and "확인하지 못했습니다" in tv.error and tv.ext_id in pvc.servers and tv.lab_server_id


def test_niminit_failure_keeps_vm(db, eng, cfg, pvc, ssh, monkeypatch):
    tv = aix.request(db, eng.id, "one", "aix72512", "SourcePool", "tiny", software=["powerha"])[0]
    monkeypatch.setattr(aix.aixssh, "run", lambda h, u, p, cmd, t=120, **kw: (1, "0042-001 niminit: failed")
                        if "niminit -a" in cmd else ssh(h, u, p, cmd, t, **kw))
    _run(db, pvc, 30)
    db.refresh(tv)
    assert tv.status == "사용 중" and "소프트웨어를 설치하지 못했습니다" in tv.error and "niminit" in tv.error
    assert tv.ext_id in pvc.servers


def test_requests_wait_for_earlier_request_across_platforms(db, eng, cfg, pvc, ssh, monkeypatch):
    """먼저 들어온 요청(Proxmox 세트)을 다 만든 뒤 AIX 요청을 시작 — 세트 2대는 한 요청이라 함께 진행."""
    from tests.test_testvm import FakePve
    db.add_all([LabServer(id="srv1", engineer_id=eng.id, group_name="Proxmox", name="PVE01"),
                LabAccount(id="tok1", server_id="srv1", username="a@pve!t", password=secure_store.encrypt("s"))])
    db.commit()
    c = testvm.load_settings(db)
    c["proxmox"].update(account_id="tok1", cert="PEM")
    testvm.save_settings(db, c)
    p1, p2 = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [10])
    a = aix.request(db, eng.id, "late", "aix72512", "SourcePool", "tiny")[0]
    assert testvm.wait_note(db, p1) == "" and "t-pcs" in testvm.wait_note(db, a)
    pve = FakePve()
    monkeypatch.setattr(testvm, "port_open", lambda ip, port: False)   # 세트가 부팅에서 멈춰 있게
    for _ in range(6):
        testvm.tick(db, pve=pve, pvc=pvc)
    db.refresh(p1); db.refresh(p2); db.refresh(a)
    assert p1.ext_id and p2.ext_id                               # 세트는 같이 복제
    assert (a.step, a.ext_id, a.status) == (testvm.QUEUE, "", "만드는 중") and not pvc.servers
    assert "t-pcs" in a.error and "대기 1번째" in a.error and eng.name in a.error
    assert testvm._vm_dict(a)["step_name"] == "순서 대기"
    monkeypatch.setattr(testvm, "port_open", lambda ip, port: True)
    for _ in range(12):
        pvc.activate()
        testvm.tick(db, pve=pve, pvc=pvc)
    db.refresh(p1); db.refresh(a)
    assert p1.status == "사용 중" and a.status == "사용 중" and not a.error


def test_software_install_holds_queue_only_30min(db, eng, cfg, pvc, ssh):
    """소프트웨어 설치(최대 120분)는 30분까지만 다음 요청을 막는다 — 그 뒤 다음 요청을 시작하고 설치 결과는 계속 기다림."""
    first = aix.request(db, eng.id, "sw", "aix72512", "SourcePool", "tiny", software=["powerha"])[0]
    nxt = aix.request(db, eng.id, "next", "aix72512", "SourcePool", "tiny")[0]
    _run(db, pvc, 30)
    db.refresh(first); db.refresh(nxt)
    assert first.step == "software" and nxt.step == testvm.QUEUE
    assert "소프트웨어 설치 중" in nxt.error and "분 뒤 시작" in nxt.error and "t-sw" in nxt.error
    first.step_at = (datetime.now() - timedelta(minutes=31)).strftime("%Y-%m-%d %H:%M:%S")
    db.commit()
    _run(db, pvc, 20)
    db.refresh(first); db.refresh(nxt)
    assert nxt.status == "사용 중" and not nxt.error
    assert (first.status, first.step) == ("만드는 중", "software")          # 설치는 계속 기다림 (120분 제한 그대로)
    ssh.cust_done = True
    _run(db, pvc, 2)
    db.refresh(first)
    assert first.status == "사용 중" and not first.error


def test_deploy_error_cleans_set(db, eng, cfg, pvc, ssh):
    one, two = aix.request(db, eng.id, "bad", "aix72512", "SourcePool", "tiny", 2, shared_disks=[10])
    testvm.tick(db, pvc=pvc)
    pvc.activate("ERROR")
    _run(db, pvc, 8, activate=False)
    db.refresh(one); db.refresh(two)
    assert one.status == two.status == "실패" and "No valid host" in (one.error + two.error)
    assert not pvc.servers and not pvc.vols
    assert db.query(LabAccessLog).filter(LabAccessLog.kind == "VM 생성 실패").count() >= 1


def test_failed_record_can_be_removed(db, eng, cfg, pvc, ssh):
    """만들다 실패해 정리까지 끝난 줄은 삭제 = 목록에서 지우기 (다시 '실패'로 돌아오지 않음)."""
    tv = aix.request(db, eng.id, "gone", "aix72512", "SourcePool", "tiny")[0]
    _run(db, pvc, 1)
    db.refresh(tv)
    tv.status, tv.error, tv.deleted_at, tv.ready_at = "실패", "만들기 실패", "2026-12-11 08:00:00", ""
    db.commit()
    testvm.delete_vm(db, tv, "시험")
    _run(db, pvc, 4)
    db.refresh(tv)
    assert tv.status == "삭제됨"


def test_software_base_then_fixpack(db, eng, cfg, pvc, ssh):
    """lpp_source 를 '기본 패치' 로 띄어 쓰면 기본 = 파일셋 설치, 패치 = update_all 순서."""
    c = testvm.load_settings(db)
    for sw in c["powervc"]["software"]:
        if sw["key"] == "openxlc":
            sw.update(lpp_source="xlc_base_16_1_0 xlc_fp_16_1_0_21", filesets="xlCcmp.16.1.0 libc++.rte", enabled=True)
    testvm.save_settings(db, c)
    aix.request(db, eng.id, "xl", "aix72512", "SourcePool", "tiny", software=["openxlc"])
    _run(db, pvc, 8)
    cust = next(c for h, c in ssh.cmds if "nim -o cust" in c)
    a, b = cust.index("lpp_source=xlc_base_16_1_0 "), cust.index("lpp_source=xlc_fp_16_1_0_21 ")
    assert a < b and "filesets='xlCcmp.16.1.0 libc++.rte'" in cust[a:b] and "fixes=update_all" in cust[b:]
    out = aix.clean_settings({"software": [{"key": "openxlc", "lpp_source": "  xlc_base_16_1_0   xlc_fp_16_1_0_21 ", "enabled": True}]},
                             testvm.load_settings(db)["powervc"])
    assert out["software"][0]["lpp_source"] == "xlc_base_16_1_0 xlc_fp_16_1_0_21"


def test_delete_refuses_foreign_server(db, eng, cfg, pvc, ssh):
    tv = aix.request(db, eng.id, "safe", "aix72512", "SourcePool", "tiny")[0]
    _run(db, pvc, 6)
    db.refresh(tv)
    assert tv.status == "사용 중"
    pvc.servers[tv.ext_id]["metadata"]["se-portal-id"] = "someone-else"
    testvm.delete_vm(db, tv)
    _run(db, pvc, 3, activate=False)
    db.refresh(tv)
    assert tv.status == "실패" and "안전 확인" in tv.error and tv.ext_id in pvc.servers


def test_pvc_down_does_not_block_proxmox(db, eng, cfg, monkeypatch):
    """PowerVC 연결이 안 돼도 Proxmox VM 은 계속 진행 (플랫폼마다 따로 연결)."""
    from tests.test_testvm import FakePve
    db.add_all([LabServer(id="srv1", engineer_id=eng.id, group_name="Proxmox", name="PVE01"),
                LabAccount(id="tok1", server_id="srv1", username="a@pve!t", password=secure_store.encrypt("s"))])
    db.commit()
    c = testvm.load_settings(db)
    c["proxmox"].update(account_id="tok1", cert="PEM")
    testvm.save_settings(db, c)
    a = aix.request(db, eng.id, "down", "aix72512", "SourcePool", "tiny")[0]
    p = testvm.request_vm(db, eng.id, "lin", "rocky9", "small")
    monkeypatch.setattr(aix, "client", lambda db, cfg: (_ for _ in ()).throw(aix.powervc.PvcError("연결 안 됨")))
    testvm.tick(db, pve=FakePve())
    db.refresh(a); db.refresh(p)
    assert p.step == "cloning" and a.step == "pvc_deploy" and a.status == "만드는 중"


def test_software_versions(db, eng, cfg, pvc, ssh):
    """같은 제품의 여러 버전(줄마다 키): 만들 때 제품마다 하나만, 고른 버전의 lpp_source 로 설치. 예전 이름 '제품 버전' 은 떼어 읽음."""
    c = testvm.load_settings(db)
    c["powervc"]["software"] = aix.clean_settings({"software": [
        {"key": "scale504", "name": "IBM Storage Scale 5.0.4", "lpp_source": "gpfs_base_5_0_4_0 gpfs_fp_5_0_4_4",
         "filesets": "gpfs.base", "enabled": True},                                        # 예전 형식 (제품·버전 칸 없음)
        {"key": "scale423", "product": "IBM Storage Scale", "version": "4.2.3.8",
         "lpp_source": "gpfs_base_4_2_3_0 gpfs_fp_4_2_3_8", "filesets": "gpfs.base", "enabled": True}]}, c["powervc"])["software"]
    testvm.save_settings(db, c)
    o = {s["key"]: s for s in aix.options(testvm.load_settings(db))["software"]}
    assert (o["scale504"]["product"], o["scale504"]["version"]) == ("IBM Storage Scale", "5.0.4")
    assert o["scale423"]["name"] == "IBM Storage Scale 4.2.3.8" and o["scale423"]["ready"]
    with pytest.raises(HTTPException, match="버전 하나만"):
        aix.request(db, eng.id, "gp", "aix72512", "SourcePool", "tiny", software=["scale504", "scale423"])
    tv = aix.request(db, eng.id, "gp", "aix72512", "SourcePool", "tiny", software=["scale423"])[0]
    assert aix.software_names(testvm.load_settings(db), tv) == ["IBM Storage Scale 4.2.3.8"]
    _run(db, pvc, 8)
    cust = " ".join(c for h, c in ssh.cmds if "nim -o cust" in c)
    assert "lpp_source=gpfs_base_4_2_3_0 " in cust and "gpfs_5_0_4" not in cust
    with pytest.raises(ValueError, match="겹칩니다"):
        aix.clean_settings({"software": [{"key": "scale1", "product": "S", "lpp_source": "a"}, {"key": "scale1", "product": "S", "lpp_source": "b"}]},
                           c["powervc"])


def test_software_fits_aix_level(db, eng, cfg, pvc, ssh):
    """이미지의 AIX 버전(칸 aix, 비면 이름에서 어림)에 맞는 소프트웨어 버전만 — 아니면 400, 비운 aix = 모든 버전."""
    c = testvm.load_settings(db)
    p = c["powervc"]
    p["images"].append({"key": "aix71", "name": "AIX 7100-05-10", "pools": {"SourcePool": "img-71"}, "enabled": True})
    p["software"] = aix.clean_settings({"software": [
        {"key": "scale423", "product": "IBM Storage Scale", "version": "4.2.3.8", "aix": "7.1 7.2", "lpp_source": "gpfs_base_4_2_3_0", "enabled": True},
        {"key": "scale504", "product": "IBM Storage Scale", "version": "5.0.4.4", "aix": "7.2,7.3", "lpp_source": "gpfs_base_5_0_4_0", "enabled": True},
        {"key": "xlc", "product": "IBM XL C/C++", "version": "16.1", "aix": "", "lpp_source": "xlc_base_16_1_0", "enabled": True}]}, p)["software"]
    testvm.save_settings(db, c)
    o = aix.options(testvm.load_settings(db))
    assert {i["key"]: i["aix"] for i in o["images"]} == {"aix72512": "7.2", "aix71": "7.1"}
    assert {s["key"]: s["aix"] for s in o["software"]} == {"scale423": ["7.1", "7.2"], "scale504": ["7.2", "7.3"], "xlc": []}
    with pytest.raises(HTTPException, match="AIX 7.1 에 설치할 수 없는"):
        aix.request(db, eng.id, "g71", "aix71", "SourcePool", "tiny", software=["scale504"])
    assert aix.request(db, eng.id, "g71", "aix71", "SourcePool", "tiny", software=["scale423", "xlc"])
    with pytest.raises(ValueError):
        aix.clean_settings({"software": [{"key": "x1", "product": "X", "aix": "7"}]}, p)
    with pytest.raises(ValueError):
        aix.clean_settings({"images": [{"key": "k1", "aix": "seven"}]}, p)
    assert aix.clean_settings({"images": [{"key": "k1", "name": "새 이미지", "aix": "7.3"}]}, p)["images"][0]["aix"] == "7.3"


def test_settings_clean(db, eng, cfg):
    cur = testvm.load_settings(db)["powervc"]
    out = aix.clean_settings({"images": [{"key": "aix72512", "name": "x", "pools": {"SourcePool": "68cce8b8-17ae-48a3-9176-944fc8ec66c2",
                                                                                   "Nope": "68cce8b8-17ae-48a3-9176-944fc8ec66c2"}, "enabled": True}],
                              "software": [{"key": "powerha", "name": "HA", "lpp_source": "powerha_7_2_7", "filesets": "cluster.es.server", "enabled": True},
                                           {"key": "openxlc", "name": "XL C", "lpp_source": "xlc_16_1_0_21", "filesets": "libc++.rte xlC.rte", "enabled": True}],
                              "nim": {"master": "nimserver_bk", "master_ip": "10.10.10.188"}}, cur)
    assert out["images"][0]["pools"] == {"SourcePool": "68cce8b8-17ae-48a3-9176-944fc8ec66c2"}
    for bad in ({"software": [{"key": "x1", "lpp_source": "a;rm -rf /"}]}, {"software": [{"key": "x1", "filesets": "a$(id)"}]},
                {"nim": {"master": "a b"}}, {"images": [{"key": "k1", "pools": {"SourcePool": "not-an-id"}}]},
                {"url": "http://x"}):
        with pytest.raises(ValueError):
            aix.clean_settings(bad, cur)


# ── 슬랙 /testvm aix ─────────────────────────────
def _slack(db, eng):
    from database import User
    from tests.test_testvm import FakeWeb
    db.add(User(id="su1", username="sl", password="x", engineer_id=eng.id, email="me@corp.com", approved=True, slack_id="US1"))
    db.commit()
    return FakeWeb()


def _aix_submit(**kw):
    a = dict(image="aix72512", pool="SourcePool", size="small", name="ha", count="2", data="5", shared="10", vip=True, sw=["powerha"])
    a.update(kw)
    sel = lambda x: {"v": {"selected_option": {"value": x}}}  # noqa: E731
    v = {"image": sel(a["image"]), "pool": sel(a["pool"]), "size": sel(a["size"]), "count": sel(a["count"]),
         "name": {"v": {"value": a["name"]}}, "data": {"v": {"value": a["data"]}}, "shared": {"v": {"value": a["shared"]}},
         "vip": {"v": {"selected_options": [{"value": "1"}] if a["vip"] else []}},
         "sw": {"v": {"selected_options": [{"value": k} for k in a["sw"]]}}, "memo": {"v": {"value": None}}}
    return {"type": "view_submission", "user": {"id": "US1"}, "view": {"callback_id": "testvm_aix", "state": {"values": v}}}


def test_slack_aix_create(db, eng, cfg, pvc, ssh):
    import slackbot
    web = _slack(db, eng)
    assert slackbot.handle_command(db, web, {"user_id": "US1", "text": "aix", "trigger_id": "t"}) is None
    view = web.calls[-1][1]
    ids = [b.get("block_id") for b in view["blocks"]]
    assert view["callback_id"] == "testvm_aix" and ids[:8] == ["image", "pool", "size", "name", "count", "data", "shared", "vip"]
    assert "sw" in ids and len(view["blocks"][4]["element"]["options"]) == 5            # VM 수 1~5
    # 칸별 오류: 이미지가 없는 풀 → pool 칸, 1대에 공유 디스크 → count 칸
    r = slackbot.handle_submit(db, web, _aix_submit(pool="DestPool"))
    assert r["response_action"] == "errors" and "pool" in r["errors"]
    r = slackbot.handle_submit(db, web, _aix_submit(count="1"))
    assert "count" in r["errors"]
    assert slackbot.handle_submit(db, web, _aix_submit()) is None
    rows = db.query(TestVM).filter(TestVM.platform == "powervc").order_by(TestVM.group_idx).all()
    assert [r.name for r in rows] == ["t-ha-1", "t-ha-2"] and all(r.via == "슬랙" for r in rows)
    head = rows[0]
    assert head.slack_ts and not rows[1].slack_ts                                    # 세트 메시지는 1번에만
    post = [c for c in web.calls if c[0] == "post"][-1][1]
    assert "t-ha" in post["text"] and "풀 SourcePool" in post["text"] and secure_store.decrypt(head.password) not in str(post)
    # 다 만든 뒤: AIX 세트는 연장·삭제만 (VM 추가·공유 디스크 추가 버튼 없음)
    _run(db, pvc, 14)
    ssh.cust_done = True                                       # NIM 설치 끝
    _run(db, pvc, 4)
    for r in rows:
        db.refresh(r)
    assert all(r.status == "사용 중" for r in rows), [(r.step, r.error) for r in rows]
    acts = [b.get("action_id") for b in slackbot.set_buttons(db, head, testvm.load_settings(db))]
    assert "tv_extend" in acts and "tv_delete" in acts and "tv_add" not in acts and "tv_disk" not in acts
    assert slackbot.sync(db, web) >= 1
    assert any(c[0] == "post" and c[1].get("thread_ts") and "준비 완료" in c[1]["text"] for c in web.calls)   # 완료 알림
    # 목록·삭제는 공통 명령 그대로
    lst = slackbot.handle_command(db, web, {"user_id": "US1", "text": "list", "trigger_id": "t"})
    assert "내 AIX VM 2/5대" in lst["blocks"][0]["text"]["text"]
    assert "tv_delete" in str(slackbot.handle_command(db, web, {"user_id": "US1", "text": "delete ha-1", "trigger_id": "t"}))


def test_expire_stops_and_restarts_aix(db, eng, cfg, pvc, ssh):
    """기한 처리는 AIX 도 같다 — PowerVC 로 끄고(os-stop), 연장하면 켬(os-start), metadata 가 다르면 손대지 않음."""
    from datetime import date, datetime, timedelta
    tv = aix.request(db, eng.id, "exp", "aix72512", "SourcePool", "tiny")[0]
    _run(db, pvc, 8)
    db.refresh(tv)
    assert tv.status == "사용 중"
    today = date.today()
    tv.expires_at = (today - timedelta(days=1)).isoformat(); db.commit()
    at = datetime(today.year, today.month, today.day, 10)
    pvc.servers[tv.ext_id]["metadata"]["se-portal-id"] = "other"
    assert testvm.expire_check(db, pvc=pvc, now=at) == [] and ("stop", tv.ext_id) not in pvc.calls
    pvc.servers[tv.ext_id]["metadata"]["se-portal-id"] = tv.id
    assert testvm.expire_check(db, pvc=pvc, now=at) == [(tv.id, "stopped")]
    assert pvc.servers[tv.ext_id]["status"] == "SHUTOFF"
    testvm.extend_vm(db, tv, pvc=pvc)
    db.refresh(tv)
    assert pvc.servers[tv.ext_id]["status"] == "ACTIVE" and not tv.stopped_at
