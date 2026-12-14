"""점검표 스캔 보관: reports.kind/period/nas_path + scan_settings (복합기 공유 폴더 → 사이트 점검표·NAS)

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-14
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade():
    insp = inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("reports")}
    with op.batch_alter_table("reports") as b:
        for name in ("kind", "period", "nas_path"):
            if name not in cols:
                b.add_column(sa.Column(name, sa.String(), server_default=""))
    if not insp.has_table("scan_settings"):
        op.create_table(
            "scan_settings",
            sa.Column("engineer_id", sa.String(), sa.ForeignKey("engineers.id"), primary_key=True),
            sa.Column("smb_path", sa.String()),
            sa.Column("smb_user", sa.String()),
            sa.Column("smb_password", sa.String()),
            sa.Column("done_dir", sa.String()),
            sa.Column("nas_url", sa.String()),
            sa.Column("nas_user", sa.String()),
            sa.Column("nas_password", sa.String()),
            sa.Column("nas_dir", sa.String()),
            sa.Column("auto", sa.Boolean()),
            sa.Column("run_time", sa.String()),
            sa.Column("last_run", sa.String()),
            sa.Column("last_result", sa.Text()),
        )


def downgrade():
    op.drop_table("scan_settings")
    with op.batch_alter_table("reports") as b:
        b.drop_column("nas_path")
        b.drop_column("period")
        b.drop_column("kind")
