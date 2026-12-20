"""그 밖의 판정 규칙: 지원 만료(support.py), OS EOS(eos_match.py), 점검 누락·체크리스트 주기,
알림 웹훅·멘션, 원격 접속 대상 제한, 비밀번호, 장애 파트, SAN 복구 매뉴얼."""
from datetime import date, timedelta
from types import SimpleNamespace as NS

import pytest
from fastapi import HTTPException

import support
from eos_match import _guess, status_of
from routers.sites import check_missing
from routers.site_checklist import period_info
from routers.notify import hook_kind, clean_mention, mention_tag
from routers.remote import blocked_target
from routers.auth import hash_pw, verify_pw
from routers.incidents import clean_parts, load_parts, _downtime_min
from routers.sanconfig import parse, restore_plan

D = lambda n: (date.today() + timedelta(days=n)).isoformat()
TODAY = date.today().isoformat()


# ── 지원 만료 (워런티·백계약·자체 유지보수) ──
def contract(kind, start, end, cid="c"):
    return NS(id=cid, kind=kind, start_date=start, end_date=end, title="", vendor="", contract_no="", sla="")


def device(*contracts, warranty="", status="운영"):
    return NS(support_links=[NS(contract=c) for c in contracts], warranty=warranty, status=status)


def test_support_picks_latest_active_contract():
    d = device(contract("워런티", D(-400), D(30), "w"), contract("백계약", D(-10), D(200), "b"))
    s = support.device_support(d)
    assert s["contract_id"] == "b" and s["active"] and s["next"] is None


def test_support_next_contract_suppresses_alert():
    d = device(contract("워런티", D(-400), D(30), "w"), contract("백계약", D(31), D(400), "b"))
    s = support.device_support(d)
    assert s["contract_id"] == "w" and s["next"]["kind"] == "백계약"
    assert support.due(d) is None                               # 이어지는 계약이 있으면 알림 없음


def test_support_due_within_warn_days():
    assert support.due(device(contract("워런티", D(-300), D(support.WARN_DAYS)))) is not None
    assert support.due(device(contract("워런티", D(-300), D(support.WARN_DAYS + 1)))) is None
    assert support.due(device(contract("워런티", D(-300), D(-5)))) is not None     # 이미 끝난 것도 포함


def test_support_retired_device_excluded():
    assert support.due(device(contract("워런티", D(-300), D(10)), status="철수")) is None


def test_support_falls_back_to_device_warranty():
    s = support.device_support(device(warranty=D(20)))
    assert s["source"] == "device" and s["kind"] == "워런티" and s["days"] == 20
    assert support.device_support(device()) is None


# ── OS → EOS 제품·버전 ──
@pytest.mark.parametrize("text, expected", [
    ("AIX 7.2 TL05 SP05", ("ibm-aix", ["7.2.5", "7.2"])),
    ("7200-05-05-2246", ("ibm-aix", ["7.2.5"])),
    ("ESXi 8.0 U2", ("esxi", ["8.0"])),
    ("HMC V10 R2", ("ibm-hmc", ["v10 r2"])),
    ("RHEL 8.6", ("rhel", ["8"])),
    ("Rocky Linux 9.4", ("rocky-linux", ["9"])),
    ("Ubuntu 22.04", ("ubuntu", ["22.04"])),
    ("", None),
    ("알수없음", None),
])
def test_guess_os(text, expected):
    assert _guess(text) == expected


def test_guess_windows_server():
    key, cycles = _guess("Windows Server 2019")
    assert key == "windows-server" and cycles[0] == "2019"


@pytest.mark.parametrize("eol, eoas, eoes, state", [
    ("2020-01-01", "", "", "end"),
    ("Y", "", "", "end"),
    ("2020-01-01", "", "2099-01-01", "ext"),
    ("2026-12-31", "", "", "soon"),
    ("2030-01-01", "2026-01-01", "", "maint"),
    ("2030-01-01", "2029-01-01", "", "ok"),
    ("N", "", "", "ok"),
])
def test_eos_status(eol, eoas, eoes, state):
    assert status_of(eol, eoas, eoes, "2026-12-05") == state


