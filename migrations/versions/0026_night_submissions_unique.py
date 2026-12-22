"""야간·휴일 지원 보고서 제출 — night_submissions (engineer_id, month) 유일 인덱스

직접 제출과 자동 제출(1일 00시)이 같은 순간에 들어오면 같은 달 사본이 2건 생길 수 있었다.
인덱스를 만들기 전에 이미 겹친 것이 있으면 가장 늦게 제출한 1건만 남긴다(같은 달 사본이라 나머지는 덮어써질 내용).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-22
"""
from alembic import op
from sqlalchemy import inspect

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

NAME = "uq_night_submissions_eng_month"


def upgrade():
    bind = op.get_bind()
    if NAME in {i["name"] for i in inspect(bind).get_indexes("night_submissions")}:
        return                                  # create_all 이 처음 만든 DB 는 이미 있음
    # 겹친 줄: 엔지니어·달마다 submitted_at 이 가장 늦은 것(같으면 rowid 가 큰 것)만 남김
    op.execute("""
        DELETE FROM night_submissions WHERE rowid NOT IN (
            SELECT rowid FROM (
                SELECT rowid, ROW_NUMBER() OVER (PARTITION BY engineer_id, month
                                                 ORDER BY submitted_at DESC, rowid DESC) AS n
                FROM night_submissions) WHERE n = 1)
    """)
    op.create_index(NAME, "night_submissions", ["engineer_id", "month"], unique=True)


def downgrade():
    op.drop_index(NAME, table_name="night_submissions")
