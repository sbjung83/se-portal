"""개인 일정 여러 날 — personal_events.end_day (비우면 하루)

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade():
    cols = [c["name"] for c in inspect(op.get_bind()).get_columns("personal_events")]
    if "end_day" not in cols:
        with op.batch_alter_table("personal_events") as b:
            b.add_column(sa.Column("end_day", sa.String(), server_default=""))


def downgrade():
    with op.batch_alter_table("personal_events") as b:
        b.drop_column("end_day")
