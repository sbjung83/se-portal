"""주간보고서 지원 내역 직접 수정 — weekly_row_edits (지원요약·교체파트·지원엔지니어)

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-19
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade():
    if not inspect(op.get_bind()).has_table("weekly_row_edits"):
        op.create_table(
            "weekly_row_edits",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("engineer_id", sa.String(), sa.ForeignKey("engineers.id"), nullable=False),
            sa.Column("week_start", sa.String(), nullable=False),
            sa.Column("row_key", sa.String(), nullable=False),
            sa.Column("field", sa.String(), nullable=False),
            sa.Column("text", sa.Text(), nullable=True),
        )
        op.create_index("ix_weekly_row_edits_engineer_id", "weekly_row_edits", ["engineer_id"])
        op.create_index("ix_weekly_row_edits_week_start", "weekly_row_edits", ["week_start"])


def downgrade():
    op.drop_index("ix_weekly_row_edits_week_start", table_name="weekly_row_edits")
    op.drop_index("ix_weekly_row_edits_engineer_id", table_name="weekly_row_edits")
    op.drop_table("weekly_row_edits")
