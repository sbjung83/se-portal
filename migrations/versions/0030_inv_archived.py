"""재고 품목 보관(숨김) — inv_items.archived

이력이 있는 품목은 지우면 장비 이력·입출고 이력이 함께 사라지므로, 지우는 대신 목록에서 숨긴다.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade():
    insp = inspect(op.get_bind())
    if "archived" not in [c["name"] for c in insp.get_columns("inv_items")]:
        with op.batch_alter_table("inv_items") as b:
            b.add_column(sa.Column("archived", sa.Boolean(), nullable=True))
    # 이미 있는 품목은 '보관 아님'으로 — NULL 로 두면 `archived != 1` 같은 SQL 조건에서 빠짐
    op.execute("UPDATE inv_items SET archived = 0 WHERE archived IS NULL")


def downgrade():
    with op.batch_alter_table("inv_items") as b:
        b.drop_column("archived")
