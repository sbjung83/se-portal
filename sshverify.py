"""테스트 VM SSH 작업 분석 4단계 — 개선안을 새 테스트 VM 에서 실제로 확인한다 (포털 쪽, appuser).

흐름 (사용자 결정: 사람이 확인 계획을 보고 [테스트 VM 으로 확인]을 눌러야 실행, 확인용 VM 은 하루 남김·대수 한도에 넣음, Linux 먼저):
  1. root 서비스(tools/ssh_analyze.py)가 3단계 개선안 뒤 '확인 계획'(result.plan.steps: title·item·cmd·expect·timeout)을 만든다.
  2. start(): 원래 VM 과 같은 OS·크기로 확인용 VM 을 요청(routers/testvm.request_vm — 한도·자원 검사 그대로), 기한은 오늘
     (→ 기존 규칙대로 다음 날 9시 꺼짐, 그다음 날 9시 삭제, [연장] 가능). 진행 파일 = sshrec.verify_path(id).
  3. tick()(app.py 주기 작업): VM 이 '사용 중'이 되면 SSH 로 들어가 단계마다 `sudo -n bash -c '<cmd>'` 를 실행하고
     종료 코드·출력(앞뒤만)·걸린 시간을 진행 파일에 적는다. Claude 는 명령을 실행하지 않는다 — 이 모듈이 확인용 VM 에서만.
  4. 다 돌면 실행 결과 글을 붙여 '확인 판정'(mode judge)을 root 서비스에 요청 → result.judge.
진행 파일은 포털만 쓴다(root 는 읽지도 않음). 포털이 재시작되면 돌던 확인은 '실패(중단됨)'로 두고 VM 은 남는다.
"""
import asyncio
import json
import os
import secrets
import shlex
import threading
import time
from datetime import date, datetime

import sshrec

