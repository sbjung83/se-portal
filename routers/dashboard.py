from fastapi import APIRouter, Depends
from sqlalchemy import or_, and_
from sqlalchemy.orm import Session
from database import get_db, Site, Device, Schedule, Issue, WorkPlan, Incident, Project, User, WeeklySubmission, VulnIssue
from datetime import datetime, timedelta, date
from routers.technotes import support_only
from routers.sites import contract_days, CONTRACT_WARN
import inspection
from routers.projects import _docs
from routers import gcal, licenses, vulns, issuedocs, testvm
import eos_match
import support

router = APIRouter(prefix="/api/engineers/{eng_id}/dashboard", tags=["dashboard"])

@router.get("")
def get_dashboard(eng_id: str, db: Session = Depends(get_db)):
    today_ym = datetime.now().strftime("%Y-%m")
    sites       = db.query(Site).filter(Site.engineer_id == eng_id).all()
    site_ids    = [s.id for s in sites if not s.archived]     # 보관한 사이트 장비는 워런티·EOS 에서 뺀다
    all_devices = db.query(Device).filter(Device.site_id.in_(site_ids)).all() if site_ids else []
    # 이번 달 서비스 지원 실적 (기술지원 = 작업계획, 장애처리 = Incident)
    monthly_support = support_only(WorkPlan.query(db).filter(
        WorkPlan.engineer_id == eng_id,
        WorkPlan.work_date.startswith(today_ym)
    )).count()
    monthly_incidents = Incident.query(db).filter(
        Incident.engineer_id == eng_id,
        Incident.occurred_at.startswith(today_ym)
    ).count()
    schedules_this_month = Schedule.query(db).filter(
        Schedule.engineer_id == eng_id,
        Schedule.sched_date.startswith(today_ym)
    ).order_by(Schedule.sched_date).all()
    # 전체 반환 - 페이지네이션은 프론트에서 처리
    open_issues = db.query(Issue).filter(
        Issue.engineer_id == eng_id,
        Issue.status != "완료"
    ).order_by(Issue.created_at.desc()).all()
    # 보안 권고가 자동으로 등록한 이슈 (대시보드는 직접 등록한 이슈만 목록으로, 자동 이슈는 건수만)
    auto_ids = {r.issue_id for r in db.query(VulnIssue.issue_id).filter(VulnIssue.engineer_id == eng_id) if r.issue_id}

    site_by_id = {s.id: s for s in sites}
    expiring = []
    for d in all_devices:   # 지원(워런티·백계약·자체 유지보수) 만료·90일 안 — support.py
        sp = support.due(d)
        if sp:
            site = site_by_id.get(d.site_id)
            expiring.append({
                "id": d.id, "name": d.name, "kind": sp["kind"], "vendor": sp["vendor"],
                "warranty": sp["end"], "warranty_days": sp["days"],
                "site_id": d.site_id, "site_name": site.name if site else ""
            })
    expiring.sort(key=lambda x: x["warranty_days"])
    # OS 지원 종료·임박 장비 (OS별 EOS 현황과 장비 OS 칸을 맞춘 결과)
    idx = eos_match.load_index(db)
    eos_devices = []
    for d in all_devices:
        m = eos_match.device_alert(d, idx)
        if m:
            site = site_by_id.get(d.site_id)
            eos_devices.append({"id": d.id, "name": d.name, "os": d.os, "site_id": d.site_id,
                                "site_name": site.name if site else "", **m})
    eos_devices.sort(key=lambda x: (x["eol"] if x["eol"][:1].isdigit() else "0", x["site_name"], x["name"]))

    # ── 이번 주 / 다음 주 할 일 (주는 월~일, 지난 미완료 포함) ──
    now      = datetime.now()
    today    = now.strftime("%Y-%m-%d")
    this_end = (now + timedelta(days=6 - now.weekday())).strftime("%Y-%m-%d")       # 이번 주 일요일
    week_end = (now + timedelta(days=13 - now.weekday())).strftime("%Y-%m-%d")      # 다음 주 일요일
    this_start = (now - timedelta(days=now.weekday())).strftime("%Y-%m-%d")         # 이번 주 월요일
    # 미완료는 다음 주 일요일까지 전부(지난 것 포함), 완료는 이번 주(월~일) 것만 함께 보낸다
    # → 대시보드에서 이번 주에 끝낸 일정이 사라지지 않고 흐리게 남는다.
    week_scheds = Schedule.query(db).filter(
        Schedule.engineer_id == eng_id, Schedule.sched_date != "",
        or_(and_(Schedule.status != "완료", Schedule.sched_date <= week_end),
            and_(Schedule.status == "완료", or_(Schedule.sched_date >= this_start, Schedule.end_date >= this_start),
                 Schedule.sched_date <= this_end + "T99"))
    ).order_by(Schedule.sched_date).all()
    week_plans = support_only(WorkPlan.query(db).filter(
        WorkPlan.engineer_id == eng_id, WorkPlan.work_date != "",
        or_(and_(WorkPlan.status != "완료", WorkPlan.work_date <= week_end + "T99"),
            and_(WorkPlan.status == "완료", or_(WorkPlan.work_date >= this_start, WorkPlan.end_date >= this_start),
                 WorkPlan.work_date <= this_end + "T99"))
    )).order_by(WorkPlan.work_date).all()
    in_week = lambda col: and_(col >= this_start, col <= this_end + "T99")
    open_incidents = Incident.query(db).filter(
        Incident.engineer_id == eng_id,
        or_(Incident.status != "완료",
            and_(Incident.status == "완료", or_(in_week(Incident.occurred_at), in_week(Incident.recovered_at))))
    ).order_by(Incident.occurred_at).all()

    open_inc = [i for i in open_incidents if i.status != "완료"]
    sched_done  = sum(1 for s in schedules_this_month if s.status == "완료")
    sched_total = len(schedules_this_month)

    return {
        "site_count":        len(sites),
        "device_count":      len(all_devices),
        "monthly_support_count":  monthly_support,
        "monthly_incident_count": monthly_incidents,
        "open_incidents": {"total": len(open_inc), "hot": sum(1 for i in open_inc if i.severity in ("긴급", "높음")),
                           "received": sum(1 for i in open_inc if i.status == "접수")},
        "todo": _todo(db, eng_id, sites, today),
        "project_todo": _project_todo(db, eng_id, today),
        "schedule_summary":  {"total": sched_total, "done": sched_done},
        "schedules":  [_sch(s, sites) for s in schedules_this_month],
        "issues":     [_iss(i, sites, auto_ids) for i in open_issues],   # 전체
        "issues_all": [_iss(i, sites, auto_ids) for i in open_issues],   # 명시적 전체 키
        "expiring_warranties": expiring,
        "eos_devices": eos_devices,
        "projects": _projects(db, eng_id),
        "week": {
            "today": today, "this_start": this_start, "this_end": this_end, "end": week_end,
            "schedules": [_sch(s, sites) for s in week_scheds],
            "workplans": [{"id": p.id, "title": p.title, "work_date": p.work_date, "end_date": p.end_date or "", "site": p.site,
                           "status": p.status, "impact": p.impact or "", "purpose": p.purpose or ""} for p in week_plans],
            "incidents": [{"id": i.id, "title": i.title, "occurred_at": i.occurred_at,
                           "recovered_at": i.recovered_at or "", "site": i.site,
                           "severity": i.severity, "status": i.status, "entry_id": i.entry_id or ""} for i in open_incidents],
        },
    }

