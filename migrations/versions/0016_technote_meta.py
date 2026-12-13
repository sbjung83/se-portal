"""기술 노트: 수정일(updated_at)·고정(pinned)·만든 작업(entry_id)

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-13
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    have = {c["name"] for c in inspect(op.get_bind()).get_columns("technotes")}
    with op.batch_alter_table("technotes") as b:
        if "updated_at" not in have:
            b.add_column(sa.Column("updated_at", sa.String(), server_default=""))
        if "pinned" not in have:
            b.add_column(sa.Column("pinned", sa.Boolean(), server_default=sa.false()))
        if "entry_id" not in have:
            b.add_column(sa.Column("entry_id", sa.String(), server_default=""))


def downgrade():
    with op.batch_alter_table("technotes") as b:
        for c in ("entry_id", "pinned", "updated_at"):
            b.drop_column(c)