MAX_STEPS = 30
STEP_MAX = 900                 # 단계 하나 최대 초
RUN_MAX = 90 * 60              # 확인 전체 최대 초
OUT_HEAD, OUT_TAIL = 6000, 3000
BUSY = ("VM 만드는 중", "실행 중", "판정 대기")
_running = set()               # 이 프로세스에서 지금 실행 중인 확인 (재시작 뒤 남은 '실행 중' 을 가려냄)
_lock = threading.Lock()


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load(log_id: str) -> dict:
    try:
        with open(sshrec.verify_path(log_id), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(log_id: str, d: dict):
    os.makedirs(sshrec.ana_dir(), exist_ok=True)
    sshrec._atomic_write(sshrec.verify_path(log_id), d)


def drop(log_id: str):
    try:
        os.remove(sshrec.verify_path(log_id))
    except OSError:
        pass


JUDGE_WAIT = 2 * 3600          # 판정 요청을 놓고 이만큼 지나도 시작 안 되면(분석 서비스 멈춤 등) 실패로 보여 줌


def state(log_id: str, ana: dict = None, now: datetime = None) -> dict:
    """화면용: 진행 파일 + 판정이 끝났는지(결과 파일의 judge_at). state ''|VM 만드는 중|실행 중|판정 대기|판정 중|완료|실패.
    '판정 대기'는 파일에 남겨 두고 여기서만 바꿔 보여 준다 — 늦게라도 판정이 오면 '완료'. 판정 요청이 사라졌거나
    JUDGE_WAIT 넘게 시작되지 않으면 '실패'(예전에는 영원히 '판정 대기'라 다른 요청이 모두 409 로 막혔음).
    can_rejudge = 명령은 다 돌았고 판정만 못 한 것 → [판정 다시](rejudge, VM 을 새로 만들지 않음)."""
    d = load(log_id)
    if not d:
        return {}
    if d.get("state") == "판정 대기":
        a = ana or sshrec.ana_state(log_id)
        r = a.get("result") or {}
        queued = d.get("judge_queued_at") or "~"
        if a.get("state") == "분석 중":
            d["state"] = "판정 중"
        elif (r.get("judge_at") or "") >= queued and r.get("judge"):
            d["state"] = "완료"
        elif r.get("judge_error") and a.get("state") != "대기":
            d["state"], d["error"] = "실패", "판정하지 못했습니다: " + r["judge_error"]
        elif a.get("state") != "대기":
            d["state"], d["error"] = "실패", "판정 요청이 처리되지 못하고 사라졌습니다"
        elif not a.get("limited_until"):
            try:
                late = ((now or datetime.now()) - datetime.strptime(queued, "%Y-%m-%d %H:%M:%S")).total_seconds() > JUDGE_WAIT
            except ValueError:
                late = False
            if late:
                d["state"] = "실패"
                d["error"] = f"판정이 {JUDGE_WAIT // 3600}시간 넘게 시작되지 않았습니다 (분석 서비스 se-portal-sshana 확인 필요)"
    d["can_rejudge"] = (d.get("state") == "실패" and bool(d.get("finished_at"))
                        and not str(d.get("error") or "").startswith("확인용 VM 에 접속하지 못했습니다"))
    return d


def rejudge(db, r) -> dict:
    """[판정 다시] — 지난 실행 결과(진행 파일의 steps)로 판정만 다시 요청. 실패하면 ValueError(이유)."""
    d = state(r.log_id)
    if not d.get("can_rejudge"):
        raise ValueError("다시 판정할 실행 결과가 없습니다")
    if sshrec.ana_state(r.log_id)["state"] in ("대기", "분석 중"):
        raise ValueError("분석이 아직 진행 중입니다")
    why = sshrec.queue_for(db, r, mode="judge", extra={"run_text": run_text(d)})
    if why:
        raise ValueError(why)
    d.pop("error", None)
    d.pop("can_rejudge", None)
    d["state"], d["judge_queued_at"] = "판정 대기", _now()
    save(r.log_id, d)
    return state(r.log_id)


def busy(log_id: str) -> bool:
    return state(log_id).get("state") in BUSY + ("판정 중",)


# ── 시작 ────────────────────────────────────────────────────────────────────
def start(db, r, who: str = "") -> dict:
    """[테스트 VM 으로 확인] — 확인용 VM 요청 + 진행 파일. 실패하면 ValueError(이유) / testvm 의 HTTPException(한도 등)."""
    from database import LabAccessLog, TestVM
    from routers import testvm
    a = sshrec.ana_state(r.log_id)
    plan = ((a.get("result") or {}).get("plan") or {})
    steps = [s for s in (plan.get("steps") or []) if isinstance(s, dict) and str(s.get("cmd") or "").strip()][:MAX_STEPS]
    if a.get("state") in ("대기", "분석 중"):
        raise ValueError("분석이 아직 진행 중입니다")
    if not steps:
        raise ValueError("확인 계획이 없습니다 — [확인 계획 다시 만들기]를 먼저 해 주세요")
    if busy(r.log_id):
        raise ValueError("이미 확인이 진행 중입니다")
    vm = db.get(TestVM, r.vm_id) if r.vm_id else None
    if not vm or (vm.platform or "proxmox") != "proxmox" or vm.conn != "SSH":
        raise ValueError("지금은 Linux 테스트 VM(Proxmox) 작업만 테스트 VM 으로 확인할 수 있습니다")
    name = f"chk-{secrets.token_hex(3)}"
    log = db.get(LabAccessLog, r.log_id)
    memo = f"작업 확인용 — {(log.server_name if log else vm.name)} {r.started_at[:16]} 작업의 개선안 확인 (하루 뒤 정리)"
    tv = testvm.request_vm(db, r.engineer_id, name, vm.os_key, vm.size, memo=memo, via="작업 확인")
    tv.expires_at = date.today().isoformat()            # 하루 남김: 내일 9시 꺼짐 → 모레 9시 삭제 (testvm.expire_check)
    db.commit()
    d = {"state": "VM 만드는 중", "vm_id": tv.id, "vm_name": tv.name, "os": vm.os_name, "requested_at": _now(), "by": who,
         "plan_at": (a.get("result") or {}).get("plan_at", ""),
         "steps": [{"n": i + 1, "title": str(s.get("title") or "")[:200], "item": int(s.get("item") or 0),
                    "cmd": str(s["cmd"])[:20000], "expect": str(s.get("expect") or "")[:2000],
                    "timeout": max(10, min(int(s.get("timeout") or 120), STEP_MAX)), "status": "대기"} for i, s in enumerate(steps)]}
    save(r.log_id, d)
    return d


# ── 실행 ────────────────────────────────────────────────────────────────────
def remote_cmd(cmd: str) -> str:
    """확인용 VM 에서 root 로, 묻는 것 없이, 표준 입력 없이, 표준 오류도 같이."""
    return ("sudo -n env LANG=C.UTF-8 LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive SYSTEMD_PAGER= PAGER=cat "
            f"bash -c {shlex.quote(cmd)} </dev/null 2>&1")


def _clip(text: str) -> str:
    text = text or ""
    if len(text) <= OUT_HEAD + OUT_TAIL:
        return text
    return text[:OUT_HEAD] + f"\n… ({len(text) - OUT_HEAD - OUT_TAIL}자 생략) …\n" + text[-OUT_TAIL:]


async def _run_steps(ip: str, user: str, pw: str, steps: list, on_step, port: int = 22):
    """steps 를 차례로 실행. on_step(i, 결과) 를 단계마다 부름(진행 저장). 연결이 끊기면 남은 단계는 '건너뜀'."""
    import asyncssh
    import sshtrust
    t_all = time.monotonic()
    async with asyncssh.connect(ip, port, username=user, password=pw, connect_timeout=15, client_keys=None, agent_path=None,
                                **sshtrust.Trust(ip, port).kwargs()) as conn:
        for i, s in enumerate(steps):
            left = RUN_MAX - (time.monotonic() - t_all)
            if left <= 0:
                on_step(i, {"status": "건너뜀", "out": "확인 전체 시간 한도를 넘어 실행하지 않음"})
                continue
            on_step(i, {"status": "실행 중", "started_at": _now()})
            t0 = time.monotonic()
            try:
                p = await conn.run(remote_cmd(s["cmd"]), timeout=min(s["timeout"], left), check=False)
                out = p.stdout if isinstance(p.stdout, str) else (p.stdout or b"").decode("utf-8", "replace")
                code = p.exit_status if p.exit_status is not None else -1
                on_step(i, {"status": "성공" if code == 0 else "실패", "exit": code, "out": _clip(out),
                            "secs": round(time.monotonic() - t0, 1)})
            except asyncssh.TimeoutError as e:
                out = e.stdout if isinstance(e.stdout, str) else ""
                on_step(i, {"status": "시간 초과", "exit": None, "out": _clip(out) + f"\n[{s['timeout']}초 안에 끝나지 않아 멈춤]",
                            "secs": round(time.monotonic() - t0, 1)})
            except (asyncssh.Error, OSError) as e:
                on_step(i, {"status": "실패", "exit": None, "out": f"연결 오류: {e}", "secs": round(time.monotonic() - t0, 1)})
                for j in range(i + 1, len(steps)):
                    on_step(j, {"status": "건너뜀", "out": "연결이 끊겨 실행하지 않음"})
                return


def run_text(d: dict) -> str:
    """판정에 보낼 실행 결과 글."""
    out = [f"확인용 VM: {d.get('vm_name', '')} (OS {d.get('os', '')}), 명령은 root(sudo)로 bash 에서 실행"]
    for s in d["steps"]:
        out.append(f"\n[S{s['n']}] {s['title']} (개선 항목 {s['item'] or '-'}) — {s.get('status')}"
                   + (f", 종료 코드 {s['exit']}" if s.get("exit") is not None else "") + (f", {s.get('secs')}초" if s.get("secs") else ""))
        out.append("명령:\n" + "\n".join("  " + ln for ln in s["cmd"].splitlines()))
        out.append("기대: " + s["expect"])
        out.append("출력:\n" + ("\n".join("  " + ln for ln in (s.get("out") or "").splitlines()) or "  (없음)"))
    return "\n".join(out)


def run(db, log_id: str, d: dict, tv, runner=None):
    """한 확인 실행(스레드에서) → 결과 저장 → 판정 요청."""
    import secure_store
    from database import LabAccessLog, SshRecord
    lk = threading.Lock()

    def on_step(i, upd):
        with lk:
            d["steps"][i].update(upd)
            save(log_id, d)
    d["state"], d["run_at"] = "실행 중", _now()
    save(log_id, d)
    err = ""
    try:
        asyncio.run((runner or _run_steps)(tv.ip, tv.username, secure_store.decrypt(tv.password), d["steps"], on_step))
    except Exception as e:  # noqa: BLE001 — 로그인 실패·연결 실패 등은 확인 실패로 보여 준다
        err = f"확인용 VM 에 접속하지 못했습니다: {type(e).__name__}: {e}"
    ok = sum(1 for s in d["steps"] if s.get("status") == "성공")
    db.add(LabAccessLog(id=str(__import__("uuid").uuid4()), engineer_id=tv.engineer_id, server_name=tv.name, kind="작업 확인 실행",
                        target=f"{tv.ip}:22", username=tv.username, client_ip="", started_at=d["run_at"], ended_at=_now(),
                        result=(f"실패: {err}"[:200] if err else f"{len(d['steps'])}단계 중 {ok}단계 성공")))
    db.commit()
    d["finished_at"] = _now()
    if err:
        d["state"], d["error"] = "실패", err
        save(log_id, d)
        return
    r = db.get(SshRecord, log_id)
    why = sshrec.queue_for(db, r, mode="judge", extra={"run_text": run_text(d)}) if r else "작업 기록이 없습니다"
    if why:
        d["state"], d["error"] = "실패", "판정을 요청하지 못했습니다: " + why
    else:
        d["state"], d["judge_queued_at"] = "판정 대기", _now()
    save(log_id, d)


def _ids() -> list:
    try:
        return [n[:-len(".verify.json")] for n in os.listdir(sshrec.ana_dir()) if n.endswith(".verify.json")]
    except OSError:
        return []


def tick(db=None, runner=None) -> int:
    """주기 작업: 만드는 중 → 사용 중이면 실행, 재시작으로 멈춘 실행은 실패로. 실행한 확인 수."""
    from database import SessionLocal, TestVM
    own = db is None
    db = db or SessionLocal()
    n = 0
    try:
        for lid in _ids():
            d = load(lid)
            st = d.get("state")
            if st == "실행 중":
                with _lock:
                    if lid not in _running:
                        d["state"], d["error"] = "실패", "포털이 재시작되어 확인이 중단되었습니다 (확인용 VM 은 남아 있음)"
                        save(lid, d)
                continue
            if st != "VM 만드는 중":
                continue
            tv = db.get(TestVM, d.get("vm_id") or "")
            if not tv or tv.status in ("실패", "삭제 중", "삭제됨"):
                d["state"] = "실패"
                d["error"] = "확인용 VM 을 만들지 못했습니다" + (f": {tv.error}" if tv and tv.error else "")
                save(lid, d)
                continue
            if tv.status != "사용 중":
                continue
            with _lock:
                if lid in _running:
                    continue
                _running.add(lid)
            try:
                run(db, lid, d, tv, runner)
                n += 1
            finally:
                with _lock:
                    _running.discard(lid)
        return n
    finally:
        if own:
            db.close()
