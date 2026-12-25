"""프로젝트 관리 — 장비 등록 매칭(교체 프로젝트), 사이트 변경 때 장비 연결 정리, 템플릿 태스크."""
import pytest
from fastapi import HTTPException

from database import Device, Project, ProjectDevice, ProjectTask
from routers import projects


def _proj(db, eng, site, **kw):
    p = Project(id=kw.pop("id", "p"), engineer_id=eng.id, name=kw.pop("name", "프로젝트"), site_id=site.id if site else "",
                customer=site.name if site else "", **kw)
    db.add(p); db.commit()
    return p


def _pdev(db, p, id, name, sn="", device_id=""):
    db.add(ProjectDevice(id=id, project_id=p.id, name=name, serial_no=sn, device_id=device_id)); db.commit()


def test_register_replacement_with_same_name_creates_new_device(db, eng, make_site):
    s = make_site()
    db.add(Device(id="old", site_id=s.id, name="DB01", serial_no="OLD-SN")); db.commit()
    p = _proj(db, eng, s, kind="교체")
    _pdev(db, p, "new", "DB01", "NEW-SN")                     # 이름은 같고 S/N 은 다름 = 교체한 새 서버
    r = projects.register_pdevs(eng.id, p.id, db)
    db.expire_all()
    dev_id = db.get(ProjectDevice, "new").device_id
    assert (r["created"], r["linked"]) == (1, 0)              # 고치기 전에는 옛 서버(old)에 연결
    assert dev_id != "old" and db.get(Device, dev_id).serial_no == "NEW-SN"


def test_register_matching_rules(db, eng, make_site):
    s = make_site()
    db.add_all([Device(id="sn", site_id=s.id, name="이름다름", serial_no="AB 12"),
                Device(id="nosn", site_id=s.id, name="WEB01"),
                Device(id="dup1", site_id=s.id, name="APP"), Device(id="dup2", site_id=s.id, name="APP")]); db.commit()
    p = _proj(db, eng, s)
    _pdev(db, p, "a", "아무 이름", "ab12")                    # S/N 같음(띄어쓰기·대소문자 무시) → 연결
    _pdev(db, p, "b", "web01", "X-1")                         # 사이트 장비에 S/N 이 없으면 이름으로 연결
    _pdev(db, p, "c", "APP")                                   # 같은 이름이 둘이면 어느 것인지 모름 → 새로 등록
    _pdev(db, p, "d", "NEWSRV", "")
    _pdev(db, p, "e", "NEWSRV", "")                            # 같은 이름(S/N 없음) 두 줄 = 두 대 (12-25 리뷰: 'SAN Switch' 두 대가 한 대로 등록됐음)
    r = projects.register_pdevs(eng.id, p.id, db)
    db.expire_all()
    got = {k: db.get(ProjectDevice, k).device_id for k in "abcde"}
    assert got["a"] == "sn" and got["b"] == "nosn"
    assert got["c"] not in ("dup1", "dup2", "")
    assert got["d"] != got["e"] and (r["created"], r["linked"]) == (3, 2)


def test_site_change_unlinks_devices_of_old_site(db, eng, make_site):
    a, b = make_site("A병원"), make_site("B병원")
    db.add_all([Device(id="da", site_id=a.id, name="SRV-A"), Device(id="db", site_id=b.id, name="SRV-B")]); db.commit()
    p = _proj(db, eng, a)
    _pdev(db, p, "x", "SRV-A", device_id="da")
    _pdev(db, p, "y", "SRV-B", device_id="db")                 # (예전 데이터) 이미 B 장비에 연결된 것
    projects.update_project(eng.id, p.id, projects.ProjectUpdate(site_id=b.id), db)
    db.expire_all()
    assert db.get(ProjectDevice, "x").device_id == ""          # 옛 사이트 장비 연결은 끊김 → 미등록, 새 사이트에 등록 가능
    assert db.get(ProjectDevice, "y").device_id == "db"        # 새 사이트 장비 연결은 그대로
    projects.update_project(eng.id, p.id, projects.ProjectUpdate(name="이름만 바꿈"), db)
    db.expire_all()
    assert db.get(ProjectDevice, "y").device_id == "db"        # 사이트를 안 바꾸면 손대지 않음
    projects.update_project(eng.id, p.id, projects.ProjectUpdate(site_id=""), db)
    db.expire_all()
    assert db.get(ProjectDevice, "y").device_id == ""          # 사이트 연결을 빼면 모두 끊김


def _create(db, eng, **kw):
    pid = projects.create_project(eng.id, projects.ProjectCreate(name="구축", **kw), db)["id"]
    return sorted(db.query(ProjectTask).filter(ProjectTask.project_id == pid), key=lambda t: t.order_idx)


def test_template_tasks(db, eng):
    ts = _create(db, eng, template="server", start_date="2026-12-07")
    assert len(ts) == 5 and ts[0].name == "12월 1주차: 서버 납품" and ts[0].status == "대기"
    assert (ts[1].start_date, ts[1].end_date) == ("2026-12-14", "2026-12-20")
    assert all(t.status == "완료" for t in _create(db, eng, template="storage", start_date="2026-12-07", status="완료"))
    with pytest.raises(HTTPException) as ei:                    # 고치기 전에는 조용히 템플릿만 빠진 채 등록됨
        _create(db, eng, template="server", start_date="2026/12/07")
    assert ei.value.status_code == 400
