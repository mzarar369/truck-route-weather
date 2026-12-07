"""Hourly forecasts from Open-Meteo (no API key).

One request can carry many locations (comma-separated latitude/longitude lists), so a whole
route's checkpoints, or the whole heatmap grid, costs a handful of requests. Chunks are fetched
in parallel and each location's series is cached.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import zip_longest

from django.conf import settings
from django.core.cache import cache

from . import http

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall"
CHUNK = 50  # locations per request; keeps URLs well under common limits
MAX_FORECAST_DAYS = 15


@dataclass
class Series:
    """Hourly values for one location, aligned to `start` (UTC, on the hour)."""

    start: datetime
    wind: list[float]
    gusts: list[float]
    rain: list[float]  # rain + showers, in/hr
    snow: list[float]  # in/hr

    def at(self, when: datetime) -> dict:
        """Values at an arbitrary time, linearly interpolated between the two nearest hours."""
        hours = (when - self.start).total_seconds() / 3600
        n = len(self.wind)
        if n == 0:
            return {"wind_mph": 0.0, "gust_mph": 0.0, "rain_in_hr": 0.0, "snow_in_hr": 0.0}
        hours = min(max(hours, 0.0), n - 1)
        i = int(hours)
        j = min(i + 1, n - 1)
        t = hours - i

        def lerp(arr):
            a, b = arr[i] or 0.0, arr[j] or 0.0
            return round(a + (b - a) * t, 3)

        return {
            "wind_mph": lerp(self.wind),
            "gust_mph": lerp(self.gusts),
            "rain_in_hr": lerp(self.rain),
            "snow_in_hr": lerp(self.snow),
        }


def floor_hour(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def clamp_window(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    """Keep the requested window inside what the forecast can answer (now .. +15 days)."""
    now = floor_hour(datetime.now(UTC))
    limit = now + timedelta(days=MAX_FORECAST_DAYS) - timedelta(hours=1)
    start = min(max(floor_hour(start), now), limit)
    end = min(max(floor_hour(end) + timedelta(hours=1), start), limit)
    return start, end


def _key(lat: float, lon: float, start: datetime, end: datetime) -> str:
    return f"wx:{lat:.2f},{lon:.2f}:{start:%Y%m%d%H}:{end:%Y%m%d%H}"


def _fetch_chunk(coords: list[tuple[float, float]], start: datetime, end: datetime) -> list[Series]:
    params = {
        "latitude": ",".join(f"{c[0]:.4f}" for c in coords),
        "longitude": ",".join(f"{c[1]:.4f}" for c in coords),
        "hourly": HOURLY_VARS,
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "GMT",
        "start_hour": start.strftime("%Y-%m-%dT%H:00"),
        "end_hour": end.strftime("%Y-%m-%dT%H:00"),
    }
    data = http.get_json(OPEN_METEO_URL, params)
    if isinstance(data, dict):  # a single location comes back as an object, many as a list
        data = [data]
    if len(data) != len(coords):
        raise http.UpstreamError("Open-Meteo returned an unexpected number of locations")
    out = []
    for item in data:
        h = item.get("hourly") or {}
        times = h.get("time") or []
        first = datetime.fromisoformat(times[0]).replace(tzinfo=UTC) if times else start
        # rain + showers; a missing series counts as zero instead of silently emptying the other
        rain = [(a or 0.0) + (b or 0.0) for a, b in zip_longest(h.get("rain") or [], h.get("showers") or [])]
        out.append(
            Series(
                start=first,
                wind=h.get("wind_speed_10m", []),
                gusts=h.get("wind_gusts_10m", []),
                rain=rain,
                snow=h.get("snowfall", []),
            )
        )
    return out


def get_series(coords: list[tuple[float, float]], start: datetime, end: datetime) -> list[Series]:
    """Hourly series for every coordinate between start and end (UTC), using the cache."""
    start, end = clamp_window(start, end)
    ttl = getattr(settings, "WEATHER_CACHE_SECONDS", 1800)
    keys = [_key(lat, lon, start, end) for lat, lon in coords]
    cached = cache.get_many(keys)
    result: list[Series | None] = [cached.get(k) for k in keys]

    missing = [i for i, s in enumerate(result) if s is None]
    # Deduplicate identical (rounded) locations before calling the API.
    uniq: dict[str, tuple[float, float]] = {}
    for i in missing:
        uniq.setdefault(keys[i], coords[i])
    uniq_keys = list(uniq)
    chunks = [uniq_keys[i : i + CHUNK] for i in range(0, len(uniq_keys), CHUNK)]

    fetched: dict[str, Series] = {}
    if chunks:
        with ThreadPoolExecutor(max_workers=min(4, len(chunks))) as pool:
            results = pool.map(lambda ks: _fetch_chunk([uniq[k] for k in ks], start, end), chunks)
            for ks, series in zip(chunks, results, strict=True):
                fetched.update(zip(ks, series, strict=True))
        cache.set_many(fetched, ttl)

    for i in missing:
        result[i] = fetched[keys[i]]
    return result  # type: ignore[return-value]