# ── 점검 누락(지원 계약의 점검 주기, inspection.py — 자세한 판정은 test_inspection.py) · 체크리스트 주기 ──
def site(cycle, *days, start="", end="", archived=False, sched_type=None):
    con = [NS(id="c1", kind="자체 유지보수", title="", check_cycle=cycle, start_date=start, end_date=end, created_at="", links=[])]
    return NS(archived=archived, support_contracts=con if cycle else [],
              entries=[NS(id=f"e{i}", is_check=True, day=d, status="예정", sched_type=sched_type or cycle) for i, d in enumerate(days)])


def test_check_missing_monthly():
    assert check_missing(site("월간"), "2026-12-05") == "12월"
    assert check_missing(site("월간", "2026-12-20"), "2026-12-05") == ""
    assert check_missing(site("월간", "2026-11-20"), "2026-12-05") == "12월"
    assert check_missing(site("월간", "2026-12-20", sched_type="분기"), "2026-12-05") == "12월"   # 분기 점검은 월간을 대신하지 않음


def test_check_missing_quarterly():
    assert check_missing(site("분기", "2026-10-15"), "2026-12-05") == ""
    assert check_missing(site("분기", "2026-09-30"), "2026-12-05") == "4분기"


def test_check_missing_skips_no_cycle_expired_archived():
    assert check_missing(site(""), "2026-12-05") == ""
    assert check_missing(site("월간", end="2026-11-30"), "2026-12-05") == ""
    assert check_missing(site("월간", archived=True), "2026-12-05") == ""


def test_checklist_period():
    assert period_info("월간", date(2026, 12, 5))[:2] == ("2026-12", "12월")
    assert period_info("분기", date(2026, 11, 5)) == ("2026-Q4", "4분기", date(2026, 12, 31))
    assert period_info("일반", date(2026, 11, 5)) == ("", "", None)


# ── 아침 알림 웹훅 ──
@pytest.mark.parametrize("url, kind", [
    ("https://hooks.slack.com/services/x", "slack"),
    ("https://discord.com/api/webhooks/1/x", "discord"),
    ("https://chat.googleapis.com/v1/spaces/x", "gchat"),
    ("https://abc.webhook.office.com/x", "teams"),
    ("https://prod-1.westus.logic.azure.com/x", "teams-flow"),
    ("https://example.com/hook", "generic"),
])
def test_hook_kind(url, kind):
    assert hook_kind(url) == kind


def test_mentions():
    assert clean_mention("<@U0ABC1234>") == "U0ABC1234"
    assert clean_mention("@channel") == "@channel"
    assert clean_mention("") == ""
    with pytest.raises(HTTPException):
        clean_mention("홍길동")
    assert mention_tag("U0ABC1234", "slack") == "<@U0ABC1234>"
    assert mention_tag("@here", "slack") == "<!here>"
    assert mention_tag("@channel", "discord") == "@everyone"
    assert mention_tag("@channel", "gchat") == "<users/all>"
    assert mention_tag("U0ABC1234", "teams") == ""


# ── 원격 접속·웹훅 대상 제한 ──
@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "10.88.0.5", "169.254.169.254", "::1", "224.0.0.1"])
def test_blocked_targets(host):
    assert blocked_target(host, resolve=False)


@pytest.mark.parametrize("host", ["192.168.0.10", "8.8.8.8", "server.example.com"])
def test_allowed_targets(host):
    assert blocked_target(host, resolve=False) is None


# ── 비밀번호 ──
def test_password_hash():
    h = hash_pw("correct-horse")
    assert h.startswith("pbkdf2_sha256$") and "correct-horse" not in h
    assert verify_pw("correct-horse", h) == (True, False)       # (맞음, 다시 저장할 필요 없음)
    assert verify_pw("wrong", h)[0] is False
    assert hash_pw("same") != hash_pw("same")                    # 솔트


def test_legacy_sha256_password_needs_upgrade():
    import hashlib
    old = hashlib.sha256("correct-horse".encode()).hexdigest()
    assert verify_pw("correct-horse", old) == (True, True)       # 로그인 성공 시 PBKDF2 로 교체
    assert verify_pw("wrong", old)[0] is False


