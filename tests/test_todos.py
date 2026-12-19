"""대시보드 To Do (routers/todos.py): 자동 항목 계산 · 해당 없음 · 개인 할 일 · 오늘 완료."""
import uuid

import pytest
from fastapi import HTTPException

import database
from routers import todos

TODAY = "2026-12-14"


def _keys(db, eng):
    return {t["key"]: t for t in todos.compute(db, eng.id, TODAY)}


def test_late_entries_and_mop(db, eng, make_site):
    a = make_site("가나병원")
    database.new_schedule(db, eng.id, a.id, "정기점검", "2026-12-10", id="s-late")             # 지난 날 · 예정
    database.new_schedule(db, eng.id, a.id, "끝난 점검", "2026-12-10", status="완료", id="s-done")
    database.new_workplan(db, eng.id, "패치", "2026-12-16T10:00", site="가나병원", id="wp-mop")   # 3일 안 · MOP 없음
    database.new_workplan(db, eng.id, "MOP 있음", "2026-12-16", site="가나병원", id="wp-ok",
                          mop_content='[{"task":"백업","detail":"","time":"","worker":""}]')
    database.new_workplan(db, eng.id, "멀리", "2026-12-25", site="가나병원", id="wp-far")
    database.new_workplan(db, eng.id, "납품", "2026-12-15", site="가나병원", support_type="납품", id="wp-dlv")
    db.commit()
    k = _keys(db, eng)
    assert k["sched:s-late"]["bucket"] == "late" and k["sched:s-late"]["act"] == "sched"
    assert "sched:s-done" not in k
    assert k["mop:wp-mop"]["bucket"] == "week" and k["mop:wp-mop"]["skip"]
    assert not {"mop:wp-ok", "mop:wp-far", "mop:wp-dlv"} & set(k)


def test_incident_report_and_no_report_rule(db, eng, make_site):
    """장애 보고서 미작성은 넣고, 점검표 미등록은 넣지 않는다(2026-12-14 사용자 결정으로 뺌)."""
    a = make_site("가나병원")
    database.new_schedule(db, eng.id, a.id, "정기점검", "2026-12-05", status="완료", id="s-a")   # 점검표 없음
    database.new_incident(db, eng.id, "디스크 장애", site="가나병원", occurred_at="2026-12-01T10:00", status="완료",
                          symptom="디스크 경고", id="inc-1")
    database.new_incident(db, eng.id, "다 쓴 장애", site="가나병원", occurred_at="2026-12-01T10:00", status="완료",
                          cause="디스크 불량", action="교체", id="inc-2")
    db.commit()
    k = _keys(db, eng)
    assert not [x for x in k if x.startswith("report:")]
    assert k["increport:inc-1"]["act"] == "incident" and "increport:inc-2" not in k


def test_vuln_only_action_needed(db, eng, make_site):
    """보안: 미확인 권고는 넣지 않고(아침 팝업에서 고름), '조치 필요'로 둔 것만 (memo 는 arg 로 — 조치 완료로 바꿀 때 유지)."""
    db.add(database.VulnAdvisory(id="vmware:VMSA-1", source="vmware", ext_id="VMSA-1", title="VMSA-1: ESXi 업데이트",
                                 published="2026-12-10", products="esxi", severity="critical"))
    db.add(database.VulnAdvisory(id="vmware:VMSA-2", source="vmware", ext_id="VMSA-2", title="vCenter 업데이트",
                                 published="2026-12-11", products="vcenter"))
    db.add(database.VulnCheck(engineer_id=eng.id, advisory_id="vmware:VMSA-1", status="조치 필요", memo="다음 점검 때"))
    db.add(database.VulnCheck(engineer_id=eng.id, advisory_id="vmware:VMSA-2", status="해당 없음"))
    db.commit()
    v = [t for t in todos.compute(db, eng.id, TODAY) if t["kind"] == "보안"]
    assert [(t["ref"], t["title"], t["bucket"], t["arg"]) for t in v] == [("vmware:VMSA-1", "VMSA-1: ESXi 업데이트", "week", "다음 점검 때")]


def test_checklist_issues_exclude_vuln_auto(db, eng, make_site):
    a, b = make_site("가나병원"), make_site("다라병원")
    db.add(database.SiteChecklist(id="c1", site_id=a.id, engineer_id=eng.id, category="일반", text="실장도 작성"))
    for sid in (a.id, b.id):   # 같은 제목 두 사이트 → 한 줄
        db.add(database.Issue(id=f"i-{sid}", engineer_id=eng.id, site_id=sid, title="vCenter 패치", severity="높음", status="오픈"))
    db.add(database.Issue(id="i-auto", engineer_id=eng.id, site_id=a.id, title="[보안 권고] 업데이트", severity="긴급", status="오픈"))
    db.add(database.VulnIssue(engineer_id=eng.id, advisory_id="adv", site_id=a.id, issue_id="i-auto"))
    db.commit()
    items = todos.compute(db, eng.id, TODAY)
    assert [t["act"] for t in items if t["kind"] == "체크"] == ["check"]
    iss = [t for t in items if t["kind"] == "이슈"]
    assert len(iss) == 1 and iss[0]["bucket"] == "week" and len(iss[0]["ref"].split(",")) == 2


def test_skip_memo_and_done_today(db, eng, make_site):
    a = make_site("가나병원")
    database.new_workplan(db, eng.id, "패치", "2026-12-15", site="가나병원", id="wp-mop")
    db.commit()
    todos.add_skip(eng.id, todos.RefIn(ref="mop:wp-mop", text="패치"), db)
    todos.add_skip(eng.id, todos.RefIn(ref="mop:wp-mop", text="패치"), db)          # 두 번 눌러도 한 줄
    assert db.query(database.Todo).filter_by(kind="skip").count() == 1
    for ref in ("issue:x", "report:x"):                                              # 이슈·(없어진) 점검표는 넘길 수 없음
        with pytest.raises(HTTPException):
            todos.add_skip(eng.id, todos.RefIn(ref=ref), db)
    mid = todos.add_memo(eng.id, todos.MemoIn(text=" 견적 회신 받기 "), db)["id"]
    k = _keys(db, eng)
    assert "mop:wp-mop" not in k and k[f"memo:{mid}"]["title"] == "견적 회신 받기"
    todos.update_memo(eng.id, mid, todos.MemoUpdate(done=True), db)
    todos.add_log(eng.id, todos.RefIn(ref="check:c1", text="실장도 작성"), db)
    done = todos.done_today(db, eng.id)
    assert {d["text"] for d in done} == {"견적 회신 받기", "실장도 작성"}
    assert f"memo:{mid}" not in _keys(db, eng)
    other = database.Engineer(id="other", name="남")
    db.add(other); db.commit()
    with pytest.raises(HTTPException):
        todos.update_memo("other", mid, todos.MemoUpdate(done=False), db)            # 남의 할 일


def test_weekly_this_week_not_late(db, eng):
    """주간보고서 미제출: 금요일부터 미리 알리는 이번 주 것은 '이번 주', 지난주 것만 '기한 지남'."""
    db.add(database.User(id="lead", username="lead", password="x", is_lead=True))
    db.add(database.WeeklySubmission(id="w0", engineer_id="other", week_start="2026-11-30"))   # 팀 주간보고서 시작
    db.commit()
    k = {t["key"]: t for t in todos.compute(db, eng.id, "2026-12-18")}             # 금요일
    assert k["go:weekly_2026-12-14"]["bucket"] == "week"
    assert k["go:weekly_2026-12-07"]["bucket"] == "late"
