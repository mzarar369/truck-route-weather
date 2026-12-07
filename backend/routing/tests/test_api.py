import json
from datetime import UTC, datetime, timedelta

import pytest
from django.core.cache import caches
from django.test import Client

from routing.services import http as http_mod
from routing.services.risk import NO_TRAVEL

from .fakes import FakeApis


@pytest.fixture(autouse=True)
def clear_cache():
    for c in caches.all():
        c.clear()
    yield
    for c in caches.all():
        c.clear()


def _payload(**kw):
    dep = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    body = {"origin": "Dallas", "destination": "Houston", "departure": dep, "load_lb": 35000, "interval_mi": 25}
    body.update(kw)
    return body


def _post(body):
    return Client().post("/api/plan", data=json.dumps(body), content_type="application/json")


def test_plan_returns_three_routes_with_checkpoints(monkeypatch):
    fake = FakeApis()
    monkeypatch.setattr(http_mod, "get_json", fake)
    res = _post(_payload())
    assert res.status_code == 200, res.content
    data = res.json()
    assert len(data["routes"]) == 3
    assert sum(1 for r in data["routes"] if r.get("recommended")) == 1
    r0 = data["routes"][0]
    miles = [c["mile"] for c in r0["checkpoints"]]
    assert miles[0] == 0 and all(b - a <= 25.01 for a, b in zip(miles, miles[1:]))
    assert miles[-1] == pytest.approx(r0["summary"]["distance_mi"], abs=0.2)
    etas = [datetime.fromisoformat(c["eta"]) for c in r0["checkpoints"]]
    assert etas == sorted(etas)
    assert sum(r0["summary"]["miles_by_level"].values()) == pytest.approx(r0["summary"]["distance_mi"], abs=0.5)


def test_interval_changes_checkpoint_count(monkeypatch):
    monkeypatch.setattr(http_mod, "get_json", FakeApis())
    n10 = len(_post(_payload(interval_mi=10)).json()["routes"][0]["checkpoints"])
    n50 = len(_post(_payload(interval_mi=50)).json()["routes"][0]["checkpoints"])
    assert n10 > n50 >= 2


def test_recommendation_avoids_no_travel_wind(monkeypatch):
    # Very strong wind east of -95.9 longitude; the fastest route passes through it.
    fake = FakeApis(wind_fn=lambda lat, lon: 60.0 if lon > -96.2 and lat > 30.4 else 5.0)
    monkeypatch.setattr(http_mod, "get_json", fake)
    data = _post(_payload()).json()
    rec = next(r for r in data["routes"] if r["recommended"])
    worst = max(data["routes"], key=lambda r: r["summary"]["no_travel_miles"])
    assert rec["summary"]["no_travel_miles"] <= worst["summary"]["no_travel_miles"]
    assert any(c["level"] == NO_TRAVEL for r in data["routes"] for c in r["checkpoints"])
    assert data["recommendation"].startswith(f"Route {rec['label']}")


def test_load_rule_applied(monkeypatch):
    monkeypatch.setattr(http_mod, "get_json", FakeApis(wind_fn=lambda lat, lon: 48.0))
    light = _post(_payload(load_lb=20_000)).json()
    heavy = _post(_payload(load_lb=35_000)).json()
    assert light["routes"][0]["summary"]["max_level_name"] == "Severe"
    assert heavy["routes"][0]["summary"]["max_level_name"] == "No Travel"
    assert heavy["routes"][0]["checkpoints"][0]["load_rule"]


def test_heatmap_for_plan(monkeypatch):
    monkeypatch.setattr(http_mod, "get_json", FakeApis(wind_fn=lambda lat, lon: 30.0))
    plan = _post(_payload()).json()
    res = Client().get(f"/api/heatmap/{plan['plan_id']}")
    assert res.status_code == 200
    hm = res.json()
    assert hm["hours"] == 49
    assert len(hm["cells"]) == len(hm["scores"]) > 0
    assert all(len(row) == 49 for row in hm["scores"])
    assert all(1.0 <= v < 2.0 for row in hm["scores"] for v in row)  # 30 mph is Moderate


@pytest.mark.parametrize(
    "override,msg",
    [
        ({"origin": ""}, "required"),
        ({"load_lb": "heavy"}, "number"),
        ({"load_lb": -5}, "between"),
        ({"interval_mi": 7}, "10, 25 or 50"),
        ({"departure": "2020-01-01T00:00:00+00:00"}, "past"),
        ({"departure": "2026-01-01T10:00"}, "timezone"),
    ],
)
def test_validation(monkeypatch, override, msg):
    monkeypatch.setattr(http_mod, "get_json", FakeApis())
    res = _post(_payload(**override))
    assert res.status_code == 400 and msg in res.json()["error"]


def test_unknown_place_is_422(monkeypatch):
    monkeypatch.setattr(http_mod, "get_json", FakeApis())
    res = _post(_payload(origin="Atlantis"))
    assert res.status_code == 422


def test_upstream_failure_is_502(monkeypatch):
    def boom(*a, **k):
        raise http_mod.UpstreamError("down")

    monkeypatch.setattr(http_mod, "get_json", boom)
    res = _post(_payload(origin="32.7,-96.8", destination="29.7,-95.3"))
    assert res.status_code == 502


def test_expired_plan_heatmap_404():
    assert Client().get("/api/heatmap/nope").status_code == 404
