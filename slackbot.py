"""테스트 VM 슬랙 봇 (기획서 12장 3단계) — Socket Mode.

포털이 슬랙으로 '나가는' 웹소켓 연결만 쓴다(들어오는 포트·공개 주소 필요 없음, 요청 서명 검증도 연결 자체가 대신함).
규칙은 모두 routers/testvm.py 의 request_vm·extend_vm·delete_vm 을 그대로 부른다 — 슬랙은 입구가 하나 더 생긴 것뿐.

  /testvm                 → 만들기 창(OS·크기·이름·메모)
  /testvm list            → 내 VM 목록 + [연장][삭제] 버튼 (나에게만 보임)
  /testvm extend 이름      → 연장
  /testvm delete 이름      → [삭제] 확인 버튼
  /testvm help

슬랙에서 만든 VM 은 요청자 DM 에 진행 메시지 하나를 올리고(test_vms.slack_channel·slack_ts), 상태가 바뀔 때마다
같은 메시지를 고친다(sync — app.py _testvm_loop 가 tick 다음에 부름). 비밀번호는 슬랙에 쓰지 않는다(포털 '비밀번호 보기').
슬랙 사용자 ↔ 포털 계정: users.slack_id, 없으면 슬랙 프로필 이메일 = 포털 이메일(승인된 계정)로 자동 연결.

토큰(봇 xoxb-, 앱 xapp-)은 testvm_settings 의 slack 칸에 secure_store 로 암호화 저장(관리자 설정 창에서 입력).
"""
import logging
import re
import threading
from datetime import date, datetime

from fastapi import HTTPException

import secure_store
from database import Engineer, SessionLocal, TestVM, User
from routers import testvm

log = logging.getLogger("slackbot")

STATUS = {"state": "꺼짐", "error": "", "since": ""}     # 관리자 설정 창에 보여 줌
_run = {"key": None, "client": None}
_lock = threading.Lock()
WEEK = "월화수목금토일"
EMOJI = {"만드는 중": "⏳", "사용 중": "✅", "실패": "❌", "삭제 중": "🗑️", "삭제됨": "🗑️"}
HELP = ("*테스트 VM 봇*\n"
        "• `/testvm` — 새 VM 만들기 (OS·크기·디스크·이름 고르는 창)\n"
        "• `/testvm list` — 내 VM 목록 · 연장 · 삭제\n"
        "• `/testvm extend 이름` — 기한 연장\n"
        "• `/testvm delete 이름` — 삭제 (확인 버튼)\n"
        "클러스터 세트(VM 2~3대 + 공유 디스크)는 포털에서 만들고, 슬랙에서는 목록·연장·삭제만 됩니다 (세트는 함께 연장·삭제).\n"
        "비밀번호는 슬랙에 보내지 않습니다 — 포털 '사내 테스트서버 → 테스트 VM' 에서 보기·접속하세요.")


