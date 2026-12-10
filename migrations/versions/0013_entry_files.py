"""점검·기술지원·장애처리 입력에 붙이는 이슈 문서 (entry_files)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-10
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    if not inspect(op.get_bind()).has_table("entry_files"):
        op.create_table(
            "entry_files",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("engineer_id", sa.String(), sa.ForeignKey("engineers.id"), nullable=False),
            sa.Column("entry_id", sa.String(), nullable=False),
            sa.Column("filename", sa.String(), nullable=False),
            sa.Column("stored_name", sa.String(), nullable=False),
            sa.Column("size", sa.Integer(), nullable=True),
            sa.Column("text", sa.Text(), nullable=True),
            sa.Column("follow_up", sa.Boolean(), nullable=True),
            sa.Column("follow_note", sa.String(), nullable=True),
            sa.Column("uploaded_at", sa.String(), nullable=True),
        )
        op.create_index("ix_entry_files_engineer_id", "entry_files", ["engineer_id"])
        op.create_index("ix_entry_files_entry_id", "entry_files", ["entry_id"])


def downgrade():
    op.drop_table("entry_files")
