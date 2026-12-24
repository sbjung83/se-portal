"""정기 코드 리뷰 — systemd 타이머(tools/se-portal-review.timer, 매일 03시)가 부른다. 상세: .claude/rules/features/claude-bridge.md

- 일요일: 기능 영역 하나를 차례로(AREAS) 전체 리뷰.  월~토: 지난 리뷰 뒤 새 커밋이 있을 때만 그 변경분 리뷰.
- Claude Code 를 **읽기 전용**으로 실행(파일 읽기·git 보기만, 수정·테스트 실행 없음) → 쉬운 한국어 보고서
  → /var/lib/se-portal-review/ 에 저장 + 슬랙 DM(슬랙 /claude 앱의 토큰·사용자, /etc/se-portal-claude.env).
- claude.ai 구독 사용 한도에 걸리면 그날은 건너뛰고 상태를 그대로 둬 다음 날 이어 한다(재시도 안 함).
- 수요일 23시 `--full`(se-portal-review-full.timer): 주간 한도가 목요일 06시에 새로 채워지므로 남은 몫으로 모든 영역을 차례로.
  영역마다 `claude -p /usage`(토큰 안 씀)로 사용량을 보고 full_step 규칙대로 계속·기다림·멈춤. 리뷰는 한 번에 하나(run_lock).
- 실행: root 소유 사본 /usr/local/lib/se-portal-claude/code_review.py (claude_bridge.py 와 같은 이유 — 저장소는 appuser 소유).
  손으로: `… code_review.py --dry-run` (무엇을 할지만) / `--area lab` / `--diff` / `--full` (`--full --dry-run` = 지금 사용량·판단만)
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import fcntl
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claude_bridge as cb  # noqa: E402  (summarize·chunks·CLAUDE 를 같이 씀)

ROOT = cb.ROOT
OUT_DIR = os.environ.get("CODE_REVIEW_DIR", "/var/lib/se-portal-review")
STATE_FILE = os.path.join(OUT_DIR, "state.json")
LOG_FILE = os.environ.get("CODE_REVIEW_LOG", "/var/log/se-portal-review.jsonl")
JOB_TIMEOUT = 40 * 60
AREA_WEEKDAY = 6               # 일요일 (date.weekday)
MAX_COMMITS = 40               # 변경분 리뷰 한 번에 볼 커밋 수 (넘으면 오래된 것부터 이만큼, 나머지는 다음 날)

# (키, 이름, .claude/rules/features 문서 또는 "", 따로 볼 파일) — 위험한 것부터
AREAS = [
    ("lab", "사내 테스트서버·원격 접속(SSH/RDP·SFTP)", "lab.md", ""),
    ("testvm", "테스트 VM (Proxmox·AIX·슬랙 봇)", "testvm.md", ""),
    ("auth", "로그인·계정·권한·관리자", "auth.md", "routers/auth.py, app.py(require_login·require_admin 등록), static/js/app/01-core.js, secure_store.py"),
    ("ops", "슬랙 /claude 연결·정기 코드 리뷰", "claude-bridge.md", "tools/claude_bridge.py, tools/code_review.py"),
    ("sites", "사이트 관리·지원 계약·랙", "sites.md", ""),
    ("service", "기술지원·공통 입력 창·장애처리", "service.md", ""),
    ("issuedocs", "작업 이슈·이슈 문서", "issuedocs.md", ""),
    ("projects", "프로젝트·SAN 설정", "projects.md", ""),
    ("docs", "결재 문서(휴가·운행·수리·경비)", "approval-docs.md", ""),
    ("technotes", "기술 노트", "technotes.md", ""),
    ("dashboard", "대시보드·체크리스트·아침 알림", "dashboard.md", ""),
    ("weekly", "주간보고서·팀 주간보고서", "weekly.md", ""),
    ("gcal", "구글 캘린더 가져오기", "gcal.md", ""),
    ("policy", "OS EOS·보안 권고·라이선스", "policy.md", ""),
]
AREA_KEYS = [a[0] for a in AREAS]

# git 은 appuser 로 낮춰 도는 래퍼만(이유는 claude_bridge.GIT_RO) — 그냥 git 은 허용하지 않음
READ_TOOLS = ["Read", "Grep", "Glob", "Bash(ls:*)", f"Bash({cb.GIT_RO}:*)"]
DENY_TOOLS = ["Edit", "Write", "NotebookEdit", "Bash(rm:*)", "Bash(sudo:*)", "Bash(git push:*)", "Bash(git commit:*)",
              "Bash(git add:*)", "Bash(git checkout:*)", "Bash(git reset:*)", "Bash(systemctl:*)", "Bash(git config:*)"]

FORMAT = """보고서 형식(이 형식 그대로, 마크다운):
# 코드 리뷰 — {title} ({day})
요약: 높음 N · 보통 N · 낮음 N — 확인 전 후보 (발견이 없으면 '발견 없음' 한 줄)

