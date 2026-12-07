"""Weather-risk heatmap along the trip corridor for hours 0..48 after departure.

The grid is regular in Web Mercator (equal steps in longitude and in projected Y), so the
frontend can paint it into a tiny canvas and stretch it over the map as an image overlay that
lines up exactly. Only cells within the corridor around the routes are fetched and returned.
All 49 hours come back in one response so the slider never waits on the network.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from . import risk, weather
from .geo import LatLon, SegmentIndex

HOURS = 49  # 0..48 inclusive
MAX_CELLS = 420  # ~9 Open-Meteo requests of 50 locations, fetched in parallel
CORRIDOR_MI = 45.0


def _merc_y(lat: float) -> float:
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def _inv_merc_y(y: float) -> float:
    return math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2)


def _hull(points: list[LatLon]) -> list[tuple[float, float]]:
    """Convex hull (Andrew's monotone chain) in (x=lon*cos(lat0), y=lat) space."""
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _inside(pt: tuple[float, float], poly: list[tuple[float, float]]) -> bool:
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _grid(lines: list[list[LatLon]], corridor_mi: float):
    lats = [p[0] for line in lines for p in line]
    lons = [p[1] for line in lines for p in line]
    pad_lat = corridor_mi / 69.0
    mid = math.radians((min(lats) + max(lats)) / 2)
    pad_lon = corridor_mi / (69.0 * max(math.cos(mid), 0.2))
    south, north = max(min(lats) - pad_lat, -84), min(max(lats) + pad_lat, 84)
    west, east = min(lons) - pad_lon, max(lons) + pad_lon

    # The corridor is the area between the routes (their convex hull) plus a buffer around each
    # route, so there are no holes between diverging alternatives.
    k = math.cos(mid)
    hull = _hull([(p[1] * k, p[0]) for line in lines for p in line])

    width_mi = (east - west) * 69.0 * math.cos(mid)
    height_mi = (north - south) * 69.0
    cell_mi = max(8.0, max(width_mi, height_mi) / 40)
    near = SegmentIndex(lines, radius_mi=corridor_mi)  # O(1)-ish "within the buffer?" per cell
    y_north, y_south = _merc_y(north), _merc_y(south)
    while True:
        nx = max(2, round(width_mi / cell_mi))
        ny = max(2, round(height_mi / cell_mi))
        dx = (east - west) / nx
        dy = (y_north - y_south) / ny
        cells = []
        for r in range(ny):
            lat = _inv_merc_y(y_north - (r + 0.5) * dy)
            for c in range(nx):
                lon = west + (c + 0.5) * dx
                if (len(hull) >= 3 and _inside((lon * k, lat), hull)) or near.within((lat, lon)):
                    cells.append((r, c, lat, lon))
        if len(cells) <= MAX_CELLS:
            return {
                "south": south,
                "north": north,
                "west": west,
                "east": east,
                "nx": nx,
                "ny": ny,
                "cell_mi": round(cell_mi, 1),
            }, cells
        cell_mi *= math.sqrt(len(cells) / MAX_CELLS) * 1.05


def build_heatmap(
    lines: list[list[LatLon]], departure: datetime, load_lb: float, corridor_mi: float = CORRIDOR_MI
) -> dict:
    grid, cells = _grid(lines, corridor_mi)
    start = weather.floor_hour(departure)
    end = start + timedelta(hours=HOURS - 1)
    series = weather.get_series([(lat, lon) for _, _, lat, lon in cells], start, end)
    actual_start, _ = weather.clamp_window(start, end)

    scores = []
    for s in series:
        row = []
        for h in range(HOURS):
            wx = s.at(start + timedelta(hours=h))
            row.append(round(risk.assess(wx["wind_mph"], wx["rain_in_hr"], wx["snow_in_hr"], load_lb).score, 2))
        scores.append(row)

    return {
        "start": start.isoformat(),
        "forecast_start": actual_start.isoformat(),
        "hours": HOURS,
        "bounds": [[grid["south"], grid["west"]], [grid["north"], grid["east"]]],
        "nx": grid["nx"],
        "ny": grid["ny"],
        "cell_mi": grid["cell_mi"],
        "cells": [[r, c] for r, c, _, _ in cells],
        "scores": scores,
    }
