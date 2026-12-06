"""대상 장비 연결 (entry_devices) — 공통 입력 창 저장·읽기, 삭제 시 정리, 장비 이력, 마이그레이션 0003."""
import os
import uuid

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

import database
from database import Device, Schedule, WorkPlan, Incident, Entry, EntryDevice, get_device_ids, set_device_ids, remove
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
    """(입력 종류, 장비) — 종류는 그 입력이 지금 점검 / 기술지원 / 장애처리만 중 무엇인지."""
    kind = lambda e: "schedule" if e.is_check else "workplan" if e.has_plan else "incident"
    ents = {e.id: e for e in db.query(Entry).all()}
    return sorted((kind(ents[r.entry_id]) if r.entry_id in ents else "?", r.device_id) for r in db.query(EntryDevice).all())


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


def test_inspection_with_incident_shares_links(db, eng, site_devs):
    """점검 + 장애처리는 입력 한 줄 → 장비 연결도 하나. 장애처리를 빼도 점검의 장비는 그대로."""
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["점검", "장애처리"], [a.id])
    assert links(db) == [("schedule", a.id)]
    assert get_entry(eng.id, r["inc_id"], db)["device_ids"] == [a.id]           # 장애 id 로 열어도 같음
    save(db, eng, s, ["점검"], None, entry_id=r["id"])
    assert links(db) == [("schedule", a.id)]


def test_delete_inspection_keeps_incident_alone(db, eng, site_devs):
    """일정만 지우면 장애 기록은 단독으로 남고(id = 장애 id) 장비 연결도 따라간다."""
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["점검", "장애처리"], [a.id, b.id])
    remove(db, Schedule.query(db).filter(Schedule.id == r["id"]).one()); db.commit()
    assert Schedule.query(db).count() == 0
    inc = Incident.query(db).one()
    assert inc.id == r["inc_id"] and inc.entry_id == ""
    assert get_entry(eng.id, r["inc_id"], db)["device_ids"] == [a.id, b.id]
    assert links(db) == sorted([("incident", a.id), ("incident", b.id)])


def test_delete_record_removes_links(db, eng, site_devs):
    s, (a, b, c) = site_devs
    r = save(db, eng, s, ["점검"], [a.id])
    remove(db, Schedule.query(db).filter(Schedule.id == r["id"]).one()); db.commit()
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
    db.query(Entry).filter(Entry.id == r["id"]).delete()                            # 이벤트를 거치지 않는 삭제
    db.add(EntryDevice(entry_id="없는-일정", device_id=b.id, pos=0))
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


# ── 마이그레이션 0003·0004: 쉼표 열 → 연결 표 → entries 한 표 ──
OLD_TABLES = """
CREATE TABLE schedules (id VARCHAR PRIMARY KEY, site_id VARCHAR NOT NULL, engineer_id VARCHAR NOT NULL, title VARCHAR NOT NULL,
  sched_date VARCHAR NOT NULL, sched_type VARCHAR, status VARCHAR, memo TEXT, extra_types VARCHAR DEFAULT '',
  end_date VARCHAR DEFAULT '', device_ids VARCHAR DEFAULT '');
CREATE TABLE workplans (id VARCHAR PRIMARY KEY, engineer_id VARCHAR, title VARCHAR NOT NULL, work_date VARCHAR, site VARCHAR,
  worker VARCHAR, reviewer VARCHAR, purpose TEXT, impact TEXT, prerequisites TEXT, mop_content TEXT, verification TEXT,
  rollback_plan TEXT, status VARCHAR, support_type VARCHAR, end_date VARCHAR DEFAULT '', device_ids VARCHAR DEFAULT '');
CREATE TABLE incidents (id VARCHAR PRIMARY KEY, engineer_id VARCHAR, title VARCHAR NOT NULL, site VARCHAR, device VARCHAR,
  severity VARCHAR, status VARCHAR, occurred_at VARCHAR, recovered_at VARCHAR, worker VARCHAR, symptom TEXT, cause TEXT,
  action TEXT, prevention TEXT, created_at VARCHAR, entry_id VARCHAR DEFAULT '', parts TEXT DEFAULT '', device_ids VARCHAR DEFAULT '');
"""


