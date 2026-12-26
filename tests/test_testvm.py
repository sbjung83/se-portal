"""테스트 VM 자동 생성 규칙 (routers/testvm.py) — 가짜 Proxmox 로 단계 진행·안전장치를 확인한다.

실제 Proxmox·ping·포트는 쓰지 않는다(ip_alive·port_open 을 바꿔 끼움). 운영 키 파일 대신 테스트용 암호화 키.
"""
import json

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
        self.running = set()           # 아직 안 끝난 작업
        self.nodes = ["pve01", "pve02", "pve03"]   # 켜진 노드
        self.free = {}                 # 노드 남은 메모리 (빈 dict = 토큰이 못 봄)
        self.storage = None            # 저장소 (남은 바이트, 전체 바이트) — None = 못 봄

    def _upid(self, what):
        self.n += 1
        return f"UPID:pve01:{self.n}:{what}"

    def vms(self):
        return list(self.vms_)

    def vm(self, vmid):
        return next((v for v in self.vms_ if int(v["vmid"]) == int(vmid)), None)

    def nodes_online(self):
        return list(self.nodes)

    def nodes_free(self):
        return dict(self.free)

    def storage_free(self, node, storage):
        return self.storage

    def close(self):
        pass

    def task(self, upid):
        if upid in self.running:
            return False, False, "running"
        what = upid.split(":")[-1]
        return (True, False, "ERROR boom") if what == self.fail_task else (True, True, "OK")

    def clone(self, node, template, vmid, name, pool, target=""):
        self.calls.append(("clone", template, vmid, name, pool))
        self.vms_.append({"vmid": vmid, "name": name, "pool": pool, "status": "stopped", "tags": "", "node": target or node})
        return self._upid("clone")

    def configure(self, node, vmid, **cfg):
        self.calls.append(("config", vmid, cfg))
        v = self.vm(vmid)
        if "tags" in cfg:
            v["tags"] = cfg["tags"]
        conf = v.setdefault("conf", {})
        if "delete" in cfg:                   # Proxmox 처럼: 주인 디스크를 빼면 unusedN, unusedN 을 지우면 볼륨 삭제
            key = cfg["delete"]
            val = conf.pop(key, "")
            if key.startswith("scsi") and f"vm-{vmid}-" in val:
                conf[f"unused{sum(k.startswith('unused') for k in conf)}"] = val.split(",")[0]
            elif key.startswith("unused"):
                self.freed = getattr(self, "freed", []) + [val]
            return
        for k, val in cfg.items():           # 새 디스크 '저장소:GB' → Proxmox 처럼 vm-<번호>-disk-N 볼륨 이름으로
            if k.startswith("scsi"):
                head, _, rest = val.partition(",")
                if head.split(":")[1].isdigit():
                    head = f"{head.split(':')[0]}:vm-{vmid}-disk-{len(conf) + 1}"
                conf[k] = head + ("," + rest if rest else "")

    def config(self, node, vmid):
        return dict(self.vm(vmid).get("conf", {}))

    def pending(self, node, vmid):
        return []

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
        self.destroyed_on = getattr(self, "destroyed_on", []) + [(vmid, node)]
        self.vms_ = [v for v in self.vms_ if int(v["vmid"]) != int(vmid)]
        return self._upid("destroy")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(secure_store, "_fernet", Fernet(Fernet.generate_key()))
    monkeypatch.setattr(testvm, "ip_alive", lambda ip: False)
    monkeypatch.setattr(testvm, "port_open", lambda ip, port: True)
    monkeypatch.setattr(testvm, "login_ok", lambda ip, user, pw: True)
    monkeypatch.setattr(testvm, "_capacity_pve", lambda db, cfg: None)     # 요청 때 자원 확인은 Proxmox 에 붙지 않음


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
    for i in range(4):
        _req(db, eng, f"v{i}")
    with pytest.raises(HTTPException) as e:
        _req(db, eng, "v4x")
    assert "4대" in e.value.detail
    c = testvm.load_settings(db); c["per_user"] = 10; c["total"] = 3; testvm.save_settings(db, c)
    with pytest.raises(HTTPException) as e:
        _req(db, eng, "v4")
    assert "전체" in e.value.detail


def test_limit_zero_is_unlimited(db, eng, cfg):
    c = testvm._clean_settings({"per_user": 0, "total": 0, "win_per_user": 0}, testvm.load_settings(db))
    assert (c["per_user"], c["total"], c["win_per_user"]) == (0, 0, 0)
    testvm.save_settings(db, c)
    for i in range(12):
        _req(db, eng, f"v{i}")
    for i in range(3):
        _req(db, eng, f"w{i}", "win2022", "medium")


GB = 2 ** 30


def test_capacity_memory_and_storage(db, eng, cfg, monkeypatch):
    pve = FakePve()
    monkeypatch.setattr(testvm, "_capacity_pve", lambda db, cfg: pve)
    _req(db, eng, "a")                                       # 노드 메모리·저장소를 못 보면 확인 건너뜀
    pve.free = {"pve01": 20 * GB, "pve02": 21 * GB, "pve03": 19 * GB}     # 16GB 남기면 4·5·3GB
    _req(db, eng, "b")                                       # 아직 안 켠 a(4GB)는 가장 여유 있는 노드에 셈 → 4·1·3 → b 는 pve01
    with pytest.raises(HTTPException) as e:                  # 0·1·3GB 남음 → small 4GB 모자람
        _req(db, eng, "c")
    assert "메모리" in e.value.detail and "16GB" in e.value.detail
    c = testvm.load_settings(db); c["capacity"]["mem_free_gb"] = 0; testvm.save_settings(db, c)
    pve.storage = (150 * GB, 1000 * GB)                      # 10% 남기면 50GB, 아직 복제 안 한 a·b 가 40GB 씩
    with pytest.raises(HTTPException) as e:
        _req(db, eng, "c")
    assert "저장소" in e.value.detail
    pve.storage = (300 * GB, 1000 * GB)
    assert _req(db, eng, "c").status == "만드는 중"


def test_capacity_checked_again_before_clone(db, eng, cfg):
    tv = _req(db, eng, "a")
    pve = FakePve()
    pve.free = {"pve01": 18 * GB, "pve02": 17 * GB, "pve03": 30 * GB}
    testvm.tick(db, pve)
    db.refresh(tv)
    assert tv.node == "pve03"                                # 16GB 를 남기고도 4GB 가 되는 노드만
    tv2 = _req(db, eng, "b")
    tv.status, tv.step = "사용 중", ""                        # 앞 요청이 끝나야 b 가 복제 단계로 감 (만들기 순서)
    db.commit()
    pve.free = {"pve01": 17 * GB, "pve02": 17 * GB, "pve03": 17 * GB}
    _run(db, pve, 2)
    db.refresh(tv2)
    assert tv2.status == "실패" and "메모리" in (tv2.error or "")


def test_windows_min_size_and_per_user(db, eng, cfg):
    c = testvm.load_settings(db); c["os"][2]["enabled"] = False; testvm.save_settings(db, c)
    with pytest.raises(HTTPException):                     # 꺼져 있으면 못 고름
        _req(db, eng, "w1", "win2022", "medium")
    c["os"][2]["enabled"] = True; testvm.save_settings(db, c)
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


def _parallel(fn, args):
    """args 마다 스레드 하나(각자 DB 세션)로 fn(session, arg) 를 동시에 → ({arg: 결과}, [오류])."""
    import threading
    from database import SessionLocal
    out, errs = {}, []

    def go(a):
        s = SessionLocal()
        try:
            out[a] = fn(s, a)
        except Exception as e:  # noqa: BLE001
            errs.append(e)
        finally:
            s.close()
    ts = [threading.Thread(target=go, args=(a,)) for a in args]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    return out, errs


def test_concurrent_requests_get_different_ips_and_names(db, eng, cfg, monkeypatch):
    """두 요청이 동시에 들어와도(다른 사람·슬랙) 같은 IP·같은 이름을 받지 않는다 — IP 고르기의 ping 이 느려도.
    (잠금 전에는 둘 다 첫 빈 IP 를 골라 같은 IP 의 VM 두 대가 생겼음)"""
    import time
    monkeypatch.setattr(testvm, "ip_alive", lambda ip: time.sleep(0.2) or False)
    out, errs = _parallel(lambda s, n: testvm.request_vm(s, eng.id, n, "rocky9", "small").ip, ["a", "b"])
    assert not errs and len(set(out.values())) == 2, (out, errs)
    out, errs = _parallel(lambda s, n: testvm.request_vm(s, eng.id, "same", "rocky9", "small").ip, [1, 2])
    assert len(out) == 1 and len(errs) == 1 and "이미 있는 이름" in errs[0].detail
    assert db.query(TestVM).filter(TestVM.name == "t-same").count() == 1


