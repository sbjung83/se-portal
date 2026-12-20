"""야간·휴일 지원 보고서 — entries.night·night_from·night_to·night_content·night_sales, night_reports

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-19
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

COLS = [("night", sa.Boolean(), "0"), ("night_from", sa.String(), ""), ("night_to", sa.String(), ""),
        ("night_content", sa.Text(), ""), ("night_sales", sa.String(), "")]


def upgrade():
    have = [c["name"] for c in inspect(op.get_bind()).get_columns("entries")]
    with op.batch_alter_table("entries") as b:
        for name, typ, default in COLS:
            if name not in have:
                b.add_column(sa.Column(name, typ, server_default=default))
    if not inspect(op.get_bind()).has_table("night_reports"):
        op.create_table(
            "night_reports",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("engineer_id", sa.String(), sa.ForeignKey("engineers.id"), nullable=False),
            sa.Column("month", sa.String(), nullable=False),
            sa.Column("written", sa.String(), nullable=True),
            sa.Column("remark", sa.Text(), nullable=True),
        )
        op.create_index("ix_night_reports_engineer_id", "night_reports", ["engineer_id"])
        op.create_index("ix_night_reports_month", "night_reports", ["month"])


def downgrade():
    op.drop_index("ix_night_reports_month", table_name="night_reports")
    op.drop_index("ix_night_reports_engineer_id", table_name="night_reports")
    op.drop_table("night_reports")
    with op.batch_alter_table("entries") as b:
        for name, _t, _d in reversed(COLS):
            b.drop_column(name)
