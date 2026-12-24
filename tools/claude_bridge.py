"""슬랙 /claude → 이 서버에서 Claude Code 실행 → 결과를 슬랙 DM 으로 (root 서비스 se-portal-claude).

포털(appuser)과 따로 돈다: 슬랙 앱도 따로(테스트 VM 봇과 다른 앱, Socket Mode), 설정은 root 만 읽는
/etc/se-portal-claude.env (SLACK_BOT_TOKEN, SLACK_APP_TOKEN, SLACK_ALLOWED_USER). 포털이 재시작돼도 작업이 안 끊긴다.

명령 (허용한 슬랙 사용자 한 명만 — 그 밖은 거절하고 기록):
  /claude <작업>            읽기 작업: 바로 실행 (파일 읽기·검색, git 보기, 서비스 상태·로그)
  /claude 수정 <작업>       수정 작업: [실행] 버튼을 눌러야 시작 (코드 수정·pytest·git add/commit)
  /claude 이어서 <내용>     마지막 작업 대화를 이어감 ('수정 이어서 …' 도 됨)
  /claude 재시작            포털 재시작: [실행] 버튼 → 열린 원격 접속이 없을 때만 이 프로그램이 직접
  /claude 상태 | 중지 | 도움말
막는 것: git push, systemctl restart/stop, rm, sudo, 운영 데이터(data/·uploads/)·/etc 쓰기.
주의: 수정 작업은 root 로 코드를 고치고 pytest 를 돌리므로 사실상 root 권한 실행이다 — [실행] 버튼이 마지막 확인.
기록: /var/log/se-portal-claude.jsonl (요청·승인·결과 한 줄씩).
"""
import json
import logging
import os
import pwd
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime

ROOT = "/opt/se-portal"
CLAUDE = os.environ.get("CLAUDE_BIN", "/root/.local/bin/claude")
LOG_FILE = os.environ.get("CLAUDE_BRIDGE_LOG", "/var/log/se-portal-claude.jsonl")
JOB_TIMEOUT = 30 * 60          # 작업 하나 최대 30분
APPROVE_TTL = 10 * 60          # [실행] 버튼 유효 10분
CHUNK = 2900                   # 슬랙 메시지 한 개에 넣는 글자 수
MAX_CHUNKS = 4                 # 이보다 길면 파일로 올림
FILE_OWNER = "appuser"         # 수정 작업 뒤 root 소유가 된 파일을 돌려놓을 주인

# root 는 저장소에서 git 을 직접 돌리지 않는다 — appuser 가 바꿀 수 있는 .git/config(core.fsmonitor·diff.external·filter 등)가
# root 로 실행되고, git log/show/diff --output=파일 로 아무 곳에나 root 로 쓸 수 있었음. 읽기 git 은 appuser 로 낮춰 도는
# root 소유 래퍼(tools/git-ro.sh 의 사본, 읽기 하위 명령만)만 허용한다. 저장소 사본이 없는 곳(시험·CI)은 그냥 git.
GIT_RO = os.environ.get("GIT_RO", "/usr/local/lib/se-portal-claude/git-ro")


def git_cmd() -> list:
    return [GIT_RO] if os.path.exists(GIT_RO) else ["git", "-C", ROOT]


READ_TOOLS = ["Read", "Grep", "Glob", f"Bash({GIT_RO}:*)",
              "Bash(ls:*)", "Bash(systemctl status:*)", "Bash(systemctl is-active:*)",
              "Bash(journalctl -u se-portal:*)", "Bash(df:*)", "Bash(free:*)", "Bash(ss -ltnp:*)"]
EDIT_TOOLS = READ_TOOLS + ["Edit", "Write",
                           "Bash(venv/bin/python -m pytest:*)", f"Bash({ROOT}/venv/bin/python -m pytest:*)",
                           "Bash(git add:*)", "Bash(git commit:*)", f"Bash(git -C {ROOT} add:*)", f"Bash(git -C {ROOT} commit:*)",
                           "Bash(node --check:*)"]
EDIT_NEEDS = ("Edit", "Write", "Bash: git add", "Bash: git commit", f"Bash: git -C {ROOT} add", f"Bash: git -C {ROOT} commit")
DENY_TOOLS = ["Bash(git push:*)", "Bash(systemctl restart:*)", "Bash(systemctl stop:*)", "Bash(rm:*)", "Bash(sudo:*)",
              f"Edit({ROOT}/data/portal.db)", f"Edit({ROOT}/data/secret.key)",
              f"Write({ROOT}/data/**)", f"Write({ROOT}/uploads/**)", f"Edit({ROOT}/uploads/**)",
              "Write(/etc/**)", "Edit(/etc/**)"]
