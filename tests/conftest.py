"""SE Portal 업무 규칙 테스트 공통 설정.

운영 DB(data/portal.db)를 절대 건드리지 않도록, 어떤 라우터보다 먼저 database 모듈의 엔진을
메모리 SQLite 로 바꿔 끼운다. 테스트마다 빈 DB 를 새로 만든다.

실행:  cd /opt/se-portal && venv/bin/python -m pytest -q tests
"""
import os
import sys
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import database  # noqa: E402

_PROD_URL = database.DATABASE_URL


def _memory_engine():
    return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


# 모듈을 불러오는 순간부터 운영 DB 대신 메모리 DB (from database import SessionLocal 로 가져간 곳도 같은 객체라 함께 바뀜)
database.engine = _memory_engine()
database.SessionLocal.configure(bind=database.engine)


@pytest.fixture
def db():
    eng = _memory_engine()
    database.Base.metadata.create_all(eng)
    database.engine = eng
    database.SessionLocal.configure(bind=eng)
    s = database.SessionLocal()
    assert str(s.get_bind().url) != _PROD_URL           # 안전장치: 운영 DB 면 즉시 실패
    yield s
    s.close()
    eng.dispose()


@pytest.fixture
def eng(db):
    e = database.Engineer(id=str(uuid.uuid4()), name="테스터")
    db.add(e)
    db.commit()
    return e


@pytest.fixture
def make_site(db, eng):
    def _make(name="가나병원", **kw):
        s = database.Site(id=str(uuid.uuid4()), engineer_id=eng.id, name=name, **kw)
        db.add(s)
        db.commit()
        return s
    return _make


@pytest.fixture(autouse=True)
def _no_libreoffice(monkeypatch):
    """워드 → PDF 변환(docpdf, LibreOffice)은 테스트에서 돌리지 않는다 — 기본은 '변환 실패'. 필요한 테스트가 바꿔 끼움."""
    import docpdf
    monkeypatch.setattr(docpdf, "to_pdf", lambda src, dst: False)


@pytest.fixture(autouse=True)
def _holidays_builtin(monkeypatch, tmp_path):
    """공휴일은 직접 적은 표(BUILTIN)만 — 서버에 받아 둔 data/holidays_fetched.json(git 제외)에 따라 결과가 달라지지 않게."""
    import holidays_kr
    monkeypatch.setattr(holidays_kr, "FETCHED_PATH", str(tmp_path / "holidays_fetched.json"))
    holidays_kr._merge({})
    yield
    holidays_kr._merge({})
