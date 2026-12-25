"""대시보드 To Do: 엔지니어가 오늘 손을 움직여야 끝나는 일을 체크 목록 하나로.

자동 항목은 지금 데이터로 계산한다(저장하지 않음) — 처리하면 다음 계산에서 저절로 빠진다.
  - 일정 완료 처리 안 됨(sched/plan): 날짜가 지났는데 '예정'인 점검·기술지원 → 체크 = 완료 처리
  - 작업계획서 미작성(mop): 3일 안 기술지원인데 세부 작업계획(MOP) 줄도, 첨부한 MOP 문서도 없음 → 입력 창 / 해당 없음
    (작성 방식이 '문서 첨부'면 칸에 남은 예전 내용은 보지 않고 문서만 본다)
  - 장애 보고서 미작성(increport): 90일 안 완료한 장애인데 원인·조치가 빔 → 장애 보고서 / 해당 없음
  - 체크리스트(check): 직접 만든 사이트 체크리스트의 이번 주기 남은 항목 → 체크 = 완료
  - 사이트 이슈(issue): 직접 등록한 미해결 이슈(보안 권고 자동 이슈 제외) → 체크 = 완료
  - 보안 이슈(vuln): '조치 필요'로 둔 권고만 (미확인 권고는 아침 팝업에서 골라 '조치 필요'로 넘김) → 체크 = 조치 완료
  - 기타(go): 대시보드 _todo 의 나머지(주간보고서·캘린더 확인·후속 조치·라이선스 등)·프로젝트·지원 만료 30일 → 그 화면
사용자가 남기는 것은 todos 표: memo(개인 할 일) / log(To Do 에서 체크한 기록, 오늘 것만 '오늘 완료'로) / skip(해당 없음).
"""
import json
import uuid
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

import support
from database import (get_db, Site, Device, Entry, EntryFile, Issue, SiteChecklist, Todo, VulnIssue, VulnCheck, VulnAdvisory,
                      Schedule, WorkPlan, past_due, last_day)
from routers import dashboard
from routers.site_checklist import _cl_dict
from routers.technotes import support_only

router = APIRouter(prefix="/api/engineers/{eng_id}/todos", tags=["todos"])

MOP_DAYS = 3        # 기술지원 며칠 전부터 작업계획서를 챙기나
INC_DAYS = 90       # 장애 보고서: 최근 며칠 안 완료한 장애
WARR_DAYS = 30      # 장비 지원 만료: 며칠 안
# 대시보드 _todo 중 To Do 가 줄 단위로 따로 계산하는 것 (건수 줄은 빼고)
_DUP_KEYS = {"late_sched", "late_plan", "vuln_new", "vuln_action"}
_LATE_KEYS = ("weekly", "team", "gcal_fail")
_WEEK_KEYS = ("review", "gcal_wait", "issue_follow", "testvm_expire")


def _vtitle(a) -> str:
    """보안 권고 한 줄 제목: KISA 는 제목만, 나머지는 '번호 제목'(제목이 번호로 시작하면 한 번만)."""
    t = a.title or ""
    return t if a.source == "kisa" or not a.ext_id or t.startswith(a.ext_id) else f"{a.ext_id} {t}"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _mop_empty(text: str) -> bool:
    """세부 작업계획(MOP, JSON 줄 목록)에 작업 내용이 한 줄도 없으면 True."""
    t = (text or "").strip()
    if not t:
        return True
    try:
        rows = json.loads(t)
    except ValueError:
        return False
    return not any(str(r.get("task") or "").strip() or str(r.get("detail") or "").strip() for r in rows if isinstance(r, dict))


def _item(key, kind, title, bucket, act, ref="", sub="", site="", when="", skip=False, go="", arg="", order="", tab=""):
    return {"key": key, "kind": kind, "title": title, "sub": sub, "site": site, "when": when, "bucket": bucket,
            "act": act, "ref": ref, "skip": skip, "go": go, "arg": arg, "tab": tab, "order": order}


