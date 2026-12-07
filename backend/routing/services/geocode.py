"""Place name -> coordinates. Photon (OpenStreetMap data, no key) with Nominatim as a fallback.

A "lat,lon" string is accepted as-is, which also makes the API easy to test.
"""

from __future__ import annotations

import hashlib
import re

from django.core.cache import cache

from . import http

PHOTON_URL = "https://photon.komoot.io/api/"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OPEN_METEO_GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
FAST_TIMEOUT = 3.0  # each provider has a fallback, so a slow one is skipped quickly
_LATLON = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


class GeocodeError(ValueError):
    pass


def _label(props: dict) -> str:
    parts = [
        props.get("name"),
        props.get("city") if props.get("city") != props.get("name") else None,
        props.get("state"),
        props.get("country"),
    ]
    return ", ".join(p for p in parts if p)


def _photon(query: str, limit: int) -> list[dict]:
    data = http.get_json(PHOTON_URL, {"q": query, "limit": limit, "lang": "en"}, timeout=FAST_TIMEOUT, retry=False)
    out = []
    for f in data.get("features") or []:
        lon, lat = f["geometry"]["coordinates"][:2]
        out.append({"lat": lat, "lon": lon, "label": _label(f.get("properties", {})) or query})
    return out


def _nominatim(query: str) -> dict | None:
    try:
        data = http.get_json(
            NOMINATIM_URL, {"q": query, "format": "json", "limit": 1}, timeout=FAST_TIMEOUT, retry=False
        )
    except http.UpstreamError:
        return None
    if not data:
        return None
    return {"lat": float(data[0]["lat"]), "lon": float(data[0]["lon"]), "label": data[0].get("display_name", query)}


def _open_meteo(query: str) -> dict | None:
    """Last resort: Open-Meteo matches place names only, so "Denver, CO" is searched as "Denver"."""
    name, _, region = (p.strip() for p in query.partition(","))
    try:
        data = http.get_json(OPEN_METEO_GEO_URL, {"name": name, "count": 10, "language": "en"}, timeout=FAST_TIMEOUT)
    except http.UpstreamError:
        return None
    results = data.get("results") or []
    if region:  # prefer a match on the state/region code or name, e.g. "CO" or "Colorado"
        r = region.lower()
        results = sorted(
            results,
            key=lambda x: (
                r
                not in " ".join(str(x.get(k, "")).lower() for k in ("admin1", "admin1_code", "country_code", "country"))
            ),
        )
    if not results:
        return None
    top = results[0]
    label = ", ".join(p for p in (top.get("name"), top.get("admin1"), top.get("country")) if p)
    return {"lat": top["latitude"], "lon": top["longitude"], "label": label}


def geocode(query: str) -> dict:
    """Return {"lat", "lon", "label"} for the best match, or raise GeocodeError."""
    query = (query or "").strip()
    if not query:
        raise GeocodeError("Location is empty")
    m = _LATLON.match(query)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise GeocodeError(f"Coordinates out of range: {query}")
        return {"lat": lat, "lon": lon, "label": f"{lat:.4f}, {lon:.4f}"}

    key = "geo:" + hashlib.sha1(query.lower().encode()).hexdigest()
    hit = cache.get(key)
    if hit:
        return hit

    try:
        hits = _photon(query, 1)
    except http.UpstreamError:
        hits = []  # fall through to Nominatim
    result = hits[0] if hits else None
    if result is None:
        result = _nominatim(query)
    if result is None:
        result = _open_meteo(query)
    if result is None:
        raise GeocodeError(f"Could not find a location for '{query}'")
    cache.set(key, result, 60 * 60 * 24)
    return result


def suggest(query: str, limit: int = 5) -> list[dict]:
    """Autocomplete suggestions for the origin/destination inputs."""
    query = (query or "").strip()
    if len(query) < 3:
        return []
    key = "sug:" + hashlib.sha1(f"{query.lower()}:{limit}".encode()).hexdigest()
    hit = cache.get(key)
    if hit is not None:
        return hit
    try:
        out = _photon(query, limit)
    except http.UpstreamError:
        return []  # suggestions are optional; the search itself still geocodes with fallbacks
    cache.set(key, out, 60 * 60 * 24)
    return out
