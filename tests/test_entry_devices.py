"""대상 장비 연결 (entry_devices) — 공통 입력 창 저장·읽기, 삭제 시 정리, 장비 이력, 마이그레이션 0003."""
import os
import uuid

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

import database
from database import Device, Schedule, WorkPlan, Incident, EntryDevice, get_device_ids, set_device_ids
from routers.entries import EntryIn, _save, get_entry
from routers.sites import device_history, delete_device


@pytest.fixture
def site_devs(db, eng, make_site):
    s = make_site("가나병원")
    devs = []
    for n in ("DB01", "WEB01", "SAN01"):
        d = Device(id=str(uuid.uuid4()), site_id=s.id, name=n, serial_no=n + "-SN")
        db.add(d)
        devs.append(d)
    db.commit()
    return s, devs


def save(db, eng, site, types, device_ids=None, entry_id=None, **kw):
    data = EntryIn(types=types, title=kw.pop("title", "작업"), day=kw.pop("day", "2026-12-02"), site_id=site.id,
                   status=kw.pop("status", "예정"), device_ids=device_ids, **kw)
    return _save(db, eng.id, data, entry_id)


def links(db):
    return sorted((r.kind, r.device_id) for r in db.query(EntryDevice).all())


def test_save_and_read_keeps_order(db, eng, site_devs):
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["기술지원"], [c.id, a.id, c.id])
    assert get_entry(eng.id, r["id"], db)["device_ids"] == [c.id, a.id]          # 중복 제거, 고른 순서


def test_none_keeps_existing_and_empty_clears(db, eng, site_devs):
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["점검"], [a.id, b.id])
    save(db, eng, s, ["점검"], None, entry_id=r["id"], title="제목만 고침")
    assert get_entry(eng.id, r["id"], db)["device_ids"] == [a.id, b.id]
    save(db, eng, s, ["점검"], [], entry_id=r["id"])
    assert get_entry(eng.id, r["id"], db)["device_ids"] == []


def test_other_site_device_ignored(db, eng, site_devs, make_site):
    s, (a, b, c) = site_devs
    other = make_site("다라병원")
    od = Device(id=str(uuid.uuid4()), site_id=other.id, name="X")
    db.add(od); db.commit()
    r = save(db, eng, s, ["기술지원"], [od.id, a.id])
    assert get_entry(eng.id, r["id"], db)["device_ids"] == [a.id]


def test_move_between_tables_keeps_devices(db, eng, site_devs):
    """기술지원 → 점검 → 장애처리만 으로 구분을 바꿔도 대상 장비는 따라간다 (옛 표의 연결은 사라짐)."""
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["기술지원"], [a.id, b.id])
    r2 = save(db, eng, s, ["점검"], None, entry_id=r["id"])
    assert r2["kind"] == "schedule" and get_entry(eng.id, r2["id"], db)["device_ids"] == [a.id, b.id]
    assert links(db) == sorted([("schedule", a.id), ("schedule", b.id)])
    r3 = save(db, eng, s, ["장애처리"], None, entry_id=r2["id"])
    assert r3["kind"] == "incident"
    assert links(db) == sorted([("incident", a.id), ("incident", b.id)])


def test_inspection_with_incident_links_both(db, eng, site_devs):
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["점검", "장애처리"], [a.id])
    assert links(db) == [("incident", a.id), ("schedule", a.id)]
    save(db, eng, s, ["점검"], None, entry_id=r["id"])                           # 장애처리 체크 해제 → 장애 삭제
    assert links(db) == [("schedule", a.id)]


def test_delete_record_removes_links(db, eng, site_devs):
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["점검"], [a.id])
    db.delete(db.get(Schedule, r["id"])); db.commit()
    assert links(db) == []


def test_delete_device_removes_links(db, eng, site_devs):
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["기술지원"], [a.id, b.id])
    delete_device(eng.id, s.id, a.id, db)
    assert get_entry(eng.id, r["id"], db)["device_ids"] == [b.id]


def test_delete_site_removes_links(db, eng, site_devs):
    s, (a, b, c) = site_devs
    save(db, eng, s, ["점검"], [a.id])
    db.delete(s); db.commit()
    assert links(db) == []


