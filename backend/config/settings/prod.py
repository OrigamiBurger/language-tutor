"""Prod settings (6a decisions 3/4/5) — completes 0b decision 4's stub.

Enforcement exactly as stubbed: raise if DJANGO_SECRET_KEY is unset or
equals the dev placeholder — the container never boots with the dev key
(decision 5; T-6a-1). ALLOWED_HOSTS comes from DJANGO_ALLOWED_HOSTS via
base.py's loader (0b's default localhost,127.0.0.1 stands); nothing
prod-specific to add there.

The /static/ and /media/ serving patterns live here (decisions 3/4);
config/urls.py includes them behind SERVE_STATIC_MEDIA so dev/test URLConfs
never import this module (its enforcement would raise under pytest's env).
document_root resolves against the live settings at request time, so tests
compose these patterns with overridden roots (T-6a-3).
"""

import os

from django.conf import settings as _live_settings
from django.core.exceptions import ImproperlyConfigured
from django.http import Http404, HttpResponseNotFound
from django.urls import re_path
from django.views import static as static_views

from .base import *  # noqa: F403

DEBUG = False

_secret_key = os.environ.get("DJANGO_SECRET_KEY")
if not _secret_key or _secret_key == "dev-only-not-a-real-secret":
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a real secret for production; "
        "the dev placeholder is refused (slice 0b decision 4)."
    )

# config/urls.py gate (decisions 3/4): prod includes the serving patterns.
SERVE_STATIC_MEDIA = True


def _serve_static(request, path, **kwargs):
    return _serve(request, path, _live_settings.STATIC_ROOT)


def _serve_media(request, path, **kwargs):
    return _serve(request, path, _live_settings.MEDIA_ROOT)


def _serve(request, path, root):
    try:
        return static_views.serve(request, path, document_root=root)
    except Http404:
        # A missing file stays the plain 404 the serving contract expects
        # (6a T-6a-3 — "404, not the SPA html"): 0b's envelope-500 middleware
        # converts any escaping exception, Http404 included (T-0b-4), so the
        # 404 must be a response here, never a raised exception.
        return HttpResponseNotFound()


SERVING_URLPATTERNS = [
    re_path(r"^static/(?P<path>.*)$", _serve_static),
    re_path(r"^media/(?P<path>.*)$", _serve_media),
]