def test_aix_request_uses_same_lock(monkeypatch):
    """AIX 요청도 Proxmox 요청과 같은 잠금 안에서 검사·저장한다 (이름은 모든 플랫폼에서 겹치면 안 됨)."""
    import testvm_aix as aix
    seen = []
    monkeypatch.setattr(aix, "_request", lambda *a, **kw: seen.append(testvm.REQUEST_LOCK._is_owned()) or [])
    aix.request(None, "e", "n", "i", "p", "s")
    assert seen == [True]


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
    # 서버 목록 화면에서는 숨김(testvm 표시) — 접속 정보는 그대로 내려줘 테스트 VM 탭 버튼이 씀
    from routers import lab
    db.add(LabServer(id="own", engineer_id=eng.id, name="내 서버", order_idx=1)); db.commit()
    rows = {r["id"]: r for r in lab.list_servers(eng.id, db)}
    assert rows[srv.id]["testvm"] is True and rows[srv.id]["conns"] and rows["own"]["testvm"] is False


def test_vmid_skips_taken(db, eng, cfg):
    pve = FakePve()
    pve.vms_.append({"vmid": 7000, "name": "x", "pool": "testvm"})
    tv = _req(db, eng)
    _run(db, pve, 1)
    assert tv.ext_id == "7001"


def test_waits_for_running_task_and_port(db, eng, cfg, monkeypatch):
    pve, tv = FakePve(), _req(db, eng)
    testvm.tick(db, pve)                                   # clone 요청
    pve.running.add(tv.task)
    _run(db, pve, 3)
    assert tv.step == "cloning"
    pve.running.clear()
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


def test_other_admin_save_keeps_accounts(db, eng, cfg):
    """다른 관리자(자기 계정 목록에 그 계정이 없음)가 설정을 저장해도 골라 둔 연결 계정은 그대로 (전에는 빈 값으로 저장돼 기능이 멈춤).
    새로 고르는 계정만 '내 계정'이어야 한다."""
    import database
    c = testvm.load_settings(db)
    c["powervc"]["account_id"] = c["powervc"]["nim"]["account_id"] = "tok1"
    testvm.save_settings(db, c)
    other = database.Engineer(id="adm2", name="관리자2"); db.add(other); db.commit()
    body = testvm.SettingsIn(data={"proxmox": {"account_id": "tok1"}, "per_user": 3,
                                   "powervc": {"account_id": "tok1", "nim": {"account_id": "tok1"}}})
    testvm.put_settings("adm2", body, db, {"engineer_id": "adm2", "is_admin": True})
    after = testvm.load_settings(db)
    assert after["proxmox"]["account_id"] == "tok1" and after["per_user"] == 3
    assert after["powervc"]["account_id"] == after["powervc"]["nim"]["account_id"] == "tok1"
    db.add_all([LabServer(id="srv2", engineer_id=eng.id, name="X"),
                LabAccount(id="tok2", server_id="srv2", username="b@pve!t", password="")]); db.commit()
    with pytest.raises(HTTPException) as e:                   # 남의 다른 계정을 새로 고를 수는 없음
        testvm.put_settings("adm2", testvm.SettingsIn(data={"proxmox": {"account_id": "tok2"}}), db,
                            {"engineer_id": "adm2", "is_admin": True})
    assert "토큰 계정" in e.value.detail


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


# ── 슬랙 봇 (slackbot.py) — 가짜 슬랙 Web API 로 명령·창·버튼·진행 메시지 ──────────
import slackbot                                    # noqa: E402
from database import Engineer, User                # noqa: E402


class FakeWeb:
    def __init__(self, emails=None):
        self.emails = emails or {}                 # 슬랙 ID → 슬랙 프로필 이메일
        self.calls = []

    def users_info(self, user):
        self.calls.append(("users_info", user))
        return {"user": {"profile": {"email": self.emails.get(user, "")}}}

    def views_open(self, trigger_id, view):
        self.calls.append(("views_open", view))

    def chat_postMessage(self, **kw):
        self.calls.append(("post", kw))
        return {"channel": "D1", "ts": f"1.{len(self.calls)}"}

    def chat_update(self, **kw):
        self.calls.append(("update", kw))


@pytest.fixture
def slack_user(db, eng):
    u = User(id="u1", username="tester", password="x", engineer_id=eng.id, email="Me@Corp.com", approved=True)
    db.add(u); db.commit()
    return u


def _cmd(text="", uid="US1"):
    return {"user_id": uid, "text": text, "trigger_id": "trg"}


def _submit(name="db", os_key="rocky9", size="small", uid="US1", count="1", shared="", vip=False):
    v = {"os": {"v": {"selected_option": {"value": os_key}}}, "size": {"v": {"selected_option": {"value": size}}},
         "name": {"v": {"value": name}}, "memo": {"v": {"value": None}}, "count": {"v": {"selected_option": {"value": count}}},
         "shared": {"v": {"value": shared}}, "vip": {"v": {"selected_options": [{"value": "1"}] if vip else []}}}
    return {"type": "view_submission", "user": {"id": uid}, "view": {"state": {"values": v}}}


def test_slack_user_links_by_email_once(db, slack_user):
    web = FakeWeb({"US1": "me@corp.com"})
    assert slackbot.portal_user(db, web, "US1").id == "u1" and slack_user.slack_id == "US1"
    assert slackbot.portal_user(db, web, "US1").id == "u1"
    assert [c for c in web.calls if c[0] == "users_info"] == [("users_info", "US1")]    # 두 번째는 저장된 ID 로
    assert slackbot.portal_user(db, FakeWeb({"US2": "other@corp.com"}), "US2") is None
    slack_user.approved = False; db.commit()
    assert slackbot.portal_user(db, web, "US1") is None                                 # 사용 중지 계정은 거부


def test_slack_unlinked_and_help(db, slack_user, cfg):
    r = slackbot.handle_command(db, FakeWeb(), _cmd("list", "UX"))
    assert r["response_type"] == "ephemeral" and "연결되지 않은" in r["text"]
    web = FakeWeb({"US1": "me@corp.com"})
    assert "/testvm list" in slackbot.handle_command(db, web, _cmd("help"))["text"]
    assert "모르는 명령" in slackbot.handle_command(db, web, _cmd("zap"))["text"]


def test_slack_create_flow_and_progress_messages(db, eng, slack_user, cfg):
    web = FakeWeb({"US1": "me@corp.com"})
    assert slackbot.handle_command(db, web, _cmd("")) is None
    view = web.calls[-1][1]
    assert view["callback_id"] == "testvm_create" and [b["block_id"] for b in view["blocks"][:9]] == ["os", "size", "name", "count", "osdisk", "data", "shared", "vip", "memo"]
    assert slackbot.handle_submit(db, web, _submit("db")) is None
    tv = db.query(TestVM).one()
    assert (tv.name, tv.via, tv.slack_channel, tv.slack_ts) == ("t-db", "슬랙", "D1", tv.slack_ts) and tv.slack_ts
    post = web.calls[-1][1]
    assert post["channel"] == "US1" and "만드는 중" in post["text"]
    dump = str(post)
    assert secure_store.decrypt(tv.password) not in dump                          # 비밀번호는 슬랙에 안 씀
    assert slackbot.sync(db, web) == 0                                              # 바뀐 것 없음
    _run(db, FakePve())
    assert tv.status == "사용 중"
    n = len(web.calls)
    assert slackbot.sync(db, web) == 1
    kinds = [c[0] for c in web.calls[n:]]
    assert kinds == ["update", "post"]                                              # 메시지 고침 + 완료 알림(스레드)
    upd = web.calls[n][1]
    assert "준비 완료" in upd["text"] and tv.ip in upd["text"]
    assert {e.get("action_id") for e in upd["blocks"][1]["elements"]} >= {"tv_extend", "tv_delete"}
    assert slackbot.sync(db, web) == 0