def _set_status(state: str, error: str = ""):
    STATUS.update(state=state, error=error, since=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


def tokens(cfg: dict):
    s = cfg.get("slack") or {}
    try:
        return (secure_store.decrypt(s["bot_token"]) if s.get("bot_token") else "",
                secure_store.decrypt(s["app_token"]) if s.get("app_token") else "")
    except Exception:
        return "", ""


# ── 포털 계정 찾기 ─────────────────────────────────
def portal_user(db, web, slack_uid: str):
    """슬랙 사용자 → 승인된 포털 계정(User). 처음이면 슬랙 이메일로 찾아 slack_id 를 채운다."""
    u = db.query(User).filter(User.slack_id == slack_uid).first()
    if u:
        return u if u.approved else None
    try:
        email = ((web.users_info(user=slack_uid).get("user") or {}).get("profile") or {}).get("email") or ""
    except Exception as e:                      # noqa: BLE001 — users:read.email 권한이 없어도 수동 연결은 됨
        log.warning("users.info 실패: %s", e)
        email = ""
    if not email:
        return None
    cands = [u for u in db.query(User).filter(User.approved == True).all()  # noqa: E712
             if (u.email or "").strip().lower() == email.strip().lower() and not u.slack_id]
    if len(cands) != 1:
        return None
    cands[0].slack_id = slack_uid
    db.commit()
    return cands[0]


NOT_LINKED = ("포털 계정과 연결되지 않은 슬랙 사용자입니다. 포털 가입 이메일을 슬랙 이메일과 같게 하거나, "
              "포털 계정 메뉴 '내 정보 수정'의 *슬랙 멤버 ID* 칸에 본인 ID(슬랙 프로필 → ⋮ → 멤버 ID 복사)를 넣으세요.")


# ── 메시지 모양 ───────────────────────────────────
def _day(iso: str) -> str:
    try:
        d = date.fromisoformat(iso)
        return f"{d.month}/{d.day}({WEEK[d.weekday()]})"
    except (TypeError, ValueError):
        return iso or ""


def _portal(cfg: dict) -> str:
    return ((cfg.get("slack") or {}).get("portal_url") or "").rstrip("/")


def vm_text(tv: TestVM, cfg: dict) -> str:
    e = EMOJI.get(tv.status, "•")
    head = f"{e} *{tv.name}* — {tv.os_name} · {tv.size} · {testvm.disk_text(tv, cfg)}"
    if tv.group_id:
        head += f"\n세트 *{tv.group_name}* {tv.group_idx}번" + (f" · 클러스터 IP `{tv.vip}`" if tv.vip else "")
    if tv.status == "만드는 중":
        eta = "Windows 는 보통 3~10분" if tv.conn == "RDP" else "보통 1~3분"
        step = testvm.STEP_NAMES.get(tv.step or "", tv.step or "")
        return f"{head}\n만드는 중 · {step} ({eta}) · IP {tv.ip}"
    if tv.status == "사용 중":
        left = (date.fromisoformat(tv.expires_at) - date.today()).days if tv.expires_at else None
        dd = "" if left is None else (" · 오늘 기한" if left == 0 else f" · D-{left}" if left > 0 else f" · 기한 {-left}일 지남")
        return (f"{head}\n준비 완료 · IP `{tv.ip}` · 계정 `{tv.username}` · {tv.conn} 접속\n"
                f"기한 {_day(tv.expires_at)}{dd} (연장 {tv.extend_count or 0}/{cfg['extend_max']}) · 비밀번호는 포털에서")
    if tv.status == "실패":
        return f"{head}\n만들지 못했습니다 — {(tv.error or '')[:300]}\n(만들다 만 VM 은 정리했습니다. 다시 만들어 보세요)"
    if tv.status == "삭제 중":
        return f"{head}\n지우는 중…"
    return f"{head}\n삭제했습니다{' (' + tv.deleted_at[:16] + ')' if tv.deleted_at else ''}"


def vm_buttons(tv: TestVM, cfg: dict) -> list:
    out = []
    url = _portal(cfg)
    if url and tv.status in ("사용 중", "만드는 중"):
        out.append({"type": "button", "text": {"type": "plain_text", "text": "포털에서 접속·비밀번호"}, "url": url + "/#lab"})
    if tv.status == "사용 중" and (tv.extend_count or 0) < cfg["extend_max"]:
        out.append({"type": "button", "action_id": "tv_extend", "value": tv.id,
                    "text": {"type": "plain_text", "text": f"{cfg['extend_days']}일 연장"}})
    if tv.status in ("사용 중", "실패"):
        out.append(_delete_button(tv))
    return out


def _delete_button(tv: TestVM) -> dict:
    what = (f"세트 *{tv.group_name}* 의 VM 모두와 공유 디스크를 지울까요?\n세트는 함께 지워지며 되돌릴 수 없습니다." if tv.group_id
            else f"*{tv.name}* ({tv.ip}) 을(를) 지울까요?\nVM 과 디스크가 모두 지워지고 되돌릴 수 없습니다.")
    return {"type": "button", "action_id": "tv_delete", "value": tv.id, "style": "danger",
            "text": {"type": "plain_text", "text": "세트 삭제" if tv.group_id else "삭제"},
            "confirm": {"title": {"type": "plain_text", "text": "세트 삭제" if tv.group_id else "VM 삭제"},
                        "text": {"type": "mrkdwn", "text": what},
                        "confirm": {"type": "plain_text", "text": "삭제"}, "deny": {"type": "plain_text", "text": "취소"}}}


def vm_blocks(tv: TestVM, cfg: dict) -> list:
    b = [{"type": "section", "text": {"type": "mrkdwn", "text": vm_text(tv, cfg)}}]
    btn = vm_buttons(tv, cfg)
    if btn:
        b.append({"type": "actions", "block_id": f"vm-{tv.id}", "elements": btn})
    return b


def state_key(tv: TestVM) -> str:
    return "|".join([tv.status or "", tv.step or "", tv.expires_at or "", str(tv.extend_count or 0), (tv.error or "")[:40]])


def create_view(cfg: dict, quota: str) -> dict:
    oss = [o for o in cfg["os"] if o.get("enabled")]
    sizes = cfg["sizes"]
    opt = lambda text, value: {"text": {"type": "plain_text", "text": text[:75]}, "value": value}  # noqa: E731
    return {
        "type": "modal", "callback_id": "testvm_create",
        "title": {"type": "plain_text", "text": "테스트 VM 만들기"},
        "submit": {"type": "plain_text", "text": "만들기"}, "close": {"type": "plain_text", "text": "취소"},
        "blocks": [
            {"type": "input", "block_id": "os", "label": {"type": "plain_text", "text": "OS"},
             "element": {"type": "static_select", "action_id": "v", "initial_option": opt(f"{oss[0]['name']} ({oss[0]['conn']})", oss[0]["key"]),
                         "options": [opt(f"{o['name']} ({o['conn']})", o["key"]) for o in oss]}},
            {"type": "input", "block_id": "size", "label": {"type": "plain_text", "text": "크기"},
             "hint": {"type": "plain_text", "text": "Windows 는 medium 이상"},
             "element": {"type": "static_select", "action_id": "v", "initial_option": opt(_size_label(sizes[0]), sizes[0]["key"]),
                         "options": [opt(_size_label(s), s["key"]) for s in sizes]}},
            {"type": "input", "block_id": "name", "label": {"type": "plain_text", "text": "이름 (앞에 t- 가 붙음)"},
             "hint": {"type": "plain_text", "text": "영문 소문자·숫자·하이픈 20자 — 호스트 이름이 됩니다"},
             "element": {"type": "plain_text_input", "action_id": "v", "max_length": 22,
                         "placeholder": {"type": "plain_text", "text": "예: db-test"}}},
            {"type": "input", "block_id": "osdisk", "optional": True, "label": {"type": "plain_text", "text": "OS 디스크 (GB)"},
             "hint": {"type": "plain_text", "text": f"비우면 크기의 기본값 · 최대 {cfg['disks']['os_max_gb']}GB (Windows 는 60GB 이상)"},
             "element": {"type": "number_input", "action_id": "v", "is_decimal_allowed": False,
                         "min_value": "10", "max_value": str(cfg["disks"]["os_max_gb"])}},
            {"type": "input", "block_id": "data", "optional": True, "label": {"type": "plain_text", "text": "데이터 디스크 (GB, 쉼표로 여러 개)"},
             "hint": {"type": "plain_text", "text": f"예: 50,100 · {cfg['disks']['data_max_count']}개까지, 하나에 {cfg['disks']['data_max_gb']}GB, "
                                                    f"합계 {cfg['disks']['data_total_gb']}GB · 클러스터 세트(공유 디스크)는 포털에서"},
             "element": {"type": "plain_text_input", "action_id": "v", "max_length": 40,
                         "placeholder": {"type": "plain_text", "text": "비우면 없음"}}},
            {"type": "input", "block_id": "memo", "optional": True, "label": {"type": "plain_text", "text": "메모"},
             "element": {"type": "plain_text_input", "action_id": "v", "max_length": 300}},
            {"type": "context", "elements": [{"type": "mrkdwn", "text":
                f"IP·비밀번호는 자동 · 기한 {cfg['days']}일 (연장 {cfg['extend_days']}일 × {cfg['extend_max']}번) · {quota}"}]},
        ]}


def _size_label(s: dict) -> str:
    return f"{s['name']} · {s['cores']}코어 · {s['mem_gb']}GB · 디스크 {s['disk_gb']}GB"


def _quota(db, eng_id: str, cfg: dict) -> str:
    act = db.query(TestVM).filter(TestVM.status.in_(testvm.ACTIVE)).all()
    return f"내 VM {sum(1 for v in act if v.engineer_id == eng_id)}/{cfg['per_user']}대 · 전체 {len(act)}/{cfg['total']}대"


def list_blocks(db, eng_id: str, cfg: dict) -> list:
    rows = (db.query(TestVM).filter(TestVM.engineer_id == eng_id, TestVM.status != "삭제됨")
            .order_by(TestVM.created_at.desc()).all())
    head = {"type": "section", "text": {"type": "mrkdwn", "text": f"*내 테스트 VM* — {_quota(db, eng_id, cfg)}"}}
    if not rows:
        return [head, {"type": "section", "text": {"type": "mrkdwn", "text": "만든 VM 이 없습니다. `/testvm` 으로 만드세요."}}]
    out = [head]
    for tv in rows:
        out += [{"type": "divider"}] + vm_blocks(tv, cfg)
    return out[:50]


def _find(db, eng_id: str, name: str):
    name = (name or "").strip().lower()
    name = name if name.startswith("t-") else "t-" + name
    return (db.query(TestVM).filter(TestVM.engineer_id == eng_id, TestVM.name == name, TestVM.status != "삭제됨")
            .order_by(TestVM.created_at.desc()).first())


def _eph(text: str, blocks=None) -> dict:
    d = {"response_type": "ephemeral", "text": text}
    if blocks:
        d["blocks"] = blocks
    return d


# ── 슬랙 요청 처리 (가짜 web 으로 시험) ─────────────
def handle_command(db, web, p: dict):
    """/testvm … → 즉시 응답(ack) 본문. None = 빈 응답(창을 연 경우)."""
    cfg = testvm.load_settings(db)
    u = portal_user(db, web, p.get("user_id", ""))
    if not u:
        return _eph(NOT_LINKED)
    words = (p.get("text") or "").split()
    cmd = words[0].lower() if words else "create"
    arg = words[1] if len(words) > 1 else ""
    if cmd in ("help", "도움말", "?"):
        return _eph(HELP)
    if not testvm.configured(cfg):
        return _eph("테스트 VM 기능이 아직 설정되지 않았습니다 (포털 관리자 설정).")
    if cmd in ("create", "new", "만들기"):
        if not [o for o in cfg["os"] if o.get("enabled")]:
            return _eph("고를 수 있는 OS 가 없습니다 (포털 관리자 설정).")
        web.views_open(trigger_id=p["trigger_id"], view=create_view(cfg, _quota(db, u.engineer_id, cfg)))
        return None
    if cmd in ("list", "ls", "목록"):
        return _eph("내 테스트 VM", list_blocks(db, u.engineer_id, cfg))
    if cmd in ("extend", "연장", "delete", "rm", "삭제"):
        if not arg:
            return _eph(f"VM 이름을 같이 쓰세요 — 예: `/testvm {cmd} db-test`")
        tv = _find(db, u.engineer_id, arg)
        if not tv:
            return _eph(f"`{arg}` 이라는 내 VM 이 없습니다 — `/testvm list`")
        if cmd in ("extend", "연장"):
            try:
                testvm.extend_vm(db, tv)
            except HTTPException as e:
                return _eph(f"연장하지 못했습니다: {e.detail}")
            return _eph(f"✅ {tv.name} 을(를) {_day(tv.expires_at)} 까지 연장했습니다 (남은 연장 {cfg['extend_max'] - tv.extend_count}번)")
        return _eph(f"{tv.name} 삭제", [{"type": "section", "text": {"type": "mrkdwn", "text": vm_text(tv, cfg)}},
                                         {"type": "actions", "elements": [_delete_button(tv)]}])
    return _eph(f"모르는 명령입니다: `{cmd}`\n\n{HELP}")


def _vals(view: dict) -> dict:
    out = {}
    for bid, acts in ((view.get("state") or {}).get("values") or {}).items():
        v = acts.get("v") or {}
        out[bid] = (v.get("selected_option") or {}).get("value") if "selected_option" in v else (v.get("value") or "")
    return out


ERR_BLOCK = (("OS 디스크", "osdisk"), ("데이터 디스크", "data"), ("이름", "name"), ("크기", "size"), ("이상만", "size"), ("OS", "os"))


def handle_submit(db, web, p: dict):
    """만들기 창 제출 → None(창 닫힘) 또는 {"response_action": "errors", ...}."""
    u = portal_user(db, web, (p.get("user") or {}).get("id", ""))
    if not u:
        return {"response_action": "errors", "errors": {"name": "포털 계정과 연결되지 않은 슬랙 사용자입니다 (/testvm help)"}}
    v = _vals(p.get("view") or {})
    data = [x for x in re.split(r"[\s,]+", (v.get("data") or "").upper().replace("GB", "").replace("G", "")) if x]
    if any(not x.isdigit() for x in data):
        return {"response_action": "errors", "errors": {"data": "GB 숫자를 쉼표로 이어 쓰세요 (예: 50,100)"}}
    try:
        tv = testvm.request_vm(db, u.engineer_id, v.get("name", ""), v.get("os", ""), v.get("size", ""), v.get("memo", ""), "슬랙",
                               int(v.get("osdisk") or 0), [int(x) for x in data])
    except HTTPException as e:
        blk = next((b for w, b in ERR_BLOCK if w in str(e.detail)), "name")
        return {"response_action": "errors", "errors": {blk: str(e.detail)[:150]}}
    cfg = testvm.load_settings(db)
    try:
        r = web.chat_postMessage(channel=u.slack_id, text=vm_text(tv, cfg), blocks=vm_blocks(tv, cfg))
        tv.slack_channel, tv.slack_ts, tv.slack_state = r["channel"], r["ts"], state_key(tv)
        db.commit()
    except Exception as e:                      # noqa: BLE001 — 메시지가 실패해도 VM 은 만들어진다
        log.warning("진행 메시지 실패: %s", e)
    return None


def handle_action(db, web, p: dict):
    """버튼(연장·삭제) → 결과 글(요청자에게만). 진행 메시지는 sync 가 고친다."""
    u = portal_user(db, web, (p.get("user") or {}).get("id", ""))
    if not u:
        return NOT_LINKED
    out = []
    for a in p.get("actions") or []:
        tv = db.get(TestVM, a.get("value") or "")
        if not tv or tv.engineer_id != u.engineer_id:
            out.append("내 VM 이 아닙니다")
            continue
        try:
            if a.get("action_id") == "tv_extend":
                testvm.extend_vm(db, tv)
                out.append(f"✅ {tv.group_name + ' 세트' if tv.group_id else tv.name} — {_day(tv.expires_at)} 까지 연장했습니다")
            elif a.get("action_id") == "tv_delete":
                testvm.delete_vm(db, tv, "슬랙")
                out.append(f"🗑️ {tv.group_name + ' 세트 전체' if tv.group_id else tv.name} — 지우는 중입니다")
        except HTTPException as e:
            out.append(f"{tv.name}: {e.detail}")
            continue
        if not tv.slack_ts and p.get("channel", {}).get("id") and p.get("message", {}).get("ts") and p.get("container", {}).get("type") == "message" \
                and not p.get("container", {}).get("is_ephemeral"):
            tv.slack_channel, tv.slack_ts = p["channel"]["id"], p["message"]["ts"]
            db.commit()
    return "\n".join(out)


def sync(db, web) -> int:
    """슬랙에서 만든 VM 의 진행 메시지를 지금 상태로 고친다. 고친 수."""
    cfg = testvm.load_settings(db)
    n = 0
    for tv in db.query(TestVM).filter(TestVM.slack_ts != "", TestVM.slack_ts.isnot(None)).all():
        k = state_key(tv)
        if k == (tv.slack_state or ""):
            continue
        try:
            web.chat_update(channel=tv.slack_channel, ts=tv.slack_ts, text=vm_text(tv, cfg), blocks=vm_blocks(tv, cfg))
            if tv.status in ("사용 중", "실패") and (tv.slack_state or "").split("|")[0] == "만드는 중":
                # 다 됐을 때는 새 글로도 알려 핸드폰 알림이 뜨게(메시지 고치기는 알림이 안 옴)
                web.chat_postMessage(channel=tv.slack_channel, thread_ts=tv.slack_ts, reply_broadcast=False,
                                     text=f"{EMOJI[tv.status]} {tv.name} {'준비 완료 · IP ' + tv.ip if tv.status == '사용 중' else '만들기 실패'}")
        except Exception as e:                  # noqa: BLE001
            log.warning("진행 메시지 고치기 실패 %s: %s", tv.name, e)
        tv.slack_state = k
        if tv.status == "삭제됨":
            tv.slack_ts = ""                     # 끝 — 더 고치지 않음
        n += 1
    db.commit()
    return n


# ── 연결 (Socket Mode) ────────────────────────────
def _listener(client, req):
    from slack_sdk.socket_mode.response import SocketModeResponse
    import httpx
    db = SessionLocal()
    try:
        body = None
        if req.type == "slash_commands":
            body = handle_command(db, client.web_client, req.payload)
        elif req.type == "interactive" and req.payload.get("type") == "view_submission":
            body = handle_submit(db, client.web_client, req.payload)
        elif req.type == "interactive" and req.payload.get("type") == "block_actions":
            client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id))
            msg = handle_action(db, client.web_client, req.payload)
            if msg and req.payload.get("response_url"):
                httpx.post(req.payload["response_url"], json={"response_type": "ephemeral", "replace_original": False, "text": msg}, timeout=10)
            return
        client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id, payload=body) if body
                                         else SocketModeResponse(envelope_id=req.envelope_id))
    except Exception as e:                      # noqa: BLE001
        log.exception("슬랙 요청 처리 실패")
        try:
            client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id, payload=_eph(f"처리 중 오류: {type(e).__name__}")))
        except Exception:                       # noqa: BLE001
            pass
    finally:
        db.close()


