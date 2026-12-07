"""Thin HTTP wrapper so external calls can be swapped out in tests."""

from __future__ import annotations

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# One pooled session shared by the worker threads. The free public APIs occasionally answer
# 429/5xx under load, so idempotent GETs get two quick retries with backoff.
_session = requests.Session()
_session.headers["User-Agent"] = getattr(settings, "HTTP_USER_AGENT", "truck-route-weather/1.0")
_adapter = HTTPAdapter(
    pool_connections=8,
    pool_maxsize=16,
    max_retries=Retry(
        total=2,
        backoff_factor=0.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
    ),
)
_session.mount("https://", _adapter)
_session.mount("http://", _adapter)

# No-retry session for calls that have a fallback: a slow first choice should fail fast, not three times.
_fast = requests.Session()
_fast.headers["User-Agent"] = _session.headers["User-Agent"]


class UpstreamError(RuntimeError):
    """A third-party API failed or returned something unusable."""


def get_json(url: str, params: dict | None = None, timeout: float = 15.0, retry: bool = True):
    try:
        resp = (_session if retry else _fast).get(url, params=params, timeout=timeout)
    except requests.RequestException as exc:  # network, DNS, timeout
        raise UpstreamError(f"Request to {url.split('?')[0]} failed: {exc}") from exc
    if resp.status_code >= 400:
        raise UpstreamError(f"{url.split('?')[0]} returned HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        return resp.json()
    except ValueError as exc:
        raise UpstreamError(f"{url.split('?')[0]} returned invalid JSON") from exc
