"""테스트 VM 슬랙 봇: users.slack_id, test_vms 의 슬랙 진행 메시지 위치

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-08
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

TV_COLS = ("slack_channel", "slack_ts", "slack_state")


def upgrade():
    insp = inspect(op.get_bind())
    if "slack_id" not in {c["name"] for c in insp.get_columns("users")}:
        with op.batch_alter_table("users") as b:
            b.add_column(sa.Column("slack_id", sa.String(), server_default=""))
    have = {c["name"] for c in insp.get_columns("test_vms")}
    with op.batch_alter_table("test_vms") as b:
        for c in TV_COLS:
            if c not in have:
                b.add_column(sa.Column(c, sa.String(), server_default=""))


def downgrade():
    with op.batch_alter_table("test_vms") as b:
        for c in TV_COLS:
            b.drop_column(c)
    with op.batch_alter_table("users") as b:
        b.drop_column("slack_id")