def test_slack_submit_errors_go_to_the_field(db, slack_user, cfg):
    web = FakeWeb({"US1": "me@corp.com"})
    r = slackbot.handle_submit(db, web, _submit("Bad_Name!"))
    assert r["response_action"] == "errors" and "이름" in r["errors"]["name"]
    r = slackbot.handle_submit(db, web, _submit("w1", "win2022", "small"))
    assert "size" in r["errors"]
    assert db.query(TestVM).count() == 0


def test_slack_list_extend_delete(db, eng, slack_user, cfg):
    web = FakeWeb({"US1": "me@corp.com"})
    tv = _req(db, eng, "db")
    _run(db, FakePve())
    r = slackbot.handle_command(db, web, _cmd("list"))
    assert "t-db" in str(r["blocks"]) and "1/4" in r["blocks"][0]["text"]["text"]
    r = slackbot.handle_command(db, web, _cmd("extend db"))
    assert "연장했습니다" in r["text"] and tv.extend_count == 1
    r = slackbot.handle_command(db, web, _cmd("delete t-db"))
    btn = r["blocks"][1]["elements"][0]
    assert btn["action_id"] == "tv_delete" and "confirm" in btn and tv.status == "사용 중"    # 확인 버튼만, 아직 안 지움
    assert "없습니다" in slackbot.handle_command(db, web, _cmd("delete nope"))["text"]
    msg = slackbot.handle_action(db, web, {"user": {"id": "US1"}, "actions": [{"action_id": "tv_delete", "value": tv.id}]})
    assert "지우는 중" in msg and tv.status == "삭제 중"


def test_slack_buttons_only_for_owner(db, eng, slack_user, cfg):
    other = Engineer(id="e2", name="남"); db.add(other)
    db.add(User(id="u2", username="o", password="x", engineer_id="e2", email="o@corp.com", approved=True, slack_id="US2"))
    db.commit()
    tv = _req(db, eng, "db")
    _run(db, FakePve())
    msg = slackbot.handle_action(db, FakeWeb(), {"user": {"id": "US2"}, "actions": [{"action_id": "tv_delete", "value": tv.id}]})
    assert "내 VM 이 아닙니다" in msg and tv.status == "사용 중"
    assert "없습니다" in slackbot.handle_command(db, FakeWeb(), _cmd("extend db", "US2"))["text"]


def test_slack_settings_tokens_encrypted_and_hidden(db, eng, cfg, monkeypatch):
    monkeypatch.setattr(testvm.proxmox, "cert_fingerprint", lambda pem: "AA:BB")
    cur = testvm.load_settings(db)
    with pytest.raises(HTTPException):
        testvm._clean_settings({"slack": {"bot_token": "xapp-wrong"}}, cur)
    with pytest.raises(HTTPException):
        testvm._clean_settings({"slack": {"portal_url": "http://x"}}, cur)
    out = testvm._clean_settings({"slack": {"enabled": True, "bot_token": "xoxb-1-abc", "app_token": "xapp-1-def",
                                            "portal_url": "https://portal.example.com/"}}, cur)
    assert out["slack"]["bot_token"].startswith("enc:") and out["slack"]["portal_url"] == "https://portal.example.com"
    testvm.save_settings(db, out)
    assert slackbot.tokens(testvm.load_settings(db)) == ("xoxb-1-abc", "xapp-1-def")
    keep = testvm._clean_settings({"slack": {"bot_token": ""}}, testvm.load_settings(db))     # 빈 값 = 그대로
    assert slackbot.tokens(keep)[0] == "xoxb-1-abc"
    g = testvm.get_settings(eng.id, db, {"is_admin": True})
    assert "xoxb" not in str(g) and "enc:" not in str(g["data"]["slack"]) and g["data"]["slack"]["bot_set"]


def test_slack_member_id_rule():
    assert slackbot.clean_slack_id(" U01ABCDEF ") == "U01ABCDEF" and slackbot.clean_slack_id("") == ""
    for bad in ("u01abcdef", "@me", "C0123456"):
        with pytest.raises(ValueError):
            slackbot.clean_slack_id(bad)


# ── 디스크 · 클러스터 세트 ──────────────────────────
def _cfgcall(pve, vmid):
    return next(c[2] for c in pve.calls if c[0] == "config" and c[1] == vmid)


def test_os_disk_and_data_disks(db, eng, cfg):
    with pytest.raises(HTTPException) as e:                 # 템플릿보다 작게는 못 만듦
        testvm.request_vm(db, eng.id, "a", "rocky9", "small", os_disk=10)
    assert e.value.detail.startswith("OS 디스크")
    with pytest.raises(HTTPException) as e:
        testvm.request_vm(db, eng.id, "a", "rocky9", "small", data_disks=[101])
    assert e.value.detail.startswith("데이터 디스크")
    with pytest.raises(HTTPException) as e:
        testvm.request_vm(db, eng.id, "a", "rocky9", "small", data_disks=[100, 100, 100, 1])
    assert "합계" in e.value.detail
    with pytest.raises(HTTPException):
        testvm.request_vm(db, eng.id, "w", "win2022", "medium", os_disk=40)   # Windows 는 60GB 이상
    tv = testvm.request_vm(db, eng.id, "a", "rocky9", "small", os_disk=60, data_disks=[50, 100])
    pve = FakePve()
    _run(db, pve)
    assert tv.status == "사용 중"
    vmid = int(tv.ext_id)
    c = _cfgcall(pve, vmid)
    assert c["scsi1"].startswith("today_pool:50,") and "serial=data1" in c["scsi1"]
    assert c["scsi2"].startswith("today_pool:100,") and "serial=data2" in c["scsi2"]
    assert ("resize", vmid, "60G") in pve.calls
    assert testvm.disk_text(tv, cfg) == "OS 60G · 데이터 50+100G"
    old = _req(db, eng, "old")                              # 디스크를 안 고르면 크기의 기본값
    _run(db, pve)
    assert ("resize", int(old.ext_id), "40G") in pve.calls and "scsi1" not in _cfgcall(pve, int(old.ext_id))


def test_cluster_set_rules(db, eng, cfg):
    with pytest.raises(HTTPException) as e:
        testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 4, [10])
    assert "2~3" in e.value.detail
    with pytest.raises(HTTPException) as e:
        testvm.request_set(db, eng.id, "pcs", "win2022", "medium", 2, [10])
    assert "Linux" in e.value.detail
    with pytest.raises(HTTPException) as e:
        testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [])
    assert "1개 이상" in e.value.detail
    with pytest.raises(HTTPException) as e:
        testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [100, 100, 100, 1])
    assert e.value.detail.startswith("공유 디스크") and "합계" in e.value.detail
    with pytest.raises(HTTPException):
        testvm.request_set(db, eng.id, "a" * 19, "rocky9", "small", 2, [10])     # t-이름-1 이 20자를 넘음
    _req(db, eng, "x1"); _req(db, eng, "x2")
    with pytest.raises(HTTPException) as e:                 # 4대 한도: 2대 쓰는 중이면 3대 세트는 안 됨
        testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 3, [10])
    assert "2대만" in e.value.detail
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [1, 50], vip=True)
    assert [t.name for t in rows] == ["t-pcs-1", "t-pcs-2"] and rows[0].vip and not rows[1].vip
    assert len({rows[0].ip, rows[1].ip, rows[0].vip, *(v.ip for v in db.query(TestVM).filter(TestVM.name.in_(["t-x1", "t-x2"])))}) == 5


