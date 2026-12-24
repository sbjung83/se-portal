"""사이트 관리 — 사이트·장비 삭제 때 프로젝트 연결·전산실 배경 그림 정리, 사이트 엑셀의 지원 남은 날, 사이트 이슈 등록 검사."""
import os
import uuid
from datetime import date, timedelta

import pytest

from database import Device, Project, ProjectDevice, RackRoom, SupportContract, SupportContractDevice
from routers import sites, racks, projects


def _proj(db, eng, site, dev=None):
    p = Project(id=str(uuid.uuid4()), engineer_id=eng.id, name="서버 구축", site_id=site.id, customer=site.name)
    db.add(p)
    pd = ProjectDevice(id=str(uuid.uuid4()), project_id=p.id, name="SRV01", device_id=dev.id if dev else "")
    db.add(pd)
    db.commit()
    return p, pd


def _dev(db, site, name="SRV01", **kw):
    d = Device(id=str(uuid.uuid4()), site_id=site.id, name=name, **kw)
    db.add(d)
    db.commit()
    return d


@pytest.fixture
def no_files(monkeypatch, tmp_path):
    """업로드 폴더를 임시 폴더로 (운영 uploads/ 를 건드리지 않게)."""
    monkeypatch.setattr(sites, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(racks, "ROOM_DIR", str(tmp_path / "rack_rooms"))
    os.makedirs(tmp_path / "rack_rooms")
    return tmp_path


def test_delete_site_keeps_project_editable(db, eng, make_site, no_files):
    s = make_site("가나병원")
    d = _dev(db, s)
    p, pd = _proj(db, eng, s, d)
    sites.delete_site(eng.id, s.id, db)
    db.expire_all()
    p = db.get(Project, p.id)
    assert p.site_id == "" and p.customer == "가나병원"        # 프로젝트는 남고 고객사 이름은 그대로
    assert db.get(ProjectDevice, pd.id).device_id == ""        # 지운 장비와 연결이 끊겨 '미등록'으로 보임
    projects._apply(p, {"name": "서버 구축 2차"}, eng.id, db)   # 고치기 전에는 400 '사이트를 찾을 수 없습니다'
    assert p.name == "서버 구축 2차"


def test_delete_device_unlinks_project_device(db, eng, make_site):
    s = make_site()
    d = _dev(db, s)
    other = _dev(db, s, "SRV02")
    p, pd = _proj(db, eng, s, d)
    pd2 = ProjectDevice(id=str(uuid.uuid4()), project_id=p.id, name="SRV02", device_id=other.id)
    db.add(pd2); db.commit()
    sites.delete_device(eng.id, s.id, d.id, db)
    db.expire_all()
    assert db.get(ProjectDevice, pd.id).device_id == ""
    assert db.get(ProjectDevice, pd2.id).device_id == other.id   # 다른 장비 연결은 그대로
    assert projects.register_pdevs(eng.id, p.id, db)["created"] == 1   # 미등록이 되어 다시 등록된다(고치기 전에는 건너뜀)
    db.expire_all()
    assert db.get(ProjectDevice, pd.id).device_id not in ("", d.id)


def test_delete_site_removes_room_background(db, eng, make_site, no_files):
    s = make_site()
    bg = "room-bg.png"
    (no_files / "rack_rooms" / bg).write_bytes(b"x")
    (no_files / "rack_rooms" / "other.png").write_bytes(b"x")
    db.add(RackRoom(id=str(uuid.uuid4()), site_id=s.id, name="전산실", bg_image=bg)); db.commit()
    sites.delete_site(eng.id, s.id, db)
    assert not (no_files / "rack_rooms" / bg).exists()
    assert (no_files / "rack_rooms" / "other.png").exists()      # 다른 사이트 그림은 남음


def test_export_support_days_follow_contract(db, eng, make_site, monkeypatch):
    s = make_site()
    soon = (date.today() + timedelta(days=30)).isoformat()
    later = (date.today() + timedelta(days=400)).isoformat()
    d1 = _dev(db, s, "A-워런티만", warranty=soon)
    d2 = _dev(db, s, "B-백계약", warranty=soon)                   # 워런티는 곧 끝나도 백계약으로 이어짐
    c = SupportContract(id=str(uuid.uuid4()), site_id=s.id, kind="백계약", start_date=date.today().isoformat(), end_date=later)
    db.add(c); db.add(SupportContractDevice(id=str(uuid.uuid4()), contract_id=c.id, device_id=d2.id)); db.commit()
    got = {}
    monkeypatch.setattr(sites, "_xl_response", lambda wb, fn: got.setdefault("wb", wb))
    sites.export_sites(eng.id, db=db)
    ws = got["wb"]["장비"]
    assert ws.cell(row=1, column=12).value == "지원 남은 날"
    rows = {ws.cell(row=r, column=2).value: ws.cell(row=r, column=12) for r in (2, 3)}
    assert rows["A-워런티만"].value == 30 and rows["A-워런티만"].font.color.rgb.endswith("DC2626")
    assert rows["B-백계약"].value == 400 and not rows["B-백계약"].font.bold


# ── 사이트 이슈 등록 검사 (routers/issues.py) ─────────────
def test_issue_needs_own_site_and_valid_values(db, eng, make_site):
    from fastapi import HTTPException
    import database
    from routers import issues
    mine = make_site("가나병원")
    other_eng = database.Engineer(id=str(uuid.uuid4()), name="다른 사람"); db.add(other_eng); db.commit()
    theirs = database.Site(id=str(uuid.uuid4()), engineer_id=other_eng.id, name="다른 병원"); db.add(theirs); db.commit()
    for sid in ("없는-사이트", theirs.id):                 # 고치기 전에는 둘 다 이슈가 만들어졌음
        with pytest.raises(HTTPException) as ei:
            issues.create_issue(eng.id, issues.IssueIn(site_id=sid, title="디스크 경고"), db)
        assert ei.value.status_code == 400
    assert theirs.issues == []
    for bad in ({"title": "  "}, {"severity": "매우 높음"}, {"status": "닫힘"}):
        with pytest.raises(HTTPException):
            issues.create_issue(eng.id, issues.IssueIn(site_id=mine.id, **{"title": "x", **bad}), db)
    r = issues.create_issue(eng.id, issues.IssueIn(site_id=mine.id, title=" 디스크 경고 ", severity=None), db)
    assert (r["title"], r["severity"], r["status"], r["site_name"]) == ("디스크 경고", "보통", "오픈", "가나병원")
    with pytest.raises(HTTPException):
        issues.update_issue(eng.id, r["id"], issues.IssueUpdate(status="닫힘"), db)
    assert issues.update_issue(eng.id, r["id"], issues.IssueUpdate(status="완료"), db)["status"] == "완료"
    other = make_site("다라병원")                                   # 수정 창에서 사이트 바꾸기 (예전엔 말없이 무시)
    assert issues.update_issue(eng.id, r["id"], issues.IssueUpdate(site_id=other.id), db)["site_name"] == "다라병원"
    for sid in ("없는-사이트", theirs.id):
        with pytest.raises(HTTPException):
            issues.update_issue(eng.id, r["id"], issues.IssueUpdate(site_id=sid), db)