# root 로 도는 Claude 는 저장소(appuser 소유)의 .claude/settings*.json·.mcp.json 을 읽지 않는다 — 포털 계정을 빼앗긴
# 공격자가 hook·허용 규칙·MCP 서버를 심어 root 로 실행시키는 길을 막음 (root 소유 /root/.claude 의 사용자 설정만 읽음)
TRUST_ARGS = ["--setting-sources", "user", "--strict-mcp-config"]
SYSTEM_NOTE = ("이 요청은 슬랙 /claude 로 왔다. 사용자에게 되물을 수 없으니 합리적으로 판단해 끝까지 진행하고, "
               "마지막 답은 슬랙에서 읽기 좋게 짧은 한국어로 요약한다(바꾼 파일·시험 결과·남은 일). "
               "커밋은 요청받았을 때만, push·서비스 재시작·운영 데이터 수정은 하지 않는다(필요하면 그렇다고 적는다). "
               "도구는 허용 목록과 명령 앞부분이 맞아야 실행되므로 Bash 명령은 하나씩 따로 실행한다(; && | 로 잇지 않는다). "
               f"git 을 볼 때는 `{GIT_RO} log …`·`{GIT_RO} diff …` 처럼 git-ro 를 쓴다(그냥 git log 등은 막혀 있음, "
               "git add·git commit 은 수정 모드에서 그냥 git).")
MODE_NOTE = {False: " 지금은 *읽기 모드*다: 파일 수정·git add/commit 은 막혀 있으니 시도하지 말고, 해야 할 수정·커밋 내용을 정리해 "
                    "'수정 권한이 필요합니다'라고 끝에 적는다(사용자가 버튼으로 수정 모드로 이어 간다).",
             True: " 지금은 *수정 모드*다: 코드 수정·pytest·git add/commit 을 할 수 있다."}
HELP = ("*/claude 사용법* (이 서버에서 Claude Code 실행, 결과는 이 DM 으로)\n"
        "• `/claude <작업>` — 읽기 작업, 바로 실행 (코드·로그 보기, 질문)\n"
        "• `/claude 수정 <작업>` — 코드 수정·시험·커밋, [실행] 버튼을 눌러야 시작\n"
        "• `/claude 이어서 <내용>` — 마지막 작업 대화를 이어감 (`수정 이어서 …`)\n"
        "• `/claude 재시작` — 포털 재시작 ([실행] 버튼, 열린 원격 접속이 있으면 안 함)\n"
        "• `/claude 상태` · `/claude 중지` · `/claude 도움말`\n"
        "push·재시작·운영 데이터 수정은 Claude 가 하지 못하게 막혀 있습니다. 작업은 한 번에 하나, 최대 30분.")

log = logging.getLogger("claude_bridge")
_state = {"job": None, "proc": None, "last_session": "", "pending": {}}
_lock = threading.Lock()


# ── 순수 도움 함수 (시험 대상) ─────────────────────────
def parse(text: str) -> dict:
    """명령 글 → {cmd: run|restart|status|stop|help, edit, resume, prompt}."""
    words = (text or "").strip().split()
    one = {"도움말": "help", "help": "help", "?": "help", "상태": "status", "status": "status",
           "중지": "stop", "stop": "stop", "재시작": "restart", "restart": "restart"}
    if not words:
        return {"cmd": "help", "edit": False, "resume": False, "prompt": ""}
    if len(words) == 1 and words[0].lower() in one:
        return {"cmd": one[words[0].lower()], "edit": False, "resume": False, "prompt": ""}
    edit = resume = False
    while words and words[0] in ("수정", "이어서"):
        if words[0] == "수정":
            edit = True
        else:
            resume = True
        words = words[1:]
    return {"cmd": "run" if words else "help", "edit": edit, "resume": resume, "prompt": " ".join(words)}


def claude_args(prompt: str, edit: bool, resume: str = "") -> list:
    args = [CLAUDE, "-p", prompt, "--output-format", "json", "--permission-mode", "dontAsk", *TRUST_ARGS,
            "--append-system-prompt", SYSTEM_NOTE + MODE_NOTE[bool(edit)],
            "--allowedTools", *(EDIT_TOOLS if edit else READ_TOOLS), "--disallowedTools", *DENY_TOOLS]
    if resume:
        args += ["--resume", resume]
    return args


def needs_edit(denied: list) -> bool:
    """읽기 작업에서 막힌 도구 중 수정 권한이면 풀리는 것이 있나 (그러면 '수정 권한으로 이어서' 버튼)."""
    return any(d.startswith(EDIT_NEEDS) for d in denied)


