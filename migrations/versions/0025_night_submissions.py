"""야간·휴일 지원 보고서 제출 — night_submissions (팀장에게 제출한 달마다 사본, 자동 제출 표시)

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-22
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade():
    if not inspect(op.get_bind()).has_table("night_submissions"):
        op.create_table(
            "night_submissions",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("engineer_id", sa.String(), sa.ForeignKey("engineers.id"), nullable=False),
            sa.Column("month", sa.String(), nullable=False),
            sa.Column("data", sa.Text(), nullable=True),
            sa.Column("submitted_at", sa.String(), nullable=True),
            sa.Column("auto", sa.Boolean(), nullable=True),
        )
        op.create_index("ix_night_submissions_engineer_id", "night_submissions", ["engineer_id"])
        op.create_index("ix_night_submissions_month", "night_submissions", ["month"])


def downgrade():
    op.drop_index("ix_night_submissions_month", table_name="night_submissions")
    op.drop_index("ix_night_submissions_engineer_id", table_name="night_submissions")
    op.drop_table("night_submissions")
