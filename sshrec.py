"""테스트 VM SSH 작업 기록 (작업 분석 1단계) — 터미널 입출력을 시각과 함께 파일로 남기고, 명령 타임라인으로 다시 읽는다.

- 기록: routers/remote.py 의 ssh_ws 가 테스트 VM(test_vms.lab_server_id 로 등록된 서버) SSH 접속이면 늘 Recorder 를 붙인다.
  파일 = asciinema v2 형식(첫 줄 머리 JSON, 그다음 [초, "o"(출력)|"i"(입력)|"r"(창 크기), 글] 한 줄씩) —
  `asciinema play 파일` 로 그대로 다시 볼 수 있다. 위치 REC_DIR/YYYY-MM/<접속 기록 id>.cast, 세션당 MAX_BYTES 까지.
- 비밀번호: 화면 마지막 줄이 비밀번호 물음(sudo·su·passwd·ssh 등 'password:')인 동안 친 입력은 '*' 로 바꿔 저장한다
  (화면에 안 보이게 친 것만 가림 — 명령 줄에 직접 쓴 비밀번호는 그대로 남는다).
- 읽기: timeline() 이 pyte(터미널 흉내)로 화면을 다시 그려 Enter 를 누른 순간의 줄 = 친 명령으로 읽는다.
  줄 맨 앞 프롬프트는 입력을 시작한 순간 커서 앞 글로 알아낸다(셸 프롬프트·프로그램 물음·비밀번호 물음 구분).
  vi·top 같은 전체 화면 프로그램 안에서 누른 Enter 는 명령으로 치지 않는다.
- 2단계(작업 분석 — Claude)는 ssh_records.ask = '요청' 인 기록만 다룬다(SSH 창의 [개선·매뉴얼 요청] 버튼, 작업 기록 창의 [분석 요청]).
  포털은 queue_analysis 로 요청 파일만 놓고, 분석은 root 서비스(tools/ssh_analyze.py)가 한다 — 아래 '2단계' 참고.
"""
import codecs
import json
import os
import re
import time
from datetime import datetime, timedelta

import pyte

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REC_DIR = os.environ.get("SE_PORTAL_SSHREC_DIR") or os.path.join(BASE_DIR, "data", "ssh-records")
MAX_BYTES = 30 * 1024 * 1024        # 세션 하나의 기록 한도 (큰 파일을 cat 해도 디스크를 채우지 않게)
KEEP_DAYS = 365                     # 이보다 오래된 기록은 prune 이 지운다
OUT_HEAD, OUT_TAIL = 30, 10         # 타임라인 응답에 넣는 명령 결과 줄 수 (앞·뒤)
FULL_MSG = "\r\n[SE Portal: 기록 한도 30MB 를 넘어 여기부터는 기록하지 않음]\r\n"

PW_PROMPT = re.compile(r"(password|passphrase|passcode|pass phrase|암호|비밀번호)[^\n]{0,60}[:：]\s*$", re.I)
SHELL_PROMPT = re.compile(r"[\$#%>]\s?$")
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[PX^_][^\x1b]*\x1b\\|[()*+][0-9A-Za-z]|[@-Z\\-_=>78])")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]")
_ALT = re.compile(r"\x1b\[\?(?:1049|1047|47)([hl])")


def rel_path(log_id: str, started: str = "") -> str:
    """REC_DIR 기준 상대 경로 'YYYY-MM/<id>.cast'."""
    ym = (started or datetime.now().strftime("%Y-%m"))[:7]
    return f"{ym}/{log_id}.cast"


def abs_path(rel: str) -> str:
    p = os.path.normpath(os.path.join(REC_DIR, rel))
    if not p.startswith(os.path.normpath(REC_DIR) + os.sep):
        raise ValueError("기록 경로가 올바르지 않습니다")
    return p


