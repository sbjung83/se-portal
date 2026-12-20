"""점검 주기를 사이트에서 지원 계약으로 — support_contracts.check_cycle

사이트에 점검 주기(sites.check_cycle)가 있던 곳은 '자체 유지보수' 계약 하나로 옮긴다(기간 = 사이트 계약 기간).
sites.check_cycle 열은 지우지 않고 비워 둔다(되돌리기용).

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-20
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from datetime import datetime
import uuid

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "check_cycle" not in [c["name"] for c in inspect(bind).get_columns("support_contracts")]:
        with op.batch_alter_table("support_contracts") as b:
            b.add_column(sa.Column("check_cycle", sa.String(), server_default=""))
    if "check_cycle" not in [c["name"] for c in inspect(bind).get_columns("sites")]:
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    rows = bind.execute(sa.text("SELECT id, contract_start, contract_end, check_cycle FROM sites "
                                "WHERE check_cycle IN ('월간', '분기')")).fetchall()
    for sid, start, end, cycle in rows:
        bind.execute(sa.text("INSERT INTO support_contracts (id, site_id, kind, title, vendor, contract_no, sla, start_date, "
                             "end_date, memo, created_at, check_cycle) VALUES (:id, :sid, '자체 유지보수', :title, '', '', '', "
                             ":start, :end, '', :now, :cycle)"),
                     {"id": str(uuid.uuid4()), "sid": sid, "title": f"{cycle} 점검", "start": start or "", "end": end or "",
                      "now": now, "cycle": cycle})
        bind.execute(sa.text("UPDATE sites SET check_cycle = '' WHERE id = :sid"), {"sid": sid})


def downgrade():
    with op.batch_alter_table("support_contracts") as b:
        b.drop_column("check_cycle")
