"""entries.percall: 퍼콜(건당 유상 지원) 표시 — 구분과 상관없이 붙고, 점검도 사이트 없이 고객사 이름만으로 저장할 수 있다

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    cols = {c["name"] for c in inspect(op.get_bind()).get_columns("entries")}
    if "percall" not in cols:
        with op.batch_alter_table("entries") as b:
            b.add_column(sa.Column("percall", sa.Boolean(), server_default=sa.false()))


def downgrade():
    with op.batch_alter_table("entries") as b:
        b.drop_column("percall")
