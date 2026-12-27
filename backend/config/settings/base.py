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

# APP_VERSION single source (6a decision 10): the repo-root VERSION file
# (copied to /app/VERSION in the image); fallback "0.0.0" only for a
# checkout without it. /api/health and the image tag read this.
_version_file = BASE_DIR.parent / "VERSION"
APP_VERSION = (
    _version_file.read_text(encoding="utf-8").strip() if _version_file.is_file() else "0.0.0"
)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-not-a-real-secret")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

# Minimal set (decision 4): no auth, no admin (the plan's confirmed decision).
# staticfiles added by 6a decision 3 (additive — static serving in prod).
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "core",
    "llm",
    # Slice 1a: domain apps (0b decision 12 — created by their owning slices).
    "sessions",
    "learners",
    # Slice 1d: the prompts app (0b decision 12 — created by its owning
    # slice; no models, no migrations — 0c's llm precedent).
    "prompts",
    # Slice 0e: the settings app (0b decision 12 — created by its owning
    # slice). App label `settings` is distinct from `config.settings` (the
    # Django settings module) — different paths, no import collision.
    "settings",
    # Slice 2b: the books app (0b decision 12 — created by its owning slice;
    # owns Series/Book, the §8 library entities).
    "books",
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

# Static (6a decision 3): collectstatic at image build under base settings;
# the SPA's built assets live in frontend/dist (0a's build target contract —
# the dir only exists after a build, so dev/pytest never need it). Prod
# serving patterns are composed in prod.py + config/urls.py.
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR.parent / "frontend" / "dist"]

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
