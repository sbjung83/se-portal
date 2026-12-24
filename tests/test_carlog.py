"""차량 운행 일지 자동 계산(routers/carlog.py distribute) — 줄마다 범위 안 무작위, 합은 정확히."""
import random

import pytest
from fastapi import HTTPException

from database import CarTrip
from routers import carlog


def test_spread_km_stays_in_ranges_and_sums_exactly():
    rnd = random.Random(1)
    for _ in range(300):
        ranges = [(40, 120)] * rnd.randint(1, 15) + [(250, 300)] * rnd.randint(0, 3)
        lo, hi = sum(a for a, _ in ranges), sum(b for _, b in ranges)
        total = rnd.randint(lo, hi)
        out = carlog.spread_km(ranges, total, rnd)
        assert sum(out) == total and all(a <= x <= b for x, (a, b) in zip(out, ranges))
    with pytest.raises(ValueError):
        carlog.spread_km([(40, 120)] * 2, 300)


def test_spread_km_is_not_flat():
    out = carlog.spread_km([(40, 120)] * 10, 800, random.Random(3))
    assert len(set(out)) > 3                              # 평균(80)으로 고르게 나누지 않음


def _trip(db, eng, day, purpose, note=""):
    db.add(CarTrip(id=f"t{day}{purpose}", engineer_id=eng.id, trip_date=f"2026-11-{day:02d}", purpose=purpose, km=0, note=note,
                   created_at=f"2026-11-{day:02d} 00:00:00"))


def test_distribute_chuncheon_by_site_location(db, eng, make_site):
    s = make_site("한빛대학교")
    s.location = "강원 춘천시"; db.commit()
    for d, p in ((3, "A사"), (5, "한빛대학교"), (9, "B사"), (12, "C사 춘천지점"), (20, "D사")):
        _trip(db, eng, d, p)
    db.commit()
    st = carlog.distribute(eng.id, carlog.DistributeIn(month="2026-11", start_km=10000, end_km=10800), db)
    km = {t["purpose"]: t["km"] for t in st["trips"]}
    assert sum(km.values()) == 800 and st["far_count"] == 2
    assert 250 <= km["한빛대학교"] <= 300 and 250 <= km["C사 춘천지점"] <= 300
    assert all(40 <= km[p] <= 120 for p in ("A사", "B사", "D사"))
    with pytest.raises(HTTPException) as e:                # 5줄로는 최대 120×3 + 300×2 = 960km
        carlog.distribute(eng.id, carlog.DistributeIn(month="2026-11", start_km=10000, end_km=11000), db)
    assert "620~960km" in e.value.detail and "더 넣" in e.value.detail


def test_prev_end_through_month_without_start_km(db, eng):
    """[자동 계산] 없이 거리만 넣은 달(첫 km 없음)도 이어 붙인다 — 예전에는 그 달을 건너뛰어 10월 끝 km 를 12월이 받았음."""
    from database import CarMonth
    db.add(CarMonth(id="m10", engineer_id=eng.id, ym="2026-10", start_km=10000))
    for i, (d, km) in enumerate([("2026-10-05", 100), ("2026-11-03", 70), ("2026-11-20", 30)]):
        db.add(CarTrip(id=f"p{i}", engineer_id=eng.id, trip_date=d, purpose="가나병원", km=km, created_at=d + " 00:00:00"))
    db.commit()
    assert carlog._prev_end(eng.id, "2026-12", db) == 10200      # 10월 10000+100 → 11월 +100
    assert carlog._prev_end(eng.id, "2026-11", db) == 10100
    assert carlog._prev_end(eng.id, "2026-10", db) is None
