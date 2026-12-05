"""장비의 지금 지원(워런티·백계약·자체 유지보수)을 한 곳에서 계산한다.

- 연결된 지원 계약(support_contracts) 중 오늘이 기간 안인 것(끝 날짜가 가장 늦은 것) → 없으면 가장 최근에 끝난 계약
- 연결된 계약이 없으면 장비의 워런티 만료일 칸(devices.warranty)을 워런티로 본다 (예전 데이터)
- 사이트 목록 '지원' 배지·개요·대시보드 '지원 만료' 카드·아침 알림·장비 리스트가 모두 이것을 쓴다.
"""
from datetime import date

KINDS = ("워런티", "백계약", "자체 유지보수")
WARN_DAYS = 90          # 이 날 수 안에 끝나면 '임박'


def _days(d: str):
    try:
        return (date.fromisoformat(d) - date.today()).days
    except (TypeError, ValueError):
        return None


def contract_active(c, today: str) -> bool:
    return (not c.start_date or c.start_date <= today) and (not c.end_date or c.end_date >= today)


def device_support(d, today: str = None):
    """→ {kind, end, days, source('contract'|'device'), contract_id, title, vendor, contract_no, sla, active} 또는 None."""
    today = today or date.today().isoformat()
    cons = [l.contract for l in (d.support_links or []) if l.contract]
    if cons:
        act = [c for c in cons if contract_active(c, today)]
        pool = act or [c for c in cons if (c.start_date or "") <= today] or cons
        c = max(pool, key=lambda c: c.end_date or "9999-12-31")
        nxt = min((o for o in cons if (o.end_date or "9999-12-31") > (c.end_date or "9999-12-31")),
                  key=lambda o: o.start_date or "", default=None)     # 이어지는 다음 계약 (있으면 만료 알림 안 함)
        return {"kind": c.kind, "end": c.end_date or "", "days": _days(c.end_date), "source": "contract",
                "contract_id": c.id, "title": c.title or "", "vendor": c.vendor or "", "contract_no": c.contract_no or "",
                "sla": c.sla or "", "active": contract_active(c, today),
                "next": {"kind": nxt.kind, "start": nxt.start_date or "", "end": nxt.end_date or ""} if nxt else None}
    if d.warranty:
        days = _days(d.warranty)
        return {"kind": "워런티", "end": d.warranty, "days": days, "source": "device", "contract_id": "", "title": "",
                "vendor": "", "contract_no": "", "sla": "", "active": days is not None and days >= 0, "next": None}
    return None


def due(d, sup=None):
    """지원 만료·임박(WARN_DAYS 안, 이미 끝난 것 포함)인 장비면 그 지원 정보, 아니면 None. 철수 장비·다음 계약이 이미 있는 장비는 제외."""
    if d.status == "철수":
        return None
    sup = sup if sup is not None else device_support(d)
    if sup and not sup.get("next") and sup["days"] is not None and sup["days"] <= WARN_DAYS:
        return sup
    return None