class Recorder:
    """접속 하나의 기록. out/inp/resize 는 이벤트 루프에서 바로 부른다(한 줄씩 바로 써서 서비스가 죽어도 거기까지 남음)."""

    def __init__(self, path: str, cols: int, rows: int, title: str = ""):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.path = path
        self.f = open(path, "w", encoding="utf-8", buffering=1)
        self.t0 = time.monotonic()
        self.size = 0
        self.full = False
        self._dec = codecs.getincrementaldecoder("utf-8")("replace")
        self._tail = ""                 # 화면에 나온 마지막 글 (색 코드 뺀 것) — 비밀번호 물음 확인
        self._mask = False
        self._w({"version": 2, "width": cols, "height": rows, "timestamp": int(time.time()), "title": title})

    def _w(self, obj):
        if self.full or self.f.closed:
            return
        line = json.dumps(obj, ensure_ascii=False) + "\n"
        n = len(line.encode("utf-8"))
        if self.size + n > MAX_BYTES:
            self.full = True
            line = json.dumps([self._t(), "o", FULL_MSG], ensure_ascii=False) + "\n"
            n = len(line.encode("utf-8"))
        self.f.write(line)
        self.size += n

    def _t(self) -> float:
        return round(time.monotonic() - self.t0, 3)

    def out(self, data: bytes):
        s = self._dec.decode(data)
        if s:
            self._w([self._t(), "o", s])
            self._tail = (self._tail + _CTRL.sub("", _ANSI.sub("", s)))[-400:]

    def _asking(self) -> bool:
        last = self._tail.replace("\r\n", "\n").split("\n")[-1].split("\r")[-1]
        return bool(PW_PROMPT.search(last))

    def inp(self, data: bytes):
        out = []
        for ch in data.decode("utf-8", "replace"):
            if not self._mask and self._asking():
                self._mask = True
            if self._mask:
                if ch in "\r\n":
                    self._mask = False
                    self._tail += "\n"          # 같은 물음에 이어 친 다음 입력을 다시 가리지 않게
                    out.append(ch)
                else:
                    out.append("*")
            else:
                out.append(ch)
        if out:
            self._w([self._t(), "i", "".join(out)])

    def resize(self, cols: int, rows: int):
        self._w([self._t(), "r", f"{cols}x{rows}"])

    def close(self) -> int:
        if not self.f.closed:
            rest = self._dec.decode(b"", final=True)
            if rest:
                self._w([self._t(), "o", rest])
            self.f.close()
        return self.size


# ── 읽기 ───────────────────────────────────────────────────────
def read_events(path: str):
    """→ (머리 dict, [(초, 종류, 글)]). 끝이 잘린 줄(서비스가 쓰다 죽음)은 건너뛴다."""
    head, events = {}, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f):
            try:
                v = json.loads(line)
            except ValueError:
                continue
            if n == 0 and isinstance(v, dict):
                head = v
            elif isinstance(v, list) and len(v) == 3:
                events.append((float(v[0]), str(v[1]), str(v[2])))
    return head, events


def _plain(text: str) -> list:
    """출력 글 → 줄 목록 (색·제어 코드 빼고, \\r 로 덮어쓴 줄은 마지막 것만)."""
    text = _ANSI.sub("", text).replace("\r\n", "\n")
    lines = []
    for ln in text.split("\n"):
        parts = [p for p in ln.split("\r") if p]
        lines.append(_CTRL.sub("", parts[-1] if parts else "").rstrip())
    return lines


def _clip(lines: list) -> dict:
    if len(lines) <= OUT_HEAD + OUT_TAIL:
        return {"out": lines, "lines": len(lines), "cut": 0}
    return {"out": lines[:OUT_HEAD] + [f"… ({len(lines) - OUT_HEAD - OUT_TAIL}줄 생략) …"] + lines[-OUT_TAIL:],
            "lines": len(lines), "cut": len(lines) - OUT_HEAD - OUT_TAIL}