def compute(db: Session, eng_id: str, today: Optional[str] = None) -> list:
    """자동 항목 + 개인 할 일(미완료). 해당 없음으로 넘긴 항목은 뺀다. bucket = late / week / any."""
    today = today or date.today().isoformat()
    td = date.fromisoformat(today)
    sites = db.query(Site).filter(Site.engineer_id == eng_id).all()
    live = {s.id: s for s in sites if not s.archived}
    sname = {s.id: s.name for s in sites}
    skips = {t.ref for t in db.query(Todo).filter(Todo.engineer_id == eng_id, Todo.kind == "skip")}
    out = []

    # 1) 날짜(여러 날이면 마지막 날)가 지났는데 완료 처리 안 한 점검·기술지원 (대시보드 '지연된 점검·기술지원'과 같은 기준)
    for s in Schedule.query(db).filter(Schedule.engineer_id == eng_id, Schedule.status != "완료", past_due(today)).all():
        out.append(_item(f"sched:{s.id}", "일정", f"{s.title} 완료 처리 안 됨", "late", "sched", s.id,
                         site=s.place, when=last_day(s), order=s.sched_date))
    for w in support_only(WorkPlan.query(db).filter(WorkPlan.engineer_id == eng_id, WorkPlan.status != "완료",
                                                    past_due(today))).all():
        out.append(_item(f"plan:{w.id}", "일정", f"{w.title} 완료 처리 안 됨", "late", "plan", w.id,
                         site=w.site or "", when=last_day(w), order=w.work_date))

    # 2) 작업계획서(MOP) 미작성: 오늘 ~ 3일 뒤 기술지원
    end = (td + timedelta(days=MOP_DAYS)).isoformat()
    mop_docs = {x for (x,) in db.query(EntryFile.entry_id).filter(EntryFile.engineer_id == eng_id, EntryFile.kind == "mop")}
    for e in db.query(Entry).filter(Entry.engineer_id == eng_id, Entry.id.startswith("wp-"), Entry.status != "완료",
                                    Entry.day >= today, Entry.day <= end).all():
        written = e.id in mop_docs or (e.plan_mode != "doc" and not _mop_empty(e.mop_content))
        if "기술지원" in (e.support or "") and not written:
            out.append(_item(f"mop:{e.id}", "MOP", f"{e.title} 작업계획서 미작성", "week", "open", e.id,
                             site=sname.get(e.site_id, e.customer or ""), when=e.day, skip=True, order=e.day))

    # 4) 장애 보고서 미작성: 최근 90일 완료한 장애 중 원인·조치가 빔
    since = (td - timedelta(days=INC_DAYS)).isoformat()
    for e in db.query(Entry).filter(Entry.engineer_id == eng_id, Entry.inc_id != "", Entry.inc_id.isnot(None),
                                    Entry.inc_status == "완료").all():
        occ = (e.occurred_at or e.day or "")[:10]
        if occ >= since and (not (e.cause or "").strip() or not (e.action or "").strip()):
            out.append(_item(f"increport:{e.inc_id}", "장애", f"{e.inc_title or e.title} 장애 보고서 미작성(원인·조치)", "late", "incident", e.inc_id,
                             site=sname.get(e.site_id, e.customer or ""), when=occ, skip=True, order=occ))

    # 5) 사이트 체크리스트: 이번 주기 남은 항목 (마감 7일 안 = 이번 주)
    for c in db.query(SiteChecklist).filter(SiteChecklist.engineer_id == eng_id, SiteChecklist.site_id.in_(list(live) or [""])).all():
        d = _cl_dict(c)
        if d["done"]:
            continue
        dl = d.get("days_left")
        out.append(_item(f"check:{c.id}", "체크", c.text, "week" if dl is not None and dl <= 7 else "any", "check", c.id,
                         sub=f"{d.get('period') or c.category}" + (f" · D-{dl}" if dl is not None and dl > 0 else " · 오늘 마감" if dl is not None else ""),
                         site=sname.get(c.site_id, ""), when=d.get("due") or "", order=d.get("due") or "9999"))

    # 6) 사이트 이슈: 직접 등록한 미해결 이슈 (같은 제목은 한 줄, 긴급·높음 = 이번 주)
    auto = {r.issue_id for r in db.query(VulnIssue.issue_id).filter(VulnIssue.engineer_id == eng_id) if r.issue_id}
    groups = {}
    for i in db.query(Issue).filter(Issue.engineer_id == eng_id, Issue.status != "완료").order_by(Issue.created_at).all():
        if i.id not in auto:
            groups.setdefault(" ".join((i.title or "").split()).lower(), []).append(i)
    sev = {"긴급": 0, "높음": 1, "보통": 2, "낮음": 3}
    for g in groups.values():
        g.sort(key=lambda x: sev.get(x.severity, 9))
        i = g[0]
        out.append(_item(f"issue:{i.id}", "이슈", i.title, "week" if i.severity in ("긴급", "높음") else "any", "issue",
                         ",".join(x.id for x in g), sub=i.severity, site=", ".join(sname.get(x.site_id, "") for x in g),
                         when=(i.created_at or "")[:10], order=f"{sev.get(i.severity, 9)}{i.created_at or ''}"))

    # 7) 보안 이슈: '조치 필요'로 둔 권고만 (미확인은 아침 팝업에서 골라 넘김 — 25-vulns.js vulPopToTodo)
    for c in db.query(VulnCheck).filter(VulnCheck.engineer_id == eng_id, VulnCheck.status == "조치 필요").all():
        a = db.get(VulnAdvisory, c.advisory_id)
        if a:
            out.append(_item(f"vuln:{a.id}", "보안", _vtitle(a), "week" if a.exploited or a.severity == "critical" else "any", "vuln", a.id,
                             sub="조치 필요" + (" · 악용 중" if a.exploited else "") + (f" · {c.memo}" if c.memo else ""),
                             arg=c.memo or "", when=a.published, order=a.published))

    # 8) 그 밖에 대시보드 '확인할 것'·프로젝트·지원 만료 (건수 줄, 누르면 그 화면)
    for t in dashboard._todo(db, eng_id, sites, today):
        if t["key"] in _DUP_KEYS:
            continue
        b = "late" if t["key"].startswith(_LATE_KEYS) else "week" if t["key"].startswith(_WEEK_KEYS) else "any"
        # 주간보고서: 금요일부터 미리 알리는 '이번 주' 미제출은 아직 기한 전 → 이번 주 (지난주 것만 기한 지남)
        if t["key"].startswith("weekly_") and t.get("arg", "") >= (td - timedelta(days=td.weekday())).isoformat():
            b = "week"
        out.append(_item(f"go:{t['key']}", "확인", t["label"], b, "go", sub=t["detail"], when=str(t["count"]),
                         go=t["go"], arg=t.get("arg", ""), tab=t.get("tab", ""), order=t["key"]))
    for g in dashboard._project_todo(db, eng_id, today):
        out.append(_item(f"go:proj_{g['key']}", "확인", f"프로젝트 {g['label']} {len(g['projects'])}건", "week" if g["key"] != "docs_due" else "any", "go",
                         sub=", ".join(p["name"] for p in g["projects"][:2]) + (" 외" if len(g["projects"]) > 2 else ""), go="projects", order=g["key"]))
    warr = []
    for d in db.query(Device).filter(Device.site_id.in_(list(live) or [""])).all():
        sp = support.due(d)
        if sp and sp["days"] is not None and 0 <= sp["days"] <= WARR_DAYS:    # D-0(오늘 끝남)도 — 아침 알림과 같은 기준
            warr.append((sp["days"], d, sp))
    if warr:
        warr.sort(key=lambda x: x[0])
        out.append(_item("go:warr", "확인", f"장비 지원 만료 {WARR_DAYS}일 안 {len(warr)}대", "week", "go",
                         sub=", ".join(f"{sname.get(d.site_id, '')} {d.name} D-{n}" for n, d, _ in warr[:2]) + (" 외" if len(warr) > 2 else ""),
                         go="sites", arg="support", order="warr"))

    # 8-1) 재고 부족: 최소 수량 아래 품목 — 재고 담당(없으면 관리자)에게만 (팀 공용 재고, routers/inventory.py)
    from routers import inventory
    from database import User
    mgr = inventory.managers(db) or [u.engineer_id for u in db.query(User).filter(User.is_admin == True).all()]  # noqa: E712
    if eng_id in mgr:
        low = inventory.low_items(db)
        if low:
            out.append(_item("go:inv_low", "확인", f"재고 부족 {len(low)}품목", "week", "go",
                             sub=", ".join(f"{it.model} {inventory._stock(it)}/{it.min_qty}" for it in low[:2]) + (" 외" if len(low) > 2 else ""),
                             go="inventory", arg="low", order="inv_low"))

    # 9) 개인 할 일 (미완료)
    for m in db.query(Todo).filter(Todo.engineer_id == eng_id, Todo.kind == "memo", Todo.done == False).order_by(Todo.created_at).all():  # noqa: E712
        out.append(_item(f"memo:{m.id}", "메모", m.text, "any", "memo", m.id, when=(m.created_at or "")[:10], order="~" + (m.created_at or "")))

    return [x for x in out if x["key"] not in skips]


