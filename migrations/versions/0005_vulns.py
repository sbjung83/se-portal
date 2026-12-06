"""보안 권고(지식 창고): vuln_advisories · vuln_checks · vuln_sources

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    have = inspect(bind).has_table
    S, T = sa.String(), sa.Text()
    if not have("vuln_advisories"):
        op.create_table(
            "vuln_advisories",
            sa.Column("id", S, primary_key=True), sa.Column("source", S), sa.Column("ext_id", S),
            sa.Column("title", S), sa.Column("url", S), sa.Column("published", S), sa.Column("updated", S),
            sa.Column("severity", S), sa.Column("exploited", sa.Boolean()), sa.Column("cves", T),
            sa.Column("products", S), sa.Column("summary", T), sa.Column("first_seen", S), sa.Column("revised_at", S))
        op.create_index("ix_vuln_advisories_source", "vuln_advisories", ["source"])
        op.create_index("ix_vuln_advisories_published", "vuln_advisories", ["published"])
    if not have("vuln_checks"):
        op.create_table(
            "vuln_checks",
            sa.Column("engineer_id", S, sa.ForeignKey("engineers.id"), primary_key=True),
            sa.Column("advisory_id", S, primary_key=True), sa.Column("status", S), sa.Column("memo", T),
            sa.Column("checked_at", S))
    if not have("vuln_sources"):
        op.create_table(
            "vuln_sources",
            sa.Column("key", S, primary_key=True), sa.Column("tried_at", S), sa.Column("ok_at", S),
            sa.Column("error", S), sa.Column("count", sa.Integer()))


def downgrade():
    op.drop_table("vuln_sources")
    op.drop_table("vuln_checks")
    op.drop_index("ix_vuln_advisories_published", "vuln_advisories")
    op.drop_index("ix_vuln_advisories_source", "vuln_advisories")
    op.drop_table("vuln_advisories")