def chunks(text: str, size: int = CHUNK) -> list:
    """긴 글을 줄 단위로 나눔 (한 줄이 size 보다 길면 그 줄을 자름)."""
    out, cur = [], ""
    for line in (text or "").splitlines(keepends=True):
        while len(line) > size:
            if cur:
                out.append(cur); cur = ""
            out.append(line[:size]); line = line[size:]
        if len(cur) + len(line) > size:
            out.append(cur); cur = ""
        cur += line
    if cur:
        out.append(cur)
    return out or [""]


def summarize(out: str, code: int) -> dict:
    """claude -p --output-format json 출력 → {text, session, denied, cost, error}."""
    try:
        d = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
    except (ValueError, IndexError):
        return {"text": out[-6000:] or f"(출력 없음, 종료 코드 {code})", "session": "", "denied": [], "cost": 0, "error": True}
    denied = [x.get("tool_name", "") + (f": {x['tool_input'].get('command', '')[:80]}" if isinstance(x.get("tool_input"), dict)
              and x["tool_input"].get("command") else "") for x in d.get("permission_denials") or []]
    return {"text": d.get("result") or "(답 없음)", "session": d.get("session_id", ""), "denied": denied,
            "cost": d.get("total_cost_usd") or 0, "error": bool(d.get("is_error"))}


