"""test_vms·testvm_settings: 포털이 만드는 테스트 VM (Proxmox 먼저, PowerVC 는 나중에 같은 표)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    insp = inspect(op.get_bind())
    if not insp.has_table("test_vms"):
        op.create_table(
            "test_vms",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("engineer_id", sa.String(), nullable=False),
            sa.Column("name", sa.String(), nullable=False),
            *[sa.Column(c, sa.String()) for c in ("os_key", "os_name", "size", "platform", "ext_id", "node", "ip",
                                                  "username", "password", "conn", "status", "step", "task")],
            sa.Column("error", sa.Text()),
            sa.Column("via", sa.String()),
            sa.Column("memo", sa.Text()),
            *[sa.Column(c, sa.String()) for c in ("created_at", "step_at", "ready_at", "expires_at")],
            sa.Column("extend_count", sa.Integer()),
            sa.Column("deleted_at", sa.String()),
            sa.Column("lab_server_id", sa.String()),
        )
        op.create_index("ix_test_vms_engineer_id", "test_vms", ["engineer_id"])
    if not insp.has_table("testvm_settings"):
        op.create_table("testvm_settings", sa.Column("id", sa.String(), primary_key=True), sa.Column("data", sa.Text()))


def downgrade():
    op.drop_index("ix_test_vms_engineer_id", "test_vms")
    op.drop_table("test_vms")
    op.drop_table("testvm_settings")