def timeline(path: str, full_output: bool = False) -> dict:
    """기록 → {head, items:[{t, dur, kind(cmd|answer|secret), prompt, cmd, out, lines, cut, full, intr}], end, truncated}.
    full_output=True 면 out 을 자르지 않는다(텍스트로 받기·2단계)."""
    head, events = read_events(path)
    cols, rows = int(head.get("width") or 120), int(head.get("height") or 32)
    screen = pyte.Screen(cols, rows)
    stream = pyte.Stream(screen)
    items, cur = [], None
    alt = False                         # 전체 화면 프로그램(vi·top 등) 안
    prompt, py0 = None, 0               # 이번 줄 입력을 시작할 때 커서 앞 글·그 줄 위치
    outbuf = []
    end = events[-1][0] if events else 0.0

    def finish(t_next):
        if cur is None:
            return
        lines = _plain("".join(outbuf))
        if lines and not lines[0].strip():
            lines = lines[1:]           # Enter 직후 줄바꿈
        if lines:
            lines = lines[:-1]          # 마지막 줄 = 다음 프롬프트
        while lines and not lines[-1].strip():
            lines.pop()
        cur.update({"out": lines, "lines": len(lines), "cut": 0} if full_output else _clip(lines))
        cur["dur"] = round(max(0.0, t_next - cur["t"]), 1)
        items.append(cur)

    for t, kind, data in events:
        if kind == "r":
            try:
                c, r = (int(x) for x in data.split("x"))
                screen.resize(r, c)
            except ValueError:
                pass
            continue
        if kind == "o":
            for m in _ALT.finditer(data):
                alt = m.group(1) == "h"
                if alt and cur is not None:
                    cur["full"] = True
            stream.feed(data)
            if cur is not None and not alt:
                outbuf.append(data)
            continue
        for ch in data:                 # 입력
            if ch == "\x03" and cur is not None and not alt:
                cur["intr"] = True
            if alt:
                continue
            if ch in "\r\n":
                y = screen.cursor.y
                if prompt is None:              # 아무것도 안 치고 Enter
                    prompt, py0 = screen.display[y][:screen.cursor.x], y
                if py0 <= y and y - py0 < 6:    # 긴 명령은 여러 줄에 걸침 (화면이 밀려 올라갔으면 지금 줄만)
                    line = "".join(screen.display[k].rstrip() if k == y else screen.display[k] for k in range(py0, y + 1))
                else:
                    line = screen.display[y].rstrip()
                p, pr = prompt, prompt.rstrip()          # 화면 줄은 끝 빈칸을 떼고 읽으므로 프롬프트도 뗀 것으로 비교
                text = (line[len(pr):] if pr and line.startswith(pr) else line).strip()
                if PW_PROMPT.search(p):
                    k, text = "secret", "(비밀번호 입력)"
                elif SHELL_PROMPT.search(p.rstrip()):
                    k = "cmd"
                else:
                    k = "answer"
                finish(t)
                cur, outbuf = None, []
                if text or k != "cmd":
                    cur = {"t": round(t, 1), "kind": k, "prompt": p.strip()[-60:], "cmd": text,
                           "full": False, "intr": False}
                prompt = None
            elif prompt is None:
                y = screen.cursor.y
                prompt, py0 = screen.display[y][:screen.cursor.x], y
    finish(end)
    return {"head": head, "items": items, "end": round(end, 1),
            "truncated": any(FULL_MSG.strip() in d for _, k, d in events[-3:] if k == "o")}


def as_text(path: str) -> str:
    """사람이 읽는 텍스트: 명령마다 '[시각] $ 명령' + 결과 전부."""
    tl = timeline(path, full_output=True)
    start = tl["head"].get("timestamp") or 0
    out = [f"# {tl['head'].get('title', '')}", ""]
    for it in tl["items"]:
        when = datetime.fromtimestamp(start + it["t"]).strftime("%H:%M:%S") if start else f"+{it['t']}s"
        mark = {"cmd": "$", "answer": ">", "secret": ">"}[it["kind"]]
        extra = " (전체 화면 프로그램)" if it["full"] else ""
        extra += " (Ctrl+C)" if it["intr"] else ""
        q = f"  [{it['prompt']}]" if it["kind"] != "cmd" and it["prompt"] else ""
        out.append(f"[{when}] {mark} {it['cmd']}{extra}{q}")
        out += ["    " + ln for ln in it["out"]]
    if tl["truncated"]:
        out.append(FULL_MSG.strip())
    return "\n".join(out) + "\n"


