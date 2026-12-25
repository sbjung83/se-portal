"""포털 전체 코드 리뷰(2026-12-25)에서 고친 것 — 같은 문제가 다시 생기지 않는지 확인."""
import io
import types
import uuid

import pytest
from fastapi import HTTPException, Response
from openpyxl import Workbook, load_workbook
from pypdf import PdfReader, PdfWriter

import database
from database import Device, Entry


# ── 주간보고서 엑셀: 줄 앞 공백이 칸보다 넓어도 끝남 (예전에는 무한 루프로 포털 전체가 멈춤) ──
def test_wrap_terminates_with_huge_indent():
    from routers import reports
    assert reports._wrap("abc", -846, 20) == ["a", "b", "c"]
    out = reports._hang_text(" " * 300 + "- 특이사항 한 줄입니다", 200, 20)
    assert "특이사항" in out.replace("\n", "")


# ── 엑셀 공통: 제어 문자 제거 + '=' 로 시작하는 글자는 계산식이 아닌 글자 ──
def test_xl_cell_text_and_control_chars():
    from routers.sites import xl_cell
    ws = Workbook().active
    c = xl_cell(ws, 1, 1, '=HYPERLINK("http://e/","a")\x1b[0m\x0b')
    assert c.data_type == "s" and "\x1b" not in c.value and "\x0b" not in c.value
    assert xl_cell(ws, 1, 2, 3).value == 3


def test_site_excel_export_keeps_formula_text(db, eng, make_site):
    from routers import sites
    s = make_site("가나병원")
    db.add(Device(id="d1", site_id=s.id, name="DB01", memo="=HYPERLINK(\"http://e\",\"x\")", os="\x1b[31mRHEL 9"))
    db.commit()
    resp = sites.export_sites(eng.id, db=db)
    wb = load_workbook(io.BytesIO(_body(resp)))
    cells = [c for row in wb["장비"].iter_rows() for c in row if isinstance(c.value, str)]
    memo = next(c for c in cells if "HYPERLINK" in c.value)
    assert memo.data_type == "s" and any(c.value == "[31mRHEL 9" for c in cells)


def _body(resp):
    import asyncio

    async def read():
        return b"".join([c async for c in resp.body_iterator])
    return asyncio.run(read())


def test_device_import_same_new_device_twice(db, eng, make_site):
    from routers import sites
    s = make_site("가나병원")
    wb = Workbook()
    ws = wb.active
    ws.append(["관리번호", "장비명 *", "S/N"])
    ws.append(["", "새서버", "ABC123"])
    ws.append(["", "새서버-2", "abc123"])                  # 같은 S/N
    ws.append(["", "스위치", ""])
    ws.append(["", "스위치", ""])                          # S/N 없이 같은 이름
    r = sites._import_devices(s, ws, db, apply=True)
    assert r["added"] == 2 and len(r["errors"]) == 2
    assert db.query(Device).filter(Device.site_id == s.id).count() == 2


# ── 작업계획서 엑셀: 붙여 넣은 터미널 색 코드가 있어도 500 이 아님 ──
def test_work_plan_excel_with_ansi(db, eng):
    from routers import technotes
    wp = database.new_workplan(db, eng.id, "작업", work_date="2026-12-20", site="가나")
    wp.e.mop_content = '[{"task":"확인","detail":"\\u001b[01;34mdir\\u001b[0m\\u0000","time":"5분"}]'
    db.commit()
    wb = technotes._build_work_plan_workbook(wp, eng.name)
    wb.save(io.BytesIO())                                  # 예전: IllegalCharacterError → 500


# ── 장애 붙이기·떼기: 퍼콜·야간 표시가 사라지지 않음 ──
def test_attach_detach_keeps_percall_and_night(db, eng, make_site):
    s = make_site("가나병원")
    sch = database.new_schedule(db, eng.id, s.id, "정기점검", "2026-12-20")
    sch.e.percall = True
    inc = database.new_incident(db, eng.id, "디스크 장애", entry=sch.e, occurred_at="2026-12-20T10:00")
    db.commit()
    left = database.detach_incident(db, inc)
    db.commit()
    assert left.e.percall is True

    alone = database.new_incident(db, eng.id, "야간 장애", site="가나병원", occurred_at="2026-12-21T22:00")
    alone.e.night, alone.e.night_from = True, "22:00"
    sch2 = database.new_schedule(db, eng.id, s.id, "점검2", "2026-12-21")
    db.commit()
    got = database.attach_incident(db, alone, sch2)
    db.commit()
    assert got.e.night is True and got.e.night_from == "22:00"


