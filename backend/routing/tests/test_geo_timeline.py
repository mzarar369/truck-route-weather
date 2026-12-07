from datetime import UTC, datetime, timedelta

import pytest

from routing.services import geo, timeline
from routing.services.planner import checkpoint_spans, rank_key
from routing.services.weather import Series

H = 3600


def test_sample_miles_includes_start_and_destination():
    assert geo.sample_miles(60, 25) == [0, 25, 50, 60]
    assert geo.sample_miles(50, 25) == [0, 25, 50]
    assert geo.sample_miles(10, 50) == [0, 10]


def test_spans_add_up_to_route_length():
    miles = geo.sample_miles(137.5, 25)
    spans = checkpoint_spans(miles)
    assert sum(spans) == pytest.approx(137.5)
    assert spans[0] == pytest.approx(12.5) and spans[-1] == pytest.approx(6.25)


def test_haversine_known_distance():
    # Dallas to Houston, roughly 225 miles straight line
    assert geo.haversine_mi((32.7767, -96.797), (29.7604, -95.3698)) == pytest.approx(225, abs=5)


def test_point_at_mile_interpolates():
    pts = [(0.0, 0.0), (0.0, 1.0)]
    cum = geo.cumulative_miles(pts)
    mid = geo.point_at_mile(pts, cum, cum[-1] / 2)
    assert mid[1] == pytest.approx(0.5)


def test_simplify_keeps_shape_endpoints():
    pts = [(0, i / 100) for i in range(101)] + [(1, 1)]
    out = geo.simplify(pts, 0.001)
    assert out[0] == pts[0] and out[-1] == pts[-1] and len(out) == 3


@pytest.mark.parametrize(
    "drive_h,elapsed_h",
    [
        (0, 0),
        (5, 5),
        (8, 8),
        (9, 9.5),
        (11, 11.5),
        (12, 22.5),
        (20, 31),
        (22, 33),
        (23, 44),
    ],
)
def test_hours_of_service(drive_h, elapsed_h):
    assert timeline.elapsed_seconds(drive_h * H) == pytest.approx(elapsed_h * H)


def test_hos_off():
    assert timeline.elapsed_seconds(20 * H, hos=False) == 20 * H


def test_hos_is_monotonic():
    vals = [timeline.elapsed_seconds(s * 600) for s in range(0, 300)]
    assert all(b >= a for a, b in zip(vals, vals[1:]))


def test_stops_list():
    s = timeline.stops(20 * H)
    assert [x["type"] for x in s] == ["break", "rest", "break"]
    assert [x["drive_s"] / H for x in s] == [8, 11, 19]
    assert timeline.stops(7 * H) == []


def test_weather_series_interpolates_between_hours():
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    s = Series(start=t0, wind=[10, 20, 30], gusts=[0, 0, 0], rain=[0, 0.2, 0], snow=[0, 0, 0])
    v = s.at(t0 + timedelta(minutes=90))
    assert v["wind_mph"] == pytest.approx(25) and v["rain_in_hr"] == pytest.approx(0.1)
    assert s.at(t0 - timedelta(hours=5))["wind_mph"] == 10  # clamped
    assert s.at(t0 + timedelta(hours=50))["wind_mph"] == 30


def _summary(nt=0, sev=0, high=0, avg=0.0, hours=10.0):
    return {"no_travel_miles": nt, "severe_miles": sev, "high_miles": high, "avg_risk": avg, "trip_hours": hours}


def test_ranking_follows_brief_order():
    a = _summary(sev=10, high=0, avg=0.1, hours=5)
    b = _summary(sev=0, high=100, avg=2.0, hours=50)
    assert sorted([a, b], key=rank_key)[0] is b  # fewest severe first
    c = _summary(high=5, avg=1.0, hours=9)
    d = _summary(high=10, avg=0.1, hours=1)
    assert sorted([d, c], key=rank_key)[0] is c  # then fewest high
    e = _summary(avg=0.3, hours=9)
    f = _summary(avg=0.5, hours=1)
    assert sorted([f, e], key=rank_key)[0] is e  # then average risk
    g = _summary(avg=0.3, hours=9)
    h = _summary(avg=0.3, hours=8)
    assert sorted([g, h], key=rank_key)[0] is h  # then time
    i = _summary(nt=1, sev=0)
    j = _summary(sev=500)
    assert sorted([i, j], key=rank_key)[0] is j  # No Travel beats nothing


def test_spur_detection():
    from routing.services.routes import Route, has_spur

    out_and_back = [(0, 0), (0, 0.1), (0, 0.2), (0.1, 0.2), (0, 0.2), (0, 0.3), (0, 0.4)]
    straight = [(0, 0), (0, 0.1), (0, 0.2), (0.05, 0.25), (0, 0.3), (0, 0.4)]

    def mk(pts, via):
        segs = [geo.haversine_mi(a, b) for a, b in zip(pts, pts[1:])]
        return Route(points=pts, seg_miles=segs, seg_drive_s=[60.0] * len(segs), name="x", via_index=via)

    assert has_spur(mk(out_and_back, 3), probe_mi=6.0, tol_mi=1.0)
    assert not has_spur(mk(straight, 3), probe_mi=3.0, tol_mi=1.0)
    assert not has_spur(mk(straight, None))