# ── 2단계: 작업 분석 (무엇을 했는지 판단) ───────────────────────────────────
# 포털(appuser)은 분석할 글(명령 타임라인)을 ANA_DIR/queue/<id>.json 에 놓기만 하고,
# root 서비스 se-portal-sshana(tools/ssh_analyze.py — 도구 없는 Claude Code)가 읽어 ANA_DIR/<id>.json 에 결과를 쓴다.
# 진행 표시: <id>.running(root 가 분석 중), status.json(root — 사용 한도로 멈춘 때 limited_until).
ANA_MAX_CHARS = 150_000             # Claude 에 보내는 글 한도 (넘으면 결과 줄을 줄여 맞춤)
_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def ana_dir() -> str:
    return os.path.join(REC_DIR, "analysis")


def _secs(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def transcript(path: str, head: str = "") -> str:
    """분석에 보낼 글: 명령마다 '#번호 [+경과] 표시 명령 (걸린 시간)' + 결과. 번호 = timeline items 순번(1부터, 화면 표의 #)."""
    items = timeline(path)["items"]

    def render(h, t):
        out = [head] if head else []
        for n, it in enumerate(items, 1):
            if it["kind"] == "cmd":
                line = f"#{n} [+{_secs(it['t'])}] $ {it['cmd']}"
            elif it["kind"] == "secret":
                line = f"#{n} [+{_secs(it['t'])}] (물음 \"{it['prompt']}\" 에 비밀번호 입력 — 가림)"
            else:
                line = f"#{n} [+{_secs(it['t'])}] (물음 \"{it['prompt']}\" 에 답) {it['cmd'] or '(Enter)'}"
            if it["dur"] >= 1:
                line += f"   ({_secs(it['dur'])} 걸림)"
            if it["full"]:
                line += "   [전체 화면 프로그램 — 안에서 한 일은 기록에서 읽지 못함]"
            if it["intr"]:
                line += "   [Ctrl+C 로 중단]"
            out.append(line)
            lines = it["out"]
            if h is not None and len(lines) > h + t:
                lines = lines[:h] + [f"… ({len(lines) - h - t}줄 생략) …"] + (lines[-t:] if t else [])
            out += ["    " + ln for ln in lines]
        return "\n".join(out)

    for h, t in ((None, 0), (12, 6), (4, 2), (1, 0), (0, 0)):   # 길면 결과를 점점 줄임 (명령은 모두 남김)
        text = render(h, t)
        if len(text) <= ANA_MAX_CHARS:
            return text
    return text[:ANA_MAX_CHARS] + "\n… (이후 생략 — 기록이 너무 김)"


def _atomic_write(path: str, data: dict):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


# mode → 그 모드에 필요한 앞 결과 키와 없을 때 안내 (tools/ssh_analyze.py MODES 와 같게)
_NEED = {"improve": ("data", "먼저 작업 분석이 끝나야 개선안을 만들 수 있습니다"),
         "plan": ("improve", "먼저 개선안이 있어야 확인 계획을 만들 수 있습니다"),
         "judge": ("plan", "확인 계획이 없습니다"),
         "manual": ("judge", "먼저 테스트 VM 확인이 끝나야 매뉴얼을 만들 수 있습니다")}


def queue_analysis(log_id: str, rec_path: str, meta: dict, mode: str = "all", extra: dict = None) -> str:
    """분석 요청 파일을 놓는다 → '' 또는 이유. 명령이 하나도 없으면 Claude 를 부르지 않고 바로 결과(빈 기록)를 씀.
    mode all = 처음부터(예전 결과·확인 진행을 지움) / improve·plan·judge = 그 단계부터 — 지금 결과를 지우지 않고 prev 로 같이 넣음.
    extra = 요청에 더 넣을 것(judge 의 run_text)."""
    if not _ID.match(log_id):
        return "잘못된 기록 번호"
    path = abs_path(rec_path)
    if not os.path.isfile(path):
        return "작업 기록 파일이 없습니다"
    q = os.path.join(ana_dir(), "queue")
    os.makedirs(q, exist_ok=True)
    res = os.path.join(ana_dir(), f"{log_id}.json")
    prev = None
    if mode in _NEED:
        prev = ana_state(log_id)["result"]
        key, why = _NEED[mode]
        if not (prev and prev.get("ok") and isinstance(prev.get(key), dict)):
            return why
    else:
        mode = "all"
        for p in (res, verify_path(log_id)):
            if os.path.exists(p):
                os.remove(p)                               # 다시 분석 = 예전 결과·확인 진행 지움
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    head = (f"서버: {meta.get('server', '')}  OS: {meta.get('os') or '알 수 없음'}  계정: {meta.get('username', '')}\n"
            f"접속: {meta.get('started', '')} ~ {meta.get('ended', '')}\n"
            "(비밀번호 입력은 가렸고, 긴 결과는 앞뒤만 남김. #번호 = 명령 순번)\n")
    if not timeline(path)["items"]:
        _atomic_write(res, {"ok": False, "at": now, "error": "기록된 명령이 없어 분석하지 않았습니다"})
        return ""
    text = transcript(path, head)
    req = {"log_id": log_id, "requested_at": now, "meta": meta, "text": text, "mode": mode, **(extra or {})}
    if prev:
        req["prev"] = prev
    _atomic_write(os.path.join(q, f"{log_id}.json"), req)
    return ""


def queue_for(db, r, mode: str = "all", extra: dict = None) -> str:
    """ssh_records 줄 하나의 분석 요청 (접속 기록·테스트 VM 에서 머리 정보를 채움)."""
    from database import LabAccessLog, TestVM
    log = db.get(LabAccessLog, r.log_id)
    vm = db.get(TestVM, r.vm_id) if r.vm_id else None
    meta = {"server": (log.server_name if log else "") or (vm.name if vm else ""), "os": vm.os_name if vm else "",
            "username": log.username if log else "", "started": r.started_at or "",
            # 접속 중에 요청하면([개선·매뉴얼 요청]) 끝난 시각 대신 요청 시각 — 거기까지의 기록을 분석
            "ended": (log.ended_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S") + " (접속 중 요청)") if log else ""}
    meta["os_key"] = vm.os_key if vm else ""
    meta["platform"] = (vm.platform or "proxmox") if vm else ""
    meta["verify_env"] = verify_env(vm) if vm else ""
    return queue_analysis(r.log_id, r.path, meta, mode, extra)


def _jl(v) -> list:
    try:
        x = json.loads(v) if v else []
        return x if isinstance(x, list) else []
    except (TypeError, ValueError):
        return []


def verify_env(vm) -> str:
    """4단계 확인용 VM 이 어떤 상태로 만들어지는지 (확인 계획·매뉴얼을 쓰는 Claude 에게 알림 — sshverify.start 와 같게)."""
    if (vm.platform or "proxmox") == "powervc":
        out = [f"AIX — {vm.os_name} 같은 이미지·크기(풀 {vm.pool or '-'})로 새로 만든 LPAR. 사용자는 root(sudo 없음), "
               "명령은 bash(없으면 ksh93)로 LANG=C 에서 실행. GNU 전용 옵션(grep -P, sed -i, date -d 등)·Linux 명령(systemctl, dnf, ip)은 없음."]
        sw = _jl(vm.software)
        out.append("원래 VM 과 같은 소프트웨어를 NIM 으로 설치해 둠: " + ", ".join(map(str, sw)) if sw else "추가 소프트웨어 없음(이미지 그대로).")
        data = _jl(vm.data_disks)
        out.append(f"데이터 디스크 {', '.join(f'{g}GB' for g in data)} 를 붙여 둠(hdisk 번호는 원래 VM 과 다를 수 있음 — lspv 로 찾을 것, VG 는 안 만듦)."
                   if data else "데이터 디스크 없음(rootvg 만).")
        if vm.group_id:
            out.append("원래 VM 은 클러스터 세트였지만 확인용 VM 은 한 대뿐이고 공유 디스크·다른 노드·클러스터 IP 가 없음.")
        return " ".join(out)
    return (f"Linux — {vm.os_name} 템플릿으로 새로 만든 VM(아무 것도 안 한 깨끗한 상태). 사용자 {vm.username}, 명령은 sudo -n 으로 root bash 에서 실행. "
            "같은 크기(OS 디스크 기본값)이고 데이터 디스크는 없음."
            + (" 원래 VM 은 클러스터 세트였지만 확인용 VM 은 한 대뿐이고 공유 디스크가 없음." if vm.group_id else ""))


def ana_state(log_id: str) -> dict:
    """{'state': ''|'대기'|'분석 중'|'완료'|'실패', 'step': 도는 단계('분석'|'개선안'), 'result': 결과 JSON|None, 'limited_until': ''}
    result 는 대기·분석 중에도 있으면 준다(개선안만 다시 만드는 동안 분석 결과를 계속 보여 줌)."""
    d = ana_dir()
    st = {"state": "", "step": "", "since": "", "result": None, "limited_until": ""}
    if not _ID.match(log_id or ""):
        return st
    try:
        with open(os.path.join(d, "status.json"), encoding="utf-8") as f:
            lu = json.load(f).get("limited_until") or ""
        if lu > datetime.now().strftime("%Y-%m-%d %H:%M:%S"):
            st["limited_until"] = lu
    except (OSError, ValueError, AttributeError):
        pass
    try:
        with open(os.path.join(d, f"{log_id}.json"), encoding="utf-8") as f:
            st["result"] = json.load(f)
        st["state"] = "완료" if st["result"].get("ok") else "실패"
    except (OSError, ValueError, AttributeError):
        st["result"] = None
    try:
        with open(os.path.join(d, f"{log_id}.running"), encoding="utf-8") as f:
            run = json.load(f)
        st["step"], st["since"] = str(run.get("step") or ""), str(run.get("since") or "")   # since = 그 단계 시작 시각
        st["state"] = "분석 중"
    except (OSError, ValueError, AttributeError):
        if os.path.exists(os.path.join(d, "queue", f"{log_id}.json")):
            st["state"] = "대기"
    return st


def verify_path(log_id: str) -> str:
    """4단계 진행 파일(포털 sshverify.py 가 씀 — root 는 안 건드림)."""
    return os.path.join(ana_dir(), f"{log_id}.verify.json")


def drop_analysis(log_id: str):
    if not _ID.match(log_id or ""):
        return
    for p in (os.path.join(ana_dir(), "queue", f"{log_id}.json"), os.path.join(ana_dir(), f"{log_id}.json"), verify_path(log_id),
              os.path.join(ana_dir(), f"{log_id}.notified")):
        try:
            os.remove(p)
        except OSError:
            pass


def prune(db, now: datetime = None) -> int:
    """KEEP_DAYS 보다 오래된 기록(파일·분석 결과·ssh_records 줄)을 지운다. 지운 개수."""
    from database import SshRecord
    cut = ((now or datetime.now()) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    n = 0
    for r in db.query(SshRecord).filter(SshRecord.started_at < cut).all():
        try:
            os.remove(abs_path(r.path))
        except (OSError, ValueError):
            pass
        drop_analysis(r.log_id)
        db.delete(r)
        n += 1
    db.commit()
    return n
