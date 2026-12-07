"""테스트 VM 자동 생성 규칙 (routers/testvm.py) — 가짜 Proxmox 로 단계 진행·안전장치를 확인한다.

실제 Proxmox·ping·포트는 쓰지 않는다(ip_alive·port_open 을 바꿔 끼움). 운영 키 파일 대신 테스트용 암호화 키.
"""
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

import secure_store
from database import LabAccessLog, LabAccount, LabServer, TestVM
from routers import testvm
from vmplat.proxmox import PveError


class FakePve:
    """호출만 기록하는 가짜 Proxmox. vms = 토큰이 보는 VM 목록(풀 안 + 템플릿)."""
    def __init__(self):
        self.calls, self.n = [], 0
        self.vms_ = [{"vmid": 9001, "name": "tpl-rocky9", "template": 1}, {"vmid": 9002, "name": "tpl-ubuntu24", "template": 1},
                     {"vmid": 9003, "name": "tpl-win2022", "template": 1}]
        self.fail_task = None          # 이 이름의 작업은 실패로 끝남
        self.pending = set()           # 아직 안 끝난 작업

    def _upid(self, what):
        self.n += 1
        return f"UPID:pve01:{self.n}:{what}"

    def vms(self):
        return list(self.vms_)

    def vm(self, vmid):
        return next((v for v in self.vms_ if int(v["vmid"]) == int(vmid)), None)

    def task(self, upid):
        if upid in self.pending:
            return False, False, "running"
        what = upid.split(":")[-1]
        return (True, False, "ERROR boom") if what == self.fail_task else (True, True, "OK")

    def clone(self, node, template, vmid, name, pool, target=""):
        self.calls.append(("clone", template, vmid, name, pool))
        self.vms_.append({"vmid": vmid, "name": name, "pool": pool, "status": "stopped", "tags": ""})
        return self._upid("clone")

    def configure(self, node, vmid, **cfg):
        self.calls.append(("config", vmid, cfg))
        v = self.vm(vmid)
        if "tags" in cfg:
            v["tags"] = cfg["tags"]

    def resize(self, node, vmid, disk, size):
        self.calls.append(("resize", vmid, size))

    def start(self, node, vmid):
        self.calls.append(("start", vmid))
        self.vm(vmid)["status"] = "running"
        return self._upid("start")

    def stop(self, node, vmid):
        self.calls.append(("stop", vmid))
        self.vm(vmid)["status"] = "stopped"
        return self._upid("stop")

    def destroy(self, node, vmid):
        self.calls.append(("destroy", vmid))
        self.vms_ = [v for v in self.vms_ if int(v["vmid"]) != int(vmid)]
        return self._upid("destroy")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(secure_store, "_fernet", Fernet(Fernet.generate_key()))
    monkeypatch.setattr(testvm, "ip_alive", lambda ip: False)
    monkeypatch.setattr(testvm, "port_open", lambda ip, port: True)
    monkeypatch.setattr(testvm, "login_ok", lambda ip, user, pw: True)


@pytest.fixture
def cfg(db, eng):
    """토큰 계정이 등록되고 인증서가 저장된(= 설정 끝난) 상태."""
    srv = LabServer(id="srv1", engineer_id=eng.id, group_name="Proxmox", name="PVE01")
    acc = LabAccount(id="tok1", server_id="srv1", username="seportal@pve!testvm", password=secure_store.encrypt("s"))
    db.add_all([srv, acc]); db.commit()
    c = testvm.load_settings(db)
    c["proxmox"].update(account_id="tok1", cert="PEM")
    testvm.save_settings(db, c)
    return c


def _req(db, eng, name="db", os_key="rocky9", size="small"):
    return testvm.request_vm(db, eng.id, name, os_key, size)


def _run(db, pve, times=6):
    for _ in range(times):
        testvm.tick(db, pve)


# ── 요청 규칙 ──────────────────────────────────────
def test_not_configured_rejects(db, eng):
    with pytest.raises(HTTPException) as e:
        _req(db, eng)
    assert "설정" in e.value.detail


def test_name_rules(db, eng, cfg):
    for bad in ("-db", "db-", "a" * 21, "db_test", ""):
        with pytest.raises(HTTPException):
            _req(db, eng, bad)
    assert _req(db, eng, "t-db-1").name == "t-db-1"       # 't-' 를 붙여 써도 한 번만
    with pytest.raises(HTTPException) as e:
        _req(db, eng, "db-1")
    assert "이미" in e.value.detail


def test_limits_per_user_and_total(db, eng, cfg):
    for i in range(3):
        _req(db, eng, f"v{i}")
    with pytest.raises(HTTPException) as e:
        _req(db, eng, "v3")
    assert "3대" in e.value.detail
    c = testvm.load_settings(db); c["per_user"] = 10; c["total"] = 3; testvm.save_settings(db, c)
    with pytest.raises(HTTPException) as e:
        _req(db, eng, "v4")
    assert "전체" in e.value.detail


