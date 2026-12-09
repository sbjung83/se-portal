"""보안 권고 → 사이트 이슈 자동 등록 기록 (vuln_issues)

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    if not inspect(op.get_bind()).has_table("vuln_issues"):
        op.create_table(
            "vuln_issues",
            sa.Column("engineer_id", sa.String(), primary_key=True),
            sa.Column("advisory_id", sa.String(), primary_key=True),
            sa.Column("site_id", sa.String(), primary_key=True),
            sa.Column("issue_id", sa.String(), nullable=True),
            sa.Column("created_at", sa.String(), nullable=True),
        )


def downgrade():
    op.drop_table("vuln_issues")
