"""세부 작업계획을 문서로 — entries.plan_mode, entry_files.kind (이슈 문서 / MOP 문서)

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def _cols(table):
    return [c["name"] for c in inspect(op.get_bind()).get_columns(table)]


def upgrade():
    if "plan_mode" not in _cols("entries"):
        with op.batch_alter_table("entries") as b:
            b.add_column(sa.Column("plan_mode", sa.String(), server_default=""))
    if "kind" not in _cols("entry_files"):
        with op.batch_alter_table("entry_files") as b:
            b.add_column(sa.Column("kind", sa.String(), server_default="issue"))


def downgrade():
    with op.batch_alter_table("entry_files") as b:
        b.drop_column("kind")
    with op.batch_alter_table("entries") as b:
        b.drop_column("plan_mode")