def test_cluster_set_shares_disks_and_deletes_owner_last(db, eng, cfg):
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 3, [1, 50], data_disks=[20])
    pve = FakePve()
    _run(db, pve, 8)
    assert all(t.status == "사용 중" for t in rows)
    ids = [int(t.ext_id) for t in rows]
    own = _cfgcall(pve, ids[0])
    assert own["scsi1"].startswith("today_pool:1,") and "cache=none" in own["scsi1"] and "serial=shared1" in own["scsi1"]
    vols = [f"today_pool:vm-{ids[0]}-disk-1", f"today_pool:vm-{ids[0]}-disk-2"]
    for vmid in ids[1:]:                                    # 2·3번은 1번 볼륨을 같은 번호·serial 로 붙임
        c = _cfgcall(pve, vmid)
        assert c["scsi1"].startswith(vols[0] + ",") and "serial=shared1" in c["scsi1"]
        assert c["scsi2"].startswith(vols[1] + ",") and "serial=shared2" in c["scsi2"]
        assert c["scsi3"].startswith("today_pool:20,") and "serial=data1" in c["scsi3"]
    testvm.extend_vm(db, rows[1])                           # 하나를 연장하면 세트 전체
    assert {t.extend_count for t in rows} == {1} and len({t.expires_at for t in rows}) == 1
    pve.calls.clear()
    testvm.delete_vm(db, rows[2])                           # 하나를 지우면 세트 전체
    assert {t.status for t in rows} == {"삭제 중"}
    _run(db, pve, 10)
    assert {t.status for t in rows} == {"삭제됨"}
    order = [c[1] for c in pve.calls if c[0] == "destroy"]
    assert sorted(order) == sorted(ids) and order[-1] == ids[0]     # 공유 디스크 주인(1번)이 마지막


def test_cluster_set_member_waits_for_owner_disks(db, eng, cfg):
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [10])
    pve = FakePve()
    testvm.tick(db, pve)                                    # 둘 다 복제 시작
    rows[0].step_at = rows[1].step_at                       # (같은 tick)
    pve.running.add(rows[0].task)                           # 1번 복제가 안 끝남 → 2번은 디스크를 못 붙이고 기다림
    testvm.tick(db, pve)
    assert rows[1].step == "cloning" and "기다리는" in rows[1].error
    pve.running.clear()
    _run(db, pve, 6)
    assert {t.status for t in rows} == {"사용 중"} and rows[1].error == ""


def test_cluster_set_starts_one_at_a_time(db, eng, cfg):
    """세트는 한 대씩 켠다 — 같은 초에 켜면 Proxmox 시작 작업이 멈춘 일이 있었음."""
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 3, [10])
    pve = FakePve()
    for _ in range(12):
        testvm.tick(db, pve)
        busy = [t for t in rows if t.step == "starting"]
        assert len(busy) <= 1                               # 켜는 중은 늘 한 대 이하
        for t in busy:
            pve.running.discard(t.task)
        if all(t.status == "사용 중" for t in rows):
            break
    assert {t.status for t in rows} == {"사용 중"}
    starts = [c[1] for c in pve.calls if c[0] == "start"]
    assert starts == [int(t.ext_id) for t in rows]           # 1 → 2 → 3 순서
    testvm.delete_vm(db, rows[0])                           # 한도(4대) 비우기
    _run(db, pve, 10)
    # 앞 VM 시작 작업이 안 끝나면 뒤 VM 은 '켜기 순서 대기'
    rows2 = testvm.request_set(db, eng.id, "pcs2", "rocky9", "small", 2, [10])
    for _ in range(4):
        testvm.tick(db, pve)
        if rows2[0].step == "starting":
            pve.running.add(rows2[0].task)
    testvm.tick(db, pve)
    assert rows2[0].step == "starting" and rows2[1].step == "startwait" and "켜진 뒤" in rows2[1].error
    pve.running.clear()
    _run(db, pve, 8)
    assert {t.status for t in rows2} == {"사용 중"} and rows2[1].error == ""


def test_cluster_set_failure_cleans_whole_set(db, eng, cfg):
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [10])
    pve = FakePve()
    pve.fail_task = "start"
    _run(db, pve, 10)
    assert {t.status for t in rows} == {"실패"}
    assert not [v for v in pve.vms_ if not v.get("template")]                 # 둘 다 지워짐
    order = [c[1] for c in pve.calls if c[0] == "destroy"]
    assert order[-1] == int(rows[0].ext_id)


def test_cluster_set_failure_keeps_tag_check_on_finished_vm(db, eng, cfg):
    """세트의 한 대가 실패해 다 만든 VM 도 함께 정리할 때: 끝나면 '실패'(오류 글 유지)이고,
    다 만든 VM 은 태그 확인을 그대로 한다 — 전에는 ready_at 을 비워 태그 확인을 건너뛰었음."""
    pve = FakePve()
    rows = _ready_set(db, eng, pve)
    rows[1].status, rows[1].step, rows[1].ready_at = "만드는 중", "booting", ""   # 2번이 아직 만드는 중에 실패한 상황
    testvm._fail(db, rows[1], "boom"); db.commit()
    assert rows[0].status == "삭제 중" and rows[0].ready_at and "함께 정리" in rows[0].error
    pve.vm(int(rows[0].ext_id))["tags"] = ""                       # 다 만든 1번의 태그가 없어짐 → 지우면 안 됨
    _run(db, pve, 8)
    assert rows[0].status == "실패" and "태그" in rows[0].error
    assert int(rows[0].ext_id) not in [c[1] for c in pve.calls if c[0] == "destroy"]
    # 태그가 맞으면 정리되고, 끝난 상태는 '삭제됨'이 아니라 '실패'(세트 실패 이유 유지)
    pve2 = FakePve()
    rows = testvm.request_set(db, eng.id, "pcs2", "rocky9", "small", 2, [10])
    _run(db, pve2, 14)
    rows[1].status, rows[1].step, rows[1].ready_at = "만드는 중", "booting", ""
    testvm._fail(db, rows[1], "boom"); db.commit()
    _run(db, pve2, 10)
    assert [t.status for t in rows] == ["실패", "실패"] and "함께 정리" in rows[0].error


def test_cluster_owner_keeps_shared_disk_if_peer_delete_failed(db, eng, cfg):
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [10])
    pve = FakePve()
    _run(db, pve, 8)
    pve.vm(int(rows[1].ext_id))["tags"] = ""                # 2번이 안전 확인에 걸려 삭제 실패
    testvm.delete_vm(db, rows[0])
    _run(db, pve, 6)
    assert rows[1].status == "실패" and rows[0].status == "실패" and "공유 디스크" in rows[0].error
    assert not any(c[0] == "destroy" for c in pve.calls)


def test_create_api_set(db, eng, cfg):
    r = testvm.create_vm(eng.id, testvm.VMIn(name="pcs", os_key="rocky9", size="small", count=2, shared_disks=[5], os_disk_gb=30), db)
    assert [x["name"] for x in r["set"]] == ["t-pcs-1", "t-pcs-2"] and r["shared_disks"] == [5] and r["os_disk_gb"] == 30


def test_slack_disks_and_set_messages(db, eng, slack_user, cfg):
    web = FakeWeb({"US1": "me@corp.com"})
    view = slackbot.create_view(cfg | {"disks": testvm.load_settings(db)["disks"]}, "")
    assert {b.get("block_id") for b in view["blocks"]} >= {"osdisk", "data"}
    p = _submit("d1")
    p["view"]["state"]["values"].update(osdisk={"v": {"value": "60"}}, data={"v": {"value": "50, 100G"}})
    assert slackbot.handle_submit(db, web, p) is None
    tv = db.query(TestVM).filter(TestVM.name == "t-d1").one()
    assert (tv.os_disk_gb, testvm.gb_list(tv.data_disks)) == (60, [50, 100])
    for bad, field in (("abc", "data"), ("200", "data")):
        p = _submit("d2"); p["view"]["state"]["values"]["data"] = {"v": {"value": bad}}
        assert field in slackbot.handle_submit(db, web, p)["errors"]
    p = _submit("d2"); p["view"]["state"]["values"]["osdisk"] = {"v": {"value": "5"}}
    assert "osdisk" in slackbot.handle_submit(db, web, p)["errors"]
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [10], vip=True)
    c = testvm.load_settings(db)
    assert "세트 *t-pcs* 1번" in slackbot.vm_text(rows[0], c) and "공유 10G" in slackbot.vm_text(rows[0], c)
    assert "세트" in slackbot._delete_button(rows[1])["confirm"]["text"]["text"]


def _ready_set(db, eng, pve, count=2, shared=(10, 20)):
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", count, list(shared), data_disks=[30])
    _run(db, pve, 14)
    assert {t.status for t in rows} == {"사용 중"}
    return rows


