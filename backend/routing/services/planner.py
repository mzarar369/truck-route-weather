"""Builds a trip plan: routes -> checkpoints at ETA -> weather -> risk -> summary -> recommendation.

Each step is a small function; build_plan() only wires them together.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from django.core.cache import caches

from . import risk, timeline, weather
from .geo import point_at_mile, sample_miles, simplify
from .geocode import geocode
from .routes import Route, get_routes

ALLOWED_INTERVALS = (10, 25, 50)
ROUTE_LABELS = "ABCD"
PLAN_TTL = 60 * 60
GEOMETRY_TOLERANCE_DEG = 0.004  # map geometry for the browser: ~200 m max deviation, ~5x fewer points
HEATMAP_TOLERANCE_DEG = 0.03  # coarse lines that only shape the 45-mile heatmap corridor (~1 km off)


@dataclass(frozen=True)
class PlanRequest:
    origin: str
    destination: str
    departure: datetime  # aware, UTC
    load_lb: float
    interval_mi: int = 25
    hos: bool = True


@dataclass
class Checkpoint:
    index: int
    mile: float
    lat: float
    lon: float
    span_mi: float  # miles of road this checkpoint stands for
    drive_s: float
    eta: datetime
    weather: dict = field(default_factory=dict)
    assessment: risk.Assessment | None = None

    def to_dict(self) -> dict:
        a = self.assessment
        return {
            "index": self.index,
            "mile": round(self.mile, 1),
            "lat": round(self.lat, 5),
            "lon": round(self.lon, 5),
            "span_mi": round(self.span_mi, 1),
            "drive_s": round(self.drive_s),
            "eta": self.eta.isoformat(),
            **self.weather,
            "level": a.level,
            "level_name": a.name,
            "score": a.score,
            "driver": a.driver,
            "load_rule": a.load_rule,
            "levels": {"wind": a.wind, "rain": a.rain, "snow": a.snow},
        }


# --- steps -----------------------------------------------------------------------------------


def checkpoint_spans(miles: list[float]) -> list[float]:
    """Miles of road each checkpoint represents: half the gap to each neighbour."""
    spans = []
    for i, m in enumerate(miles):
        left = (m - miles[i - 1]) / 2 if i > 0 else 0.0
        right = (miles[i + 1] - m) / 2 if i < len(miles) - 1 else 0.0
        spans.append(left + right)
    return spans


def build_checkpoints(route: Route, req: PlanRequest) -> list[Checkpoint]:
    miles = sample_miles(route.distance_mi, req.interval_mi)
    cps = []
    for i, (m, span) in enumerate(zip(miles, checkpoint_spans(miles), strict=True)):
        lat, lon = point_at_mile(route.points, route.cum_miles, m)
        drive_s = route.drive_seconds_at_mile(m)
        eta = req.departure + timedelta(seconds=timeline.elapsed_seconds(drive_s, req.hos))
        cps.append(Checkpoint(index=i, mile=m, lat=lat, lon=lon, span_mi=span, drive_s=drive_s, eta=eta))
    return cps


def apply_weather(checkpoints: list[Checkpoint], load_lb: float) -> None:
    """One batched forecast lookup for every checkpoint of every route, then the risk rules."""
    start = min(cp.eta for cp in checkpoints)
    end = max(cp.eta for cp in checkpoints)
    series = weather.get_series([(cp.lat, cp.lon) for cp in checkpoints], start, end)
    for cp, s in zip(checkpoints, series, strict=True):
        cp.weather = s.at(cp.eta)
        cp.assessment = risk.assess(cp.weather["wind_mph"], cp.weather["rain_in_hr"], cp.weather["snow_in_hr"], load_lb)


def summarize(route: Route, cps: list[Checkpoint], req: PlanRequest) -> dict:
    miles_by_level = [0.0] * len(risk.LEVEL_NAMES)
    for cp in cps:
        miles_by_level[cp.assessment.level] += cp.span_mi
    total = sum(miles_by_level) or 1.0
    avg_risk = sum(level * miles for level, miles in enumerate(miles_by_level)) / total
    worst = max(cps, key=lambda c: (c.assessment.level, c.assessment.score))
    elapsed = timeline.elapsed_seconds(route.drive_s, req.hos)
    return {
        "distance_mi": round(route.distance_mi, 1),
        "drive_hours": round(route.drive_s / 3600, 2),
        "trip_hours": round(elapsed / 3600, 2),
        "arrival": (req.departure + timedelta(seconds=elapsed)).isoformat(),
        "miles_by_level": {name: round(v, 1) for name, v in zip(risk.LEVEL_NAMES, miles_by_level, strict=True)},
        "no_travel_miles": round(miles_by_level[risk.NO_TRAVEL], 1),
        "severe_miles": round(miles_by_level[risk.SEVERE], 1),
        "high_miles": round(miles_by_level[risk.HIGH], 1),
        "avg_risk": round(avg_risk, 3),
        "max_level": worst.assessment.level,
        "max_level_name": worst.assessment.name,
        "worst_checkpoint": worst.index,
        "stops": _stops(route, req),
    }


def _stops(route: Route, req: PlanRequest) -> list[dict]:
    out = []
    for s in timeline.stops(route.drive_s, req.hos):
        mile = route.mile_at_drive_seconds(s["drive_s"])
        lat, lon = point_at_mile(route.points, route.cum_miles, mile)
        # A stop starts once that much driving, plus any earlier stops, has elapsed.
        start = req.departure + timedelta(seconds=timeline.elapsed_seconds(s["drive_s"], req.hos))
        out.append(
            {
                "type": s["type"],
                "mile": round(mile, 1),
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "start": start.isoformat(),
                "duration_h": s["duration_s"] / 3600,
            }
        )
    return out


def rank_key(summary: dict) -> tuple:
    """Order from the brief: fewest Severe miles, fewest High miles, lowest average risk,
    shortest travel time. No Travel miles are worse than Severe, so they come first."""
    return (
        summary["no_travel_miles"],
        summary["severe_miles"],
        summary["high_miles"],
        summary["avg_risk"],
        summary["trip_hours"],
    )


def explain(best: dict, others: list[dict]) -> str:
    if not others:
        return f"Route {best['label']}: the only route available."
    b = best["summary"]
    reasons = []
    for key, label in (("no_travel_miles", "No Travel"), ("severe_miles", "Severe"), ("high_miles", "High")):
        worse = [o for o in others if o["summary"][key] > b[key]]
        if worse:
            reasons.append(
                f"{b[key]:.0f} {label} miles, against "
                + ", ".join(f"{o['summary'][key]:.0f} on route {o['label']}" for o in worse)
            )
            break
    else:
        if any(o["summary"]["avg_risk"] > b["avg_risk"] for o in others):
            reasons.append(f"lowest average risk ({b['avg_risk']:.2f})")
        else:
            reasons.append("same weather risk as the others and the shortest trip time")

    fastest = min([best, *others], key=lambda r: r["summary"]["trip_hours"])
    extra = b["trip_hours"] - fastest["summary"]["trip_hours"]
    if fastest is not best and extra >= 0.05:
        reasons.append(f"about {extra:.1f} h longer than route {fastest['label']}, the fastest")
    if b["no_travel_miles"] > 0:
        reasons.append("but it still crosses No Travel conditions, consider delaying departure")
    return f"Route {best['label']}: " + "; ".join(reasons) + "."


def _route_payload(i: int, route: Route, geometry: list, cps: list[Checkpoint], req: PlanRequest) -> dict:
    return {
        "id": i,
        "label": ROUTE_LABELS[i],
        "name": route.name,
        "source": route.source,
        "geometry": [[round(lat, 5), round(lon, 5)] for lat, lon in geometry],
        "checkpoints": [cp.to_dict() for cp in cps],
        "summary": summarize(route, cps, req),
        "recommended": False,
    }


def _remember_for_heatmap(geometries: list[list], req: PlanRequest) -> str:
    """Keep coarse geometry server-side so the heatmap request only needs the plan id."""
    plan_id = uuid.uuid4().hex
    caches["shared"].set(
        f"plan:{plan_id}",
        {
            # simplified again from the already simplified map geometry: hundreds of points, not 10k+
            "lines": [simplify(g, HEATMAP_TOLERANCE_DEG) for g in geometries],
            "departure": req.departure.isoformat(),
            "load_lb": req.load_lb,
        },
        PLAN_TTL,
    )
    return plan_id


# --- orchestration ---------------------------------------------------------------------------


def build_plan(req: PlanRequest) -> dict:
    if req.interval_mi not in ALLOWED_INTERVALS:
        raise ValueError(f"interval_mi must be one of {ALLOWED_INTERVALS}")
    with ThreadPoolExecutor(max_workers=2) as pool:  # two independent lookups, so run them side by side
        origin_job, dest_job = pool.submit(geocode, req.origin), pool.submit(geocode, req.destination)
        origin, dest = origin_job.result(), dest_job.result()
    routes = get_routes((origin["lat"], origin["lon"]), (dest["lat"], dest["lon"]))

    per_route = [build_checkpoints(r, req) for r in routes]
    apply_weather([cp for cps in per_route for cp in cps], req.load_lb)
    geometries = [simplify(r.points, GEOMETRY_TOLERANCE_DEG) for r in routes]  # once per route, O(n log n)
    payloads = [
        _route_payload(i, r, g, cps, req)
        for i, (r, g, cps) in enumerate(zip(routes, geometries, per_route, strict=True))
    ]

    ranked = sorted(payloads, key=lambda p: rank_key(p["summary"]))
    for position, p in enumerate(ranked, start=1):
        p["rank"] = position
    best = ranked[0]
    best["recommended"] = True

    return {
        "plan_id": _remember_for_heatmap(geometries, req),
        "origin": origin,
        "destination": dest,
        "departure": req.departure.isoformat(),
        "load_lb": req.load_lb,
        "interval_mi": req.interval_mi,
        "hos": req.hos,
        "routes": payloads,
        "recommended_id": best["id"],
        "recommendation": explain(best, ranked[1:]),
        "generated_at": datetime.now(UTC).isoformat(),
    }
