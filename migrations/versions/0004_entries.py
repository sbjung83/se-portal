"""점검 일정·기술지원·장애처리 세 표 → entries 한 표 (입력 1건 = 1줄)

- schedules(+ id 가 같은 workplans 연동 레코드) → is_check 입력, 연동 레코드가 있으면 has_plan 과 작업자·MOP 칸.
- workplans 'wp-…'(점검 연동이 아닌 것) → 기술지원 입력. 사이트 이름이 사이트와 같으면 site_id, 아니면 customer.
- incidents: entry_id 가 있는 입력에 붙이고(inc_* 칸), 없거나 그 입력이 없으면 '장애처리만 한' 입력(id = 장애 id).
- 예전 시작 처리(_unify_workplan_status: 작업완료→완료 등, _sync_linked_plans)를 옮겨 담으며 적용한다.
- entry_devices: kind 칸을 없애고 입력 id 로 (장애 연결은 그 장애가 붙은 입력으로).
- 옛 표는 지우지 않고 zz_schedules_0004 / zz_workplans_0004 / zz_incidents_0004 / zz_entry_devices_0004 로 보관
  (migrations/env.py LEGACY_TABLES). downgrade 는 entries 에서 세 표를 다시 만든다(그동안 바뀐 내용 포함).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SUPPORT_TYPES = ("기술지원", "납품", "유선원격", "이전", "기타")
PLAN = ("worker", "reviewer", "impact", "prerequisites", "mop_content", "verification", "rollback_plan")
BACKUP = {"schedules": "zz_schedules_0004", "workplans": "zz_workplans_0004", "incidents": "zz_incidents_0004",
          "entry_devices": "zz_entry_devices_0004"}


def _cols():
    T, S = sa.Text(), sa.String()
    return [
        sa.Column("id", S, primary_key=True),
        sa.Column("engineer_id", S, sa.ForeignKey("engineers.id"), nullable=False),
        sa.Column("day", S), sa.Column("time", S), sa.Column("end_date", S),
        sa.Column("site_id", S, sa.ForeignKey("sites.id"), nullable=True),
        sa.Column("customer", S), sa.Column("title", S, nullable=False),
        sa.Column("status", S), sa.Column("is_check", sa.Boolean()), sa.Column("sched_type", S),
        sa.Column("support", S), sa.Column("has_plan", sa.Boolean()), sa.Column("memo", T),
        sa.Column("worker", S), sa.Column("reviewer", S), sa.Column("impact", T), sa.Column("prerequisites", T),
        sa.Column("mop_content", T), sa.Column("verification", T), sa.Column("rollback_plan", T),
        sa.Column("inc_id", S), sa.Column("inc_title", S), sa.Column("inc_device", S), sa.Column("inc_severity", S),
        sa.Column("inc_status", S), sa.Column("occurred_at", S), sa.Column("recovered_at", S),
        sa.Column("inc_worker", S), sa.Column("symptom", T), sa.Column("cause", T), sa.Column("action", T),
        sa.Column("prevention", T), sa.Column("parts", T), sa.Column("inc_created", S),
    ]


def _support(v, default="기술지원"):
    got = {t.strip() for t in str(v or "").split(",")}
    return ",".join(t for t in SUPPORT_TYPES if t in got) or default


def _status(v):
    return "완료" if v in ("완료", "작업완료") else "예정"


def _rows(bind, sql, **kw):
    return [dict(r._mapping) for r in bind.execute(sa.text(sql), kw)]


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("entries"):
        op.create_table("entries", *_cols())
    idx = {i["name"] for i in sa.inspect(bind).get_indexes("entries")}
    for name, col in (("ix_entries_engineer_id", "engineer_id"), ("ix_entries_day", "day"),
                      ("ix_entries_site_id", "site_id"), ("ix_entries_inc_id", "inc_id")):
        if name not in idx:
            op.create_index(name, "entries", [col])
    old = {t for t in ("schedules", "workplans", "incidents") if insp.has_table(t)}
    if old == {"schedules", "workplans", "incidents"}:
        _copy(bind)
        for t in ("schedules", "workplans", "incidents"):
            op.rename_table(t, BACKUP[t])
    _rebuild_devices(bind)


def _copy(bind):
    sites = {}
    for r in _rows(bind, "SELECT id, engineer_id, name FROM sites"):
        sites.setdefault((r["engineer_id"], r["name"]), r["id"])
    plans = {r["id"]: r for r in _rows(bind, "SELECT * FROM workplans ORDER BY rowid")}
    scheds = _rows(bind, "SELECT * FROM schedules ORDER BY rowid")
    sched_ids = {s["id"] for s in scheds}
    out = {}                                           # id → 행 (넣는 순서 유지)

    def base(**kw):
        d = {c.name: "" for c in _cols()}
        d.update(is_check=False, has_plan=False, site_id=None, sched_type="월간", status="예정",
                 inc_severity="보통", inc_status="접수")
        d.update(kw)
        return d

    for s in scheds:
        p = plans.get(s["id"]) if (plans.get(s["id"]) or {}).get("engineer_id") == s["engineer_id"] else None
        day = (s["sched_date"] or "")[:10]
        wd = (p or {}).get("work_date") or ""
        d = base(id=s["id"], engineer_id=s["engineer_id"], day=day, time=wd[11:16] if (p and wd[10:11] == "T") else "",
                 end_date=s.get("end_date") or "", site_id=s["site_id"], title=s["title"] or "",
                 status=_status(s["status"]), is_check=True, sched_type=s["sched_type"] or "월간",
                 support=_support(s.get("extra_types"), ""), has_plan=p is not None, memo=s["memo"] or "")
        for f in PLAN:
            d[f] = ((p or {}).get(f) or "")
        out[d["id"]] = d
    for p in plans.values():
        if p["id"] in sched_ids:
            continue
        if not str(p["id"]).startswith("wp-"):
            continue                                   # 일정이 지워지고 남은 연동 레코드 (예전에도 보이지 않음)
        wd = p["work_date"] or ""
        sid = sites.get((p["engineer_id"], p["site"] or ""))
        d = base(id=p["id"], engineer_id=p["engineer_id"], day=wd[:10], time=wd[11:16] if wd[10:11] == "T" else "",
                 end_date=p.get("end_date") or "", site_id=sid, customer="" if sid else (p["site"] or ""),
                 title=p["title"] or "", status=_status(p["status"]), support=_support(p["support_type"]),
                 has_plan=True, memo=p["purpose"] or "")
        for f in PLAN:
            d[f] = p.get(f) or ""
        out[d["id"]] = d
    for i in _rows(bind, "SELECT * FROM incidents ORDER BY rowid"):
        inc = dict(inc_id=i["id"], inc_title=i["title"] or "", inc_device=i["device"] or "",
                   inc_severity=i["severity"] or "보통", inc_status=i["status"] or "접수",
                   occurred_at=i["occurred_at"] or "", recovered_at=i["recovered_at"] or "", inc_worker=i["worker"] or "",
                   symptom=i["symptom"] or "", cause=i["cause"] or "", action=i["action"] or "",
                   prevention=i["prevention"] or "", parts=i.get("parts") or "", inc_created=i["created_at"] or "")
        host = out.get(i.get("entry_id") or "")
        if host is not None and host["engineer_id"] == i["engineer_id"] and not host["inc_id"]:
            host.update(inc)
            continue
        occ = i["occurred_at"] or ""
        sid = sites.get((i["engineer_id"], i["site"] or ""))
        d = base(id=i["id"], engineer_id=i["engineer_id"], day=occ[:10], time=occ[11:16] if occ[10:11] == "T" else "",
                 site_id=sid, customer="" if sid else (i["site"] or ""), title=i["title"] or "",
                 status="완료" if i["status"] == "완료" else "예정", **inc)
        out[d["id"]] = d
    if out:
        tbl = sa.table("entries", *[sa.column(c.name) for c in _cols()])
        op.bulk_insert(tbl, list(out.values()))


def _rebuild_devices(bind):
    insp = sa.inspect(bind)
    if not insp.has_table("entry_devices") or "kind" not in {c["name"] for c in insp.get_columns("entry_devices")}:
        return                                         # 이미 새 모양
    rows = _rows(bind, "SELECT kind, entry_id, device_id, pos FROM entry_devices ORDER BY pos")
    by_inc = {r["inc_id"]: r["id"] for r in _rows(bind, "SELECT id, inc_id FROM entries WHERE inc_id != ''")}
    ids = {r["id"] for r in _rows(bind, "SELECT id FROM entries")}
    op.rename_table("entry_devices", BACKUP["entry_devices"])
    for name in ("ix_entry_devices_device_id",):
        try:
            op.drop_index(name, table_name=BACKUP["entry_devices"])
        except Exception:
            pass
    op.create_table("entry_devices",
                    sa.Column("entry_id", sa.String(), primary_key=True),
                    sa.Column("device_id", sa.String(), sa.ForeignKey("devices.id"), primary_key=True),
                    sa.Column("pos", sa.Integer(), nullable=True))
    op.create_index("ix_entry_devices_device_id", "entry_devices", ["device_id"])
    acc = {}
    order = {"schedule": 0, "workplan": 1, "incident": 2}
    for r in sorted(rows, key=lambda r: (order.get(r["kind"], 3), r["pos"] or 0)):
        eid = by_inc.get(r["entry_id"]) if r["kind"] == "incident" else r["entry_id"]
        if eid not in ids:
            continue
        lst = acc.setdefault(eid, {})
        if lst and r["kind"] == "incident" and not any(k == "incident" for k in lst.values()):
            continue                                   # 일정 쪽 연결이 있으면 그것을 쓴다 (예전 화면과 같음)
        lst.setdefault(r["device_id"], r["kind"])
    data = [{"entry_id": e, "device_id": d, "pos": n} for e, devs in acc.items() for n, d in enumerate(devs)]
    if data:
        op.bulk_insert(sa.table("entry_devices", sa.column("entry_id"), sa.column("device_id"), sa.column("pos")), data)


def downgrade():
    bind = op.get_bind()
    ents = _rows(bind, "SELECT * FROM entries ORDER BY rowid")
    links = _rows(bind, "SELECT entry_id, device_id, pos FROM entry_devices ORDER BY entry_id, pos")
    names = {r["id"]: r["name"] for r in _rows(bind, "SELECT id, name FROM sites")}
    for t in ("schedules", "workplans", "incidents", "entry_devices"):
        if sa.inspect(bind).has_table(BACKUP[t]):
            op.drop_table(BACKUP[t])
    op.drop_table("entry_devices")
    op.drop_table("entries")
    S, T = sa.String(), sa.Text()
    op.create_table("schedules", sa.Column("id", S, primary_key=True), sa.Column("site_id", S, sa.ForeignKey("sites.id"), nullable=False),
                    sa.Column("engineer_id", S, sa.ForeignKey("engineers.id"), nullable=False), sa.Column("title", S, nullable=False),
                    sa.Column("sched_date", S, nullable=False), sa.Column("sched_type", S), sa.Column("status", S),
                    sa.Column("memo", T), sa.Column("extra_types", S), sa.Column("end_date", S))
    op.create_table("workplans", sa.Column("id", S, primary_key=True), sa.Column("engineer_id", S, sa.ForeignKey("engineers.id")),
                    sa.Column("title", S, nullable=False), sa.Column("work_date", S), sa.Column("site", S),
                    *[sa.Column(f, T if f not in ("worker", "reviewer") else S) for f in PLAN[:2]],
                    sa.Column("purpose", T), *[sa.Column(f, T) for f in PLAN[2:]],
                    sa.Column("status", S), sa.Column("support_type", S), sa.Column("end_date", S))
    op.create_table("incidents", sa.Column("id", S, primary_key=True), sa.Column("engineer_id", S, sa.ForeignKey("engineers.id")),
                    sa.Column("title", S, nullable=False), sa.Column("site", S), sa.Column("device", S),
                    sa.Column("severity", S), sa.Column("status", S), sa.Column("occurred_at", S), sa.Column("recovered_at", S),
                    sa.Column("worker", S), sa.Column("symptom", T), sa.Column("cause", T), sa.Column("action", T),
                    sa.Column("prevention", T), sa.Column("created_at", S), sa.Column("entry_id", S), sa.Column("parts", T))
    op.create_table("entry_devices", sa.Column("kind", S, primary_key=True), sa.Column("entry_id", S, primary_key=True),
                    sa.Column("device_id", S, sa.ForeignKey("devices.id"), primary_key=True), sa.Column("pos", sa.Integer()))
    op.create_index("ix_entry_devices_device_id", "entry_devices", ["device_id"])
    sch, wps, incs, eds = [], [], [], []
    for e in ents:
        site = names.get(e["site_id"]) if e["site_id"] else (e["customer"] or "")
        when = (e["day"] or "") + (f"T{e['time']}" if e["time"] else "")
        plan = {f: e[f] or "" for f in PLAN}
        if e["is_check"]:
            sch.append(dict(id=e["id"], site_id=e["site_id"], engineer_id=e["engineer_id"], title=e["title"], sched_date=e["day"],
                            sched_type=e["sched_type"], status=e["status"], memo=e["memo"] or "", extra_types=e["support"] or "",
                            end_date=e["end_date"] or ""))
            if e["has_plan"]:
                wps.append(dict(id=e["id"], engineer_id=e["engineer_id"], title=e["title"], work_date=when, site=site,
                                purpose="", status=e["status"], support_type="기술지원", end_date="", **plan))
            kind = "schedule"
        elif e["has_plan"]:
            wps.append(dict(id=e["id"], engineer_id=e["engineer_id"], title=e["title"], work_date=when, site=site,
                            purpose=e["memo"] or "", status=e["status"], support_type=e["support"] or "기술지원",
                            end_date=e["end_date"] or "", **plan))
            kind = "workplan"
        else:
            kind = None
        if e["inc_id"]:
            incs.append(dict(id=e["inc_id"], engineer_id=e["engineer_id"], title=e["inc_title"], site=site, device=e["inc_device"],
                             severity=e["inc_severity"], status=e["inc_status"], occurred_at=e["occurred_at"],
                             recovered_at=e["recovered_at"], worker=e["inc_worker"], symptom=e["symptom"], cause=e["cause"],
                             action=e["action"], prevention=e["prevention"], created_at=e["inc_created"],
                             entry_id=e["id"] if kind else "", parts=e["parts"]))
        for l in links:
            if l["entry_id"] == e["id"]:
                if kind:
                    eds.append(dict(kind=kind, entry_id=e["id"], device_id=l["device_id"], pos=l["pos"]))
                if e["inc_id"]:
                    eds.append(dict(kind="incident", entry_id=e["inc_id"], device_id=l["device_id"], pos=l["pos"]))
    tb = lambda name, rows: rows and op.bulk_insert(sa.table(name, *[sa.column(k) for k in rows[0]]), rows)
    tb("schedules", sch); tb("workplans", wps); tb("incidents", incs); tb("entry_devices", eds)