def test_add_to_set_attaches_existing_shared_volumes(db, eng, cfg):
    """쓰던 2대 세트에 1대 더 — 1번 VM 의 공유 볼륨을 그대로 붙인다(새로 만들지 않음 → 데이터 유지)."""
    pve = FakePve()
    rows = _ready_set(db, eng, pve)
    testvm.extend_vm(db, rows[0])
    vols = json.loads(rows[0].shared_vols)
    made = len([c for c in pve.calls if c[0] == "config"])
    new = testvm.add_to_set(db, rows[1])                     # 어느 줄에서 눌러도 같은 세트
    assert new.name == "t-pcs-3" and new.group_idx == 3 and new.group_id == rows[0].group_id
    assert new.expires_at == rows[0].expires_at and new.extend_count == 1 and new.via.endswith(testvm.ADDED)
    _run(db, pve, 8)
    assert new.status == "사용 중"
    conf = [c[2] for c in pve.calls if c[0] == "config"][made:]
    assert len(conf) == 1
    assert [conf[0][f"scsi{i}"].split(",")[0] for i in (1, 2)] == vols           # 같은 볼륨
    assert "serial=shared1" in conf[0]["scsi1"] and "serial=data1" in conf[0]["scsi3"]
    assert conf[0]["scsi3"].startswith("today_pool:30")                          # 데이터 디스크는 새로
    # 한도: 세트 최대 3대
    with pytest.raises(HTTPException, match="3대까지"):
        testvm.add_to_set(db, rows[0])
    # 세트 삭제: 추가한 VM·2번 먼저, 1번(공유 디스크 주인)이 마지막
    testvm.delete_vm(db, rows[0])
    _run(db, pve, 12)
    assert {t.status for t in rows + [new]} == {"삭제됨"}
    order = [c[1] for c in pve.calls if c[0] == "destroy"]
    assert order[-1] == int(rows[0].ext_id) and int(new.ext_id) in order[:-1]


def test_add_to_set_rules(db, eng, cfg):
    pve = FakePve()
    single = _req(db, eng, "solo")
    with pytest.raises(HTTPException, match="세트의 VM 에만"):
        testvm.add_to_set(db, single)
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [10])
    with pytest.raises(HTTPException, match="모두 '사용 중'"):
        testvm.add_to_set(db, rows[0])                       # 아직 만드는 중
    _run(db, pve, 14)
    _req(db, eng, "solo2")                                   # 1 + 2 + 1 = 한 사람 4대 한도
    with pytest.raises(HTTPException, match="한 사람당"):
        testvm.add_to_set(db, rows[0])


def test_add_to_set_failure_cleans_only_new_vm(db, eng, cfg):
    """추가한 VM 이 실패하면 그 VM 만 정리 — 쓰던 세트(와 공유 디스크 데이터)는 그대로."""
    pve = FakePve()
    rows = _ready_set(db, eng, pve)
    new = testvm.add_to_set(db, rows[0])
    pve.fail_task = "start"
    _run(db, pve, 10)
    assert new.status == "실패" and new.group_id == ""           # 세트에서 떼어 냄
    assert {t.status for t in rows} == {"사용 중"}
    assert [c[1] for c in pve.calls if c[0] == "destroy"] == [int(new.ext_id)]
    pve.fail_task = None
    again = testvm.add_to_set(db, rows[0])                       # 다시 추가 가능, 같은 번호
    assert again.name == "t-pcs-3"
    _run(db, pve, 8)
    assert again.status == "사용 중"
    testvm.extend_vm(db, rows[0])                                # 실패한 VM 이 세트 연장을 막지 않음


def _tick_all(db, pve, web, times=16):
    for _ in range(times):
        testvm.tick(db, pve)
        slackbot.sync(db, web)


def test_slack_create_set_one_message_and_add_vm(db, eng, slack_user, cfg):
    """슬랙 만들기 창에서 VM 수 2 + 공유 디스크 → 세트, DM 은 세트 메시지 하나. 다 되면 스레드 알림 1번.
    그 뒤 [VM 추가](또는 /testvm add) → 새 VM 은 공유 볼륨을 그대로 붙이고 자기 진행 메시지를 받는다."""
    web, pve = FakeWeb({"US1": "me@corp.com"}), FakePve()
    assert slackbot.handle_submit(db, web, _submit("pcs", count="2", shared="10, 20", vip=True)) is None
    rows = db.query(TestVM).order_by(TestVM.group_idx).all()
    assert [t.name for t in rows] == ["t-pcs-1", "t-pcs-2"] and rows[0].via == "슬랙" and rows[0].vip
    assert testvm.gb_list(rows[0].shared_disks) == [10, 20]
    posts = [c for c in web.calls if c[0] == "post"]
    assert len(posts) == 1 and "클러스터 세트 *t-pcs*" in posts[0][1]["text"] and "t-pcs-2" in posts[0][1]["text"]
    assert rows[0].slack_ts and not rows[1].slack_ts                 # 메시지 자리는 1번에만
    _tick_all(db, pve, web)
    assert {t.status for t in rows} == {"사용 중"}
    threads = [c[1] for c in web.calls if c[0] == "post" and c[1].get("thread_ts")]
    assert len(threads) == 1 and "세트 t-pcs 준비 완료" in threads[0]["text"] and rows[1].ip in threads[0]["text"]
    last = [c[1] for c in web.calls if c[0] == "update"][-1]
    acts = {e.get("action_id") for e in last["blocks"][1]["elements"]}
    assert {"tv_extend", "tv_add", "tv_delete"} <= acts
    assert secure_store.decrypt(rows[0].password) not in str(web.calls)
    # 목록: 세트는 한 덩어리
    lst = slackbot.handle_command(db, web, _cmd("list"))
    assert sum("클러스터 세트" in str(b) for b in lst["blocks"]) == 1
    # 버튼으로 VM 추가
    n = len(web.calls)
    msg = slackbot.handle_action(db, web, {"user": {"id": "US1"}, "actions": [{"action_id": "tv_add", "value": rows[0].id}]})
    new = db.query(TestVM).filter(TestVM.name == "t-pcs-3").one()
    assert "t-pcs-3" in msg and new.via == "슬랙 · " + testvm.ADDED and new.slack_ts
    _tick_all(db, pve, web)
    assert new.status == "사용 중"
    conf = [c[2] for c in pve.calls if c[0] == "config" and c[1] == int(new.ext_id)][0]
    assert [conf[f"scsi{i}"].split(",")[0] for i in (1, 2)] == json.loads(rows[0].shared_vols)
    new_threads = [c[1] for c in web.calls[n:] if c[0] == "post" and c[1].get("thread_ts")]
    assert [t["text"] for t in new_threads] == [f"✅ t-pcs-3 준비 완료 · IP {new.ip}"]   # 세트 메시지는 다시 알리지 않음
    assert "t-pcs-3" in [c[1] for c in web.calls if c[0] == "update" and c[1]["ts"] == rows[0].slack_ts][-1]["text"]
    # 3대 = 최대 → 명령으로 더 추가하면 거부, 세트 삭제 → 메시지 '삭제'
    assert "3대까지" in slackbot.handle_command(db, web, _cmd("add pcs"))["text"]
    slackbot.handle_action(db, web, {"user": {"id": "US1"}, "actions": [{"action_id": "tv_delete", "value": rows[1].id}]})
    _tick_all(db, pve, web)
    assert {t.status for t in rows + [new]} == {"삭제됨"} and rows[0].slack_ts == ""
    assert not [v for v in pve.vms_ if not v.get("template")]


def test_slack_set_submit_errors(db, slack_user, cfg):
    web = FakeWeb({"US1": "me@corp.com"})
    r = slackbot.handle_submit(db, web, _submit("pcs", count="2"))
    assert "shared" in r["errors"]                                   # 공유 디스크 없음
    r = slackbot.handle_submit(db, web, _submit("pcs", count="2", shared="10,x"))
    assert "shared" in r["errors"]
    r = slackbot.handle_submit(db, web, _submit("w", "win2022", "medium", count="2", shared="10"))
    assert "count" in r["errors"] and "Linux" in r["errors"]["count"]
    r = slackbot.handle_submit(db, web, _submit("one", shared="10"))
    assert "count" in r["errors"]                                    # 단독인데 공유 디스크
    assert "세트가 없습니다" in slackbot.handle_command(db, web, _cmd("add nope"))["text"]
    assert db.query(TestVM).count() == 0


