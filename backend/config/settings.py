import os
import secrets
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent
FRONTEND_DIST = Path(os.environ.get("FRONTEND_DIST", REPO_DIR / "frontend" / "dist"))

ON_VERCEL = bool(os.environ.get("VERCEL"))
DEBUG = os.environ.get("DJANGO_DEBUG", "0" if ON_VERCEL else "1") == "1"
# The app keeps no sessions or signed data, so on Vercel a per-instance random key is enough when none is set.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or (
    "dev-only-not-secret" if DEBUG else (secrets.token_urlsafe(50) if ON_VERCEL else "")
)
if not SECRET_KEY:
    raise RuntimeError("Set DJANGO_SECRET_KEY when DJANGO_DEBUG=0")
ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "*").split(",") if h]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # Render/most PaaS terminate TLS at a proxy
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"  # map tile servers (OSM) require a Referer
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = []
DATABASES = {}

# Two caches, chosen by access pattern:
#  - "default": in-process hash map (LocMem), O(1) get/set. Holds many small, re-fetchable entries
#    (one per weather location, OSRM route, geocode). A miss in another worker just refetches.
#  - "shared": file cache visible to every gunicorn worker. Holds only one entry per plan, because the
#    heatmap request may reach a different worker than the plan request. Django's file cache lists its
#    directory on every write, so it must not be used for thousands of small entries (that was O(n^2)).
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "truck-route-weather",
        "OPTIONS": {"MAX_ENTRIES": 50_000, "CULL_FREQUENCY": 4},
    },
    "shared": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": os.environ.get("CACHE_DIR", os.path.join(tempfile.gettempdir(), "truck-route-weather-cache")),
        "TIMEOUT": 60 * 60,
        "OPTIONS": {"MAX_ENTRIES": 2_000},
    },
}


# The built React app: index.html is served by routing.views.spa, assets by WhiteNoise.
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [FRONTEND_DIST] if FRONTEND_DIST.exists() else []
WHITENOISE_ROOT = FRONTEND_DIST if FRONTEND_DIST.exists() else None
STORAGES = {"staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"}}

USE_TZ = True
TIME_ZONE = "UTC"

HTTP_USER_AGENT = os.environ.get("HTTP_USER_AGENT", "truck-route-weather/1.0 (assessment demo)")
OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org")
WEATHER_CACHE_SECONDS = 1800

LOGGING = {
    "version": 1,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
