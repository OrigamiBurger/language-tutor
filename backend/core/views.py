"""0b's HTTP surface: the health probe and the enveloped catch-all 404."""

import os
from pathlib import Path

from django.conf import settings
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.utils import OperationalError
from django.http import FileResponse, HttpResponseNotAllowed
from rest_framework.response import Response
from rest_framework.views import APIView

from .envelope import error_response


class HealthView(APIView):
    """App health probe (not the model probe — that is 0c).

    Two cheap probes (PERF-1): SELECT 1 on the default connection;
    os.access(MEDIA_ROOT, W_OK) after ensuring the directory exists.
    status ok only when both pass; degraded (still 200) when media is
    unwritable but db is fine; db failure is never degraded → 503.
    """

    def get(self, request):
        if not _db_ok():
            return error_response("db_unavailable", 503)
        media_ok = _media_ok()
        return Response(
            {
                "status": "ok" if media_ok else "degraded",
                "version": settings.APP_VERSION,
                "components": {"db": "ok", "media": "ok" if media_ok else "error"},
            }
        )


def _db_ok():
    try:
        with connections[DEFAULT_DB_ALIAS].cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except OperationalError:
        return False
    return True


def _media_ok():
    try:
        os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
        return os.access(settings.MEDIA_ROOT, os.W_OK)
    except OSError:
        return False


def catch_all_404(request, *args, **kwargs):
    """Every unmatched /api/* path (decision 3): enveloped 404, any verb."""
    return error_response("not_found", 404)


def spa_index(request):
    """SPA catch-all (6a decision 2): the built index.html, GET/HEAD only.

    Mounted last in config/urls.py, after the /api/ tree — unknown /api/*
    stays the enveloped 404. Served no-store: hashed asset filenames carry
    the caching (decision 3). A missing index.html surfaces as the plain 500
    in the failure-modes table — collectstatic at image build is gated by
    V-6a-1, so that fails at verification, not silently.
    """
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])
    index = Path(settings.STATIC_ROOT) / "index.html"
    response = FileResponse(index.open("rb"), content_type="text/html")
    response["Cache-Control"] = "no-store"
    return response
