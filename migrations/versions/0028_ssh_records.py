"""테스트 VM SSH 작업 기록 — ssh_records (기록 파일은 data/ssh-records/, sshrec.py)

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade():
    if not inspect(op.get_bind()).has_table("ssh_records"):
        op.create_table(
            "ssh_records",
            sa.Column("log_id", sa.String(), primary_key=True),
            sa.Column("engineer_id", sa.String(), nullable=False),
            sa.Column("vm_id", sa.String(), nullable=True),
            sa.Column("path", sa.String(), nullable=True),
            sa.Column("size", sa.Integer(), nullable=True),
            sa.Column("truncated", sa.Boolean(), nullable=True),
            sa.Column("started_at", sa.String(), nullable=True),
            sa.Column("ask", sa.String(), nullable=True),
            sa.Column("asked_at", sa.String(), nullable=True),
        )
        op.create_index("ix_ssh_records_engineer_id", "ssh_records", ["engineer_id"])


def downgrade():
    op.drop_index("ix_ssh_records_engineer_id", table_name="ssh_records")
    op.drop_table("ssh_records")
