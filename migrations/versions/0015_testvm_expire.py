"""테스트 VM 기한 처리: 기한 지나 꺼 둔 때(stopped_at)·보낸 기한 알림(expire_note)

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-12
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

STR_COLS = ("stopped_at", "expire_note")


def upgrade():
    have = {c["name"] for c in inspect(op.get_bind()).get_columns("test_vms")}
    with op.batch_alter_table("test_vms") as b:
        for c in STR_COLS:
            if c not in have:
                b.add_column(sa.Column(c, sa.String(), server_default=""))


def downgrade():
    with op.batch_alter_table("test_vms") as b:
        for c in STR_COLS:
            b.drop_column(c)
