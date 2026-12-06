"""entries.lead: 동행 점검의 주 담당 엔지니어 이름 (다른 엔지니어 사이트 점검에 함께 간 경우)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    cols = {c["name"] for c in inspect(op.get_bind()).get_columns("entries")}
    if "lead" not in cols:
        with op.batch_alter_table("entries") as b:
            b.add_column(sa.Column("lead", sa.String(), server_default=""))


def downgrade():
    with op.batch_alter_table("entries") as b:
        b.drop_column("lead")