def _stop():
    c = _run["client"]
    _run.update(client=None, key=None)
    if c:
        try:
            c.close()
        except Exception:                       # noqa: BLE001
            pass


def ensure_running():
    """설정에 맞게 연결을 켜고 끈다 (app.py 주기 작업이 30초마다 부름). 토큰이 바뀌면 다시 연결."""
    with _lock:
        db = SessionLocal()
        try:
            cfg = testvm.load_settings(db)
        finally:
            db.close()
        on = bool((cfg.get("slack") or {}).get("enabled"))
        bot, app = tokens(cfg)
        key = (on, bot, app)
        if not on or not bot or not app:
            if _run["client"]:
                _stop()
            if STATUS["state"] != "꺼짐":
                _set_status("꺼짐", "" if on is False else "토큰이 없습니다")
            return
        c = _run["client"]
        if key == _run["key"] and c and c.is_connected():
            if STATUS["state"] != "연결됨":
                _set_status("연결됨")
            return
        _stop()
        try:
            from slack_sdk import WebClient
            from slack_sdk.socket_mode import SocketModeClient
            web = WebClient(token=bot, timeout=15)
            me = web.auth_test()
            c = SocketModeClient(app_token=app, web_client=web, auto_reconnect_enabled=True)
            c.socket_mode_request_listeners.append(_listener)
            c.connect()
            _run.update(client=c, key=key)
            _set_status("연결됨", f"{me.get('team', '')} · @{me.get('user', '')}")
        except Exception as e:                  # noqa: BLE001
            _set_status("연결 실패", f"{type(e).__name__}: {str(e)[:200]}")


def sync_now():
    """주기 작업에서: 연결돼 있으면 진행 메시지 갱신."""
    c = _run["client"]
    if not c:
        return
    db = SessionLocal()
    try:
        sync(db, c.web_client)
    finally:
        db.close()


def check_token(bot: str) -> str:
    """관리자 '슬랙 시험': 봇 토큰으로 auth.test → '워크스페이스 · @봇이름'."""
    from slack_sdk import WebClient
    me = WebClient(token=bot, timeout=15).auth_test()
    return f"{me.get('team', '')} · @{me.get('user', '')}"


def clean_slack_id(v: str) -> str:
    v = (v or "").strip()
    if v and not re.fullmatch(r"[UW][A-Z0-9]{6,15}", v):
        raise ValueError("슬랙 멤버 ID 는 U 또는 W 로 시작하는 영문 대문자·숫자입니다 (슬랙 프로필 → ⋮ → 멤버 ID 복사)")
    return v