# ── 테스트 VM: 기한이 지나 꺼 둔 세트는 바꾸지 않음 ──
def test_stopped_set_refuses_changes():
    from routers import testvm

    class M:
        def __init__(self, stopped): self.stopped_at = stopped
    testvm._not_stopped([M(""), M("")])
    with pytest.raises(HTTPException) as e:
        testvm._not_stopped([M(""), M("2026-12-24 09:00")])
    assert "연장" in e.value.detail


# ── 점검표 NAS: 하위 경로 설치 + 합친 조각을 다시 넣지 않음 ──
def test_nas_subpath_root():
    from routers.checkscan import NasDav
    n = NasDav("https://nas.example/nextcloud/", "kim", "pw")
    assert n.root_path == "/nextcloud/remote.php/dav/files/kim"
    n.close() if hasattr(n, "close") else None


def _pdf(width):
    w = PdfWriter()
    w.add_blank_page(width=width, height=200)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def test_merge_skips_pieces_already_merged():
    from routers import checkscan as cs
    from tests.test_checkscan import FakeNas
    nas = FakeNas()
    folder = "가나병원/2026/12월/"
    nas.files[folder + "가나병원_12월_점검표_1.pdf"] = _pdf(201)
    nas.files[folder + "가나병원_12월_점검표_2.pdf"] = _pdf(202)
    p3 = _pdf(203)
    nas.files[folder + "가나병원_12월_점검표_3.pdf"] = p3
    real_delete = nas.delete

    def flaky(parts):                                     # _3 지우기만 실패
        if parts[-1].endswith("_3.pdf"):
            raise RuntimeError("시간 초과")
        real_delete(parts)
    nas.delete = flaky
    with pytest.raises(RuntimeError):
        cs.merge_month(nas, "가나병원", "2026-12")
    nas.delete = real_delete
    nas.files[folder + "가나병원_12월_점검표_4.pdf"] = _pdf(204)
    cs.merge_month(nas, "가나병원", "2026-12")             # 남은 _3 은 다시 넣지 않음
    target = folder + "가나병원_12월_점검표.pdf"
    assert list(nas.files) == [target]
    assert len(PdfReader(io.BytesIO(nas.files[target])).pages) == 4


# ── 프로젝트 장비 등록: 같은 이름·S/N 없는 두 줄은 두 대 ──
# (tests/test_projects.py test_register_matching_rules 에서 확인)


# ── 재고: 반납 한도는 test_inventory.py test_review_fixes ──


# ══ 5단계 ══════════════════════════════════════════════════════════════

# ── 점검표 띠: 점검 주기 계약 기간(spans) ──
def test_checks_spans_from_support_contract(db, eng, make_site):
    from database import SupportContract
    from routers import checkscan
    s = make_site("가나병원")
    db.add(SupportContract(id=str(uuid.uuid4()), site_id=s.id, kind="자체 유지보수", title="월간", start_date="2026-07-01",
                           end_date="2027-06-30", check_cycle="월간"))
    db.commit()
    db.refresh(s)
    d = checkscan.list_checks(eng.id, s.id, db)
    assert d["cycle"] == "월간" and d["spans"] == [["2026-07", "2027-06"]]