def changed_files(root: str = ROOT) -> set:
    r = subprocess.run([*git_cmd(), "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True)
    return {ln[3:].split(" -> ")[-1].strip('"') for ln in r.stdout.splitlines() if len(ln) > 3}


def fix_owner(paths, root: str = ROOT, owner: str = FILE_OWNER) -> list:
    """root 소유가 된 파일을 포털 계정 소유로 (포털이 못 읽어 안 뜨는 일 방지). 바꾼 경로 목록."""
    try:
        pw = pwd.getpwnam(owner)
    except KeyError:
        return []
    fixed = []
    for p in sorted(paths):
        full = os.path.join(root, p)
        if os.path.exists(full) and not os.path.islink(full) and os.stat(full).st_uid == 0:
            os.chown(full, pw.pw_uid, pw.pw_gid)
            fixed.append(p)
    return fixed


def open_remote_sessions(db_path: str = f"{ROOT}/data/portal.db") -> list:
    """재시작 전 확인: 열린 원격 접속 이름 (읽기 전용으로 엶)."""
    c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return [f"{r[0]}({r[1]})" for r in c.execute("select server_name, kind from lab_access_logs where result='접속 중'")]
    finally:
        c.close()


def write_log(**kw):
    kw["at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(kw, ensure_ascii=False) + "\n")
    except OSError:
        log.exception("기록 실패")


# ── 슬랙 ───────────────────────────────────────────
class Bridge:
    def __init__(self, web, allowed: str):
        self.web, self.allowed = web, allowed
        self._dm = ""

    def dm(self) -> str:
        if not self._dm:
            self._dm = self.web.conversations_open(users=self.allowed)["channel"]["id"]
        return self._dm

    def say(self, text, thread="", blocks=None) -> str:
        r = self.web.chat_postMessage(channel=self.dm(), text=text[:3900], thread_ts=thread or None, blocks=blocks)
        return r["ts"]

    def post_long(self, text: str, thread: str, title: str):
        parts = chunks(text)
        if len(parts) <= MAX_CHUNKS:
            for p in parts:
                self.say(p, thread)
            return
        try:
            self.web.files_upload_v2(channel=self.dm(), thread_ts=thread, content=text, filename="claude-result.md", title=title)
            self.say(parts[0] + "\n…(전체는 위 파일)", thread)
        except Exception:                                   # noqa: BLE001  files:write 권한이 없을 때
            for p in parts[:MAX_CHUNKS]:
                self.say(p, thread)
            self.say(f"…(너무 길어 {MAX_CHUNKS * CHUNK}자에서 자름)", thread)

    def approve_blocks(self, kind: str, jid: str, text: str) -> list:
        return [{"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}},
                {"type": "actions", "elements": [
                    {"type": "button", "text": {"type": "plain_text", "text": "실행"}, "style": "primary",
                     "action_id": f"claude_ok_{kind}", "value": jid},
                    {"type": "button", "text": {"type": "plain_text", "text": "취소"}, "action_id": "claude_no", "value": jid}]}]

    # 명령 받기 → 즉시 응답 글 (빈 글이면 응답 없음)
    def command(self, user: str, text: str) -> str:
        if user != self.allowed:
            write_log(event="denied_user", user=user, text=text[:300])
            return "이 명령은 허용된 사용자만 쓸 수 있습니다."
        c = parse(text)
        write_log(event="command", **c)
        if c["cmd"] == "help":
            return HELP
        if c["cmd"] == "status":
            j = _state["job"]
            return (f"작업 중 ({'수정' if j['edit'] else '읽기'}, {int(time.time() - j['started'])}초): {j['prompt'][:200]}"
                    if j else "쉬는 중입니다." + (" 이어서 할 대화가 있습니다." if _state["last_session"] else ""))
        if c["cmd"] == "stop":
            p = _state["proc"]
            if not p:
                return "진행 중인 작업이 없습니다."
            os.killpg(p.pid, signal.SIGTERM)
            return "작업을 멈추라고 했습니다."
        if _state["job"]:
            return "다른 작업이 진행 중입니다. `/claude 상태` 로 보거나 `/claude 중지`."
        if c["resume"] and not _state["last_session"]:
            return "이어서 할 대화가 없습니다 (서비스 재시작 뒤에는 새로 시작)."
        if c["cmd"] == "restart" or c["edit"]:
            jid = uuid.uuid4().hex[:12]
            _state["pending"][jid] = {**c, "at": time.time()}
            what = "*포털 재시작*" if c["cmd"] == "restart" else f"*수정 작업*{' (이어서)' if c['resume'] else ''}\n>{c['prompt'][:1500]}"
            self.say("승인 요청", blocks=self.approve_blocks(c["cmd"], jid, f"{what}\n[실행]을 누르면 시작합니다 (10분 안에)."))
            return "봇 DM 에 [실행] 버튼을 보냈습니다 — 눌러야 시작합니다."   # 보낸 사람에게만 보이는 즉시 답
        threading.Thread(target=self.run_job, args=(c,), daemon=True).start()
        return "읽기 작업을 시작했습니다 — 결과는 봇 DM 으로 옵니다. (수정·커밋은 `/claude 수정 …`)"

    def action(self, user: str, action_id: str, jid: str) -> str:
        if user != self.allowed:
            write_log(event="denied_action", user=user, action=action_id)
            return "허용된 사용자만 누를 수 있습니다."
        c = _state["pending"].pop(jid, None)
        if not c or time.time() - c["at"] > APPROVE_TTL:
            return "만료됐거나 이미 처리한 요청입니다."
        if action_id == "claude_no":
            write_log(event="cancel", **{k: v for k, v in c.items() if k != "at"})
            return "취소했습니다."
        if _state["job"]:
            return "다른 작업이 진행 중입니다."
        write_log(event="approve", **{k: v for k, v in c.items() if k != "at"})
        target = self.restart if c["cmd"] == "restart" else self.run_job
        threading.Thread(target=target, args=(c,), daemon=True).start()
        return "시작합니다."

    def restart(self, c):
        busy = open_remote_sessions()
        if busy:
            self.say("열린 원격 접속이 있어 재시작하지 않았습니다: " + ", ".join(busy))
            return
        r = subprocess.run(["systemctl", "restart", "se-portal"], capture_output=True, text=True, timeout=60)
        time.sleep(6)
        st = subprocess.run(["systemctl", "is-active", "se-portal"], capture_output=True, text=True).stdout.strip()
        write_log(event="restart", code=r.returncode, state=st)
        self.say(f"포털 재시작 {'완료' if st == 'active' else '확인 필요'} — 상태 `{st}`" + (f"\n```{r.stderr[-800:]}```" if r.returncode else ""))

    def run_job(self, c):
        with _lock:
            if _state["job"]:
                return
            _state["job"] = {**c, "started": time.time()}
        mode = "수정" if c["edit"] else "읽기"
        head, t0 = None, time.time()
        try:        # 시작 알림·git 도 try 안 — 밖에 있으면 슬랙이 실패할 때 finally 가 안 돌아 job 이 남고, 이후 모든 작업이 '진행 중'으로 막혔음
            head = self.say(f"▶ {mode} 작업 시작{' (이어서)' if c['resume'] else ''}: {c['prompt'][:300]}")
            before = changed_files() if c["edit"] else set()
            p = subprocess.Popen(claude_args(c["prompt"], c["edit"], _state["last_session"] if c["resume"] else ""),
                                 cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
            _state["proc"] = p
            try:
                out, err = p.communicate(timeout=JOB_TIMEOUT)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGTERM)
                out, err = p.communicate()
                err = f"{JOB_TIMEOUT // 60}분이 지나 멈췄습니다. " + err
            s = summarize(out, p.returncode)
            if s["session"]:
                _state["last_session"] = s["session"]
            foot = [f"{mode} · {int(time.time() - t0)}초"]
            if c["edit"]:
                after = changed_files()
                fixed = fix_owner(after)
                new = sorted(after - before)
                if new:
                    foot.append("바뀐 파일: " + ", ".join(new[:15]) + (" 외" if len(new) > 15 else ""))
                if fixed:
                    foot.append(f"소유자 되돌림 {len(fixed)}개")
            if s["denied"]:
                foot.append("막힌 도구: " + "; ".join(s["denied"][:5]))
            if p.returncode and not s["session"]:
                foot.append(f"종료 코드 {p.returncode} {err.strip()[-300:]}")
            self.post_long(s["text"], head, "Claude 결과")
            self.say("— " + " · ".join(foot) + "\n이어서 하려면 `/claude 이어서 …`", head)
            if not c["edit"] and s["session"] and needs_edit(s["denied"]):   # 읽기에서 막힌 수정 → 버튼 한 번으로 이어서
                jid = uuid.uuid4().hex[:12]
                _state["pending"][jid] = {"cmd": "run", "edit": True, "resume": True, "at": time.time(),
                                          "prompt": "방금 읽기 모드라 막힌 수정·커밋을 이제 수정 모드로 이어서 해 줘."}
                self.say("수정 권한 필요", head, blocks=self.approve_blocks(
                    "run", jid, f"수정 권한이 필요한 일이 막혔습니다.\n>{c['prompt'][:500]}\n[실행]을 누르면 같은 대화를 *수정 모드*로 이어 갑니다 (10분 안에)."))
            write_log(event="done", mode=mode, prompt=c["prompt"][:500], session=s["session"], code=p.returncode,
                      sec=int(time.time() - t0), denied=s["denied"], api_usd_est=s["cost"])   # API 로 했다면의 어림값 — 구독 로그인이라 청구 아님
        except Exception as e:                              # noqa: BLE001
            log.exception("작업 실패")
            write_log(event="error", error=f"{type(e).__name__}: {e}")
            try:
                self.say(f"작업 실패: {type(e).__name__}: {e}", head)
            except Exception:                               # noqa: BLE001  슬랙 자체가 실패한 경우 — 기록만
                log.exception("실패 알림도 보내지 못함")
        finally:
            _state.update(job=None, proc=None)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    bot, app, allowed = (os.environ.get(k, "").strip() for k in ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_ALLOWED_USER"))
    if not (bot and app and allowed):
        sys.exit("SLACK_BOT_TOKEN, SLACK_APP_TOKEN, SLACK_ALLOWED_USER 가 필요합니다 (/etc/se-portal-claude.env)")
    from slack_sdk import WebClient
    from slack_sdk.socket_mode import SocketModeClient
    from slack_sdk.socket_mode.response import SocketModeResponse
    web = WebClient(token=bot, timeout=20)
    br = Bridge(web, allowed)

    def listener(client, req):
        try:
            if req.type == "slash_commands":
                p = req.payload
                msg = br.command(p.get("user_id", ""), p.get("text", ""))
                client.send_socket_mode_response(SocketModeResponse(
                    envelope_id=req.envelope_id, payload={"response_type": "ephemeral", "text": msg} if msg else None))
            elif req.type == "interactive" and req.payload.get("type") == "block_actions":
                client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id))
                p = req.payload
                a = (p.get("actions") or [{}])[0]
                if not a.get("action_id", "").startswith("claude_"):
                    return
                msg = br.action(p.get("user", {}).get("id", ""), a["action_id"], a.get("value", ""))
                ch, ts = p.get("channel", {}).get("id"), p.get("message", {}).get("ts")
                if ch and ts:   # 버튼을 지우고 결과 글로 바꿈 (두 번 누르기 방지)
                    web.chat_update(channel=ch, ts=ts, text=msg, blocks=[
                        p["message"]["blocks"][0], {"type": "context", "elements": [{"type": "mrkdwn", "text": msg}]}])
            else:
                client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id))
        except Exception:                                   # noqa: BLE001
            log.exception("요청 처리 실패")

    me = web.auth_test()
    sm = SocketModeClient(app_token=app, web_client=web, auto_reconnect_enabled=True)
    sm.socket_mode_request_listeners.append(listener)
    sm.connect()
    log.info("연결됨: %s @%s", me.get("team"), me.get("user"))
    write_log(event="start")
    stop = threading.Event()
    for sg in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sg, lambda *_: stop.set())
    while not stop.wait(3600):
        pass
    if _state["proc"]:
        os.killpg(_state["proc"].pid, signal.SIGTERM)
    sm.close()


if __name__ == "__main__":
    main()