def done_today(db: Session, eng_id: str, today: Optional[str] = None) -> list:
    """오늘 완료한 것: 개인 할 일 + To Do 에서 체크한 기록. 지난 기록(log)은 7일 지나면 지운다."""
    today = today or date.today().isoformat()
    old = (date.fromisoformat(today) - timedelta(days=7)).isoformat()
    db.query(Todo).filter(Todo.engineer_id == eng_id, Todo.kind == "log", Todo.done_at < old).delete(synchronize_session=False)
    db.commit()
    rows = db.query(Todo).filter(Todo.engineer_id == eng_id, Todo.kind.in_(["memo", "log"]), Todo.done == True,  # noqa: E712
                                 Todo.done_at.startswith(today)).order_by(Todo.done_at.desc()).all()
    return [{"id": t.id, "kind": t.kind, "text": t.text, "ref": t.ref, "done_at": t.done_at} for t in rows]


# ── API ───────────────────────────────────────────
class MemoIn(BaseModel):
    text: str


class MemoUpdate(BaseModel):
    text: Optional[str] = None
    done: Optional[bool] = None


class RefIn(BaseModel):
    ref: str
    text: str = ""


@router.get("")
def list_todos(eng_id: str, db: Session = Depends(get_db)):
    return {"items": compute(db, eng_id), "done": done_today(db, eng_id)}