def test_windows_min_size_and_per_user(db, eng, cfg):
    with pytest.raises(HTTPException):                     # 꺼져 있으면 못 고름
        _req(db, eng, "w1", "win2022", "medium")
    c = testvm.load_settings(db); c["os"][2]["enabled"] = True; testvm.save_settings(db, c)
    with pytest.raises(HTTPException) as e:
        _req(db, eng, "w1", "win2022", "small")
    assert "medium" in e.value.detail
    tv = _req(db, eng, "w1", "win2022", "medium")
    assert (tv.conn, tv.username) == ("RDP", "Administrator")
    with pytest.raises(HTTPException) as e:
        _req(db, eng, "w2", "win2022", "medium")
    assert "Windows" in e.value.detail


def test_ip_skips_used_and_alive(db, eng, cfg, monkeypatch):
    monkeypatch.setattr(testvm, "ip_alive", lambda ip: ip == "10.10.10.71")
    assert _req(db, eng, "a").ip == "10.10.10.70"
    assert _req(db, eng, "b").ip == "10.10.10.72"          # .71 은 응답 → 건너뜀
    c = testvm.load_settings(db); c["net"]["ip_to"] = "10.10.10.72"; testvm.save_settings(db, c)
    with pytest.raises(HTTPException) as e:
        _req(db, eng, "c")
    assert "IP" in e.value.detail


def test_password_is_complex_and_encrypted(db, eng, cfg):
    tv = _req(db, eng)
    pw = secure_store.decrypt(tv.password)
    assert tv.password.startswith("enc:v1:") and len(pw) == 16
    assert any(ch.isupper() for ch in pw) and any(ch.islower() for ch in pw) and any(ch.isdigit() for ch in pw)


# ── 단계 진행 ──────────────────────────────────────
def test_create_flow_registers_lab_server(db, eng, cfg):
    pve, tv = FakePve(), _req(db, eng)
    _run(db, pve)
    db.refresh(tv)
    assert tv.status == "사용 중" and tv.ext_id == "7000" and tv.ready_at
    kinds = [c[0] for c in pve.calls]
    assert kinds == ["clone", "config", "resize", "start"]
    clone, conf = pve.calls[0], pve.calls[1][2]
    assert clone[1:] == (9001, 7000, "t-db", "testvm")
    assert conf["ipconfig0"] == "ip=10.10.10.70/24,gw=10.10.10.200" and conf["tags"] == "se-portal"
    assert conf["memory"] == 4096 and conf["cipassword"] == secure_store.decrypt(tv.password)
    srv = db.get(LabServer, tv.lab_server_id)
    assert srv.group_name == "테스트 VM" and srv.address == "10.10.10.70"
    assert srv.conns[0].kind == "SSH" and srv.conns[0].account_id == srv.accounts[0].id
    assert srv.accounts[0].password == tv.password


def test_vmid_skips_taken(db, eng, cfg):
    pve = FakePve()
    pve.vms_.append({"vmid": 7000, "name": "x", "pool": "testvm"})
    tv = _req(db, eng)
    _run(db, pve, 1)
    assert tv.ext_id == "7001"


def test_waits_for_running_task_and_port(db, eng, cfg, monkeypatch):
    pve, tv = FakePve(), _req(db, eng)
    testvm.tick(db, pve)                                   # clone 요청
    pve.pending.add(tv.task)
    _run(db, pve, 3)
    assert tv.step == "cloning"
    pve.pending.clear()
    monkeypatch.setattr(testvm, "port_open", lambda ip, port: False)
    _run(db, pve, 4)
    assert (tv.status, tv.step) == ("만드는 중", "booting")


def test_boot_timeout_fails_and_cleans_up(db, eng, cfg, monkeypatch):
    monkeypatch.setattr(testvm, "port_open", lambda ip, port: False)
    pve, tv = FakePve(), _req(db, eng)
    _run(db, pve, 4)
    assert tv.step == "booting"
    tv.step_at = "2000-01-01 00:00:00"; db.commit()
    _run(db, pve, 5)
    assert tv.status == "실패" and "시간" in tv.error
    assert pve.vm(7000) is None and ("destroy", 7000) in pve.calls


def test_clone_task_failure_marks_failed(db, eng, cfg):
    pve = FakePve(); pve.fail_task = "clone"
    tv = _req(db, eng)
    _run(db, pve)
    assert tv.status == "실패" and "복제 실패" in tv.error
    assert pve.vm(7000) is None                            # 태그 붙기 전이라도 반쯤 만든 VM 은 정리


