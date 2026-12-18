"""Base settings (slice 0b decision 4): dev-safe defaults so `make check` and
pytest work with no `.env` (T-0b-9).

Env names are exactly 0a §5.3's reserved set — 0b adds none (T-0b-10 pins
this). Relative DATABASE_PATH/MEDIA_ROOT resolve against backend/ (Django
BASE_DIR) so `make` (repo root CWD) and pytest (`uv --directory backend`)
agree on file locations (decision 5).
"""

import os
from pathlib import Path

# backend/ — BASE_DIR for the project (decision 5). This file lives at
# backend/config/settings/base.py, so backend/ is parents[2].
BASE_DIR = Path(__file__).resolve().parents[2]

# Phase 6 packaging (6a) sets the real version; constant "0.0.0" until then.
APP_VERSION = "0.0.0"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-not-a-real-secret")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

# Minimal set (decision 4): no auth, no admin (the plan's confirmed decision).
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "core",
    "rest_framework",
    "corsheaders",
    "drf_spectacular",
]

# Middleware-minimal (phase-0 risk mitigation): CORS + the envelope-500
# middleware for unhandled exceptions (decision 15).
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "core.middleware.EnvelopeErrorMiddleware",
]

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / os.environ.get("DATABASE_PATH", "db.sqlite3"),
        # Busy timeout in seconds (decision 6): bounds writer contention for
        # a single-user app; PERF-1 — no endpoint blocks the UI indefinitely.
        "OPTIONS": {"timeout": 10},
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Media (decision 11): configurable; Django serves /media/ in dev only —
# production static/media serving is Phase 6 (6a).
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / os.environ.get("MEDIA_ROOT", "media")

# CORS (decision 10): the dev Vite origin by default.
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True

# REST framework: the shared error envelope (0b contract) on every /api/
# failure; JSON only — the envelope contract is identical in dev and prod.
# No auth (decision 4): DRF's auth defaults reference django.contrib.auth,
# which is not installed — clear them so request.user stays None.
REST_FRAMEWORK = {
    "EXCEPTION_HANDLER": "core.exceptions.envelope_exception_handler",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    # drf-spectacular requires its AutoSchema as the default (decision 9).
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

# OpenAPI stub (decision 9): drf-spectacular at /api/schema/.
SPECTACULAR_SETTINGS = {
    "TITLE": "Tutor API",
    "VERSION": APP_VERSION,
}