def _old_schema_db():
    """0002 상태: 세 표(+device_ids 쉼표 열), entries·entry_devices 없음."""
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    database.Base.metadata.create_all(eng)
    with eng.begin() as c:
        c.execute(text("DROP TABLE entries"))
        c.execute(text("DROP TABLE entry_devices"))
        for stmt in OLD_TABLES.split(";"):
            if stmt.strip():
                c.execute(text(stmt))
        c.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
        c.execute(text("INSERT INTO alembic_version VALUES ('0002')"))
        c.execute(text("INSERT INTO engineers (id, name) VALUES ('e1', '테스터')"))
        c.execute(text("INSERT INTO sites (id, engineer_id, name) VALUES ('s1', 'e1', '가나')"))
        for d in ("d1", "d2", "d3"):
            c.execute(text("INSERT INTO devices (id, site_id, name) VALUES (:d, 's1', :d)"), {"d": d})
        # 점검 + 연동 레코드(시간 09:30) + 함께 등록한 장애
        c.execute(text("INSERT INTO schedules (id, site_id, engineer_id, title, sched_date, sched_type, status, memo, extra_types, device_ids) "
                       "VALUES ('x1', 's1', 'e1', '정기점검', '2026-12-01', '분기', '완료', '메모', '납품', 'd3,d1,없는장비,d3')"))
        c.execute(text("INSERT INTO workplans (id, engineer_id, title, work_date, site, worker, status, support_type, purpose, mop_content) "
                       "VALUES ('x1', 'e1', '정기점검', '2026-12-01T09:30', '가나', '홍길동', '완료', '기술지원', '', 'MOP')"))
        c.execute(text("INSERT INTO incidents (id, engineer_id, title, site, status, occurred_at, symptom, entry_id, device_ids, created_at) "
                       "VALUES ('i1', 'e1', '디스크', '가나', '완료', '2026-12-01T10:00', '증상', 'x1', 'd1', '2026-12-01')"))
        # 기술지원(사이트 이름 일치 / 미등록 고객사, 예전 상태 '작업완료')
        c.execute(text("INSERT INTO workplans (id, engineer_id, title, work_date, site, worker, status, support_type, purpose, device_ids) "
                       "VALUES ('wp-1', 'e1', '지원', '2026-12-02', '가나', '홍길동', '작업완료', '유선원격,기술지원', '목적', 'd2')"))
        c.execute(text("INSERT INTO workplans (id, engineer_id, title, work_date, site, status, support_type, purpose) "
                       "VALUES ('wp-2', 'e1', '납품', '2026-12-03T14:00', '미등록고객', '계획중', '', '')"))
        # 장애처리만 / 지워진 일정을 가리키는 장애
        c.execute(text("INSERT INTO incidents (id, engineer_id, title, site, status, occurred_at, worker, parts, device_ids) "
                       "VALUES ('i2', 'e1', '전원', '가나', '처리중', '2026-12-04T08:15', '김', '[{\"name\": \"PSU\"}]', 'd2')"))
        c.execute(text("INSERT INTO incidents (id, engineer_id, title, site, status, occurred_at, entry_id) "
                       "VALUES ('i3', 'e1', '고아', '외부', '접수', '2026-12-05', 'gone')"))
    return eng


def _ents(eng):
    with eng.connect() as c:
        return {r._mapping["id"]: dict(r._mapping) for r in c.execute(text("SELECT * FROM entries"))}


