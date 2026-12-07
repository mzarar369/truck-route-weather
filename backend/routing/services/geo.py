"""Small geometry helpers. Coordinates are (lat, lon) tuples in degrees."""

from __future__ import annotations

import heapq
import math
from bisect import bisect_left

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344

LatLon = tuple[float, float]


def haversine_mi(a: LatLon, b: LatLon) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(min(1.0, h)))


def cumulative_miles(points: list[LatLon]) -> list[float]:
    """Distance from the start to each vertex, in miles."""
    out = [0.0]
    for p, q in zip(points, points[1:], strict=False):
        out.append(out[-1] + haversine_mi(p, q))
    return out


def locate(xs: list[float], x: float) -> tuple[int, float]:
    """For an ascending list xs, return (i, t) such that x lies t of the way from xs[i] to xs[i+1].

    Values outside the range are clamped to the first or last point. Shared by every
    "position/time at mile" lookup so the clamping and zero-length-segment rules live in one place.
    """
    if x <= xs[0]:
        return 0, 0.0
    if x >= xs[-1]:
        return len(xs) - 2, 1.0 if len(xs) > 1 else 0.0
    j = bisect_left(xs, x)
    span = xs[j] - xs[j - 1]
    return j - 1, 0.0 if span == 0 else (x - xs[j - 1]) / span


def interp(xs: list[float], ys: list[float], x: float) -> float:
    """Piecewise-linear y at x."""
    if len(xs) == 1:
        return ys[0]
    i, t = locate(xs, x)
    return ys[i] + (ys[i + 1] - ys[i]) * t


def point_at_mile(points: list[LatLon], cum: list[float], mile: float) -> LatLon:
    """Position `mile` miles along the polyline."""
    if len(points) == 1:
        return points[0]
    i, t = locate(cum, mile)
    a, b = points[i], points[i + 1]
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def sample_miles(total: float, interval: float) -> list[float]:
    """0, interval, 2*interval, ... and always the destination."""
    if interval <= 0:
        raise ValueError("interval must be positive")
    miles = [0.0]
    m = interval
    while m < total - 1e-6:
        miles.append(m)
        m += interval
    if total > 0:
        miles.append(total)
    return miles


def _perp_dist(p: LatLon, a: LatLon, b: LatLon) -> float:
    # Flat-earth approximation in degrees, scaled by cos(lat); fine for simplification tolerance.
    k = math.cos(math.radians(p[0]))
    ax, ay, bx, by, px, py = a[1] * k, a[0], b[1] * k, b[0], p[1] * k, p[0]
    dx, dy = bx - ax, by - ay
    if dx == dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _tri_area(a: LatLon, b: LatLon, c: LatLon) -> float:
    """Area of triangle abc in squared latitude-degrees (longitude scaled by cos(lat))."""
    k = math.cos(math.radians(b[0]))
    return abs((b[1] - a[1]) * k * (c[0] - a[0]) - (c[1] - a[1]) * k * (b[0] - a[0])) / 2


def thin(points: list[LatLon], tolerance_deg: float) -> list[LatLon]:
    """Radial-distance pass, O(n): drop vertices closer than tolerance to the last kept one.

    OSRM returns a vertex every few dozen metres; this removes most of them in one linear pass so
    the O(n log n) simplifier works on far fewer points. Deviation stays below the tolerance.
    """
    if len(points) < 3:
        return list(points)
    tol2 = tolerance_deg * tolerance_deg
    out = [points[0]]
    last = points[0]
    k = math.cos(math.radians(points[0][0]))
    for p in points[1:-1]:
        dy, dx = p[0] - last[0], (p[1] - last[1]) * k
        if dx * dx + dy * dy >= tol2:
            out.append(p)
            last = p
    out.append(points[-1])
    return out


def simplify(points: list[LatLon], tolerance_deg: float = 0.002) -> list[LatLon]:
    """Visvalingam-Whyatt line simplification. O(n log n) time, O(n) space for any input.

    Repeatedly drops the vertex whose triangle with its neighbours has the smallest area, until
    every remaining triangle is larger than tolerance_deg**2. A min-heap picks the next vertex and
    prev/next index arrays act as a doubly linked list, so each removal costs O(log n).
    (Douglas-Peucker was used first, but it is O(n^2) on some shapes: 11 s for 8,000 points.)
    Callers pick the tolerance from measured deviation; see the constants in planner.py.
    """
    points = thin(points, tolerance_deg / 2)
    n = len(points)
    if n < 3:
        return points
    threshold = tolerance_deg * tolerance_deg
    prev = list(range(-1, n - 1))
    nxt = list(range(1, n + 1))
    nxt[-1] = -1
    area = [math.inf] * n  # endpoints are never removed
    for i in range(1, n - 1):
        area[i] = _tri_area(points[i - 1], points[i], points[i + 1])
    heap = [(area[i], i) for i in range(1, n - 1)]
    heapq.heapify(heap)
    removed = [False] * n
    floor = 0.0  # effective areas never decrease, which keeps the result stable

    while heap:
        a_i, i = heapq.heappop(heap)
        if removed[i] or a_i != area[i]:
            continue  # stale heap entry (lazy deletion)
        if a_i >= threshold:
            break
        floor = max(floor, a_i)
        removed[i] = True
        p, q = prev[i], nxt[i]
        nxt[p], prev[q] = q, p
        for j in (p, q):
            if prev[j] != -1 and nxt[j] != -1:
                area[j] = max(_tri_area(points[prev[j]], points[j], points[nxt[j]]), floor)
                heapq.heappush(heap, (area[j], j))
    return [pt for pt, gone in zip(points, removed, strict=True) if not gone]


