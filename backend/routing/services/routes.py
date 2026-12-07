"""Route options from OSRM (public demo server, no key), plus a truck timeline.

OSRM often returns only one or two alternatives. When it does, extra candidates are made by
forcing the route through a via point pushed sideways off the fastest route, and kept only if
they are genuinely different (less than 80% overlap) and not absurdly long.
"""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cached_property

from django.conf import settings
from django.core.cache import cache

from . import http
from .geo import (
    METERS_PER_MILE,
    LatLon,
    SegmentIndex,
    cumulative_miles,
    haversine_mi,
    interp,
    offset_point,
    overlap_fraction,
    point_at_mile,
    thin,
)

OSRM_URL = getattr(settings, "OSRM_URL", "https://router.project-osrm.org")
TRUCK_MAX_MPH = 65.0
MAX_DETOUR_RATIO = 1.45  # discard generated alternatives more than 45% longer than the fastest
MAX_OVERLAP = 0.80
OVERLAP_TOL_MI = 0.5  # a point within half a mile of another route counts as "on" it
WANTED = 3


class RoutingError(ValueError):
    pass


@dataclass
class Route:
    points: list[LatLon]
    seg_miles: list[float]  # length of each segment (len = points - 1)
    seg_drive_s: list[float]  # truck driving time of each segment
    name: str
    source: str = "osrm"  # "osrm" or "via-point"
    via_index: int | None = None  # vertex where the via leg ends (via-point routes only)
    cum_miles: list[float] = field(default_factory=list)
    cum_drive_s: list[float] = field(default_factory=list)

    def __post_init__(self):
        self.cum_miles = [0.0]
        self.cum_drive_s = [0.0]
        for m, s in zip(self.seg_miles, self.seg_drive_s, strict=True):
            self.cum_miles.append(self.cum_miles[-1] + m)
            self.cum_drive_s.append(self.cum_drive_s[-1] + s)

    @property
    def distance_mi(self) -> float:
        return self.cum_miles[-1]

    @property
    def drive_s(self) -> float:
        return self.cum_drive_s[-1]

    @cached_property
    def index(self) -> SegmentIndex:
        """Built once per route and reused by every overlap check against it."""
        # Thinned to ~110 m: irrelevant for a half-mile overlap test, ~4x fewer segments to index.
        return SegmentIndex([thin(self.points, 0.001)], radius_mi=OVERLAP_TOL_MI)

    def drive_seconds_at_mile(self, mile: float) -> float:
        """Truck driving time from the start to `mile`."""
        return interp(self.cum_miles, self.cum_drive_s, mile)

    def mile_at_drive_seconds(self, secs: float) -> float:
        """Inverse of drive_seconds_at_mile (driving time only increases along the route)."""
        return interp(self.cum_drive_s, self.cum_miles, secs)


def _from_osrm(r: dict, source: str) -> Route:
    coords = r["geometry"]["coordinates"]
    points = [(c[1], c[0]) for c in coords]
    dist_m, dur_s = [], []
    for leg in r["legs"]:
        ann = leg.get("annotation") or {}
        dist_m += ann.get("distance", [])
        dur_s += ann.get("duration", [])
    if not (len(dist_m) == len(dur_s) == len(points) - 1):
        # Fall back to spreading the total duration proportionally to geometry length.
        miles = cumulative_miles(points)
        seg_mi = [b - a for a, b in zip(miles, miles[1:], strict=False)]
        total = miles[-1] or 1.0
        dist_m = [m * METERS_PER_MILE for m in seg_mi]
        dur_s = [r["duration"] * m / total for m in seg_mi]
    max_mps = TRUCK_MAX_MPH * METERS_PER_MILE / 3600
    seg_drive = [max(d, m / max_mps) for m, d in zip(dist_m, dur_s, strict=True)]
    # Leg summaries look like "I 76, I 80"; join legs and drop repeats ("X, X" or the via leg repeating).
    parts: list[str] = []
    for leg in r["legs"]:
        for part in (leg.get("summary") or "").split(","):
            part = part.strip()
            if part and part not in parts:
                parts.append(part)
    name = ", ".join(parts[:3]) or "Route"
    via_index = None
    if len(r["legs"]) > 1:
        n0 = len((r["legs"][0].get("annotation") or {}).get("distance", []))
        via_index = n0 if 0 < n0 < len(points) else None
    return Route(
        points=points,
        seg_miles=[m / METERS_PER_MILE for m in dist_m],
        seg_drive_s=seg_drive,
        name=name,
        source=source,
        via_index=via_index,
    )