def _todo(db, eng_id, sites, today):
    """대시보드 맨 위 '확인할 것': 건수가 있는 것만 [{key, label, count, detail, go, arg}]. go = 누르면 갈 화면."""
    out = []
    def add(key, label, count, detail="", go="", arg=""):
        if count:
            out.append({"key": key, "label": label, "count": count, "detail": detail, "go": go, "arg": arg})
    # 1) 날짜가 지났는데 완료하지 않은 점검·기술지원 (장애는 위 요약 칸 '미처리 장애')
    late_s = Schedule.query(db).filter(Schedule.engineer_id == eng_id, Schedule.status != "완료",
                                       Schedule.sched_date != "", Schedule.sched_date < today).all()
    late_w = support_only(WorkPlan.query(db).filter(WorkPlan.engineer_id == eng_id, WorkPlan.status != "완료",
                                                    WorkPlan.work_date != "", WorkPlan.work_date < today)).all()
    oldest = lambda rows, col: min(getattr(r, col)[:10] for r in rows)
    add("late_sched", "지연된 점검", len(late_s), f"가장 오래된 일정 {oldest(late_s, 'sched_date')}" if late_s else "", "schedule-mgmt")
    add("late_plan", "지연된 기술지원", len(late_w), f"가장 오래된 일정 {oldest(late_w, 'work_date')}" if late_w else "", "work-plan")
    # 1-1) 이슈 문서 중 '후속 조치 남음' (routers/issuedocs.py) → 작업 이슈 화면의 후속 조치 탭
    n_fu, fu_day = issuedocs.follow_count(db, eng_id)
    add("issue_follow", "작업 이슈 후속 조치", n_fu, f"가장 오래된 작업 {fu_day}" if fu_day else "", "work-issues", "follow")
    # 2-0) 캘린더 가져오기: 하루 넘게 실패 중 / '확인 대기'(포털에 아직 등록 안 됨 — 주간보고서에서 빠짐)
    trouble = gcal.sync_trouble(db.query(gcal.CalendarLink).filter(gcal.CalendarLink.engineer_id == eng_id).first())
    if trouble:
        add("gcal_fail", "캘린더 가져오기 실패", 1,
            (f"마지막 성공 {trouble['since'][5:16].replace('-', '/')}" if trouble["since"] else "아직 한 번도 가져오지 못함")
            + f" — {trouble['reason']}", "gcal")
    wait = gcal.waiting_events(db, eng_id)
    if wait:
        w0 = wait[0]
        add("gcal_wait", "캘린더 확인 대기 (포털에 미등록)", len(wait),
            f"사이트·종류를 정해 등록하세요 ({w0.event_date[5:7].lstrip('0')}/{w0.event_date[8:10].lstrip('0')} {w0.summary[:30]}{' 외' if len(wait) > 1 else ''})", "gcal")
    # 2) 구글 캘린더에서 가져와 내용을 확인하지 않은 기술지원·장애처리 (주간보고서 제목이 됨)
    rv = db.query(gcal.CalendarEvent).filter(gcal.CalendarEvent.engineer_id == eng_id, gcal.CalendarEvent.state == gcal.ST_DONE,
                                             gcal.CalendarEvent.need_review == True).order_by(gcal.CalendarEvent.event_date).all()   # noqa: E712
    if rv:
        n_inc = sum(1 for r in rv if r.target_type == "incident")
        kinds = " · ".join(x for x in [f"기술지원 {len(rv) - n_inc}" if len(rv) - n_inc else "", f"장애처리 {n_inc}" if n_inc else ""] if x)
        first = rv[0]                          # 누르면 가장 이른 건의 입력 창을 바로 연다
        add("review", "캘린더에서 가져온 건 제목 확인", len(rv),
            f"{kinds} — 눌러서 제목 확인 후 저장 ({first.event_date[5:7].lstrip('0')}/{first.event_date[8:10].lstrip('0')} 건부터)",
            "entry", first.target_id)
        out[-1]["tab"] = "report" if first.target_type == "incident" else ""
    # 3) 내 주간보고서 제출 — 팀 주간보고서를 쓰기 시작한 뒤(누군가 처음 제출한 주부터), 팀장이 있을 때만
    #    (팀원 제출 현황은 넣지 않는다: 팀장은 어차피 팀 주간보고서 화면에서 보고 고친다 — 사용자 결정)
    first = db.query(WeeklySubmission.week_start).order_by(WeeklySubmission.week_start).first()
    if first and db.query(User).filter(User.is_lead == True).count():                   # noqa: E712
        t = date.fromisoformat(today)
        mon = t - timedelta(days=t.weekday())
        weeks = [(mon - timedelta(days=7), "지난주")] + ([(mon, "이번 주")] if t.weekday() >= 4 else [])   # 이번 주는 금요일부터
        weeks = [(w.isoformat(), name) for w, name in weeks if w.isoformat() >= first[0]]
        mine = {w for (w,) in db.query(WeeklySubmission.week_start).filter(WeeklySubmission.engineer_id == eng_id)}
        for w, name in weeks:
            if w not in mine:
                add(f"weekly_{w}", f"{name} 주간보고서 미제출", 1, f"{w[5:].replace('-', '/')} 주", "weekly-report", w)
    # 4) 사이트: 이번 달·분기 점검 일정 없음 / 지난 기간 점검 누락(최근 12개월, 완료 기준) / 계약 종료 임박 — inspection.py
    ins = [(s.name, inspection.site_status(s, today)) for s in sites if not s.archived]
    miss = [(n, x["missing"]) for n, x in ins if x["missing"]]
    add("check_missing", "점검 일정 누락", len(miss), ", ".join(f"{n}({p})" for n, p in miss[:3]) + (" 외" if len(miss) > 3 else ""), "sites", "check_missing")
    late = [(n, x["late"]) for n, x in ins if x["late"]]
    add("check_late", "지난 점검 누락", sum(len(l) for _, l in late),
        ", ".join(f"{n}({l[-1]['label']}{' 외' if len(l) > 1 else ''})" for n, l in late[:3]) + (" 외" if len(late) > 3 else ""), "sites", "check")
    due = sorted((contract_days(s), s.name) for s in sites if not s.archived and contract_days(s) is not None and contract_days(s) <= CONTRACT_WARN)
    add("contract_due", "계약 종료·임박", len(due), ", ".join(f"{n} {'D-' + str(d) if d >= 0 else '종료'}" for d, n in due[:3]) + (" 외" if len(due) > 3 else ""), "sites", "contract_due")
    # 5) 프로젝트 관련(산출물 미제출·이번 달 마감)은 프로젝트 현황 카드의 '확인할 것'(_project_todo)
    # 6) 라이선스 정책 근거 문서 변경 감지 (누구나 확인 가능)
    lic = licenses.pending_changes(db)
    add("license", "라이선스 근거 문서 변경", len(lic), ", ".join(sorted({n for n, _ in lic})[:2]), "license")
    # 7) 보안 권고: 내 장비에 해당하는 최근 30일 권고 중 확인 안 한 것 / '조치 필요'로 둔 것
    vc = vulns.todo_counts(db, eng_id, today)
    add("vuln_new", "내 장비에 해당하는 보안 권고 확인", len(vc["unchecked"]), ", ".join(vc["unchecked"][:2]) + (" 외" if len(vc["unchecked"]) > 2 else ""), "vulns", "unchecked")
    add("vuln_action", "보안 권고 조치 필요", vc["action"], "", "vulns", "action")
    # 8) 테스트 VM 기한: 3일 안·지남·꺼 둠 (routers/testvm.py — 기한 다음 날 꺼지고 그다음 날 삭제)
    tvx = testvm.expiring(db, eng_id, date.fromisoformat(today))
    if tvx:
        add("testvm_expire", "테스트 VM 기한", len(tvx), " / ".join(testvm.expire_text(x) for x in tvx[:2]) + (" 외" if len(tvx) > 2 else ""),
            "lab", "aix" if tvx[0]["aix"] else "vms")
    return out


