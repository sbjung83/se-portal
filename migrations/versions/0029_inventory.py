"""재고 관리 — inv_locations·inv_items·inv_units·inv_moves, users.is_inv(재고 담당)

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "is_inv" not in [c["name"] for c in insp.get_columns("users")]:
        with op.batch_alter_table("users") as b:
            b.add_column(sa.Column("is_inv", sa.Boolean(), nullable=True))
    if not insp.has_table("inv_locations"):
        op.create_table(
            "inv_locations",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("name", sa.String(), nullable=False),
            sa.Column("memo", sa.String(), nullable=True),
            sa.Column("order_idx", sa.Integer(), nullable=True),
        )
    if not insp.has_table("inv_items"):
        op.create_table(
            "inv_items",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("kind", sa.String(), nullable=True),
            sa.Column("category", sa.String(), nullable=True),
            sa.Column("vendor", sa.String(), nullable=True),
            sa.Column("model", sa.String(), nullable=False),
            sa.Column("part_no", sa.String(), nullable=True),
            sa.Column("spec", sa.String(), nullable=True),
            sa.Column("track", sa.String(), nullable=True),
            sa.Column("qty", sa.Integer(), nullable=True),
            sa.Column("min_qty", sa.Integer(), nullable=True),
            sa.Column("location_id", sa.String(), nullable=True),
            sa.Column("memo", sa.Text(), nullable=True),
            sa.Column("created_at", sa.String(), nullable=True),
            sa.Column("updated_at", sa.String(), nullable=True),
        )
    if not insp.has_table("inv_units"):
        op.create_table(
            "inv_units",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("item_id", sa.String(), sa.ForeignKey("inv_items.id"), nullable=False),
            sa.Column("serial_no", sa.String(), nullable=False),
            sa.Column("status", sa.String(), nullable=True),
            sa.Column("location_id", sa.String(), nullable=True),
            sa.Column("site_name", sa.String(), nullable=True),
            sa.Column("device_name", sa.String(), nullable=True),
            sa.Column("out_at", sa.String(), nullable=True),
            sa.Column("in_at", sa.String(), nullable=True),
            sa.Column("memo", sa.String(), nullable=True),
        )
        op.create_index("ix_inv_units_item_id", "inv_units", ["item_id"])
    if not insp.has_table("inv_moves"):
        op.create_table(
            "inv_moves",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("item_id", sa.String(), sa.ForeignKey("inv_items.id"), nullable=False),
            sa.Column("unit_id", sa.String(), nullable=True),
            sa.Column("serial_no", sa.String(), nullable=True),
            sa.Column("kind", sa.String(), nullable=False),
            sa.Column("qty", sa.Integer(), nullable=True),
            sa.Column("stock_after", sa.Integer(), nullable=True),
            sa.Column("location_name", sa.String(), nullable=True),
            sa.Column("site_id", sa.String(), nullable=True),
            sa.Column("site_name", sa.String(), nullable=True),
            sa.Column("device_id", sa.String(), nullable=True),
            sa.Column("device_name", sa.String(), nullable=True),
            sa.Column("entry_id", sa.String(), nullable=True),
            sa.Column("entry_label", sa.String(), nullable=True),
            sa.Column("to_text", sa.String(), nullable=True),
            sa.Column("engineer_id", sa.String(), nullable=True),
            sa.Column("engineer_name", sa.String(), nullable=True),
            sa.Column("at", sa.String(), nullable=True),
            sa.Column("memo", sa.String(), nullable=True),
        )
        for c in ("item_id", "site_id", "device_id", "at"):
            op.create_index(f"ix_inv_moves_{c}", "inv_moves", [c])


def downgrade():
    for t in ("inv_moves", "inv_units", "inv_items", "inv_locations"):
        op.drop_table(t)
    with op.batch_alter_table("users") as b:
        b.drop_column("is_inv")