# ── 장애 파트·장애 시간 ──
def test_parts_roundtrip():
    raw = clean_parts([{"name": " 디스크 ", "part_no": "01AB", "qty": 2}, {"name": "", "part_no": ""}])
    parts = load_parts(raw)
    assert len(parts) == 1 and parts[0]["name"] == "디스크" and parts[0]["part_no"] == "01AB"
    assert load_parts("") == [] and load_parts("깨진 값") == []


def test_downtime():
    assert _downtime_min("2026-11-20T06:30", "2026-11-20T12:40") == 370
    assert _downtime_min("2026-11-20T06:30", "") is None


# ── SAN 복구 매뉴얼 (Brocade) ──
BROCADE = """[Zoning]
alias.host1:10:00:00:00:00:00:00:01
alias.stor1:20:00:00:00:00:00:00:02
alias.unused:30:00:00:00:00:00:00:03
zone.z_host1_stor1:host1;stor1
zone.z_old:unused
cfg.cfg1:z_host1_stor1
cfg.cfg_old:z_old
enable:cfg1
"""


def test_san_parse_brocade():
    p = parse(BROCADE)
    assert p["vendor"] == "brocade" and p["active"] == ["cfg1"]
    assert {z["name"]: z["active"] for z in p["zones"]} == {"z_host1_stor1": True, "z_old": False}


def test_san_restore_only_active_config():
    r = restore_plan(BROCADE)
    lines = [l for st in r["steps"] for l in st["lines"]]
    assert r["used"] == {"cfgs": ["cfg1"], "zones": ["z_host1_stor1"], "aliases": ["host1", "stor1"]}
    assert not any("unused" in l or "z_old" in l for l in lines)
    order = [next(i for i, l in enumerate(lines) if l.startswith(c)) for c in ("alicreate", "zonecreate", "cfgcreate", "cfgsave", "cfgenable")]
    assert order == sorted(order)


def test_san_restore_confirm_answers():
    """확인 질문을 하는 명령 바로 다음 줄은 'y' (여러 줄 붙여넣기 때 다음 명령이 답으로 먹히지 않게)."""
    r = restore_plan(BROCADE)
    for block in [r["pre"]["lines"]] + [st["lines"] for st in r["steps"]]:
        for i, l in enumerate(block):
            if l.split()[0] in ("cfgsave", "cfgenable", "cfgdisable", "cfgclear"):
                assert block[i + 1] == "y", l


def test_remote_os_detects_aix_and_tolerates_no_exec():
    """웹 SSH: AIX 면 브라우저가 대체 화면 전환을 무시(smitty 결과 화면 깨짐 방지) — OS 확인이 실패해도 터미널은 열림."""
    import asyncio
    from routers import remote

    class R:
        def __init__(self, out): self.stdout = out

    class Conn:
        def __init__(self, out=None, err=None): self.out, self.err = out, err
        async def run(self, cmd, check=False):
            assert cmd == "uname -s"
            if self.err:
                raise self.err
            return R(self.out)

    run = lambda c: asyncio.run(remote._remote_os(c))  # noqa: E731
    assert run(Conn("AIX\n")) == "AIX"
    assert run(Conn(b"Linux\n")) == "Linux"
    assert run(Conn(err=OSError("exec 거부"))) == ""          # 스위치 등 명령 실행을 막은 장비
    # 지우기 키: AIX 는 terminfo 백스페이스가 ^H (smitty 에서 DEL 이면 안 지워짐), 나머지는 DEL
    assert remote._erase_char("AIX") == 0x08
    assert remote._erase_char("Linux") == 0x7f and remote._erase_char("") == 0x7f


def test_project_done_finishes_tasks():
    from routers.projects import finish_tasks
    t1, t2 = NS(status="완료"), NS(status="진행중")
    p = NS(status="완료", tasks=[t1, t2])
    finish_tasks(p, "진행 중")
    assert t2.status == "완료"
    t3 = NS(status="대기")
    finish_tasks(NS(status="완료", tasks=[t3]), "완료")   # 이미 완료였던 프로젝트를 다시 저장 = 그대로
    assert t3.status == "대기"
    t4 = NS(status="대기")
    finish_tasks(NS(status="보류", tasks=[t4]), "진행 중")
    assert t4.status == "대기"