def _project_todo(db, eng_id, today):
    """프로젝트 현황 카드의 '확인할 것': 산출물 미제출(완료·지연·작업 100%인데 다 안 냄) / 이번 달 마감.
    [{key, label, projects: [{id, name, detail}]}] — 화면 _pjDocsDue·_pjMonthDue 와 같은 기준."""
    docs_due, month_due = [], []
    for p in db.query(Project).filter(Project.engineer_id == eng_id).order_by(Project.end_date).all():
        d = _docs(p)
        tasks = list(p.tasks)
        full = bool(tasks) and all(t.status == "완료" for t in tasks)
        late = bool(p.end_date) and p.status not in ("완료", "보류") and p.end_date < today
        if len(d["done"]) < len(d["required"]) and (p.status == "완료" or late or full):
            miss = [x for x in d["required"] if x not in d["done"]]
            docs_due.append({"id": p.id, "name": p.name, "detail": "미제출: " + ", ".join(miss)})
        if p.status not in ("완료", "보류") and (p.end_date or "").startswith(today[:7]):
            left = sum(1 for t in tasks if t.status != "완료")
            month_due.append({"id": p.id, "name": p.name,
                              "detail": f"마감 {p.end_date[5:7].lstrip('0')}/{p.end_date[8:10].lstrip('0')}" + (f" · 남은 작업 {left}개" if left else "")})
    out = []
    if docs_due:
        out.append({"key": "docs_due", "label": "산출물 미제출", "projects": docs_due})
    if month_due:
        out.append({"key": "month_due", "label": "이번 달 마감", "projects": month_due})
    return out