def test_config_failure_before_tag_still_cleaned(db, eng, cfg):
    class BadCfg(FakePve):
        def configure(self, node, vmid, **c):
            raise PveError("Proxmox 500: bad config")
    pve, tv = BadCfg(), _req(db, eng)
    _run(db, pve)
    assert tv.status == "실패" and "bad config" in tv.error and pve.vm(7000) is None


def test_delete_flow_and_lab_removed(db, eng, cfg):
    pve, tv = FakePve(), _req(db, eng)
    _run(db, pve)
    lab_id = tv.lab_server_id
    testvm.delete_vm(db, tv)
    assert tv.status == "삭제 중"
    _run(db, pve)
    assert tv.status == "삭제됨" and tv.deleted_at
    assert [c[0] for c in pve.calls[-2:]] == ["stop", "destroy"]
    assert db.get(LabServer, lab_id) is None
    assert db.query(LabAccessLog).filter(LabAccessLog.kind == "VM 삭제 완료").count() == 1


@pytest.mark.parametrize("change,why", [({"pool": "other"}, "풀"), ({"name": "SE-Portal"}, "이름"),
                                        ({"tags": ""}, "태그"), ({"template": 1}, "템플릿")])
def test_delete_safety_checks(db, eng, cfg, change, why):
    pve, tv = FakePve(), _req(db, eng)
    _run(db, pve)
    pve.vm(7000).update(change)
    testvm.delete_vm(db, tv)
    _run(db, pve, 3)
    assert tv.status == "실패" and why in tv.error
    assert not any(c[0] in ("stop", "destroy") for c in pve.calls)


def test_delete_outside_vmid_range_refused(db, eng, cfg):
    pve, tv = FakePve(), _req(db, eng)
    _run(db, pve)
    tv.ext_id = "101"                                     # 포털 VM 번호로 바뀌었다고 가정
    pve.vms_.append({"vmid": 101, "name": tv.name, "pool": "testvm", "tags": "se-portal", "status": "running"})
    testvm.delete_vm(db, tv)
    _run(db, pve, 3)
    assert tv.status == "실패" and "범위" in tv.error and ("stop", 101) not in pve.calls


def test_cannot_delete_while_creating(db, eng, cfg):
    tv = _req(db, eng)
    with pytest.raises(HTTPException):
        testvm.delete_vm(db, tv)


def test_extend_rules(db, eng, cfg):
    pve, tv = FakePve(), _req(db, eng)
    with pytest.raises(HTTPException):                     # 만드는 중
        testvm.extend_vm(db, tv)
    _run(db, pve)
    first = tv.expires_at
    testvm.extend_vm(db, tv)
    testvm.extend_vm(db, tv)
    from datetime import date, timedelta
    assert tv.expires_at == (date.fromisoformat(first) + timedelta(days=14)).isoformat()
    with pytest.raises(HTTPException) as e:
        testvm.extend_vm(db, tv)
    assert "2번" in e.value.detail
    assert _req(db, eng, "Upper").name == "t-upper"        # 대문자는 소문자로 받아 줌


def test_connection_error_keeps_jobs_until_30min(db, eng, cfg):
    tv = _req(db, eng)

    class Broken(FakePve):
        def vms(self):
            raise PveError("Proxmox 연결 실패")
    _run(db, Broken(), 2)
    assert tv.status == "실패"                             # 플랫폼 오류는 그 VM 실패 (ext_id 없음 → 바로 실패)


def test_settings_validation(db, eng, cfg):
    cur = testvm.load_settings(db)
    with pytest.raises(HTTPException):
        testvm._clean_settings({"net": {"ip_from": "10.10.20.1"}}, cur)        # 게이트웨이 망 밖
    with pytest.raises(HTTPException):
        testvm._clean_settings({"proxmox": {"url": "http://x"}}, cur)
    out = testvm._clean_settings({"per_user": 999, "days": 0}, cur)
    assert (out["per_user"], out["days"]) == (20, 1)


def test_ssh_ready_needs_password_login(db, eng, cfg, monkeypatch):
    """22 번이 열려도 비밀번호 로그인이 안 되면 '사용 중'이 아니다 (클라우드 이미지 기본값은 비밀번호 SSH 막힘)."""
    monkeypatch.setattr(testvm, "login_ok", lambda ip, user, pw: False)
    pve, tv = FakePve(), _req(db, eng)
    _run(db, pve)
    assert (tv.status, tv.step) == ("만드는 중", "booting") and "비밀번호 로그인" in tv.error
    monkeypatch.setattr(testvm, "login_ok", lambda ip, user, pw: True)
    _run(db, pve, 1)
    assert tv.status == "사용 중" and tv.error == ""
    assert pve.calls[1][2]["ciupgrade"] == 0                # 첫 부팅 전체 업데이트 끔