def test_prune_orphans(db, eng, site_devs):
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["기술지원"], [a.id])
    db.query(WorkPlan).filter(WorkPlan.id == r["id"]).delete()                      # 이벤트를 거치지 않는 삭제
    db.add(EntryDevice(kind="schedule", entry_id="없는-일정", device_id=b.id, pos=0))
    db.commit()
    assert len(links(db)) == 2
    database._prune_entry_devices()
    db.expire_all()
    assert links(db) == []


def test_device_history_uses_links(db, eng, site_devs):
    s, (a, b, c) = site_devs
    save(db, eng, s, ["점검"], [a.id], title="정기점검", day="2026-12-01")
    save(db, eng, s, ["기술지원"], [a.id, b.id], title="펌웨어", day="2026-12-02")
    save(db, eng, s, ["장애처리"], [b.id], title="디스크 장애", day="2026-12-03")
    titles = lambda d: sorted(x["title"] for x in device_history(eng.id, s.id, d.id, db)["items"])
    assert titles(a) == ["정기점검", "펌웨어"]
    assert titles(b) == ["디스크 장애", "펌웨어"]
    assert titles(c) == []


# ── 마이그레이션 0003: 쉼표 열 → 연결 표 ──
def _old_schema_db():
    """0002 상태(device_ids 열 있음, entry_devices 없음)의 DB."""
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    database.Base.metadata.create_all(eng)
    with eng.begin() as c:
        c.execute(text("DROP TABLE entry_devices"))
        for t in ("schedules", "workplans", "incidents"):
            c.execute(text(f"ALTER TABLE {t} ADD COLUMN device_ids VARCHAR DEFAULT ''"))
        c.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
        c.execute(text("INSERT INTO alembic_version VALUES ('0002')"))
        c.execute(text("INSERT INTO engineers (id, name) VALUES ('e1', '테스터')"))
        c.execute(text("INSERT INTO sites (id, engineer_id, name) VALUES ('s1', 'e1', '가나')"))
        for d in ("d1", "d2", "d3"):
            c.execute(text("INSERT INTO devices (id, site_id, name) VALUES (:d, 's1', :d)"), {"d": d})
        c.execute(text("INSERT INTO schedules (id, site_id, engineer_id, title, sched_date, memo, device_ids) "
                       "VALUES ('x1', 's1', 'e1', '정기점검', '2026-12-01', '메모 그대로', 'd3,d1,없는장비,d3')"))
        c.execute(text("INSERT INTO workplans (id, engineer_id, title, work_date, device_ids) VALUES ('x1', 'e1', '연동', '2026-12-01', '')"))
        c.execute(text("INSERT INTO workplans (id, engineer_id, title, work_date, device_ids) VALUES ('wp-1', 'e1', '지원', '2026-12-02', 'd2')"))
        c.execute(text("INSERT INTO incidents (id, engineer_id, title, device_ids, symptom) VALUES ('i1', 'e1', '장애', 'd1,d2', '증상')"))
    return eng


def test_migration_0003_moves_values_and_drops_columns():
    eng = _old_schema_db()
    database._migrate(eng, was_empty=False)
    with eng.connect() as c:
        rows = c.execute(text("SELECT kind, entry_id, device_id, pos FROM entry_devices ORDER BY kind, entry_id, pos")).fetchall()
        assert [tuple(r) for r in rows] == [("incident", "i1", "d1", 0), ("incident", "i1", "d2", 1),
                                            ("schedule", "x1", "d3", 0), ("schedule", "x1", "d1", 1),
                                            ("workplan", "wp-1", "d2", 0)]
        assert c.execute(text("SELECT memo FROM schedules WHERE id='x1'")).scalar() == "메모 그대로"      # 다른 칸은 그대로
        assert c.execute(text("SELECT symptom FROM incidents WHERE id='i1'")).scalar() == "증상"
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0003"
    for t in ("schedules", "workplans", "incidents"):
        assert "device_ids" not in {col["name"] for col in inspect(eng).get_columns(t)}


def test_migration_0003_downgrade_restores_columns():
    from alembic import command
    from alembic.config import Config
    eng = _old_schema_db()
    database._migrate(eng, was_empty=False)
    cfg = Config(os.path.join(database.BASE_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(database.BASE_DIR, "migrations"))
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0002")
    with eng.connect() as c:
        assert c.execute(text("SELECT device_ids FROM schedules WHERE id='x1'")).scalar() == "d3,d1"
        assert c.execute(text("SELECT device_ids FROM incidents WHERE id='i1'")).scalar() == "d1,d2"
    assert not inspect(eng).has_table("entry_devices")
