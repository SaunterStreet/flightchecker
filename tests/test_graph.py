from datetime import date

from app.graph import GraphSearcher, allowed_legs, cheapest_per_day
from app.providers import DemoProvider

from .conftest import flight


def test_leg_matrix_never_goes_backwards(cfg):
    legs = set(allowed_legs(cfg))
    assert ("KUF", "SVO") in legs and ("SVO", "SGN") in legs and ("SGN", "DAD") in legs
    assert ("SGN", "SVO") not in legs  # Asia -> Russia is pointless
    assert not any(d == "KUF" or o == "DAD" for o, d in legs)


def test_cheapest_per_day_keeps_limit():
    fl = [flight("A", "B", "2027-03-10T00:00", 1, p) for p in range(10, 0, -1)]
    kept = cheapest_per_day(fl, limit=3)
    assert [f.price for f in kept] == [1, 2, 3]


def test_combine_respects_layovers_and_picks_cheapest(cfg):
    by_origin = {
        "KUF": [
            flight("KUF", "SVO", "2027-03-10T06:00", 2, 3000),
            flight("KUF", "DAD", "2027-03-10T06:00", 15, 90000),
        ],
        "SVO": [
            flight("SVO", "SGN", "2027-03-10T09:00", 9, 20000),  # 1h gap: too short
            flight("SVO", "SGN", "2027-03-10T12:00", 9, 25000),  # 4h gap: ok
        ],
        "SGN": [flight("SGN", "DAD", "2027-03-11T01:00", 1, 2000)],  # 4h gap: ok
    }
    routes = GraphSearcher(DemoProvider(), cfg).combine(
        by_origin, "KUF", "DAD", date(2027, 3, 10), date(2027, 3, 10)
    )
    assert [r.signature() for r in routes] == ["KUF-SVO-SGN-DAD", "KUF-DAD"]
    assert routes[0].total_price == 30000
    assert [round(h) for _, h in routes[0].layovers] == [4, 4]


def test_combine_limits_segments(cfg):
    cfg.max_segments = 2
    by_origin = {
        "KUF": [flight("KUF", "SVO", "2027-03-10T06:00", 2, 1)],
        "SVO": [flight("SVO", "SGN", "2027-03-10T12:00", 2, 1)],
        "SGN": [flight("SGN", "DAD", "2027-03-10T18:00", 1, 1)],
    }
    routes = GraphSearcher(DemoProvider(), cfg).combine(
        by_origin, "KUF", "DAD", date(2027, 3, 10), date(2027, 3, 10)
    )
    assert routes == []


async def test_demo_end_to_end(cfg):
    cfg.ru_cis_hubs, cfg.asian_hubs = ["SVO", "TAS"], ["TFU", "BKK", "SGN"]
    routes = await GraphSearcher(DemoProvider(), cfg).find_routes(
        "KUF", "DAD", date(2027, 3, 10), flex_days=1
    )
    assert routes, "demo data should always produce routes"
    assert routes == sorted(routes, key=lambda r: r.total_price)
    for r in routes:
        assert r.origin == "KUF" and r.destination == "DAD"
        assert len(r.segments) <= cfg.max_segments
        assert all(cfg.min_connect_hours <= h <= cfg.max_connect_hours for _, h in r.layovers)
