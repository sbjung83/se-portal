"""랙 인덱스: _ensure_column 으로 붙인 열이라 운영 DB 에 빠져 있던 인덱스 2개

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    # 새로 설치한 DB 는 create_all 이 이미 만들었으므로 IF NOT EXISTS
    op.execute("CREATE INDEX IF NOT EXISTS ix_rack_items_parent_device_id ON rack_items (parent_device_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_racks_room_id ON racks (room_id)")


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_racks_room_id")
    op.execute("DROP INDEX IF EXISTS ix_rack_items_parent_device_id")
