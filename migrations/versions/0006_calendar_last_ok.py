"""calendar_links.last_ok: 캘린더 가져오기 마지막 성공 시각 (실패가 하루 넘게 이어지면 알림)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    cols = {c["name"] for c in inspect(op.get_bind()).get_columns("calendar_links")}
    if "last_ok" not in cols:
        with op.batch_alter_table("calendar_links") as b:
            b.add_column(sa.Column("last_ok", sa.String(), server_default=""))
    # 지금 성공 상태인 연동은 마지막 확인 시각을 성공 시각으로
    op.execute("UPDATE calendar_links SET last_ok = last_sync WHERE (last_ok IS NULL OR last_ok = '') "
               "AND last_sync != '' AND last_result NOT LIKE '실패%'")


def downgrade():
    with op.batch_alter_table("calendar_links") as b:
        b.drop_column("last_ok")