def test_add_shared_disk_hotplugs_to_every_member(db, eng, cfg):
    """쓰던 세트에 공유 디스크 추가 — 1번이 만들고 나머지는 같은 볼륨·같은 serial, VM 을 끄거나 다시 켜지 않음."""
    pve = FakePve()
    rows = _ready_set(db, eng, pve, count=2, shared=(10,))       # scsi1 공유, scsi2 데이터
    n = len(pve.calls)
    r = testvm.add_shared_disk(db, rows[1], 50, pve=pve)         # 어느 VM 에서 해도 같은 세트
    assert r["serial"] == "shared2" and r["vms"] == ["t-pcs-1", "t-pcs-2"]
    cfgs = [c for c in pve.calls[n:] if c[0] == "config"]
    assert [c[1] for c in cfgs] == [int(rows[0].ext_id), int(rows[1].ext_id)]
    own, peer = cfgs[0][2]["scsi3"], cfgs[1][2]["scsi3"]          # 빈 자리(데이터 디스크 다음)
    assert own.startswith("today_pool:50,") and "serial=shared2" in own
    vols = json.loads(rows[0].shared_vols)
    assert len(vols) == 2 and peer.startswith(vols[1] + ",") and "serial=shared2" in peer
    assert not [c for c in pve.calls[n:] if c[0] in ("stop", "start", "destroy")]
    assert testvm.gb_list(rows[0].shared_disks) == [10, 50] == testvm.gb_list(rows[1].shared_disks)
    # 그 뒤 VM 을 추가하면 새 공유 디스크까지 붙는다
    new = testvm.add_to_set(db, rows[0])
    m = len(pve.calls)
    _run(db, pve, 8)
    conf = [c[2] for c in pve.calls[m:] if c[0] == "config"][0]
    assert [conf[f"scsi{i}"].split(",")[0] for i in (1, 2)] == vols and "serial=shared2" in conf["scsi2"]
    assert new.status == "사용 중"


def test_add_shared_disk_rules_and_partial_failure(db, eng, cfg):
    pve = FakePve()
    single = _req(db, eng, "solo")
    with pytest.raises(HTTPException, match="세트의 VM 에만"):
        testvm.add_shared_disk(db, single, 10, pve=pve)
    rows = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [100, 100])
    with pytest.raises(HTTPException, match="모두 '사용 중'"):
        testvm.add_shared_disk(db, rows[0], 10, pve=pve)
    _run(db, pve, 14)
    with pytest.raises(HTTPException, match="1~100GB"):
        testvm.add_shared_disk(db, rows[0], 101, pve=pve)
    testvm.add_shared_disk(db, rows[0], 100, pve=pve)            # 100+100+100 = 300GB 딱 맞음
    with pytest.raises(HTTPException, match="합계는 300GB"):
        testvm.add_shared_disk(db, rows[0], 1, pve=pve)

    class PeerFails(FakePve):
        def configure(self, node, vmid, **c):
            if vmid == int(rows[1].ext_id) and any(k.startswith("scsi") for k in c):
                raise PveError("Proxmox 500: hotplug failed")
            return super().configure(node, vmid, **c)
    bad = PeerFails(); bad.vms_ = pve.vms_; bad.calls = pve.calls
    c = testvm.load_settings(db); c["disks"]["shared_total_gb"] = 400; testvm.save_settings(db, c)
    with pytest.raises(HTTPException, match="t-pcs-2 에 붙이지 못했습니다"):
        testvm.add_shared_disk(db, rows[0], 10, pve=bad)
    assert rows[1].status == "사용 중" and "shared4" in rows[1].error        # 지우지 않고 오류만
    assert not [x for x in bad.calls if x[0] == "destroy"]
    kinds = [l.kind for l in db.query(LabAccessLog).all()]
    assert "공유 디스크 추가" in kinds and "공유 디스크 추가 실패" in kinds


def test_slack_shared_disk_command_button_and_form(db, eng, slack_user, cfg, monkeypatch):
    web, pve = FakeWeb({"US1": "me@corp.com"}), FakePve()
    monkeypatch.setattr(testvm, "platform", lambda db, cfg: pve)
    assert slackbot.handle_submit(db, web, _submit("pcs", count="2", shared="10")) is None
    rows = db.query(TestVM).order_by(TestVM.group_idx).all()
    _tick_all(db, pve, web)
    last = [c[1] for c in web.calls if c[0] == "update"][-1]
    assert "tv_disk" in {e.get("action_id") for e in last["blocks"][1]["elements"]}
    # 명령
    assert "예:" in slackbot.handle_command(db, web, _cmd("disk pcs"))["text"]
    r = slackbot.handle_command(db, web, _cmd("disk pcs 20GB"))
    assert "shared2 (20GB)" in r["text"] and testvm.gb_list(rows[1].shared_disks) == [10, 20]
    slackbot.sync(db, web)
    assert "공유 10+20G" in [c[1] for c in web.calls if c[0] == "update"][-1]["text"]   # 세트 메시지도 고침
    # 버튼 → 크기 창 → 제출
    slackbot.handle_action(db, web, {"user": {"id": "US1"}, "trigger_id": "t2", "actions": [{"action_id": "tv_disk", "value": rows[1].id}]})
    view = [c[1] for c in web.calls if c[0] == "views_open"][-1]
    assert view["callback_id"] == "testvm_disk" and view["private_metadata"] == rows[0].id and "shared3" in str(view)
    sub = {"type": "view_submission", "user": {"id": "US1"},
           "view": {**view, "state": {"values": {"gb": {"v": {"value": "500"}}}}}}
    assert "gb" in slackbot.handle_submit(db, web, sub)["errors"]                     # 규칙 오류는 창에
    sub["view"]["state"]["values"]["gb"]["v"]["value"] = "30"
    assert slackbot.handle_submit(db, web, sub) is None
    note = [c[1] for c in web.calls if c[0] == "post"][-1]
    assert note.get("thread_ts") == rows[0].slack_ts and "shared3 (30GB)" in note["text"]
    assert testvm.gb_list(rows[0].shared_disks) == [10, 20, 30]


def test_remove_shared_disk_detaches_peers_then_deletes_on_owner(db, eng, cfg):
    """공유 디스크 삭제 — 다른 VM 에서 먼저 떼고 1번에서 빼서 볼륨까지 지움. 남은 디스크 번호는 그대로."""
    pve = FakePve()
    rows = _ready_set(db, eng, pve, count=2, shared=(10, 20, 30))
    vols = json.loads(rows[0].shared_vols)
    n = len(pve.calls)
    r = testvm.remove_shared_disk(db, rows[1], "shared2", pve=pve)
    assert r["serial"] == "shared2" and r["gb"] == 20
    dels = [(c[1], c[2]["delete"]) for c in pve.calls[n:] if c[0] == "config" and "delete" in c[2]]
    assert dels[0][0] == int(rows[1].ext_id)                                 # 다른 VM 먼저
    assert [d[1][:6] for d in dels[1:]] == ["scsi2", "unused"] and dels[1][0] == int(rows[0].ext_id)
    assert pve.freed == [vols[1]]                                             # 볼륨은 한 번만, 그 볼륨만
    assert not [c for c in pve.calls[n:] if c[0] in ("stop", "start")]
    assert testvm.gb_list(rows[0].shared_disks) == [10, 0, 30] == testvm.gb_list(rows[1].shared_disks)
    assert json.loads(rows[0].shared_vols) == [vols[0], "", vols[2]]
    assert "공유 10+30G" in testvm.disk_text(rows[0], testvm.load_settings(db))
    with pytest.raises(HTTPException, match="shared2 라는 공유 디스크가 없습니다"):
        testvm.remove_shared_disk(db, rows[0], 2, pve=pve)
    # 새로 추가하면 다음 번호(shared4), 나중에 더한 VM 은 남은 디스크를 같은 번호로
    assert testvm.add_shared_disk(db, rows[0], 5, pve=pve)["serial"] == "shared4"
    new = testvm.add_to_set(db, rows[0])
    m = len(pve.calls)
    _run(db, pve, 8)
    conf = [c[2] for c in pve.calls[m:] if c[0] == "config"][0]
    serials = sorted(v.split("serial=")[1] for k, v in conf.items() if k.startswith("scsi") and "serial=shared" in v)
    assert serials == ["shared1", "shared3", "shared4"] and new.status == "사용 중"
    testvm.remove_shared_disk(db, rows[0], 4, pve=pve)
    testvm.remove_shared_disk(db, rows[0], 3, pve=pve)                       # 3대 모두에서 떼고 지움
    with pytest.raises(HTTPException, match="마지막 공유 디스크"):
        testvm.remove_shared_disk(db, rows[0], 1, pve=pve)


