"""대상 장비: schedules·workplans·incidents 의 device_ids(쉼표) 열 → entry_devices 연결 표

- 값은 고른 순서(pos) 그대로 옮기고, 이미 지워진 장비 id·중복은 버린다.
- SQLite 3.34 는 DROP COLUMN 이 없어 batch(새 표로 옮겨 담기)로 열을 지운다.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = (("schedules", "schedule"), ("workplans", "workplan"), ("incidents", "incident"))


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("entry_devices"):
        op.create_table(
            "entry_devices",
            sa.Column("kind", sa.String(), primary_key=True),
            sa.Column("entry_id", sa.String(), primary_key=True),
            sa.Column("device_id", sa.String(), sa.ForeignKey("devices.id"), primary_key=True),
            sa.Column("pos", sa.Integer(), nullable=True),
        )
        op.create_index("ix_entry_devices_device_id", "entry_devices", ["device_id"])
    devices = {r[0] for r in bind.execute(sa.text("SELECT id FROM devices"))}
    for table, kind in TABLES:
        if not insp.has_table(table) or "device_ids" not in {c["name"] for c in insp.get_columns(table)}:
            continue
        rows = bind.execute(sa.text(f"SELECT id, device_ids FROM {table} WHERE device_ids IS NOT NULL AND device_ids != ''")).fetchall()
        for entry_id, csv in rows:
            ids = [d for d in dict.fromkeys(x.strip() for x in csv.split(",")) if d and d in devices]
            for pos, dev in enumerate(ids):
                bind.execute(sa.text("INSERT OR IGNORE INTO entry_devices (kind, entry_id, device_id, pos) VALUES (:k, :e, :d, :p)"),
                             {"k": kind, "e": entry_id, "d": dev, "p": pos})
        with op.batch_alter_table(table) as b:
            b.drop_column("device_ids")


def downgrade():
    bind = op.get_bind()
    for table, kind in TABLES:
        with op.batch_alter_table(table) as b:
            b.add_column(sa.Column("device_ids", sa.String(), server_default="", nullable=True))
        rows = bind.execute(sa.text("SELECT entry_id, device_id FROM entry_devices WHERE kind = :k ORDER BY entry_id, pos"),
                            {"k": kind}).fetchall()
        acc = {}
        for e, d in rows:
            acc.setdefault(e, []).append(d)
        for e, ids in acc.items():
            bind.execute(sa.text(f"UPDATE {table} SET device_ids = :v WHERE id = :e"), {"v": ",".join(ids), "e": e})
    op.drop_index("ix_entry_devices_device_id", table_name="entry_devices")
    op.drop_table("entry_devices")
