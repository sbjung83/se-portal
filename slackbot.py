"""테스트 VM 슬랙 봇 (기획서 12장 3단계) — Socket Mode.

포털이 슬랙으로 '나가는' 웹소켓 연결만 쓴다(들어오는 포트·공개 주소 필요 없음, 요청 서명 검증도 연결 자체가 대신함).
규칙은 모두 routers/testvm.py 의 request_vm·extend_vm·delete_vm 을 그대로 부른다 — 슬랙은 입구가 하나 더 생긴 것뿐.

  /testvm                 → 만들기 창(OS·크기·이름·VM 수·디스크·공유 디스크·메모) — VM 수 2~3 = 클러스터 세트(request_set)
  /testvm list            → 내 VM 목록 + [연장][VM 추가][삭제] 버튼 (나에게만 보임, 세트는 한 덩어리)
  /testvm extend 이름      → 연장
  /testvm add 세트이름      → 쓰던 세트에 VM 한 대 더(add_to_set — 공유 디스크·데이터 그대로)
  /testvm disk 세트이름 GB  → 쓰던 세트에 공유 디스크 하나 더(add_shared_disk — 켜진 채로, 세트 메시지 버튼은 크기 창)
  /testvm diskrm 세트이름 shared2 → 경고 + [삭제](확인 창) → remove_shared_disk (모든 VM 에서 떼고 지움, 데이터 영구 삭제)
  /testvm delete 이름      → [삭제] 확인 버튼
  /testvm help

슬랙에서 만든 VM 은 요청자 DM 에 진행 메시지 하나를 올리고(세트는 1번 VM 에 세트 메시지 하나 — set_text, 나중에 더한 VM 은 자기 메시지)(test_vms.slack_channel·slack_ts), 상태가 바뀔 때마다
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
import testvm_aix as aix

log = logging.getLogger("slackbot")

STATUS = {"state": "꺼짐", "error": "", "since": ""}     # 관리자 설정 창에 보여 줌
_run = {"key": None, "client": None}
_lock = threading.Lock()
WEEK = "월화수목금토일"
EMOJI = {"만드는 중": "⏳", "사용 중": "✅", "실패": "❌", "삭제 중": "🗑️", "삭제됨": "🗑️"}
HELP = ("*테스트 VM 봇*\n"
        "• `/testvm` — 새 VM 만들기 (OS·크기·디스크·이름 고르는 창)\n"
        "• `/testvm aix` — 새 AIX VM 만들기 (PowerVC · AIX 버전·스토리지 풀·VM 1~5대·디스크·NIM 소프트웨어)\n"
        "• `/testvm list` — 내 VM 목록 · 연장 · 삭제\n"
        "• `/testvm extend 이름` — 기한 연장\n"
        "• `/testvm add 세트이름` — 쓰던 클러스터 세트에 VM 한 대 더 (공유 디스크·데이터 그대로)\n"
        "• `/testvm disk 세트이름 GB` — 쓰던 세트에 공유 디스크 하나 더 (VM 을 끄지 않고 모두에 붙임)\n"
        "• `/testvm diskrm 세트이름 shared2` — 세트의 공유 디스크 삭제 (경고 확인 후, 데이터 복구 불가)\n"
        "• `/testvm delete 이름` — 삭제 (확인 버튼)\n"
        "클러스터 세트: 만들기 창에서 *VM 수* 2대 이상 + *공유 디스크*. 세트는 함께 연장·삭제됩니다 (AIX 세트는 VM·공유 디스크 나중 추가 없음).\n"
        "비밀번호는 슬랙에 보내지 않습니다 — 포털 '테스트 서버·VM → 테스트 VM' 에서 보기·접속하세요.")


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
    head = f"{e} *{tv.name}* — {tv.os_name} · {tv.size} · {testvm.disk_text(tv, cfg)}" + (_aix_extra(tv, cfg) if _is_aix(tv) else "")
    if tv.group_id:
        head += f"\n세트 *{tv.group_name}* {tv.group_idx}번" + (f" · 클러스터 IP `{tv.vip}`" if tv.vip else "")
    if tv.status == "만드는 중":
        eta = ("보통 5~15분 · 소프트웨어를 고르면 설치까지 더" if _is_aix(tv)
               else "Windows 는 보통 3~10분" if tv.conn == "RDP" else "보통 1~3분")
        step = testvm.STEP_NAMES.get(tv.step or "", tv.step or "")
        if tv.step == testvm.QUEUE:              # 앞 요청을 기다리는 중 — 이유(누구의 무엇, 몇 번째)
            return f"{head}\n⏳ {tv.error or '순서 대기'} · IP {tv.ip}"
        return f"{head}\n만드는 중 · {step} ({eta}) · IP {tv.ip}"
    if tv.status == "사용 중" and tv.stopped_at:
        return (f"{head}\n⏸️ 기한({_day(tv.expires_at)})이 지나 꺼 두었습니다 · *{_day(testvm.delete_day(tv))} {testvm.EXPIRE_HOUR}시 삭제*\n"
                + (f"연장하면 다시 켜집니다 (연장 {tv.extend_count or 0}/{cfg['extend_max']})" if (tv.extend_count or 0) < cfg["extend_max"]
                   else "연장 횟수를 다 써서 더 연장할 수 없습니다 — 필요한 자료는 옮겨 두세요"))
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


def _is_aix(tv: TestVM) -> bool:
    return (tv.platform or "") == aix.PLATFORM


def _aix_extra(tv: TestVM, cfg: dict) -> str:
    """AIX: 풀 · 소프트웨어 (메시지 머리 줄 뒤)."""
    sw = aix.software_names(cfg, tv)
    return f" · 풀 {tv.pool}" + (f" · {', '.join(sw)}" if sw else "")


def is_set_head(tv: TestVM) -> bool:
    """세트 메시지로 보여 줄 VM — 세트의 1번(나중에 더한 VM 은 자기 메시지)."""
    return bool(tv.group_id) and tv.group_idx == 1


def _group(db, head: TestVM) -> list:
    rows = testvm.members(db, head)
    live = [m for m in rows if m.status != "삭제됨"]
    return live or rows


def _set_state(rows: list) -> str:
    """세트 전체 상태 하나 (처음 만든 VM 기준 — 나중에 더한 VM 은 자기 메시지로 알림)."""
    st = {m.status for m in rows if not testvm._added_later(None, m)} or {m.status for m in rows}
    for s in ("만드는 중", "삭제 중", "실패", "사용 중"):
        if s in st:
            return s
    return "삭제됨"


def set_text(db, head: TestVM, cfg: dict) -> str:
    rows = _group(db, head)
    st = _set_state(rows)
    out = [f"{EMOJI.get(st, '•')} 클러스터 세트 *{head.group_name}* ({len([m for m in rows if m.status != '삭제됨']) or len(rows)}대) — "
           f"{head.os_name} · {head.size} · {testvm.disk_text(head, cfg)}" + (_aix_extra(head, cfg) if _is_aix(head) else "")]
    for m in rows:
        if m.status == "만드는 중" and m.step == testvm.QUEUE:
            info = f"⏳ {m.error or '순서 대기'} · IP {m.ip}"
        elif m.status == "만드는 중":
            info = f"만드는 중 · {testvm.STEP_NAMES.get(m.step or '', m.step or '')} · IP {m.ip}"
        elif m.status == "사용 중":
            info = f"`{m.ip}` · 계정 `{m.username}`"
        elif m.status == "실패":
            info = f"실패 — {(m.error or '')[:150]}"
        else:
            info = m.status
        out.append(f"{EMOJI.get(m.status, '•')} {m.name} {info}")
    if head.vip:
        out.append(f"클러스터 IP `{head.vip}` (VM 에는 설정하지 않음)")
    if st == "만드는 중":
        out.append("PowerVC 배포 → 부팅 → 디스크 · 보통 세트 전체 10~20분 (소프트웨어 설치는 더)" if _is_aix(head)
                   else "한 대씩 켭니다 · 보통 세트 전체 2~4분")
    elif st == "사용 중":
        left = (date.fromisoformat(head.expires_at) - date.today()).days if head.expires_at else None
        dd = "" if left is None else (" · 오늘 기한" if left == 0 else f" · D-{left}" if left > 0 else f" · 기한 {-left}일 지남")
        where = (f"디스크 `{head.disk_map}` (공유는 reserve_policy=no_reserve)" if _is_aix(head) and head.disk_map
                 else "공유 디스크는 VM 안 `/dev/disk/by-id/scsi-SQEMU_QEMU_HARDDISK_shared1` …")
        out.append(f"{where} · "
                   f"기한 {_day(head.expires_at)}{dd} (연장 {head.extend_count or 0}/{cfg['extend_max']}) · 비밀번호는 포털에서")
    elif st == "실패":
        out.append("세트를 만들지 못해 만든 VM 을 모두 정리했습니다. 다시 만들어 보세요")
    elif st == "삭제됨":
        out.append("세트를 모두 삭제했습니다 (공유 디스크 포함)")
    return "\n".join(out)


def set_buttons(db, head: TestVM, cfg: dict) -> list:
    rows = _group(db, head)
    st, out, url = _set_state(rows), [], _portal(cfg)
    if url and st in ("사용 중", "만드는 중"):
        out.append({"type": "button", "text": {"type": "plain_text", "text": "포털에서 접속·비밀번호"}, "url": url + "/#lab"})
    if st == "사용 중" and all(m.status == "사용 중" for m in rows):
        if (head.extend_count or 0) < cfg["extend_max"]:
            out.append({"type": "button", "action_id": "tv_extend", "value": head.id,
                        "text": {"type": "plain_text", "text": f"{cfg['extend_days']}일 연장"}})
        if not _is_aix(head) and len(rows) < int(cfg["disks"]["set_max"]):      # AIX 세트는 나중 추가 없음
            out.append(_add_button(head, rows))
        sh = [g for g in testvm.gb_list(head.shared_disks) if g]
        if not _is_aix(head) and len(sh) < int(cfg["disks"]["shared_max_count"]) and sum(sh) < int(cfg["disks"]["shared_total_gb"]):
            out.append({"type": "button", "action_id": "tv_disk", "value": head.id,
                        "text": {"type": "plain_text", "text": "공유 디스크 추가"}})
    if st in ("사용 중", "실패") and not any(m.status == "만드는 중" for m in rows):
        out.append(_delete_button(head))
    return out


def _add_button(head: TestVM, rows: list) -> dict:
    nxt = f"{head.group_name}-{max(m.group_idx or 0 for m in rows) + 1}"
    return {"type": "button", "action_id": "tv_add", "value": head.id, "text": {"type": "plain_text", "text": "VM 추가"},
            "confirm": {"title": {"type": "plain_text", "text": "세트에 VM 추가"},
                        "text": {"type": "mrkdwn", "text":
                                 f"세트 *{head.group_name}* 에 *{nxt}* 를 추가할까요?\n"
                                 "• OS·크기·데이터 디스크·기한은 세트와 같게\n"
                                 "• 공유 디스크는 지금 쓰는 것을 그대로 붙임 — 데이터 그대로\n"
                                 "• 새 VM 에서 공유 디스크에 mkfs·pvcreate 금지, 클러스터에 넣은 뒤 마운트 (GFS2 는 기존 노드에서 `gfs2_jadd`)\n"
                                 "• 새 VM 이 실패하면 그 VM 만 정리"},
                        "confirm": {"type": "plain_text", "text": "추가"}, "deny": {"type": "plain_text", "text": "취소"}}}


def disk_view(head: TestVM, cfg: dict) -> dict:
    d, sh = cfg["disks"], testvm.gb_list(head.shared_disks)
    top = min(int(d["shared_max_gb"]), int(d["shared_total_gb"]) - sum(sh))   # 0 = 지운 디스크라 합계에 안 들어감
    now = " · ".join(f"shared{i} {g}GB" for i, g in enumerate(sh, 1) if g)
    return {"type": "modal", "callback_id": "testvm_disk", "private_metadata": head.id,
            "title": {"type": "plain_text", "text": "공유 디스크 추가"},
            "submit": {"type": "plain_text", "text": "추가"}, "close": {"type": "plain_text", "text": "취소"},
            "blocks": [
                {"type": "section", "text": {"type": "mrkdwn", "text": f"세트 *{head.group_name}* · 지금 {now}"}},
                {"type": "input", "block_id": "gb", "label": {"type": "plain_text", "text": "크기 (GB)"},
                 "hint": {"type": "plain_text", "text": f"1~{top}GB · VM 안 이름 /dev/disk/by-id/scsi-SQEMU_QEMU_HARDDISK_shared{len(sh) + 1}"},
                 "element": {"type": "number_input", "action_id": "v", "is_decimal_allowed": False, "min_value": "1", "max_value": str(max(1, top))}},
                {"type": "context", "elements": [{"type": "mrkdwn", "text":
                    "VM 을 끄지 않고 세트의 모든 VM 에 같은 디스크로 붙입니다. 기존 디스크·데이터는 그대로, 떼어 내기는 없음(세트 삭제 때 함께 지워짐)."}]},
            ]}


def diskrm_blocks(head: TestVM, no: int, gb: int, names: list) -> list:
    warn = (f"⚠️ *공유 디스크 shared{no} ({gb}GB) 삭제* — 세트 *{head.group_name}*\n"
            f"• {', '.join(names)} 모두에서 떼고 디스크를 지웁니다\n"
            "• *데이터는 영구 삭제되며 되돌릴 수 없습니다*\n"
            "• VM 안에서 아직 쓰고 있으면(마운트·클러스터 자원·LVM VG·SBD 장치) 서비스·클러스터가 깨질 수 있습니다 — 먼저 풀어 두세요\n"
            "• 남은 공유 디스크의 이름(…_shared 번호)은 바뀌지 않습니다")
    btn = {"type": "button", "action_id": "tv_diskrm", "value": f"{head.id}|{no}", "style": "danger",
           "text": {"type": "plain_text", "text": f"shared{no} 삭제"},
           "confirm": {"title": {"type": "plain_text", "text": "공유 디스크 삭제"},
                       "text": {"type": "mrkdwn", "text": f"정말 *shared{no} ({gb}GB)* 를 지울까요? 데이터는 되돌릴 수 없습니다."},
                       "confirm": {"type": "plain_text", "text": "삭제"}, "deny": {"type": "plain_text", "text": "취소"}}}
    return [{"type": "section", "text": {"type": "mrkdwn", "text": warn}}, {"type": "actions", "elements": [btn]}]


def disk_add(db, web, u, tv: TestVM, gb) -> str:
    """공유 디스크 추가 (명령·창 공통) → 결과 글."""
    try:
        r = testvm.add_shared_disk(db, tv, gb, "슬랙")
    except HTTPException as e:
        return f"공유 디스크를 추가하지 못했습니다: {e.detail}"
    return f"💽 세트 {tv.group_name} — {r['serial']} ({r['gb']}GB) 를 {', '.join(r['vms'])} 에 붙였습니다 (켜진 채로)"


def msg_text(db, tv: TestVM, cfg: dict) -> str:
    return set_text(db, tv, cfg) if is_set_head(tv) else vm_text(tv, cfg)


def msg_blocks(db, tv: TestVM, cfg: dict) -> list:
    if not is_set_head(tv):
        return vm_blocks(tv, cfg)
    b = [{"type": "section", "text": {"type": "mrkdwn", "text": set_text(db, tv, cfg)}}]
    btn = set_buttons(db, tv, cfg)
    if btn:
        b.append({"type": "actions", "block_id": f"set-{tv.id}", "elements": btn})
    return b


def msg_key(db, tv: TestVM) -> str:
    if not is_set_head(tv):
        return state_key(tv)
    rows = _group(db, tv)
    return _set_state(rows) + "#" + "#".join(f"{m.name}:{state_key(m)}" for m in rows) + "#disk:" + (tv.shared_disks or "")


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
    return "|".join([tv.status or "", tv.step or "", tv.expires_at or "", str(tv.extend_count or 0), (tv.error or "")[:40],
                     "off" if tv.stopped_at else ""])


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
            {"type": "input", "block_id": "count", "label": {"type": "plain_text", "text": "VM 수"},
             "hint": {"type": "plain_text", "text": "2·3대 = 클러스터 세트 (Linux 만, 이름 18자) — t-이름-1, t-이름-2 … 와 모두에 붙는 공유 디스크"},
             "element": {"type": "static_select", "action_id": "v", "initial_option": opt("1대 (단독 VM)", "1"),
                         "options": [opt("1대 (단독 VM)", "1")] + [opt(f"{n}대 클러스터 세트", str(n)) for n in
                                     range(int(cfg["disks"]["set_min"]), int(cfg["disks"]["set_max"]) + 1)]}},
            {"type": "input", "block_id": "osdisk", "optional": True, "label": {"type": "plain_text", "text": "OS 디스크 (GB)"},
             "hint": {"type": "plain_text", "text": f"비우면 크기의 기본값 · 최대 {cfg['disks']['os_max_gb']}GB (Windows 는 60GB 이상)"},
             "element": {"type": "number_input", "action_id": "v", "is_decimal_allowed": False,
                         "min_value": "10", "max_value": str(cfg["disks"]["os_max_gb"])}},
            {"type": "input", "block_id": "data", "optional": True, "label": {"type": "plain_text", "text": "데이터 디스크 (GB, 쉼표로 여러 개)"},
             "hint": {"type": "plain_text", "text": f"예: 50,100 · {cfg['disks']['data_max_count']}개까지, 하나에 {cfg['disks']['data_max_gb']}GB, "
                                                    f"합계 {cfg['disks']['data_total_gb']}GB · 세트는 VM 마다 따로"},
             "element": {"type": "plain_text_input", "action_id": "v", "max_length": 40,
                         "placeholder": {"type": "plain_text", "text": "비우면 없음"}}},
            {"type": "input", "block_id": "shared", "optional": True, "label": {"type": "plain_text", "text": "공유 디스크 (GB, 쉼표로 여러 개) — 세트만"},
             "hint": {"type": "plain_text", "text": f"예: 1,50 · {cfg['disks']['shared_max_count']}개까지, 하나에 {cfg['disks']['shared_max_gb']}GB, "
                                                    f"합계 {cfg['disks']['shared_total_gb']}GB · 세트의 모든 VM 에 같은 디스크로 붙음"},
             "element": {"type": "plain_text_input", "action_id": "v", "max_length": 40,
                         "placeholder": {"type": "plain_text", "text": "VM 수 2대 이상일 때 1개 이상"}}},
            {"type": "input", "block_id": "vip", "optional": True, "label": {"type": "plain_text", "text": "클러스터 IP"},
             "element": {"type": "checkboxes", "action_id": "v", "options": [
                 {"text": {"type": "plain_text", "text": "가상 IP 1개 더 잡아 두기 (세트만, VM 에는 설정 안 함)"}, "value": "1"}]}},
            {"type": "input", "block_id": "memo", "optional": True, "label": {"type": "plain_text", "text": "메모"},
             "element": {"type": "plain_text_input", "action_id": "v", "max_length": 300}},
            {"type": "context", "elements": [{"type": "mrkdwn", "text":
                f"IP·비밀번호는 자동 · 기한 {cfg['days']}일 (연장 {cfg['extend_days']}일 × {cfg['extend_max']}번) · {quota}"}]},
        ]}


def aix_view(cfg: dict, quota: str) -> dict:
    """/testvm aix — AIX VM 만들기 창 (규칙은 testvm_aix.request, 풀에 이미지가 없으면 그 칸에 오류)."""
    o = aix.options(cfg)
    d = o["disks"]
    opt = lambda text, value: {"text": {"type": "plain_text", "text": text[:75]}, "value": value}  # noqa: E731
    imgs = [i for i in o["images"] if i["pools"]]
    pools = {x["key"]: x["name"] for x in o["pools"]}
    sizes = o["sizes"]
    sz0 = next((z for z in sizes if z["key"] == "small"), sizes[0])
    sel = lambda bid, label, items, first, hint="": dict(  # noqa: E731
        {"type": "input", "block_id": bid, "label": {"type": "plain_text", "text": label},
         "element": {"type": "static_select", "action_id": "v", "initial_option": first, "options": items}},
        **({"hint": {"type": "plain_text", "text": hint}} if hint else {}))
    img_opts = [opt(i["name"], i["key"]) for i in imgs]
    pool_keys = [k for k in pools if any(k in i["pools"] for i in imgs)]
    pool_opts = [opt(pools[k], k) for k in pool_keys]
    cnt_opts = [opt("1대 (단독 VM)", "1")] + [opt(f"{n}대 세트 (클러스터 시험)", str(n)) for n in range(2, int(o["set_max"]) + 1)]
    ready = [x for x in o["software"] if x["ready"]]
    blocks = [
        sel("image", "AIX 이미지 (버전)", img_opts, img_opts[0]),
        sel("pool", "스토리지 풀", pool_opts, pool_opts[0],
            " · ".join(f"{i['name']}: {', '.join(pools[k] for k in i['pools'])}" for i in imgs)[:150]),
        sel("size", "크기", [opt(f"{z['name']} · {z['cores']}코어 · {z['mem_gb']}GB", z["key"]) for z in sizes],
            opt(f"{sz0['name']} · {sz0['cores']}코어 · {sz0['mem_gb']}GB", sz0["key"])),
        {"type": "input", "block_id": "name", "label": {"type": "plain_text", "text": "이름 (앞에 t- 가 붙음)"},
         "hint": {"type": "plain_text", "text": "영문 소문자·숫자·하이픈 — 호스트 이름이 됩니다 (세트는 18자, t-이름-1 …)"},
         "element": {"type": "plain_text_input", "action_id": "v", "max_length": 22,
                     "placeholder": {"type": "plain_text", "text": "예: ha-test"}}},
        sel("count", "VM 수", cnt_opts, cnt_opts[0], "2대 이상 = 세트 — 모든 VM 에 붙는 공유 디스크·클러스터 서비스 IP 를 쓸 수 있음"),
        {"type": "input", "block_id": "data", "optional": True, "label": {"type": "plain_text", "text": "데이터 디스크 (GB, 쉼표로 여러 개)"},
         "hint": {"type": "plain_text", "text": f"예: 20,50 · VM 마다 따로 · {d['data_max_count']}개까지, 하나에 {d['data_max_gb']}GB, 합계 {d['data_total_gb']}GB"},
         "element": {"type": "plain_text_input", "action_id": "v", "max_length": 40, "placeholder": {"type": "plain_text", "text": "비우면 없음"}}},
        {"type": "input", "block_id": "shared", "optional": True, "label": {"type": "plain_text", "text": "공유 디스크 (GB, 쉼표로 여러 개) — 세트만"},
         "hint": {"type": "plain_text", "text": f"예: 1,10 · 세트의 모든 VM 에 붙음(no_reserve) · {d['shared_max_count']}개까지, 하나에 {d['shared_max_gb']}GB, 합계 {d['shared_total_gb']}GB"},
         "element": {"type": "plain_text_input", "action_id": "v", "max_length": 40, "placeholder": {"type": "plain_text", "text": "VM 수 2대 이상일 때"}}},
        {"type": "input", "block_id": "vip", "optional": True, "label": {"type": "plain_text", "text": "클러스터 서비스 IP"},
         "element": {"type": "checkboxes", "action_id": "v", "options": [
             {"text": {"type": "plain_text", "text": "IP 1개 더 잡아 두기 (세트만 — PowerHA 서비스 IP 등, VM 에는 설정 안 함)"}, "value": "1"}]}},
    ]
    if ready:
        blocks.append({"type": "input", "block_id": "sw", "optional": True, "label": {"type": "plain_text", "text": "설치할 소프트웨어 (NIM)"}, "hint": {"type": "plain_text", "text": "괄호 = 설치되는 AIX 버전 — 고른 이미지에 맞는 것만, 제품마다 버전 하나"},
                       "element": {"type": "checkboxes", "action_id": "v", "options": [
                           {"text": {"type": "plain_text", "text": (x["name"] + (f" (AIX {'·'.join(x['aix'])})" if x["aix"] else ""))[:75]},
                            "value": x["key"]} for x in ready]}})
    blocks += [
        {"type": "input", "block_id": "memo", "optional": True, "label": {"type": "plain_text", "text": "메모"},
         "element": {"type": "plain_text_input", "action_id": "v", "max_length": 300}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text":
            f"IP·root 비밀번호는 자동 · 기한 {cfg['days']}일 (연장 {cfg['extend_days']}일 × {cfg['extend_max']}번) · {quota}"}]}]
    return {"type": "modal", "callback_id": "testvm_aix", "title": {"type": "plain_text", "text": "AIX VM 만들기"},
            "submit": {"type": "plain_text", "text": "만들기"}, "close": {"type": "plain_text", "text": "취소"}, "blocks": blocks}


def _lim(n: int, lim: int) -> str:
    """'2/4대', 한도 0(무제한)이면 '2대'."""
    return f"{n}/{lim}대" if lim else f"{n}대"


def _aix_quota(db, eng_id: str, cfg: dict) -> str:
    act = [v for v in db.query(TestVM).filter(TestVM.status.in_(testvm.ACTIVE)).all() if _is_aix(v)]
    p = cfg["powervc"]
    return f"내 AIX VM {_lim(sum(1 for v in act if v.engineer_id == eng_id), p['per_user'])} · 전체 {_lim(len(act), p['total'])}"


def _size_label(s: dict) -> str:
    return f"{s['name']} · {s['cores']}코어 · {s['mem_gb']}GB · 디스크 {s['disk_gb']}GB"


def _quota(db, eng_id: str, cfg: dict) -> str:
    act = [v for v in db.query(TestVM).filter(TestVM.status.in_(testvm.ACTIVE)).all() if not _is_aix(v)]
    return f"내 VM {_lim(sum(1 for v in act if v.engineer_id == eng_id), cfg['per_user'])} · 전체 {_lim(len(act), cfg['total'])}"


def list_blocks(db, eng_id: str, cfg: dict) -> list:
    rows = (db.query(TestVM).filter(TestVM.engineer_id == eng_id, TestVM.status != "삭제됨")
            .order_by(TestVM.created_at.desc()).all())
    q = _quota(db, eng_id, cfg) + (f" · {_aix_quota(db, eng_id, cfg)}" if aix.configured(cfg) else "")
    head = {"type": "section", "text": {"type": "mrkdwn", "text": f"*내 테스트 VM* — {q}"}}
    if not rows:
        return [head, {"type": "section", "text": {"type": "mrkdwn", "text": "만든 VM 이 없습니다. `/testvm` 으로 만드세요."}}]
    out = [head]
    for tv in rows:
        if tv.group_id and not is_set_head(tv):
            continue                             # 세트는 1번 VM 자리에 한 덩어리로
        out += [{"type": "divider"}] + msg_blocks(db, tv, cfg)
    return out[:50]


def _find(db, eng_id: str, name: str):
    name = (name or "").strip().lower()
    name = name if name.startswith("t-") else "t-" + name
    return (db.query(TestVM).filter(TestVM.engineer_id == eng_id, TestVM.name == name, TestVM.status != "삭제됨")
            .order_by(TestVM.created_at.desc()).first())


def _find_set(db, eng_id: str, name: str):
    """세트 이름(t-ha-test) 또는 세트 VM 이름(t-ha-test-2) → 그 세트의 1번 VM."""
    name = (name or "").strip().lower()
    name = name if name.startswith("t-") else "t-" + name
    q = db.query(TestVM).filter(TestVM.engineer_id == eng_id, TestVM.status != "삭제됨", TestVM.group_id != "", TestVM.group_id.isnot(None))
    tv = q.filter((TestVM.group_name == name) | (TestVM.name == name)).order_by(TestVM.created_at.desc()).first()
    if not tv:
        return None
    return next((m for m in testvm.members(db, tv) if m.group_idx == 1), tv)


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
    if cmd in ("aix", "에익스"):
        if not aix.configured(cfg):
            return _eph("AIX 테스트 VM 기능이 아직 설정되지 않았습니다 (포털 관리자 설정).")
        if not any(i["pools"] for i in aix.options(cfg)["images"]):
            return _eph("고를 수 있는 AIX 이미지가 없습니다 (포털 관리자 설정).")
        web.views_open(trigger_id=p["trigger_id"], view=aix_view(cfg, _aix_quota(db, u.engineer_id, cfg)))
        return None
    if not testvm.configured(cfg) and not (aix.configured(cfg) and cmd not in ("create", "new", "만들기")):
        return _eph("테스트 VM 기능이 아직 설정되지 않았습니다 (포털 관리자 설정).")
    if cmd in ("create", "new", "만들기"):
        if not [o for o in cfg["os"] if o.get("enabled")]:
            return _eph("고를 수 있는 OS 가 없습니다 (포털 관리자 설정).")
        web.views_open(trigger_id=p["trigger_id"], view=create_view(cfg, _quota(db, u.engineer_id, cfg)))
        return None
    if cmd in ("list", "ls", "목록"):
        return _eph("내 테스트 VM", list_blocks(db, u.engineer_id, cfg))
    if cmd in ("add", "추가"):
        if not arg:
            return _eph("세트 이름을 같이 쓰세요 — 예: `/testvm add ha-test`")
        tv = _find_set(db, u.engineer_id, arg)
        if not tv:
            return _eph(f"`{arg}` 이라는 내 클러스터 세트가 없습니다 — `/testvm list`")
        return _eph(add_vm(db, web, u, tv))
    if cmd in ("disk", "디스크"):
        gb = words[2] if len(words) > 2 else ""
        if not arg or not gb.upper().rstrip("GB").isdigit():
            return _eph("세트 이름과 크기(GB)를 같이 쓰세요 — 예: `/testvm disk ha-test 50`")
        tv = _find_set(db, u.engineer_id, arg)
        if not tv:
            return _eph(f"`{arg}` 이라는 내 클러스터 세트가 없습니다 — `/testvm list`")
        return _eph(disk_add(db, web, u, tv, int(gb.upper().rstrip("GB"))))
    if cmd in ("diskrm", "디스크삭제"):
        what = (words[2] if len(words) > 2 else "").lower().replace("shared", "")
        if not arg or not what.isdigit():
            return _eph("세트 이름과 지울 공유 디스크를 같이 쓰세요 — 예: `/testvm diskrm ha-test shared2`")
        head = _find_set(db, u.engineer_id, arg)
        if not head:
            return _eph(f"`{arg}` 이라는 내 클러스터 세트가 없습니다 — `/testvm list`")
        sh, no = testvm.gb_list(head.shared_disks), int(what)
        if not 1 <= no <= len(sh) or not sh[no - 1]:
            have = ", ".join(f"shared{i}" for i, g in enumerate(sh, 1) if g)
            return _eph(f"세트 {head.group_name} 에 shared{no} 가 없습니다 (지금: {have})")
        names = [m.name for m in testvm.members(db, head) if m.status != "삭제됨"]
        return _eph(f"shared{no} 삭제 확인", diskrm_blocks(head, no, sh[no - 1], names))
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
        if "selected_options" in v:              # 체크박스
            out[bid] = [o.get("value") for o in v.get("selected_options") or []]
        else:
            out[bid] = (v.get("selected_option") or {}).get("value") if "selected_option" in v else (v.get("value") or "")
    return out


ERR_BLOCK = (("Linux 만", "count"), ("OS 디스크", "osdisk"), ("데이터 디스크", "data"), ("공유 디스크", "shared"), ("이름", "name"), ("크기", "size"),
             ("이상만", "size"), ("세트", "count"), ("한 사람당", "count"), ("OS", "os"))


def _gb_field(v: str):
    """'50, 100GB' → [50, 100] / 숫자가 아니면 None."""
    xs = [x for x in re.split(r"[\s,]+", (v or "").upper().replace("GB", "").replace("G", "")) if x]
    return [int(x) for x in xs] if all(x.isdigit() for x in xs) else None


def _post(db, web, u, tv: TestVM, cfg: dict):
    """요청자 DM 에 진행 메시지 → 이 VM(세트면 1번)에 메시지 자리 저장."""
    try:
        r = web.chat_postMessage(channel=u.slack_id, text=msg_text(db, tv, cfg), blocks=msg_blocks(db, tv, cfg))
        tv.slack_channel, tv.slack_ts, tv.slack_state = r["channel"], r["ts"], msg_key(db, tv)
        db.commit()
    except Exception as e:                      # noqa: BLE001 — 메시지가 실패해도 VM 은 만들어진다
        log.warning("진행 메시지 실패: %s", e)


def handle_submit(db, web, p: dict):
    """만들기 창 제출 → None(창 닫힘) 또는 {"response_action": "errors", ...}. 공유 디스크 창(testvm_disk)도 여기로."""
    u = portal_user(db, web, (p.get("user") or {}).get("id", ""))
    view = p.get("view") or {}
    if view.get("callback_id") == "testvm_disk":
        return _disk_submit(db, web, u, view)
    if view.get("callback_id") == "testvm_aix":
        return _aix_submit(db, web, u, view)
    if not u:
        return {"response_action": "errors", "errors": {"name": "포털 계정과 연결되지 않은 슬랙 사용자입니다 (/testvm help)"}}
    v = _vals(view)
    data, shared = _gb_field(v.get("data")), _gb_field(v.get("shared"))
    if data is None:
        return {"response_action": "errors", "errors": {"data": "GB 숫자를 쉼표로 이어 쓰세요 (예: 50,100)"}}
    if shared is None:
        return {"response_action": "errors", "errors": {"shared": "GB 숫자를 쉼표로 이어 쓰세요 (예: 1,50)"}}
    count = int(v.get("count") or 1)
    vip = "1" in (v.get("vip") or [])
    if count < 2 and (shared or vip):
        return {"response_action": "errors", "errors": {"count": "공유 디스크·클러스터 IP 는 VM 수 2대 이상(클러스터 세트)일 때만 씁니다"}}
    try:
        if count >= 2:
            tv = testvm.request_set(db, u.engineer_id, v.get("name", ""), v.get("os", ""), v.get("size", ""), count, shared,
                                    int(v.get("osdisk") or 0), data, vip, v.get("memo", ""), "슬랙")[0]
        else:
            tv = testvm.request_vm(db, u.engineer_id, v.get("name", ""), v.get("os", ""), v.get("size", ""), v.get("memo", ""), "슬랙",
                                   int(v.get("osdisk") or 0), data)
    except HTTPException as e:
        blk = next((b for w, b in ERR_BLOCK if w in str(e.detail)), "name")
        return {"response_action": "errors", "errors": {blk: str(e.detail)[:150]}}
    _post(db, web, u, tv, testvm.load_settings(db))
    return None


AIX_ERR = (("설치할 수 없는", "sw"), ("2대 이상", "count"), ("풀에 준비된", "pool"), ("풀", "pool"), ("이미지", "image"), ("데이터 디스크", "data"),
           ("공유 디스크", "shared"), ("VM 수", "count"), ("한 사람당", "count"), ("전체", "count"), ("세트 이름", "name"),
           ("매체", "sw"), ("버전 하나만", "sw"), ("소프트웨어", "sw"), ("크기", "size"), ("이름", "name"))


def _aix_submit(db, web, u, view: dict):
    """AIX 만들기 창 제출 → 규칙은 testvm_aix.request (via '슬랙'). 오류는 해당 칸에."""
    if not u:
        return {"response_action": "errors", "errors": {"name": "포털 계정과 연결되지 않은 슬랙 사용자입니다 (/testvm help)"}}
    v = _vals(view)
    data, shared = _gb_field(v.get("data")), _gb_field(v.get("shared"))
    if data is None:
        return {"response_action": "errors", "errors": {"data": "GB 숫자를 쉼표로 이어 쓰세요 (예: 20,50)"}}
    if shared is None:
        return {"response_action": "errors", "errors": {"shared": "GB 숫자를 쉼표로 이어 쓰세요 (예: 1,10)"}}
    sw = v.get("sw") or []
    try:
        rows = aix.request(db, u.engineer_id, v.get("name", ""), v.get("image", ""), v.get("pool", ""), v.get("size", ""),
                           int(v.get("count") or 1), data, shared, sw, "1" in (v.get("vip") or []), v.get("memo", "") or "", "슬랙")
    except HTTPException as e:
        blk = next((b for w, b in AIX_ERR if w in str(e.detail)), "name")
        if blk == "sw" and "sw" not in (view.get("state") or {}).get("values", {}):
            blk = "name"
        return {"response_action": "errors", "errors": {blk: str(e.detail)[:150]}}
    _post(db, web, u, rows[0], testvm.load_settings(db))
    return None


def _disk_submit(db, web, u, view: dict):
    if not u:
        return {"response_action": "errors", "errors": {"gb": "포털 계정과 연결되지 않은 슬랙 사용자입니다"}}
    tv = db.get(TestVM, view.get("private_metadata") or "")
    if not tv or tv.engineer_id != u.engineer_id:
        return {"response_action": "errors", "errors": {"gb": "내 세트가 아닙니다"}}
    gb = _vals(view).get("gb") or ""
    try:
        r = testvm.add_shared_disk(db, tv, int(gb), "슬랙")
    except (ValueError, TypeError):
        return {"response_action": "errors", "errors": {"gb": "GB 숫자로 넣으세요"}}
    except HTTPException as e:
        if e.status_code == 400:                 # 규칙 오류 — 창에 그대로
            return {"response_action": "errors", "errors": {"gb": str(e.detail)[:150]}}
        msg = f"⚠️ 공유 디스크 추가 중 문제: {e.detail}"
    else:
        msg = f"💽 세트 {tv.group_name} — {r['serial']} ({r['gb']}GB) 를 {', '.join(r['vms'])} 에 붙였습니다 (켜진 채로)"
    head = next((m for m in testvm.members(db, tv) if m.group_idx == 1), tv)
    try:                                         # 결과는 세트 메시지 스레드(없으면 DM)
        if head.slack_ts:
            web.chat_postMessage(channel=head.slack_channel, thread_ts=head.slack_ts, text=msg)
        else:
            web.chat_postMessage(channel=u.slack_id, text=msg)
    except Exception as e:                       # noqa: BLE001
        log.warning("공유 디스크 결과 메시지 실패: %s", e)
    return None


def add_vm(db, web, u, tv: TestVM) -> str:
    """세트에 VM 추가 (명령·버튼 공통) → 결과 글. 새 VM 은 자기 진행 메시지를 받는다."""
    try:
        new = testvm.add_to_set(db, tv, via="슬랙")
    except HTTPException as e:
        return f"추가하지 못했습니다: {e.detail}"
    _post(db, web, u, new, testvm.load_settings(db))
    return f"➕ 세트 {new.group_name} 에 {new.name} (IP {new.ip}) 를 만드는 중입니다 — 공유 디스크는 지금 것을 그대로 붙입니다"


def handle_action(db, web, p: dict):
    """버튼(연장·삭제) → 결과 글(요청자에게만). 진행 메시지는 sync 가 고친다."""
    u = portal_user(db, web, (p.get("user") or {}).get("id", ""))
    if not u:
        return NOT_LINKED
    out = []
    for a in p.get("actions") or []:
        val = a.get("value") or ""
        if a.get("action_id") == "tv_diskrm":
            vid, _, no = val.partition("|")
            tv = db.get(TestVM, vid)
            if not tv or tv.engineer_id != u.engineer_id:
                out.append("내 VM 이 아닙니다")
                continue
            try:
                r = testvm.remove_shared_disk(db, tv, no, "슬랙")
                out.append(f"🗑️ 세트 {tv.group_name} — {r['serial']} ({r['gb']}GB) 를 {', '.join(r['vms'])} 에서 떼고 지웠습니다")
            except HTTPException as e:
                out.append(f"공유 디스크를 지우지 못했습니다: {e.detail}")
            continue
        tv = db.get(TestVM, val)
        if not tv or tv.engineer_id != u.engineer_id:
            out.append("내 VM 이 아닙니다")
            continue
        try:
            if a.get("action_id") == "tv_extend":
                testvm.extend_vm(db, tv)
                out.append(f"✅ {tv.group_name + ' 세트' if tv.group_id else tv.name} — {_day(tv.expires_at)} 까지 연장했습니다")
            elif a.get("action_id") == "tv_disk":
                head = next((m for m in testvm.members(db, tv) if m.group_idx == 1), tv)
                web.views_open(trigger_id=p.get("trigger_id"), view=disk_view(head, testvm.load_settings(db)))
                continue
            elif a.get("action_id") == "tv_add":
                out.append(add_vm(db, web, u, tv))
                continue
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
        k = msg_key(db, tv)
        if k == (tv.slack_state or ""):
            continue
        head = is_set_head(tv)
        now = k.split("#")[0].split("|")[0]
        was = (tv.slack_state or "").split("#")[0].split("|")[0]
        try:
            web.chat_update(channel=tv.slack_channel, ts=tv.slack_ts, text=msg_text(db, tv, cfg), blocks=msg_blocks(db, tv, cfg))
            if now in ("사용 중", "실패") and was == "만드는 중":
                # 다 됐을 때는 새 글로도 알려 핸드폰 알림이 뜨게(메시지 고치기는 알림이 안 옴)
                if head:
                    rows = _group(db, tv)
                    txt = (f"✅ 세트 {tv.group_name} 준비 완료 · " + ", ".join(f"{m.name} {m.ip}" for m in rows if m.status == "사용 중")
                           if now == "사용 중" else f"❌ 세트 {tv.group_name} 만들기 실패")
                else:
                    txt = f"{EMOJI[tv.status]} {tv.name} {'준비 완료 · IP ' + tv.ip if tv.status == '사용 중' else '만들기 실패'}"
                web.chat_postMessage(channel=tv.slack_channel, thread_ts=tv.slack_ts, reply_broadcast=False, text=txt)
        except Exception as e:                  # noqa: BLE001
            log.warning("진행 메시지 고치기 실패 %s: %s", tv.name, e)
        tv.slack_state = k
        if now == "삭제됨":
            tv.slack_ts = ""                     # 끝 — 더 고치지 않음
        n += 1
    db.commit()
    return n


EXPIRE_HEAD = {"d3": "⏰ 기한 {left}일 전", "d0": "⏰ 오늘이 기한", "stopped": "⏸️ 기한이 지나 꺼 두었습니다", "deleted": "🗑️ 기한이 지나 지웠습니다"}


def expire_message(db, tv: TestVM, kind: str, cfg: dict):
    """기한 알림 DM (text, blocks). 대상 = 세트면 세트 전체."""
    rows = [m for m in testvm.members(db, tv) if m.status != "삭제됨"] if tv.group_id else [tv]
    what = f"세트 *{tv.group_name}* ({', '.join(m.name for m in rows)})" if tv.group_id else f"*{tv.name}* ({tv.ip})"
    can_ext = (tv.extend_count or 0) < cfg["extend_max"]
    hour = testvm.EXPIRE_HOUR
    left = testvm.days_left(tv)
    if kind == "d3":
        body = f"{what} — 기한 {_day(tv.expires_at)}. 기한 다음 날 {hour}시에 꺼지고, 그다음 날 지워집니다."
    elif kind == "d0":
        body = f"{what} — 오늘({_day(tv.expires_at)})까지 씁니다. *내일 {hour}시에 꺼지고* 그다음 날 지워집니다."
    elif kind == "stopped":
        body = f"{what} — 기한({_day(tv.expires_at)})이 지나 꺼 두었습니다. *{_day(testvm.delete_day(tv))} {hour}시에 지웁니다.*"
    else:
        body = f"{what} — 기한({_day(tv.expires_at)})이 지나 지웠습니다 (디스크 포함)."
    if kind != "deleted":
        body += (f"\n계속 쓰려면 [{cfg['extend_days']}일 연장]" + (" — 꺼진 VM 은 다시 켜집니다" if kind == "stopped" else "")
                 + f" (연장 {tv.extend_count or 0}/{cfg['extend_max']})" if can_ext
                 else "\n연장 횟수를 다 써서 더 연장할 수 없습니다 — 필요한 자료는 미리 옮겨 두세요.")
    title = EXPIRE_HEAD[kind].format(left=left if left is not None else "")
    text = f"{title} — {tv.group_name + ' 세트' if tv.group_id else tv.name}"
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": f"*{title}*\n{body}"}}]
    btn = []
    if kind != "deleted" and tv.status == "사용 중":
        if can_ext:
            btn.append({"type": "button", "action_id": "tv_extend", "value": tv.id, "style": "primary",
                        "text": {"type": "plain_text", "text": f"{cfg['extend_days']}일 연장"}})
        btn.append(_delete_button(tv))
    if btn:
        blocks.append({"type": "actions", "block_id": f"exp-{tv.id}-{kind}", "elements": btn})
    return text, blocks


def notify_expire(events: list, web=None, db=None) -> int:
    """testvm.expire_check 가 돌려준 알릴 일 → VM 주인에게 슬랙 DM (슬랙 멤버 ID 가 연결된 사람만). 보낸 수."""
    if web is None:
        c = _run["client"]
        if not c or not events:
            return 0
        web = c.web_client
    own = db is None
    db = db or SessionLocal()
    n = 0
    try:
        cfg = testvm.load_settings(db)
        for vid, kind in events:
            tv = db.get(TestVM, vid)
            u = tv and db.query(User).filter(User.engineer_id == tv.engineer_id, User.approved == True,   # noqa: E712
                                             User.slack_id != "", User.slack_id.isnot(None)).first()
            if not u:
                continue
            text, blocks = expire_message(db, tv, kind, cfg)
            try:
                web.chat_postMessage(channel=u.slack_id, text=text, blocks=blocks)
                n += 1
            except Exception as e:              # noqa: BLE001
                log.warning("기한 알림 보내기 실패 %s: %s", tv.name, e)
    finally:
        if own:
            db.close()
    return n


def dm_engineer(db, eng_id: str, text: str, web=None):
    """엔지니어에게 테스트 VM 봇으로 DM (SSH 작업 분석 완료 알림 — sshverify.notify_tick).
    True = 보냄, False = 보낼 수 없음(슬랙 멤버 ID 없음·보내기 실패), None = 봇이 아직 연결 안 됨(다음에 다시)."""
    if web is None:
        c = _run["client"]
        if not c:
            return None
        web = c.web_client
    u = db.query(User).filter(User.engineer_id == eng_id, User.approved == True,   # noqa: E712
                              User.slack_id != "", User.slack_id.isnot(None)).first()
    if not u:
        return False
    try:
        web.chat_postMessage(channel=u.slack_id, text=text)
        return True
    except Exception as e:                      # noqa: BLE001
        log.warning("작업 분석 알림 보내기 실패 %s: %s", eng_id, e)
        return False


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
