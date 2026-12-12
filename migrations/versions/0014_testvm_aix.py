"""AIX 테스트 VM(PowerVC) 칸: 스토리지 풀·설치 소프트웨어·데이터 볼륨 id·hdisk 이름표

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

STR_COLS = ("pool", "software", "data_vols", "disk_map")


def upgrade():
    have = {c["name"] for c in inspect(op.get_bind()).get_columns("test_vms")}
    with op.batch_alter_table("test_vms") as b:
        for c in STR_COLS:
            if c not in have:
                b.add_column(sa.Column(c, sa.String(), server_default=""))


def downgrade():
    with op.batch_alter_table("test_vms") as b:
        for c in STR_COLS:
            b.drop_column(c)
