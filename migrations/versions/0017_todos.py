"""대시보드 To Do: 개인 할 일·체크 기록·해당 없음 (todos)

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-14
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade():
    if not inspect(op.get_bind()).has_table("todos"):
        op.create_table(
            "todos",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("engineer_id", sa.String(), sa.ForeignKey("engineers.id")),
            sa.Column("kind", sa.String()),
            sa.Column("text", sa.String()),
            sa.Column("ref", sa.String()),
            sa.Column("done", sa.Boolean()),
            sa.Column("done_at", sa.String()),
            sa.Column("created_at", sa.String()),
        )
        op.create_index("ix_todos_engineer_id", "todos", ["engineer_id"])


def downgrade():
    op.drop_index("ix_todos_engineer_id", "todos")
    op.drop_table("todos")