# ── 전산실 격자 줄이기: 가장자리 표시가 랙 밑으로 밀리면 거부 ──
def test_room_shrink_pushes_marker_under_rack(db, eng, make_site):
    from routers import racks
    s = make_site()
    room = racks.create_room(eng.id, s.id, racks.RoomIn(name="1층", cols=10, rows=6), db)["id"]
    racks.update_room(eng.id, s.id, room, racks.RoomIn(name="1층", cols=10, rows=6,
                                                       objects=[{"kind": "기둥", "x": 9, "y": 0, "w": 1, "h": 1}]), db)
    rid = racks.create_rack(eng.id, s.id, racks.RackIn(name="A01", room_id=room), db)["id"]
    racks.place_on_floor(eng.id, s.id, rid, racks.FloorIn(room_id=room, x=7, y=0), db)
    with pytest.raises(HTTPException) as e:                # 10 → 8칸: 기둥(x=9)이 x=7 로 밀려 랙과 겹침
        racks.update_room(eng.id, s.id, room, racks.RoomIn(name="1층", cols=8, rows=6), db)
    assert "먼저 옮기세요" in e.value.detail
    racks.update_room(eng.id, s.id, room, racks.RoomIn(name="1층", cols=10, rows=8), db)   # 겹치지 않으면 됨


# ── 복합기 SMB: 같은 주소를 두 사람이 쓰면 마지막 사람만 연결을 닫음 ──
def test_smb_session_closed_by_last_user(monkeypatch):
    import sys, types as _t
    from routers import checkscan as cs
    closed = []
    fake = _t.SimpleNamespace(ClientConfig=lambda **k: None, register_session=lambda *a, **k: None,
                              delete_session=lambda h: closed.append(h), scandir=lambda p: [])
    monkeypatch.setitem(sys.modules, "smbclient", fake)
    a = cs.SmbShare(r"\\10.0.0.5\scan\kim", "u", "p")
    b = cs.SmbShare(r"\\10.0.0.5\scan\lee", "u", "p")
    a.close()
    assert closed == []                                    # b 가 아직 씀
    a.close()                                              # 두 번 닫아도 셈이 틀어지지 않음
    b.close()
    assert closed == ["10.0.0.5"]


# ── 캘린더: 확인 대기 등록 때 태그의 장애처리·지원 구분 유지, 자정에 끝나는 일정 ──
def test_register_waiting_keeps_tag_extras(db, eng, make_site):
    from database import CalendarLink, CalendarEvent, Incident, Schedule
    from routers import gcal
    db.add(CalendarLink(engineer_id=eng.id, url="", start_date="2026-11-01"))
    s = make_site("가나병원")
    db.commit()
    gcal.sync_engineer(db, eng.id, events=([{"key": "e1", "summary": "[점검 및 기술지원/장애처리] 없는병원 - 테스터",
                                             "date": "2026-12-02", "end": "", "desc": ""}], 1, ("2026-11-01", "2027-06-01")))
    db.commit()
    row = db.query(CalendarEvent).one()
    assert row.state == gcal.ST_WAIT
    gcal.register_event(eng.id, row.id, gcal.RegisterIn(kind="점검", site_id=s.id, sub_type="월간"), db)
    sch = Schedule.query(db).one()
    assert "기술지원" in (sch.extra_types or "") and Incident.query(db).filter(Incident.entry_id == sch.id).count() == 1


def test_end_day_midnight_is_same_day():
    from datetime import datetime as dt
    from routers import gcal
    ev = {"DTEND": types.SimpleNamespace(dt=dt(2026, 12, 3, 0, 0))}
    assert gcal._end_day(ev, "2026-12-02") == ""           # 12/2 22:00 ~ 12/3 00:00 = 하루
    ev = {"DTEND": types.SimpleNamespace(dt=dt(2026, 12, 3, 9, 0))}
    assert gcal._end_day(ev, "2026-12-02") == "2026-12-03"


# ── 아침 알림: Discord 멘션 그대로 붙여 넣기, 구역 오류는 '불러오지 못함' ──
def test_discord_mention_pasted_as_is():
    from routers.notify import clean_mention
    assert clean_mention("<@123456789012345678>") == "123456789012345678"
    assert clean_mention("<@!123456789012345678>") == "123456789012345678"
    assert clean_mention("@U0ABC1234") == "U0ABC1234"


def test_digest_section_failure_is_visible(db, eng, monkeypatch, caplog):
    from datetime import datetime as dt
    from routers import notify, vulns
    monkeypatch.setattr(vulns, "todo_counts", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("깨짐")))
    out = notify.build_digest(db, eng.id, dt(2026, 12, 21, 9, 0))
    text = str(out)
    assert "보안 권고 — 불러오지 못함" in text and "아침 알림 구역 실패" in caplog.text