class SegmentIndex:
    """Spatial hash of polyline segments for fast "distance to the nearest road" queries.

    Each segment is filed under every grid bucket its bounding box touches. A query only looks at
    the buckets within `radius` of the point, so it costs O(segments nearby) instead of
    O(all segments). Build is O(segments x buckets per segment); with buckets about the size of
    the query radius that is close to linear in the number of segments.
    """

    def __init__(self, lines: list[list[LatLon]], radius_mi: float):
        self.radius_mi = radius_mi
        self.cell = max(radius_mi / 69.0, 1e-4)  # bucket edge in latitude degrees
        lats = [p[0] for line in lines for p in line]
        mid = (min(lats) + max(lats)) / 2 if lats else 0.0
        self.k = max(math.cos(math.radians(mid)), 0.05)  # longitude degrees per bucket = cell / k
        self.segments: list[tuple[LatLon, LatLon]] = []
        self.buckets: dict[tuple[int, int], list[int]] = {}
        for line in lines:
            if len(line) == 1:
                line = [line[0], line[0]]
            for a, b in zip(line, line[1:], strict=False):
                sid = len(self.segments)
                self.segments.append((a, b))
                for key in self._keys(min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])):
                    self.buckets.setdefault(key, []).append(sid)

    def _keys(self, lat0: float, lat1: float, lon0: float, lon1: float):
        lon_cell = self.cell / self.k
        for r in range(math.floor(lat0 / self.cell), math.floor(lat1 / self.cell) + 1):
            for c in range(math.floor(lon0 / lon_cell), math.floor(lon1 / lon_cell) + 1):
                yield (r, c)

    def nearest_mi(self, p: LatLon) -> float:
        """Distance in miles to the nearest segment, or inf if none is within the radius."""
        pad_lat = self.radius_mi / 69.0
        pad_lon = pad_lat / self.k
        seen: set[int] = set()
        best = math.inf
        for key in self._keys(p[0] - pad_lat, p[0] + pad_lat, p[1] - pad_lon, p[1] + pad_lon):
            for sid in self.buckets.get(key, ()):
                if sid not in seen:
                    seen.add(sid)
                    a, b = self.segments[sid]
                    best = min(best, _perp_dist(p, a, b) * 69.0)
        return best

    def within(self, p: LatLon, miles: float | None = None) -> bool:
        return self.nearest_mi(p) <= (self.radius_mi if miles is None else miles)


def min_dist_to_polyline_mi(p: LatLon, line: list[LatLon]) -> float:
    """Shortest distance from p to a polyline, in miles (linear scan; fine for one-off queries)."""
    if len(line) == 1:
        return haversine_mi(p, line[0])
    best = min(_perp_dist(p, a, b) for a, b in zip(line, line[1:], strict=False))
    # _perp_dist works in latitude-degree units (longitude scaled by cos(lat)); 1 deg lat ~ 69 mi
    return best * 69.0


def offset_point(p: LatLon, bearing_from: LatLon, bearing_to: LatLon, miles: float, side: int) -> LatLon:
    """Point `miles` away from p, perpendicular to the a->b direction. side=+1 left, -1 right."""
    k = math.cos(math.radians(p[0])) or 1e-6
    dx = (bearing_to[1] - bearing_from[1]) * k
    dy = bearing_to[0] - bearing_from[0]
    norm = math.hypot(dx, dy) or 1e-9
    # perpendicular unit vector (in degree space with longitude scaled)
    px, py = -dy / norm * side, dx / norm * side
    deg = miles / 69.0
    return (p[0] + py * deg, p[1] + px * deg / k)


def overlap_fraction(a: list[LatLon], a_cum: list[float], b_index: SegmentIndex) -> float:
    """Share of ~60 evenly spaced points on route a that lie within b_index's radius of route b.

    O(60 x segments near each point) thanks to the index, instead of O(60 x all of b).
    """
    if a_cum[-1] == 0:
        return 1.0
    miles = sample_miles(a_cum[-1], max(a_cum[-1] / 60, 1.0))
    hits = sum(1 for m in miles if b_index.within(point_at_mile(a, a_cum, m)))
    return hits / len(miles)