def test_remove_shared_disk_keeps_volume_if_peer_detach_fails(db, eng, cfg):
    pve = FakePve()
    rows = _ready_set(db, eng, pve, count=2, shared=(10, 20))

    class Stuck(FakePve):
        def pending(self, node, vmid):
            return [{"key": "scsi2", "pending": 1}]
        def configure(self, node, vmid, **c):
            if "delete" in c and vmid == int(rows[1].ext_id):
                self.calls.append(("config", vmid, c))        # 빠지지 않고 '재시작 후 적용'으로 남음
                return
            return super().configure(node, vmid, **c)
    bad = Stuck(); bad.vms_ = pve.vms_
    with pytest.raises(HTTPException, match="t-pcs-2 에서 shared2 를 떼지 못해"):
        testvm.remove_shared_disk(db, rows[0], 2, pve=bad)
    assert not getattr(bad, "freed", []) and "재시작 후 적용" in rows[1].error
    assert testvm.gb_list(rows[0].shared_disks) == [10, 20]                  # 1번은 그대로
    assert not [c for c in bad.calls if c[0] == "config" and c[1] == int(rows[0].ext_id) and "delete" in c[2]]


def test_slack_diskrm_warns_then_deletes(db, eng, slack_user, cfg, monkeypatch):
    web, pve = FakeWeb({"US1": "me@corp.com"}), FakePve()
    monkeypatch.setattr(testvm, "platform", lambda db, cfg: pve)
    assert slackbot.handle_submit(db, web, _submit("pcs", count="2", shared="10,20")) is None
    rows = db.query(TestVM).order_by(TestVM.group_idx).all()
    _tick_all(db, pve, web)
    assert "예:" in slackbot.handle_command(db, web, _cmd("diskrm pcs"))["text"]
    assert "shared5 가 없습니다" in slackbot.handle_command(db, web, _cmd("diskrm pcs shared5"))["text"]
    r = slackbot.handle_command(db, web, _cmd("diskrm pcs shared2"))
    assert "영구 삭제" in str(r["blocks"]) and testvm.gb_list(rows[0].shared_disks) == [10, 20]   # 경고만, 아직 안 지움
    btn = r["blocks"][1]["elements"][0]
    assert btn["style"] == "danger" and "confirm" in btn
    msg = slackbot.handle_action(db, web, {"user": {"id": "US1"}, "actions": [{"action_id": "tv_diskrm", "value": btn["value"]}]})
    assert "shared2 (20GB)" in msg and testvm.gb_list(rows[0].shared_disks) == [10, 0]
    assert "마지막 공유 디스크" in slackbot.handle_action(db, web, {"user": {"id": "US1"}, "actions": [
        {"action_id": "tv_diskrm", "value": f"{rows[0].id}|1"}]})


# ── 노드 고르기 ──────────────────────────────────────
def test_set_members_spread_over_nodes(db, eng, cfg):
    """세트는 VM 마다 다른 노드 (노드 장애 시험), 나중에 더한 VM 도 세트가 없는 노드로."""
    pve = FakePve()
    rows = _ready_set(db, eng, pve, count=2)
    assert sorted(t.node for t in rows) == ["pve01", "pve02"]
    assert {v["node"] for v in pve.vms_ if v.get("pool")} == {"pve01", "pve02"}   # 실제로 그 노드로 복제
    new = testvm.add_to_set(db, rows[0])
    _run(db, pve, 8)
    assert new.status == "사용 중" and new.node == "pve03"
    assert testvm._vm_dict(new)["node"] == "pve03"


def test_single_vms_balance_and_node_setting(db, eng, cfg):
    pve = FakePve()
    a = _req(db, eng, "a"); _run(db, pve)
    b = _req(db, eng, "b"); _run(db, pve)
    assert (a.node, b.node) == ("pve01", "pve02")             # 테스트 VM 메모리 합이 적은 노드
    pve.free = {"pve01": 90 << 30, "pve02": 10 << 30, "pve03": 20 << 30}
    c = _req(db, eng, "c"); _run(db, pve)
    assert c.node == "pve01"                                  # 남은 메모리가 보이면 그것이 먼저


def test_node_setting_offline_and_unreadable(db, eng, cfg):
    pve = FakePve()
    cfg["proxmox"]["nodes"] = "pve03"; testvm.save_settings(db, cfg)
    a = _req(db, eng, "a"); _run(db, pve)
    assert a.node == "pve03"
    pve.nodes = ["pve01", "pve02"]                            # 정한 노드가 꺼짐 → 실패 (다른 노드로 몰래 만들지 않음)
    b = _req(db, eng, "b"); _run(db, pve)
    assert b.status == "실패" and "pve03" in b.error
    cfg["proxmox"]["nodes"] = ""; testvm.save_settings(db, cfg)
    pve.nodes = []                                            # 노드 목록을 못 읽음 → 템플릿 노드
    c = _req(db, eng, "c"); _run(db, pve)
    assert c.status == "사용 중" and c.node == "pve01"


def test_delete_follows_vm_moved_to_other_node(db, eng, cfg):
    pve = FakePve()
    a = _req(db, eng, "a"); _run(db, pve)
    pve.vm(int(a.ext_id))["node"] = "pve03"                   # 사람이 옮김
    testvm.delete_vm(db, a); _run(db, pve)
    assert a.status == "삭제됨" and pve.destroyed_on == [(int(a.ext_id), "pve03")]


# ── 기한 처리 (expire_check): 3일 전·당일 알림 → 기한 다음 날 9시 끄기 → 그다음 날 9시 삭제, 연장하면 다시 켬 ──
from datetime import date as _date, datetime as _dt, timedelta as _td


def _at(day: _date, hour=10):
    return _dt(day.year, day.month, day.day, hour, 0)


def _ready(db, eng, pve, name="db"):
    tv = _req(db, eng, name)
    _run(db, pve)
    db.refresh(tv)
    assert tv.status == "사용 중"
    return tv


def test_expire_notes_stop_and_delete(db, eng, cfg):
    pve, today = FakePve(), _date.today()
    tv = _ready(db, eng, pve)
    tv.expires_at = (today + _td(days=3)).isoformat(); db.commit()
    assert testvm.expire_check(db, pve, now=_at(today, 8)) == []            # 9시 전에는 아무것도 안 함
    assert testvm.expire_check(db, pve, now=_at(today)) == [(tv.id, "d3")]
    assert testvm.expire_check(db, pve, now=_at(today)) == []               # 같은 알림은 한 번
    assert testvm.expiring(db, eng.id, today)[0]["left"] == 3
    tv.expires_at = today.isoformat(); db.commit()
    assert testvm.expire_check(db, pve, now=_at(today)) == [(tv.id, "d0")]
    # 기한 다음 날 → 끔 (지우지 않음)
    tomorrow = today + _td(days=1)
    assert testvm.expire_check(db, pve, now=_at(tomorrow)) == [(tv.id, "stopped")]
    db.refresh(tv)
    assert tv.status == "사용 중" and tv.stopped_at.startswith(tomorrow.isoformat()) and ("stop", 7000) in pve.calls
    assert pve.vm(7000)["status"] == "stopped" and testvm.delete_day(tv) == (tomorrow + _td(days=1)).isoformat()
    x = testvm.expiring(db, eng.id, tomorrow)[0]
    assert x["stopped"] and "삭제" in testvm.expire_text(x)
    assert testvm.expire_check(db, pve, now=_at(tomorrow, 18)) == []        # 끈 날에는 지우지 않음
    # 끈 다음 날 → 삭제 흐름
    assert testvm.expire_check(db, pve, now=_at(tomorrow + _td(days=1))) == [(tv.id, "deleted")]
    db.refresh(tv)
    assert tv.status == "삭제 중"
    _run(db, pve)
    db.refresh(tv)
    assert tv.status == "삭제됨" and pve.vm(7000) is None
    kinds = [r.kind for r in db.query(LabAccessLog).filter(LabAccessLog.server_name == "t-db")]
    assert "VM 정지" in kinds and "VM 삭제 완료" in kinds


