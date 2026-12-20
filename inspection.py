"""점검 이행 — 지원 계약(사이트 상세 '지원 계약' 탭)의 점검 주기(월간/분기)마다 기간별로 점검을 했는지 판정한다.

- 주기는 사이트가 아니라 계약에 둔다(support_contracts.check_cycle): 같은 사이트에 월간 계약(서버)·분기 계약(스토리지)을 따로 둘 수 있다.
- 판정은 주기별로 한 줄: 그 주기의 계약 중 하나라도 기간에 걸치면 '계약 중'. 계약 시작일이 비면 계약을 만든 달부터 센다.
- 칸 = 월간이면 달(YYYY-MM), 분기면 분기(YYYY-Qn). 그 기간에 **같은 유형(월간/분기)** 점검이 '완료'면 했음.
  월간과 분기는 서로 대신하지 않는다(사용자 결정 — 3월 분기 점검만 하면 3월 월간은 누락).
- 다른 엔지니어가 대신 간 점검(동행 아님, database.covered_checks)도 했음으로 친다.
- 상태: done 완료 / plan 예정만 있음 / none 이번 기간인데 일정 없음 / miss 지난 기간인데 완료 없음 / future 앞으로 / out 계약 밖
"""
from datetime import date, timedelta

CYCLES = ("월간", "분기")
LATE_MONTHS = 12        # '확인할 것'의 누락은 최근 이만큼 달(이번 달 제외) 안의 지난 기간만
DUE_DAYS = 7            # 기간 끝 이 날 수 안인데 완료가 없으면 아침 알림


def _ym(d: str) -> str:
    return (d or "")[:7]


def period_key(cycle: str, ym: str) -> str:
    if cycle == "분기":
        return f"{ym[:4]}-Q{(int(ym[5:7]) - 1) // 3 + 1}"
    return ym


def period_months(key: str) -> list:
    if "-Q" in key:
        y, q = key[:4], int(key[-1])
        return [f"{y}-{(q - 1) * 3 + i:02d}" for i in (1, 2, 3)]
    return [key]


def period_label(key: str, year: str = "") -> str:
    """'12월' / '4분기' (year 와 다른 해면 '25년 12월')."""
    pre = f"{key[2:4]}년 " if year and key[:4] != year else ""
    return pre + (f"{key[-1]}분기" if "-Q" in key else f"{int(key[5:7])}월")


def period_end(key: str) -> date:
    y, m = map(int, period_months(key)[-1].split("-"))
    return (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))


def year_keys(cycle: str, year: str) -> list:
    return [f"{year}-Q{q}" for q in (1, 2, 3, 4)] if cycle == "분기" else [f"{year}-{m:02d}" for m in range(1, 13)]


def contracts_by_cycle(site) -> dict:
    """{'월간': [계약…], '분기': [...]} — 보관 사이트는 빈 dict."""
    if getattr(site, "archived", False):
        return {}
    out = {}
    for c in getattr(site, "support_contracts", None) or []:
        if (c.check_cycle or "") in CYCLES:
            out.setdefault(c.check_cycle, []).append(c)
    return {k: out[k] for k in CYCLES if k in out}


def _span(c):
    start = _ym(c.start_date) or _ym(c.created_at) or "0000-00"
    return start, _ym(c.end_date) or "9999-12"


def _in_contract(cons, months) -> bool:
    return any(s <= months[-1] and e >= months[0] for s, e in map(_span, cons))


def site_checks(site) -> list:
    """이 사이트 점검(본인 것 + 다른 엔지니어가 대신 간 것) → [{id, day, status, type, by}]."""
    out = [{"id": e.id, "day": e.day or "", "status": e.status or "", "type": e.sched_type or "", "by": ""}
           for e in (getattr(site, "entries", None) or []) if e.is_check]
    try:
        from sqlalchemy.orm import object_session
        from database import Engineer, covered_checks, lead_kind
        db = object_session(site)
    except Exception:
        db = None
    if db is not None:
        owner = db.get(Engineer, site.engineer_id)
        rows = [e for e in covered_checks(db, site, owner.name if owner else "") if lead_kind(e) == "대신"]
        names = {x.id: x.name for x in db.query(Engineer).filter(Engineer.id.in_({r.engineer_id for r in rows}))} if rows else {}
        out += [{"id": e.id, "day": e.day or "", "status": e.status or "", "type": e.sched_type or "",
                 "by": names.get(e.engineer_id, "")} for e in rows]
    return out