# ── To Do: 오늘 끝나는 워런티(D-0) ──
def test_todo_warranty_d0(db, eng, make_site):
    from datetime import date
    from routers import todos
    s = make_site("가나병원")
    db.add(Device(id="w0", site_id=s.id, name="DB01", warranty=date.today().isoformat(), status="운영중"))
    db.commit()
    items = todos.compute(db, eng.id, date.today().isoformat())
    w = [t for t in items if t["key"] == "go:warr"]
    assert w and "D-0" in w[0]["sub"]


# ── 팀 주간보고서: 사용 중지된 엔지니어도 실명 ──
def test_team_report_name_of_suspended(db):
    from database import Engineer
    from routers import team
    e = Engineer(id=str(uuid.uuid4()), name="김철수")
    db.add(e)
    db.commit()
    assert team._gone(db, e.id)["name"] == "김철수 (사용 중지)"
    assert team._gone(db, "없음")["name"] == "(사용 중지된 계정)"


# ── EOS: 연장 지원 종료 미발표(N) = 연장 지원만 ──
def test_eos_extended_support_not_announced():
    import eos_match
    assert eos_match.status_of("2025-01-01", "2024-01-01", "N", "2026-12-25") == "ext"
    assert eos_match.status_of("2025-01-01", "2024-01-01", "2026-01-01", "2026-12-25") == "end"


# ── 보안 권고: '신규' 기준 = 전체에서 처음 가져온 날 ──
def test_vulns_first_day_is_global(db, eng):
    from database import VulnAdvisory
    from routers import vulns
    db.add_all([VulnAdvisory(id="a1", source="kisa", ext_id="1", title="옛 글", published="2025-01-01", first_seen="2025-01-02T00:00"),
                VulnAdvisory(id="a2", source="kisa", ext_id="2", title="새 글", published="2026-12-24", first_seen="2026-12-24T09:00")])
    db.commit()
    assert vulns.list_vulns(eng.id, days=30, db=db)["first_day"] == "2025-01-02"


# ── 예전 기술지원 저장 API: 보낸 칸만 고침 ──
def test_legacy_workplan_save_keeps_unsent_fields(db, eng):
    from routers import technotes
    wp = database.new_workplan(db, eng.id, "작업", work_date="2026-12-20", site="가나", status="완료", purpose="목적", worker="김")
    db.commit()
    technotes.create_work_plan(eng.id, technotes.WorkPlanIn(id=wp.id, title="작업 수정"), db)
    db.expire_all()
    got = database.WorkPlan.query(db).filter(database.WorkPlan.id == wp.id).one()
    assert (got.title, got.status, got.purpose, got.worker) == ("작업 수정", "완료", "목적", "김")


def test_note_draft_parts_not_list(db, eng):
    from routers import technotes
    wp = database.new_workplan(db, eng.id, "작업", work_date="2026-12-20", site="가나")
    wp.e.parts = "null"
    db.commit()
    assert technotes.entry_note_draft(wp.e)["title"]


# ── SSH 작업 기록: DB 에 못 넣어도 접속은 엶 ──
def test_rec_start_db_failure_keeps_connection(tmp_path, monkeypatch):
    from routers import remote
    import sshrec
    monkeypatch.setattr(sshrec, "abs_path", lambda rel: str(tmp_path / "r.cast"))

    class BadDb:
        def add(self, x): pass
        def commit(self): raise RuntimeError("database is locked")
        def rollback(self): pass
        def close(self): pass
    monkeypatch.setattr(remote.database, "SessionLocal", lambda: BadDb())
    rec, err = remote._rec_start({"log_id": "L1", "eng": "e", "vm_id": "v", "server": "s", "username": "u", "host": "h",
                                  "started": "2026-12-25 10:00"}, 80, 24)
    assert rec is None and "DB" in err and not (tmp_path / "r.cast").exists()


# ── 테스트 VM: 풀 밖 VM 이 쓰는 번호는 건너뜀 ──
def test_vmid_skips_number_used_outside_pool(db):
    from routers import testvm

    class P:
        def vms(self): return []
        def id_free(self, n): return n != 7000
    cfg = {"proxmox": {"vmid_min": 7000, "vmid_max": 7005}}
    assert testvm._vmid_free(db, cfg, P()) == 7001