def has_spur(route: Route, probe_mi: float = 3.0, tol_mi: float = 1.0) -> bool:
    """True if the route drives out to the via point and comes straight back (a U-turn spur)."""
    if route.via_index is None:
        return False
    m = route.cum_miles[route.via_index]
    if m < probe_mi or m > route.distance_mi - probe_mi:
        return False
    before = point_at_mile(route.points, route.cum_miles, m - probe_mi)
    after = point_at_mile(route.points, route.cum_miles, m + probe_mi)
    return haversine_mi(before, after) < tol_mi


def _osrm(coords: list[LatLon], alternatives: int) -> list[dict]:
    path = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in coords)
    key = "osrm:" + hashlib.sha1(f"{path}:{alternatives}".encode()).hexdigest()
    hit = cache.get(key)
    if hit is not None:
        return hit
    # steps=true is only needed for the leg summaries (road names); OSRM leaves them empty otherwise.
    params = {"overview": "full", "geometries": "geojson", "annotations": "distance,duration", "steps": "true"}
    if alternatives:
        params["alternatives"] = str(alternatives)
    data = http.get_json(f"{OSRM_URL}/route/v1/driving/{path}", params, timeout=25)
    if data.get("code") != "Ok":
        if data.get("code") == "NoRoute":
            raise RoutingError("No drivable route between these points")
        raise http.UpstreamError(f"OSRM error: {data.get('code')} {data.get('message', '')}")
    routes = data.get("routes") or []
    for r in routes:  # the turn-by-turn steps are large and unused once the summary is read
        for leg in r.get("legs", []):
            leg.pop("steps", None)
    cache.set(key, routes, 60 * 60 * 6)
    return routes


def _is_new(candidate: Route, existing: list[Route], fastest: Route) -> bool:
    if has_spur(candidate):
        return False
    if candidate.distance_mi > fastest.distance_mi * MAX_DETOUR_RATIO:
        return False
    return all(overlap_fraction(candidate.points, candidate.cum_miles, r.index) < MAX_OVERLAP for r in existing)


def get_routes(origin: LatLon, dest: LatLon, wanted: int = WANTED) -> list[Route]:
    base = [_from_osrm(r, "osrm") for r in _osrm([origin, dest], alternatives=wanted)]
    if not base:
        raise RoutingError("No route found")
    routes: list[Route] = [base[0]]
    for r in base[1:]:
        if len(routes) < wanted and _is_new(r, routes, base[0]):
            routes.append(r)

    if len(routes) < wanted:
        fastest = routes[0]
        total = fastest.distance_mi
        push = max(15.0, min(0.15 * total, 120.0))
        # Candidate via points: middle first, then quarters/thirds, both sides, then a wider push.
        vias = []
        for scale in (1.0, 1.8):
            for frac in (0.5, 0.35, 0.65, 0.25, 0.75):
                for side in (1, -1):
                    m = total * frac
                    p = point_at_mile(fastest.points, fastest.cum_miles, m)
                    a = point_at_mile(fastest.points, fastest.cum_miles, max(0.0, m - 10))
                    b = point_at_mile(fastest.points, fastest.cum_miles, min(total, m + 10))
                    vias.append(offset_point(p, a, b, push * scale, side))

        def fetch(via):
            try:
                raw = _osrm([origin, via, dest], alternatives=0)
                return _from_osrm(raw[0], "via-point") if raw else None
            except (RoutingError, http.UpstreamError):
                return None

        # Fetch in small parallel batches (the public OSRM server is shared) and stop early.
        with ThreadPoolExecutor(max_workers=4) as pool:
            for i in range(0, len(vias), 4):
                for cand in pool.map(fetch, vias[i : i + 4]):
                    if cand and len(routes) < wanted and _is_new(cand, routes, fastest):
                        routes.append(cand)
                if len(routes) >= wanted:
                    break
    return routes