def _projects(db, eng_id):
    """대시보드 '프로젝트 현황': 완료 전 프로젝트 전부(종료일 빠른 순) + 최근 완료 3건. 진행률은 세부 작업 완료 수 기준."""
    rows = db.query(Project).filter(Project.engineer_id == eng_id).all()
    def d(p):
        tasks = list(p.tasks)
        return {"id": p.id, "name": p.name, "customer": p.customer or "", "status": p.status or "진행 대기",
                "start_date": p.start_date or "", "end_date": p.end_date or "",
                "task_total": len(tasks), "task_done": sum(1 for t in tasks if t.status == "완료")}
    active = sorted((p for p in rows if p.status != "완료"), key=lambda p: (p.end_date or "9999", p.name))
    done = sorted((p for p in rows if p.status == "완료"), key=lambda p: p.end_date or "", reverse=True)[:3]
    return {"active": [d(p) for p in active], "recent_done": [d(p) for p in done]}

def _sch(s, sites):
    site = next((x for x in sites if x.id == s.site_id), None)
    return {"id": s.id, "title": s.title, "sched_date": s.sched_date, "end_date": s.end_date or "",
            "sched_type": s.sched_type, "status": s.status, "memo": s.memo or "",
            "site_id": s.site_id, "site_name": site.name if site else (s.customer or ""), "lead": s.lead or "", "lead_kind": s.lead_kind, "percall": bool(s.percall)}

def _iss(i, sites, auto_ids=()):
    site = next((x for x in sites if x.id == i.site_id), None)
    return {"id": i.id, "title": i.title, "body": i.body or "", "auto": i.id in auto_ids,
            "severity": i.severity, "status": i.status,
            "created_at": i.created_at, "site_id": i.site_id,
            "site_name": site.name if site else ""}

def _warranty_days(date_str):
    if not date_str:
        return None
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
        return (d - datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)).days
    except:
        return None
