"""Alembic 마이그레이션 (database._migrate, migrations/)."""
import os

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

import database

ROOT = database.BASE_DIR


def _engine():
    return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


def _script():
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    return ScriptDirectory.from_config(cfg)


def _version(eng):
    with eng.connect() as c:
        return c.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _diffs(eng):
    legacy = {"rack_models", "doc_templates", "alembic_version"}
    def include(obj, name, type_, reflected, compare_to):
        tbl = name if type_ == "table" else getattr(getattr(obj, "table", None), "name", "")
        return tbl not in legacy
    with eng.connect() as c:
        ctx = MigrationContext.configure(c, opts={"include_object": include, "compare_type": False})
        return compare_metadata(ctx, database.Base.metadata)


def test_single_head():
    assert len(_script().get_heads()) == 1, "마이그레이션 갈래가 둘 이상 — down_revision 을 확인"


def test_every_revision_has_downgrade_and_chain():
    revs = list(_script().walk_revisions())
    assert revs[-1].revision == database.BASELINE_REV               # 맨 처음은 기준점
    for r in revs:
        assert hasattr(r.module, "upgrade") and hasattr(r.module, "downgrade")


def test_fresh_db_is_stamped_head():
    eng = _engine()
    database.Base.metadata.create_all(eng)
    database._migrate(eng, was_empty=True)
    assert _version(eng) == _script().get_current_head()
    assert _diffs(eng) == []


def test_existing_db_without_version_gets_baseline_then_upgrades():
    """운영 DB 처럼 버전 표시가 없고 인덱스 2개가 빠진 DB → 0001 로 표시한 뒤 0002 가 인덱스를 만든다."""
    eng = _engine()
    database.Base.metadata.create_all(eng)
    with eng.begin() as c:
        c.execute(text("DROP INDEX ix_rack_items_parent_device_id"))
        c.execute(text("DROP INDEX ix_racks_room_id"))
    assert _diffs(eng) != []
    database._migrate(eng, was_empty=False)
    assert _version(eng) == _script().get_current_head()
    idx = {i["name"] for i in inspect(eng).get_indexes("rack_items")} | {i["name"] for i in inspect(eng).get_indexes("racks")}
    assert {"ix_rack_items_parent_device_id", "ix_racks_room_id"} <= idx
    assert _diffs(eng) == []


def test_migrate_is_idempotent():
    eng = _engine()
    database.Base.metadata.create_all(eng)
    database._migrate(eng, was_empty=False)
    database._migrate(eng, was_empty=False)                        # 재시작해도 아무 일 없음
    assert _version(eng) == _script().get_current_head()


def test_legacy_tables_never_dropped():
    eng = _engine()
    database.Base.metadata.create_all(eng)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE rack_models (id VARCHAR PRIMARY KEY)"))
    database._migrate(eng, was_empty=False)
    assert inspect(eng).has_table("rack_models")
    assert _diffs(eng) == []