def test_heatmap_corridor_has_no_hole_between_routes():
    from routing.services.heatmap import _grid

    north = [(40.0, -100 + i * 0.1) for i in range(101)]
    south = [(37.0, -100 + i * 0.1) for i in range(101)]  # ~200 mi apart, far beyond the buffer
    grid, cells = _grid([north, south], 30.0)
    mid_row_cells = [c for c in cells if abs(c[2] - 38.5) < 0.4]
    assert mid_row_cells, "cells between the two routes must be included"


def test_missing_showers_series_does_not_drop_rain(monkeypatch):
    from routing.services import http as http_mod
    from routing.services import weather

    def fake(url, params=None, timeout=15.0):
        return {
            "hourly": {
                "time": ["2030-01-01T00:00", "2030-01-01T01:00"],
                "wind_speed_10m": [5, 5],
                "wind_gusts_10m": [8, 8],
                "rain": [0.3, 0.4],
                "snowfall": [0, 0],
            }
        }

    monkeypatch.setattr(http_mod, "get_json", fake)
    t0 = datetime(2030, 1, 1, tzinfo=UTC)
    series = weather._fetch_chunk([(40.0, -100.0)], t0, t0 + timedelta(hours=1))
    assert series[0].rain == [0.3, 0.4]


def test_segment_index_matches_brute_force():
    import math
    import random

    rnd = random.Random(3)
    lines = [[(40 + rnd.uniform(-1, 1), -100 + i * 0.05) for i in range(200)] for _ in range(3)]
    idx = geo.SegmentIndex(lines, radius_mi=20)
    for _ in range(2000):
        p = (40 + rnd.uniform(-2, 2), -100 + rnd.uniform(-1, 11))
        brute = min(geo.min_dist_to_polyline_mi(p, line) for line in lines)
        got = idx.nearest_mi(p)
        if brute <= 20:
            assert got == pytest.approx(brute, abs=1e-9)
        else:
            assert got == math.inf or got > 20
        assert idx.within(p) == (brute <= 20)


def test_simplify_is_not_quadratic_on_adversarial_input():
    import time

    # A decaying zigzag made Douglas-Peucker take ~11 s at 8,000 points.
    pts = [(40 + (0.3 * 0.9995**i) * (1 if i % 2 else -1), -100 + i * 0.0002) for i in range(8000)]
    t0 = time.perf_counter()
    out = geo.simplify(pts, 0.0008)
    assert time.perf_counter() - t0 < 1.0
    assert out[0] == pts[0] and out[-1] == pts[-1]


def test_simplify_drops_noise_but_keeps_corners():
    import random

    rnd = random.Random(1)
    # an L-shaped road with tiny jitter
    leg1 = [(40 + rnd.uniform(-1e-5, 1e-5), -100 + i * 0.001) for i in range(1000)]
    leg2 = [(40 + i * 0.001, -99 + rnd.uniform(-1e-5, 1e-5)) for i in range(1, 1000)]
    out = geo.simplify(leg1 + leg2, 0.001)
    assert len(out) < 20
    assert any(abs(p[0] - 40) < 0.01 and abs(p[1] + 99) < 0.01 for p in out)  # the corner survives


def test_overlap_fraction_with_index():
    a = [(40.0, -100 + i * 0.01) for i in range(500)]
    shifted = [(40.2, -100 + i * 0.01) for i in range(500)]  # ~14 mi north, parallel
    cum = geo.cumulative_miles(a)
    assert geo.overlap_fraction(a, cum, geo.SegmentIndex([a], 0.5)) == 1.0
    assert geo.overlap_fraction(a, cum, geo.SegmentIndex([shifted], 0.5)) == 0.0


def test_geocode_falls_back_to_open_meteo_and_prefers_the_region(monkeypatch):
    from django.core.cache import cache

    from routing.services import geocode as g
    from routing.services import http

    cache.clear()

    def fake(url, params=None, timeout=15.0, retry=True):  # noqa: ARG001
        if "photon" in url or "nominatim" in url:
            raise http.UpstreamError("timed out")
        return {
            "results": [
                {
                    "name": "Denver",
                    "admin1": "Iowa",
                    "country": "United States",
                    "latitude": 42.67,
                    "longitude": -92.33,
                },
                {
                    "name": "Denver",
                    "admin1": "Colorado",
                    "country": "United States",
                    "latitude": 39.74,
                    "longitude": -104.98,
                },
            ]
        }

    monkeypatch.setattr(http, "get_json", fake)
    hit = g.geocode("Denver, Colorado")
    assert hit["lat"] == 39.74 and "Colorado" in hit["label"]
    assert g.suggest("Denver") == []