def test_migration_0004_builds_entries():
    eng = _old_schema_db()
    database._migrate(eng, was_empty=False)
    E = _ents(eng)
    assert set(E) == {"x1", "wp-1", "wp-2", "i2", "i3"}
    x = E["x1"]
    assert (x["is_check"], x["has_plan"], x["day"], x["time"], x["sched_type"], x["status"], x["support"], x["memo"],
            x["worker"], x["mop_content"]) == (1, 1, "2026-12-01", "09:30", "분기", "완료", "납품", "메모", "홍길동", "MOP")
    assert (x["inc_id"], x["inc_title"], x["inc_status"], x["occurred_at"], x["symptom"]) == ("i1", "디스크", "완료", "2026-12-01T10:00", "증상")
    w = E["wp-1"]
    assert (w["is_check"], w["has_plan"], w["site_id"], w["customer"], w["status"], w["support"], w["memo"]) == \
           (0, 1, "s1", "", "완료", "기술지원,유선원격", "목적")
    w2 = E["wp-2"]
    assert (w2["site_id"], w2["customer"], w2["status"], w2["support"], w2["day"], w2["time"]) == \
           (None, "미등록고객", "예정", "기술지원", "2026-12-03", "14:00")
    i = E["i2"]
    assert (i["is_check"], i["has_plan"], i["inc_id"], i["day"], i["time"], i["site_id"], i["inc_status"], i["inc_worker"]) == \
           (0, 0, "i2", "2026-12-04", "08:15", "s1", "처리중", "김")
    assert (E["i3"]["inc_id"], E["i3"]["customer"]) == ("i3", "외부")                 # 일정이 없으면 장애처리만
    with eng.connect() as c:
        links = c.execute(text("SELECT entry_id, device_id, pos FROM entry_devices ORDER BY entry_id, pos")).fetchall()
        assert [tuple(r) for r in links] == [("i2", "d2", 0), ("wp-1", "d2", 0), ("x1", "d3", 0), ("x1", "d1", 1)]
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() >= "0004"   # head 까지(뒤 번호가 생겨도)
        assert c.execute(text("SELECT count(*) FROM zz_schedules_0004")).scalar() == 1    # 옛 표는 보관
    assert not inspect(eng).has_table("schedules")


def test_migration_0004_views_read_like_before():
    """옮긴 뒤 보기(Schedule/WorkPlan/Incident)가 예전 표와 같은 값을 준다."""
    from sqlalchemy.orm import sessionmaker
    eng = _old_schema_db()
    database._migrate(eng, was_empty=False)
    db = sessionmaker(bind=eng)()
    s = Schedule.query(db).one()
    assert (s.id, s.sched_date, s.extra_types, s.memo) == ("x1", "2026-12-01", "납품", "메모")
    plans = {p.id: p for p in WorkPlan.query(db).all()}
    assert (plans["x1"].work_date, plans["x1"].purpose, plans["x1"].support_type, plans["x1"].site) == \
           ("2026-12-01T09:30", "", "기술지원", "가나")
    assert (plans["wp-1"].site, plans["wp-1"].purpose, plans["wp-2"].site, plans["wp-2"].work_date) == \
           ("가나", "목적", "미등록고객", "2026-12-03T14:00")
    incs = {i.id: i for i in Incident.query(db).all()}
    assert (incs["i1"].entry_id, incs["i2"].entry_id, incs["i2"].site, incs["i3"].site) == ("x1", "", "가나", "외부")
    assert [i.id for i in Incident.query(db).filter(Incident.site == "가나").order_by(Incident.occurred_at)] == ["i1", "i2"]
    db.close()


def test_migration_0004_downgrade_restores_tables():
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
        assert c.execute(text("SELECT work_date, worker FROM workplans WHERE id='x1'")).fetchone() == ("2026-12-01T09:30", "홍길동")
        assert c.execute(text("SELECT entry_id, device_ids FROM incidents WHERE id='i1'")).fetchone() == ("x1", "d3,d1")
        assert c.execute(text("SELECT site, status FROM workplans WHERE id='wp-1'")).fetchone() == ("가나", "완료")
    assert not inspect(eng).has_table("entries")