def cell(cycle, key, cons, checks, today: str) -> dict:
    months = period_months(key)
    mine = [c for c in checks if c["type"] == cycle and _ym(c["day"]) in months]
    done = [c for c in mine if c["status"] == "완료"]
    plan = [c for c in mine if c["status"] != "완료"]
    t = _ym(today)
    if not _in_contract(cons, months):
        st = "out"
    elif done:
        st = "done"
    elif months[-1] < t:
        st = "miss"
    elif plan:
        st = "plan"
    elif t in months:
        st = "none"
    else:
        st = "future"
    pick = lambda xs: [{"id": c["id"], "day": c["day"], "by": c["by"]} for c in sorted(xs, key=lambda c: c["day"])]
    return {"key": key, "state": st, "done": pick(done), "plan": pick(plan)}


def _recent_keys(cycle: str, today: str) -> list:
    """이번 달 앞 LATE_MONTHS 달 안에서 이미 끝난 기간."""
    t = date.fromisoformat(today)
    yms, y, m = [], t.year, t.month
    for _ in range(LATE_MONTHS):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        yms.append(f"{y}-{m:02d}")
    keys = dict.fromkeys(period_key(cycle, ym) for ym in reversed(yms))
    return [k for k in keys if period_months(k)[-1] < _ym(today) and period_months(k)[0] >= yms[-1]]


def site_status(site, today: str, checks=None) -> dict:
    """사이트 목록·대시보드·알림용 요약.
    cycles: 점검 주기가 있는 계약의 주기들 / missing: 이번 기간에 점검 일정이 하나도 없는 것 '12월·4분기'
    late: 최근 지난 기간 중 완료가 없는 것 [{cycle, key, label}] / due: 기간 끝 DUE_DAYS 안인데 아직 완료 안 함."""
    by = contracts_by_cycle(site)
    out = {"cycles": list(by), "missing": "", "late": [], "due": []}
    if not by:
        return out
    checks = site_checks(site) if checks is None else checks
    miss = []
    for cy, cons in by.items():
        cur = cell(cy, period_key(cy, _ym(today)), cons, checks, today)
        if cur["state"] == "none":
            miss.append(period_label(cur["key"]))
        if cur["state"] in ("none", "plan") and (period_end(cur["key"]) - date.fromisoformat(today)).days < DUE_DAYS:
            out["due"].append({"cycle": cy, "label": period_label(cur["key"]), "end": period_end(cur["key"]).isoformat(),
                               "plan": [p["day"] for p in cur["plan"]]})
        for k in _recent_keys(cy, today):
            if cell(cy, k, cons, checks, today)["state"] == "miss":
                out["late"].append({"cycle": cy, "key": k, "label": period_label(k, today[:4])})
    out["missing"] = "·".join(miss)
    return out


def site_year(site, year: str, today: str, checks=None) -> list:
    """'점검 이행' 보기: 주기마다 한 줄 [{cycle, contracts, cells}]."""
    rows = []
    by = contracts_by_cycle(site)
    if by and checks is None:
        checks = site_checks(site)
    for cy, cons in by.items():
        rows.append({"cycle": cy,
                     "contracts": [{"id": c.id, "kind": c.kind, "title": c.title or "", "start": c.start_date or "",
                                    "end": c.end_date or "", "devices": len(c.links)} for c in cons],
                     "cells": [{**cell(cy, k, cons, checks, today), "label": period_label(k)} for k in year_keys(cy, year)]})
    return rows