# ── 로그인 잠금: 아이디 + IP ──
def test_login_lock_is_per_ip(db, monkeypatch):
    from routers import auth
    from database import User, Engineer
    db.add(Engineer(id="e9", name="홍"))
    db.add(User(id="u9", username="hong", password=auth.hash_pw("pw-12345678"), engineer_id="e9", approved=True, approved_at="x"))
    db.commit()
    auth._login_fails.clear()

    def req(ip):
        return types.SimpleNamespace(headers={"x-real-ip": ip}, client=None, url=types.SimpleNamespace(scheme="https"))
    for _ in range(auth.LOGIN_MAX_FAIL):
        with pytest.raises(HTTPException):
            auth.login(auth.LoginIn(username="hong", password="wrong"), req("10.0.0.9"), Response(), db)
    with pytest.raises(HTTPException) as e:
        auth.login(auth.LoginIn(username="hong", password="pw-12345678"), req("10.0.0.9"), Response(), db)
    assert e.value.status_code == 429                      # 틀린 곳은 잠김
    try:
        auth.login(auth.LoginIn(username="hong", password="pw-12345678"), req("10.0.0.1"), Response(), db)
    except HTTPException as x:
        assert x.status_code != 429                        # 본인 PC 는 막히지 않음
    auth._login_fails.clear()


# ── 개발 체크리스트 상태 값 ──
def test_dev_checklist_status_checked(monkeypatch, tmp_path):
    from routers import development
    data = {"sections": [{"items": [{"id": "a", "status": "예정"}]}]}
    monkeypatch.setattr(development, "load_checklist", lambda: data)
    monkeypatch.setattr(development, "DEV_CHECKLIST_FILE", str(tmp_path / "dev.json"))   # git 추적 파일을 건드리지 않게
    with pytest.raises(HTTPException) as e:
        development.update_item("a", development.ItemUpdate(status="아무거나"))
    assert e.value.status_code == 400 and data["sections"][0]["items"][0]["status"] == "예정"
    development.update_item("a", development.ItemUpdate(status="완료"))
    assert (tmp_path / "dev.json").exists() and not list(tmp_path.glob("*.tmp"))       # 임시 파일 → 바꿔치기


# ── 개인 일정: 하루짜리 끝 시간 < 시작 시간 거부 ──
def test_personal_end_before_start(db, eng):
    from routers import personal
    with pytest.raises(HTTPException) as e:
        personal.add_event(eng.id, personal.EventIn(day="2026-12-25", title="시험", time="15:00", end_time="09:00"), db)
    assert "끝 시간" in e.value.detail
    ev = personal.add_event(eng.id, personal.EventIn(day="2026-12-25", end_day="2026-12-26", title="밤샘", time="22:00", end_time="06:00"), db)
    with pytest.raises(HTTPException):
        personal.update_event(eng.id, ev["id"], personal.EventUpdate(end_day=""), db)   # 하루로 바꾸면 순서가 틀림


# ── 이슈 수정: 사이트를 빈 값으로 못 바꿈 ──
def test_issue_site_cannot_be_blank(db, eng, make_site):
    from routers import issues
    s = make_site("가나병원")
    iss = issues.create_issue(eng.id, issues.IssueIn(site_id=s.id, title="이슈"), db)
    with pytest.raises(HTTPException):
        issues.update_issue(eng.id, iss["id"], issues.IssueUpdate(site_id=""), db)


def test_pve_id_free_only_400_means_taken(monkeypatch):
    from vmplat import proxmox
    p = proxmox.Proxmox.__new__(proxmox.Proxmox)
    for err, free in [("Proxmox 400: VM 7000 already exists", False), ("Proxmox 403: Permission check failed", True),
                      ("Proxmox 연결 실패: ConnectTimeout", True)]:
        monkeypatch.setattr(p, "_call", lambda *a, e=err: (_ for _ in ()).throw(proxmox.PveError(e)), raising=False)
        assert p.id_free(7000) is free
    monkeypatch.setattr(p, "_call", lambda *a: "7001", raising=False)
    assert p.id_free(7001) is True