## 1. [높음|보통|낮음] 무엇이 문제인지 한 줄 (개발 용어 없이)
- 언제: 어떤 상황·조작에서 생기는지
- 영향: 사용자·데이터에 무슨 일이 생기는지
- 고치면: 고친 뒤 무엇이 달라지는지 (화면 사용법이 바뀌는지)
- 추천: 고침 / 보류 — 이유 한 줄
- 위치: `파일:줄` (개발용)

위험도: 높음 = 다른 사람 데이터가 보이거나 바뀜·권한 없이 실행·비밀번호/키 노출·데이터 손실, 보통 = 잘못된 표시·계산·저장 실패·500 오류, 낮음 = 드문 경우의 불편.
높음부터 정렬, 최대 8개."""

RULES = """너는 SE Portal(FastAPI + SQLite + 바닐라 JS SPA) 정기 코드 리뷰어다. 읽는 사람은 전문 개발자가 아닌 관리자다.
- 먼저 .claude/rules/backend.md·frontend.md 를 읽어 프로젝트 규칙(엔지니어 소유 데이터는 eng_id 필터, 관리자 API 는 require_admin, 상태 값은 한국어 등)을 안다.
- 찾을 것: 실제로 생길 수 있는 버그, 권한 확인 누락(남의 eng_id·관리자 전용), 보안(경로 조작·명령 실행·SQL 조립·화면에 사용자 글을 innerHTML 로 그대로 넣기·비밀번호/토큰 노출), 데이터 손실, 처리 안 된 예외로 500, 기능 문서(.claude/rules/features)와 다른 동작.
- 찾지 말 것: 코드 모양·이름·리팩터링·성능 추측·'있으면 좋을' 기능. 확신이 낮으면 빼라 — 헛짚은 항목은 관리자의 시간을 버린다.
- 각 항목은 코드에서 직접 확인한 근거(파일:줄)와 구체적인 상황이 있어야 한다.
- 너는 읽기 전용이다: 파일 수정·테스트 실행·git 쓰기는 막혀 있으니 시도하지 말라. Bash 는 허용된 명령을 하나씩 따로 실행한다(; && | 로 잇지 않음). git 은 `@GIT_RO@ log …`·`@GIT_RO@ diff …`·`@GIT_RO@ show …` 처럼 git-ro 로만 본다(그냥 git 은 막힘).
- 마지막 답은 보고서 본문만 쓴다(앞뒤 인사·설명 없이).""".replace("@GIT_RO@", cb.GIT_RO)


# ── 순수 도움 함수 (시험 대상) ─────────────────────────
def load_state(path: str = STATE_FILE) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state: dict, path: str = STATE_FILE):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def area_of(state: dict) -> tuple:
    return AREAS[int(state.get("area_idx", 0)) % len(AREAS)]


def pick_job(state: dict, today: date, head: str, commits: list):
    """오늘 할 일: ("area", 영역) / ("diff", 커밋 목록) / None.  commits = 지난 리뷰 뒤 새 커밋 [(sha, 제목)], 오래된 것부터."""
    if today.weekday() == AREA_WEEKDAY:
        return ("area", area_of(state))
    if state.get("last_commit") and commits:
        return ("diff", commits[:MAX_COMMITS])
    return None


def build_prompt(kind: str, target, day: str) -> str:
    if kind == "area":
        key, title, doc, extra = target
        where = []
        if doc:
            where.append(f"기능 문서 .claude/rules/features/{doc} 를 읽고, 거기 나온 라우터·화면 JS·도움 모듈을 따라가며 읽는다")
        if extra:
            where.append(f"이 파일들을 본다: {extra}")
        body = f"이번 리뷰 범위는 '{title}' 영역 전체다. " + ". ".join(where) + "."
        return RULES + "\n\n" + body + "\n\n" + FORMAT.format(title=title, day=day)
    first, last = target[0][0], target[-1][0]
    lst = "\n".join(f"- {sha[:8]} {subj}" for sha, subj in target)
    body = (f"이번 리뷰 범위는 지난 리뷰 뒤 새로 커밋된 변경분이다 ({len(target)}개 커밋):\n{lst}\n"
            f"`{cb.GIT_RO} diff {first}~1 {last}` 로 바뀐 내용을 보고(크면 `{cb.GIT_RO} show <sha>` 로 하나씩), "
            "바뀐 코드가 기존 코드와 맞물리는 곳까지 읽어 이 변경이 새로 만든 문제만 찾는다.")
    return RULES + "\n\n" + body + "\n\n" + FORMAT.format(title=f"변경분 {len(target)}개 커밋", day=day)


def claude_args(prompt: str) -> list:
    return [cb.CLAUDE, "-p", prompt, "--output-format", "json", "--permission-mode", "dontAsk", *cb.TRUST_ARGS,
            "--allowedTools", *READ_TOOLS, "--disallowedTools", *DENY_TOOLS]


_LIMIT = re.compile(r"usage limit|rate limit|limit reached|hit your limit|5-hour limit|weekly limit|사용 한도|한도에", re.I)


def is_limited(s: dict) -> bool:
    """claude.ai 구독 사용 한도에 걸렸나 (그러면 오늘은 건너뛰고 상태를 그대로 둔다)."""
    return bool(s.get("error")) and bool(_LIMIT.search(s.get("text") or ""))


def headline(report: str) -> str:
    """보고서의 '요약:' 줄 (없으면 첫 줄)."""
    for line in (report or "").splitlines():
        if line.strip().startswith("요약"):
            return line.strip()
    return (report or "").strip().splitlines()[0] if (report or "").strip() else "(빈 보고서)"


def has_high(report: str) -> bool:
    return bool(re.search(r"^##\s*\d+\.\s*\[높음\]", report or "", re.M))


# ── 수요일 전체 리뷰: 사용량 판단 (시험 대상) ──────────────
FULL_SESSION_WAIT = 85         # 5시간 사용량이 이 % 이상이면 그 창이 초기화될 때까지 기다림
FULL_WEEK_STOP = 95            # 주간 사용량이 이 % 이상이면 멈춤
FULL_CUTOFF_MIN = 30           # 주간 초기화 이만큼 전에는 새 영역을 시작하지 않음 (초기화 뒤엔 다음 주 몫을 씀)
_MON = {m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}
_RESET = r"resets (\w{3}) (\d{1,2}),? (\d{1,2})(?::(\d{2}))?\s*(am|pm)"


def _reset_at(m, now: datetime):
    mon, day, hh, mm, ap = m.group(1)[:3].title(), int(m.group(2)), int(m.group(3)), int(m.group(4) or 0), m.group(5).lower()
    if mon not in _MON:
        return None
    hh = hh % 12 + (12 if ap == "pm" else 0)
    dt = datetime(now.year, _MON[mon], day, hh, mm)
    if (now - dt).days > 180:                  # 12월에 '1월 …' → 다음 해
        dt = dt.replace(year=now.year + 1)
    return dt


def parse_usage(text: str, now: datetime) -> dict:
    """`claude -p /usage` 결과 글 → {session, session_reset, week, week_reset} (% 는 int, 못 읽으면 None)."""
    out = {"session": None, "session_reset": None, "week": None, "week_reset": None}
    for line in (text or "").splitlines():
        key = "session" if line.strip().startswith("Current session") else \
              "week" if line.strip().startswith("Current week (all models)") else None
        if not key:
            continue
        m = re.search(r"(\d+)% used", line)
        if m:
            out[key] = int(m.group(1))
        r = re.search(_RESET, line, re.I)
        if r:
            out[key + "_reset"] = _reset_at(r, now)
    return out


def full_step(u: dict, now: datetime):
    """다음 영역을 해도 되나: "go" / ("wait", 다시 볼 때) / ("stop", 이유)."""
    if u.get("week") is None or not u.get("week_reset"):
        return ("stop", "사용량을 읽지 못함")
    cutoff = u["week_reset"] - timedelta(minutes=FULL_CUTOFF_MIN)
    if now >= cutoff:
        return ("stop", f"주간 한도 초기화({u['week_reset']:%m-%d %H:%M}) 직전")
    if u["week"] >= FULL_WEEK_STOP:
        return ("stop", f"주간 사용량 {u['week']}%")
    if (u.get("session") or 0) >= FULL_SESSION_WAIT:
        until = (u.get("session_reset") or now) + timedelta(minutes=2)
        if u.get("session_reset") and until < cutoff:
            return ("wait", until)
        return ("stop", f"5시간 사용량 {u['session']}%, 초기화 전에 마감")
    return "go"


# ── 실행 ─────────────────────────────────────────
def git(*args) -> str:
    return subprocess.run([*cb.git_cmd(), *args], capture_output=True, text=True, check=True).stdout.strip()


def new_commits(since: str) -> list:
    if not since:
        return []
    out = git("log", "--reverse", "--format=%H%x09%s", f"{since}..HEAD")
    return [tuple(line.split("\t", 1)) for line in out.splitlines() if "\t" in line]


def write_log(**kw):
    kw["at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(kw, ensure_ascii=False) + "\n")
    except OSError:
        pass


def run_claude(prompt: str) -> dict:
    p = subprocess.run(claude_args(prompt), cwd=ROOT, capture_output=True, text=True, timeout=JOB_TIMEOUT)
    return cb.summarize(p.stdout, p.returncode)


def read_usage() -> dict:
    """공식 `claude -p /usage` (토큰을 쓰지 않음) → parse_usage. 실패하면 모두 None."""
    try:
        p = subprocess.run([cb.CLAUDE, "-p", "/usage", "--output-format", "json", *cb.TRUST_ARGS], cwd=ROOT,
                           capture_output=True, text=True, timeout=120)
        return parse_usage(cb.summarize(p.stdout, p.returncode)["text"], datetime.now())
    except (OSError, subprocess.TimeoutExpired):
        return parse_usage("", datetime.now())


def run_lock():
    """리뷰는 한 번에 하나 (수요일 전체 리뷰가 도는 동안 03시 리뷰는 건너뜀). 잡으면 파일 객체, 못 잡으면 None."""
    os.makedirs(OUT_DIR, mode=0o700, exist_ok=True)
    f = open(os.path.join(OUT_DIR, "run.lock"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def slack_dm():
    bot, user = os.environ.get("SLACK_BOT_TOKEN", "").strip(), os.environ.get("SLACK_ALLOWED_USER", "").strip()
    if not (bot and user):
        return None, None
    from slack_sdk import WebClient
    web = WebClient(token=bot, timeout=30)
    return web, web.conversations_open(users=user)["channel"]["id"]


def slack_say(text: str, thread: str = None):
    try:
        web, ch = slack_dm()
        if web:
            return web.chat_postMessage(channel=ch, text=text, thread_ts=thread)["ts"]
    except Exception:                                       # noqa: BLE001
        pass
    return None


def slack_send(title: str, report: str, path: str, thread: str = None):
    web, ch = slack_dm()
    if not web:
        return "슬랙 설정 없음"
    mark = ":rotating_light: *높음 있음* · " if has_high(report) else ""
    head = f"*정기 코드 리뷰* — {title}\n{mark}{headline(report)}\n(확인 전 후보입니다. 고칠 항목은 번호로 알려 주세요.)"
    try:
        web.files_upload_v2(channel=ch, content=report, filename=os.path.basename(path), title=title,
                            initial_comment=head, thread_ts=thread)
    except Exception:                                       # noqa: BLE001  files:write 권한이 없을 때
        web.chat_postMessage(channel=ch, text=head, thread_ts=thread)
        for part in cb.chunks(report)[:cb.MAX_CHUNKS]:
            web.chat_postMessage(channel=ch, text=part, thread_ts=thread)
    return "보냄"


def review_one(kind: str, target, today: date, thread: str = None, tag: str = "") -> dict:
    """리뷰 하나 실행 → 보고서 저장·슬랙. {ok, limited, title, report, path, sec}."""
    title = target[1] if kind == "area" else f"변경분 {len(target)}개 커밋"
    t0 = time.time()
    try:
        s = run_claude(build_prompt(kind, target, today.isoformat()))
    except subprocess.TimeoutExpired:
        s = {"text": f"{JOB_TIMEOUT // 60}분 안에 끝나지 않음", "error": True, "cost": 0, "session": ""}
    sec = int(time.time() - t0)
    if is_limited(s):
        write_log(event="limited", kind=kind, title=title, sec=sec, text=s["text"][:300], tag=tag)
        return {"ok": False, "limited": True, "title": title, "sec": sec}
    os.makedirs(OUT_DIR, mode=0o700, exist_ok=True)
    key = target[0] if kind == "area" else "diff"
    path = os.path.join(OUT_DIR, f"{today.isoformat()}-{tag + '-' if tag else ''}{key}.md")
    report = s["text"] if not s.get("error") else f"# 코드 리뷰 실패 — {title}\n\n{s['text']}"
    with open(path, "w", encoding="utf-8") as f:
        f.write(report + "\n")
    try:
        sent = slack_send(title, report, path, thread)
    except Exception as e:                                  # noqa: BLE001
        sent = f"슬랙 실패 {type(e).__name__}: {e}"
    write_log(event="done", kind=kind, title=title, sec=sec, error=bool(s.get("error")), summary=headline(report),
              file=path, slack=sent, tag=tag, api_usd_est=s.get("cost", 0))
    return {"ok": not s.get("error"), "limited": False, "title": title, "report": report, "path": path, "sec": sec}


def remember(state: dict, today: date, kind: str, r: dict):
    state.setdefault("history", []).append({"day": today.isoformat(), "kind": kind, "title": r["title"],
                                            "summary": headline(r["report"]), "file": r["path"]})
    state["history"] = state["history"][-60:]


def full_review(dry_run: bool = False) -> int:
    """수요일 밤: 사용량을 보며 모든 영역을 차례로 (state.full_idx 부터, 못 다 하면 다음 주에 이어서)."""
    state, today = load_state(), date.today()
    u = read_usage()
    step = full_step(u, datetime.now())
    start = int(state.get("full_idx", 0)) % len(AREAS)
    info = f"5시간 {u['session']}% · 주간 {u['week']}% (주간 초기화 {u['week_reset']:%m-%d %H:%M})" if u["week_reset"] else "사용량 못 읽음"
    if dry_run:
        print(f"[full] {info} → {step}, 시작 영역 {AREAS[start][0]}")
        return 0
    if step != "go" and step[0] == "stop":
        write_log(event="full_skip", reason=step[1], usage=info)
        slack_say(f"*수요일 전체 코드 리뷰* — 시작 안 함: {step[1]} ({info})")
        return 0
    thread = slack_say(f"*수요일 전체 코드 리뷰* 시작 — {info}\n{AREAS[start][1]} 부터 차례로, 영역마다 사용량을 다시 봅니다. 결과는 이 스레드에.")
    done, failed, reason = [], [], "모든 영역 끝"
    for k in range(len(AREAS)):
        while True:
            step = full_step(read_usage(), datetime.now())
            if step == "go" or step[0] == "stop":
                break
            slack_say(f"5시간 사용량이 차서 {step[1]:%H:%M} 까지 기다립니다.", thread)
            time.sleep(max(60, (step[1] - datetime.now()).total_seconds()))
        if step != "go":
            reason = step[1]
            break
        i = (start + k) % len(AREAS)
        area = AREAS[i]
        r = review_one("area", area, today, thread, tag="full")
        if r["limited"]:
            reason = "사용 한도에 걸림"
            break
        if r["ok"]:
            if not failed:                  # 다음 주 시작 = 처음 실패한 영역 (실패가 없으면 마지막 성공 다음)
                state["full_idx"] = (i + 1) % len(AREAS)
            remember(state, today, "full", r)
            done.append(f"• {area[1]}: {headline(r['report'])}")
        else:                               # 다음 영역으로 — 예전에는 차례를 안 넘겨 같은 영역을 최대 14번 다시 돌렸음
            failed.append(area[1])
        save_state(state)
    u = read_usage()
    nxt = AREAS[int(state.get("full_idx", 0)) % len(AREAS)][1]
    summary = (f"*전체 리뷰 끝* — {len(done)}개 영역 ({reason})\n" + "\n".join(done) +
               (f"\n실패: {', '.join(failed)} (다음 전체 리뷰에서 다시)" if failed else "") +
               f"\n지금 사용량: 5시간 {u['session']}% · 주간 {u['week']}%\n다음 전체 리뷰는 '{nxt}' 부터.")
    slack_say(summary, thread)
    write_log(event="full_done", areas=len(done), reason=reason)
    print(summary)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="정기 코드 리뷰")
    ap.add_argument("--dry-run", action="store_true", help="무엇을 할지만 보여 줌")
    ap.add_argument("--area", choices=AREA_KEYS, help="이 영역을 지금 리뷰 (순서는 그대로)")
    ap.add_argument("--diff", action="store_true", help="오늘 요일과 상관없이 변경분 리뷰")
    ap.add_argument("--full", action="store_true", help="사용량을 보며 모든 영역 (수요일 밤 타이머)")
    a = ap.parse_args(argv)

    lock = None if a.dry_run else run_lock()
    if not a.dry_run and lock is None:
        write_log(event="busy", args=argv or sys.argv[1:])
        print("다른 리뷰가 도는 중 — 건너뜀")
        return 0
    if a.full:
        return full_review(a.dry_run)

    state, head, today = load_state(), git("rev-parse", "HEAD"), date.today()
    if not state.get("last_commit"):            # 처음: 지금까지는 본 것으로 치고 다음 커밋부터
        state["last_commit"] = head
        if not a.dry_run:
            save_state(state)
    commits = new_commits(state.get("last_commit", ""))
    if a.area:
        job = ("area", AREAS[AREA_KEYS.index(a.area)])
    elif a.diff:
        job = ("diff", commits[:MAX_COMMITS]) if commits else None
    else:
        job = pick_job(state, today, head, commits)
    if not job:
        print("할 일 없음 (새 커밋 없음)")
        return 0
    kind, target = job
    if a.dry_run:
        print(f"[{kind}] {target[1] if kind == 'area' else len(target)}\n\n{build_prompt(kind, target, today.isoformat())}")
        return 0
    r = review_one(kind, target, today)
    if r["limited"]:
        print("사용 한도 — 오늘은 건너뜀")
        return 0
    if r["ok"]:                                  # 성공했을 때만 다음으로 넘어감
        if kind == "area" and target[0] == area_of(state)[0]:   # 차례인 영역이면 (손으로 돌려도) 다음으로
            state["area_idx"] = (int(state.get("area_idx", 0)) + 1) % len(AREAS)
        if kind == "diff":
            state["last_commit"] = target[-1][0]
        remember(state, today, kind, r)
        save_state(state)
    print(f"{r['title']}: {headline(r['report'])} ({r['sec']}초)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
