"""Alembic 실행 환경.

- 포털 시작 시(database._migrate)에는 열려 있는 연결을 config.attributes["connection"] 으로 받아 쓴다.
- 명령줄(venv/bin/alembic ...)에서는 database.DATABASE_URL(운영 DB)에 붙는다.
- SQLite 는 ALTER 가 제한적이라 render_as_batch=True (열 변경은 batch_alter_table 로).
"""
import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database  # noqa: E402

config = context.config
target_metadata = database.Base.metadata

# 모델에는 없지만 운영 DB 에 남아 있는 옛 테이블 — 지우자는 초안을 만들지 않는다 (데이터 보호)
LEGACY_TABLES = {"rack_models", "doc_templates", "alembic_version",
                 "zz_schedules_0004", "zz_workplans_0004", "zz_incidents_0004", "zz_entry_devices_0004"}   # 0004 이전 표 보관본


def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table" and name in LEGACY_TABLES:
        return False
    if type_ == "index" and getattr(getattr(obj, "table", None), "name", "") in LEGACY_TABLES:
        return False
    return True


def _configure(conn):
    context.configure(connection=conn, target_metadata=target_metadata, render_as_batch=True,
                      include_object=include_object, compare_type=False)
    with context.begin_transaction():
        context.run_migrations()


conn = config.attributes.get("connection")
if conn is not None:
    _configure(conn)
else:
    if config.config_file_name:
        fileConfig(config.config_file_name)
    if context.is_offline_mode():
        context.configure(url=database.DATABASE_URL, target_metadata=target_metadata, render_as_batch=True,
                          include_object=include_object, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
    else:
        with create_engine(database.DATABASE_URL).connect() as c:
            _configure(c)
            c.commit()