def test_expire_long_overdue_stops_first(db, eng, cfg):
    """포털이 며칠 꺼져 있었어도 바로 지우지 않고 먼저 끈다(하루 여유)."""
    pve, today = FakePve(), _date.today()
    tv = _ready(db, eng, pve)
    tv.expires_at = (today - _td(days=5)).isoformat(); db.commit()
    assert testvm.expire_check(db, pve, now=_at(today)) == [(tv.id, "stopped")]
    assert testvm.expire_check(db, pve, now=_at(today, 20)) == []


def test_extend_restarts_stopped_vm(db, eng, cfg):
    pve, today = FakePve(), _date.today()
    tv = _ready(db, eng, pve)
    tv.expires_at = (today - _td(days=1)).isoformat(); db.commit()
    testvm.expire_check(db, pve, now=_at(today))
    db.refresh(tv)
    assert tv.stopped_at
    n_start = pve.calls.count(("start", 7000))
    testvm.extend_vm(db, tv, pve=pve)
    db.refresh(tv)
    assert pve.calls.count(("start", 7000)) == n_start + 1 and pve.vm(7000)["status"] == "running"
    assert not tv.stopped_at and tv.expire_note == "" and tv.expires_at == (today + _td(days=7)).isoformat()
    assert testvm.expire_check(db, pve, now=_at(today + _td(days=1))) == []   # 새 기한 전 → 아무 일 없음


def test_extend_refuses_when_restart_fails(db, eng, cfg):
    pve, today = FakePve(), _date.today()
    tv = _ready(db, eng, pve)
    tv.expires_at = (today - _td(days=1)).isoformat(); db.commit()
    testvm.expire_check(db, pve, now=_at(today))
    pve.vm(7000)["name"] = "someone-else"                                    # 안전 확인에 걸림
    with pytest.raises(HTTPException) as e:
        testvm.extend_vm(db, tv, pve=pve)
    assert e.value.status_code == 502
    db.refresh(tv)
    assert tv.stopped_at and tv.extend_count == 0


def test_expire_stop_safety_check(db, eng, cfg):
    """끌 때도 지울 때와 같은 안전 확인 — 맞지 않으면 끄지 않고 오류만 남기고 다음에 다시."""
    pve, today = FakePve(), _date.today()
    tv = _ready(db, eng, pve)
    tv.expires_at = (today - _td(days=1)).isoformat(); db.commit()
    pve.vm(7000)["tags"] = ""
    assert testvm.expire_check(db, pve, now=_at(today)) == []
    db.refresh(tv)
    assert not tv.stopped_at and tv.error.startswith(testvm.EXPIRE_ERR) and ("stop", 7000) not in pve.calls
    pve.vm(7000)["tags"] = "se-portal"
    assert testvm.expire_check(db, pve, now=_at(today)) == [(tv.id, "stopped")]
    db.refresh(tv)
    assert tv.error == ""


def test_expire_set_as_one(db, eng, cfg):
    pve, today = FakePve(), _date.today()
    vms = testvm.request_set(db, eng.id, "pcs", "rocky9", "small", 2, [10])
    _run(db, pve, 12)
    for v in vms:
        db.refresh(v)
    assert all(v.status == "사용 중" for v in vms)
    for v in vms:
        v.expires_at = (today - _td(days=1)).isoformat()
    db.commit()
    assert testvm.expire_check(db, pve, now=_at(today)) == [(vms[0].id, "stopped")]   # 세트는 알림 하나
    assert all(pve.vm(int(v.ext_id))["status"] == "stopped" for v in vms)
    assert testvm.expiring(db, eng.id, today)[0]["name"] == "세트 t-pcs"
    assert testvm.expire_check(db, pve, now=_at(today + _td(days=1))) == [(vms[0].id, "deleted")]
    for v in vms:
        db.refresh(v)
    assert all(v.status == "삭제 중" for v in vms)


def test_expire_slack_dm_and_digest(db, eng, cfg, slack_user):
    import slackbot
    from routers import dashboard, notify
    pve, today = FakePve(), _date.today()
    slack_user.slack_id = "US1"; db.commit()
    tv = _ready(db, eng, pve)
    tv.expires_at = today.isoformat(); db.commit()
    ev = testvm.expire_check(db, pve, now=_at(today))
    web = FakeWeb()
    assert slackbot.notify_expire(ev, web=web, db=db) == 1
    kw = web.calls[0][1]
    assert kw["channel"] == "US1" and "오늘이 기한" in kw["text"]
    acts = [e["action_id"] for b in kw["blocks"] if b["type"] == "actions" for e in b["elements"]]
    assert acts == ["tv_extend", "tv_delete"]
    # 대시보드 '확인할 것' · 아침 알림
    todo = {t["key"]: t for t in dashboard._todo(db, eng.id, [], today.isoformat())}
    assert todo["testvm_expire"]["go"] == "lab" and todo["testvm_expire"]["arg"] == "vms" and "오늘 기한" in todo["testvm_expire"]["detail"]
    _, sections = notify.build_digest(db, eng.id, _at(today, 8))
    assert any(t.startswith("테스트 VM 기한") for t, _ in sections)
    # 꺼 둔 VM 의 진행 메시지 글
    testvm.expire_check(db, pve, now=_at(today + _td(days=1)))
    db.refresh(tv)
    assert "꺼 두었습니다" in slackbot.vm_text(tv, testvm.load_settings(db))


# ── 접속 계정 바꾸기 ────────────────────────────────
def _user(eng, **kw):
    return {"engineer_id": eng.id, "username": "me", "is_admin": False, **kw}


class _Req:
    client = None


def _row(db, eng):
    return testvm.list_vms(eng.id, False, False, db, _user(eng))["vms"][0]


def test_change_login_keeps_first_account(db, eng, cfg):
    tv = _ready(db, eng, FakePve())
    first = secure_store.decrypt(tv.password)
    assert _row(db, eng)["login"] == tv.username and _row(db, eng)["login_changed"] is False
    r = testvm.change_login(eng.id, tv.id, testvm.LoginIn(username=" LAB\\Administrator ", password="Dom@1"), db, _user(eng))
    assert r["login"] == "LAB\\Administrator" and r["login_changed"] is True and r["username"] == tv.username
    # 접속 버튼이 쓰는 계정만 바뀌고(암호화 저장) 처음 계정은 그대로
    acc = db.get(LabServer, tv.lab_server_id).accounts[0]
    assert acc.password != "Dom@1" and secure_store.decrypt(acc.password) == "Dom@1"
    assert secure_store.decrypt(tv.password) == first and _row(db, eng)["login"] == "LAB\\Administrator"
    assert testvm.password(eng.id, tv.id, _Req(), False, db, _user(eng))["password"] == "Dom@1"
    assert testvm.password(eng.id, tv.id, _Req(), True, db, _user(eng))["password"] == first
    logs = [(x.kind, x.result) for x in db.query(LabAccessLog).all()]
    assert ("접속 계정 변경", "LAB\\Administrator") in logs and not any("Dom@1" in (x or "") for _, x in logs)
    # 같은 계정이면 비밀번호를 비워도 그대로
    testvm.change_login(eng.id, tv.id, testvm.LoginIn(username="LAB\\Administrator"), db, _user(eng))
    assert secure_store.decrypt(acc.password) == "Dom@1"
    r = testvm.change_login(eng.id, tv.id, testvm.LoginIn(reset=True), db, _user(eng))
    assert r["login"] == tv.username and r["login_changed"] is False and secure_store.decrypt(acc.password) == first


def test_change_login_rules(db, eng, cfg):
    tv = _req(db, eng)

    def bad(code, user=None, **kw):
        with pytest.raises(HTTPException) as e:
            testvm.change_login(eng.id, tv.id, testvm.LoginIn(**kw), db, user or _user(eng))
        assert e.value.status_code == code
    bad(400, username="a", password="b")                     # 아직 만드는 중
    _run(db, FakePve())
    db.refresh(tv)
    for name in ("", "  ", "LAB\\", "\\kim", "a\nb", "x" * 101):
        bad(400, username=name, password="b")
    bad(400, username="LAB\\Administrator")                  # 계정을 바꾸면서 비밀번호를 비움
    bad(404, {"engineer_id": "other", "username": "o", "is_admin": False}, username="a", password="b")
    bad(403, {"engineer_id": "adm", "username": "adm", "is_admin": True}, username="a", password="b")
    assert _row(db, eng)["login_changed"] is False
