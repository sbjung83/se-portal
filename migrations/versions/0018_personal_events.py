"""대시보드 개인 일정(개인 테스트·사내 업무) — 주간보고서에 안 들어감 (personal_events)

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-14
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    if not inspect(op.get_bind()).has_table("personal_events"):
        op.create_table(
            "personal_events",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("engineer_id", sa.String(), sa.ForeignKey("engineers.id")),
            sa.Column("day", sa.String()),
            sa.Column("time", sa.String()),
            sa.Column("end_time", sa.String()),
            sa.Column("category", sa.String()),
            sa.Column("title", sa.String()),
            sa.Column("memo", sa.Text()),
            sa.Column("record", sa.Text()),
            sa.Column("done", sa.Boolean()),
            sa.Column("created_at", sa.String()),
            sa.Column("updated_at", sa.String()),
        )
        op.create_index("ix_personal_events_engineer_id", "personal_events", ["engineer_id"])
        op.create_index("ix_personal_events_day", "personal_events", ["day"])


def downgrade():
    op.drop_index("ix_personal_events_day", "personal_events")
    op.drop_index("ix_personal_events_engineer_id", "personal_events")
    op.drop_table("personal_events")
