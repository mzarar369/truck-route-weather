from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.core.cache import cache, caches
from django.http import FileResponse, Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .services.geocode import GeocodeError, suggest
from .services.heatmap import build_heatmap
from .services.http import UpstreamError
from .services.planner import ALLOWED_INTERVALS, PlanRequest, build_plan
from .services.routes import RoutingError

log = logging.getLogger(__name__)
MAX_LOAD_LB = 120_000


def _error(msg: str, status: int = 400):
    return JsonResponse({"error": msg}, status=status)


def _parse_request(body: dict) -> PlanRequest:
    origin = str(body.get("origin", "")).strip()
    destination = str(body.get("destination", "")).strip()
    if not origin or not destination:
        raise ValueError("Origin and destination are required")

    raw_dep = body.get("departure")
    if not raw_dep:
        raise ValueError("Departure date/time is required")
    try:
        dep = datetime.fromisoformat(str(raw_dep).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Departure must be an ISO 8601 date/time") from exc
    if dep.tzinfo is None:
        raise ValueError("Departure must include a timezone offset")
    dep = dep.astimezone(UTC)
    now = datetime.now(UTC)
    if dep < now - timedelta(hours=1):
        raise ValueError("Departure is in the past")
    if dep > now + timedelta(days=10):
        raise ValueError("Departure must be within the next 10 days (forecast range)")

    try:
        load = float(body.get("load_lb"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Load weight must be a number (lb)") from exc
    if not 0 <= load <= MAX_LOAD_LB:
        raise ValueError(f"Load weight must be between 0 and {MAX_LOAD_LB:,} lb")

    try:
        interval = int(body.get("interval_mi", 25))
    except (TypeError, ValueError) as exc:
        raise ValueError("interval_mi must be 10, 25 or 50") from exc
    if interval not in ALLOWED_INTERVALS:
        raise ValueError("interval_mi must be 10, 25 or 50")

    # Up to an hour in the past is accepted (clock skew, slow form) and treated as "now".
    return PlanRequest(
        origin=origin,
        destination=destination,
        departure=max(dep, now),
        load_lb=load,
        interval_mi=interval,
        hos=bool(body.get("hos", True)),
    )


@csrf_exempt  # stateless JSON API: no cookies or sessions, so there is nothing for CSRF to protect
@require_POST
def plan(request):
    try:
        body = json.loads(request.body or b"{}")
        req = _parse_request(body)
    except (ValueError, json.JSONDecodeError) as exc:
        return _error(str(exc))
    try:
        return JsonResponse(build_plan(req))
    except (GeocodeError, RoutingError) as exc:
        return _error(str(exc), 422)
    except UpstreamError as exc:
        log.warning("upstream failure: %s", exc)
        return _error("A routing or weather service is not responding. Please try again.", 502)


@require_GET
def heatmap(_request, plan_id: str):
    stored = caches["shared"].get(f"plan:{plan_id}")
    if not stored:
        return _error("Plan expired, please search again", 404)
    key = f"heat:{plan_id}"
    hit = cache.get(key)
    if hit:
        return JsonResponse(hit)
    try:
        data = build_heatmap(stored["lines"], datetime.fromisoformat(stored["departure"]), stored["load_lb"])
    except UpstreamError as exc:
        log.warning("upstream failure: %s", exc)
        return _error("The weather service is not responding. Please try again.", 502)
    cache.set(key, data, 60 * 30)
    return JsonResponse(data)


@require_GET
def suggestions(request):
    try:
        return JsonResponse({"results": suggest(request.GET.get("q", ""))})
    except UpstreamError:
        return JsonResponse({"results": []})


@require_GET
def health(_request):
    return JsonResponse({"ok": True})


def spa(_request, path: str = ""):  # noqa: ARG001  (path is captured by the URL pattern)
    """Serve the built React app (single-service deploy)."""
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        raise Http404("Frontend not built. Run `npm run build` in frontend/.")
    return FileResponse(open(index, "rb"), content_type="text/html")
