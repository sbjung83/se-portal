"""테스트 VM 디스크(OS 크기·데이터 디스크)와 클러스터 세트(공유 디스크) 칸

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-08
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

STR_COLS = ("data_disks", "shared_disks", "shared_vols", "group_id", "group_name", "vip")
INT_COLS = ("os_disk_gb", "group_idx")


def upgrade():
    have = {c["name"] for c in inspect(op.get_bind()).get_columns("test_vms")}
    with op.batch_alter_table("test_vms") as b:
        for c in STR_COLS:
            if c not in have:
                b.add_column(sa.Column(c, sa.String(), server_default=""))
        for c in INT_COLS:
            if c not in have:
                b.add_column(sa.Column(c, sa.Integer(), server_default="0"))
    idx = {i["name"] for i in inspect(op.get_bind()).get_indexes("test_vms")}
    if "ix_test_vms_group_id" not in idx:
        op.create_index("ix_test_vms_group_id", "test_vms", ["group_id"])


def downgrade():
    op.drop_index("ix_test_vms_group_id", "test_vms")
    with op.batch_alter_table("test_vms") as b:
        for c in STR_COLS + INT_COLS:
            b.drop_column(c)
