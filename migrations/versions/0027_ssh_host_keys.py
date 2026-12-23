"""SSH 호스트 키 — ssh_host_keys (포털이 SSH 로 붙는 서버의 키를 처음 접속 때 저장, sshtrust.py)

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade():
    if not inspect(op.get_bind()).has_table("ssh_host_keys"):
        op.create_table(
            "ssh_host_keys",
            sa.Column("addr", sa.String(), primary_key=True),
            sa.Column("key", sa.Text(), nullable=True),
            sa.Column("saved_at", sa.String(), nullable=True),
        )


def downgrade():
    op.drop_table("ssh_host_keys")