@router.post("")
def add_memo(eng_id: str, data: MemoIn, db: Session = Depends(get_db)):
    text = data.text.strip()
    if not text:
        raise HTTPException(400, "할 일을 입력해 주세요")
    t = Todo(id=str(uuid.uuid4()), engineer_id=eng_id, kind="memo", text=text[:300], created_at=_now())
    db.add(t); db.commit()
    return {"id": t.id}


def _own(db, eng_id, todo_id, kinds):
    t = db.get(Todo, todo_id)
    if not t or t.engineer_id != eng_id or t.kind not in kinds:
        raise HTTPException(404, "할 일을 찾을 수 없습니다")
    return t


@router.patch("/{todo_id}")
def update_memo(eng_id: str, todo_id: str, data: MemoUpdate, db: Session = Depends(get_db)):
    t = _own(db, eng_id, todo_id, ("memo",))
    if data.text is not None and data.text.strip():
        t.text = data.text.strip()[:300]
    if data.done is not None:
        t.done, t.done_at = data.done, (_now() if data.done else "")
    db.commit()
    return {"ok": True}


@router.delete("/{todo_id}")
def delete_todo(eng_id: str, todo_id: str, db: Session = Depends(get_db)):
    t = _own(db, eng_id, todo_id, ("memo", "log", "skip"))
    db.delete(t); db.commit()
    return {"ok": True}


@router.post("/log")
def add_log(eng_id: str, data: RefIn, db: Session = Depends(get_db)):
    """자동 항목을 To Do 에서 체크했음 — '오늘 완료'에 흐리게 남길 기록."""
    db.add(Todo(id=str(uuid.uuid4()), engineer_id=eng_id, kind="log", text=data.text[:300], ref=data.ref[:200],
                done=True, done_at=_now(), created_at=_now()))
    db.commit()
    return {"ok": True}


@router.post("/skip")
def add_skip(eng_id: str, data: RefIn, db: Session = Depends(get_db)):
    """자동 항목(MOP·장애 보고서)을 '해당 없음'으로 넘김 — 다시 계산해도 나오지 않는다."""
    if not data.ref.startswith(("mop:", "increport:")):
        raise HTTPException(400, "넘길 수 없는 항목입니다")
    if not db.query(Todo).filter(Todo.engineer_id == eng_id, Todo.kind == "skip", Todo.ref == data.ref).first():
        db.add(Todo(id=str(uuid.uuid4()), engineer_id=eng_id, kind="skip", text=data.text[:300], ref=data.ref[:200],
                    done=True, done_at=_now(), created_at=_now()))
        db.commit()
    return {"ok": True}
