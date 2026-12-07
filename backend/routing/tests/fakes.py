"""Offline stand-ins for Photon, OSRM and Open-Meteo, shaped like the real responses."""

from __future__ import annotations

from datetime import datetime, timedelta

from routing.services.geo import METERS_PER_MILE, haversine_mi

PLACES = {
    "dallas": (32.7767, -96.7970),
    "houston": (29.7604, -95.3698),
    "denver": (39.7392, -104.9903),
    "chicago": (41.8781, -87.6298),
}


def _line(a, b, n=40):
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]


def _osrm_route(points):
    coords = [[lon, lat] for lat, lon in points]
    dist = [haversine_mi(p, q) * METERS_PER_MILE for p, q in zip(points, points[1:])]
    dur = [d / 29.0 for d in dist]  # ~65 mph
    return {
        "geometry": {"coordinates": coords, "type": "LineString"},
        "distance": sum(dist),
        "duration": sum(dur),
        "legs": [{"summary": "I-45", "annotation": {"distance": dist, "duration": dur}}],
    }


class FakeApis:
    """Callable replacing http.get_json. `wind_fn(lat, lon)` sets wind speed everywhere."""

    def __init__(self, wind_fn=lambda _lat, _lon: 5.0, osrm_alternatives=1):
        self.wind_fn = wind_fn
        self.osrm_alternatives = osrm_alternatives
        self.calls = []

    def __call__(self, url, params=None, timeout=15.0, retry=True):  # noqa: ARG002  (same signature as http.get_json)
        self.calls.append(url)
        params = params or {}
        if "photon" in url:
            name = params["q"].lower()
            if name not in PLACES:
                return {"features": []}
            lat, lon = PLACES[name]
            return {
                "features": [
                    {
                        "geometry": {"coordinates": [lon, lat]},
                        "properties": {"name": name.title(), "state": "TX", "country": "United States"},
                    }
                ]
            }
        if "nominatim" in url:
            return []
        if "geocoding-api" in url:
            return {"results": []}
        if "/route/v1/" in url:
            path = url.split("/driving/")[1]
            pts = [(float(c.split(",")[1]), float(c.split(",")[0])) for c in path.split(";")]
            if len(pts) == 2:
                main = _line(pts[0], pts[1])
                routes = [_osrm_route(main)]
                if self.osrm_alternatives > 1:
                    bent = [(lat + 0.3 * (1 - abs(i - 20) / 20), lon) for i, (lat, lon) in enumerate(main)]
                    routes.append(_osrm_route(bent))
                return {"code": "Ok", "routes": routes}
            # via route: origin -> via -> destination
            return {"code": "Ok", "routes": [_osrm_route(_line(pts[0], pts[1], 20) + _line(pts[1], pts[2], 20)[1:])]}
        if "open-meteo" in url:
            lats = [float(x) for x in params["latitude"].split(",")]
            lons = [float(x) for x in params["longitude"].split(",")]
            start = datetime.fromisoformat(params["start_hour"])
            end = datetime.fromisoformat(params["end_hour"])
            n = int((end - start).total_seconds() // 3600) + 1
            times = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(n)]
            out = []
            for lat, lon in zip(lats, lons):
                w = self.wind_fn(lat, lon)
                out.append(
                    {
                        "latitude": lat,
                        "longitude": lon,
                        "hourly": {
                            "time": times,
                            "wind_speed_10m": [w] * n,
                            "wind_gusts_10m": [w * 1.4] * n,
                            "rain": [0.0] * n,
                            "showers": [0.0] * n,
                            "snowfall": [0.0] * n,
                        },
                    }
                )
            return out if len(out) > 1 else out[0]
        raise AssertionError(f"unexpected URL {url}")
