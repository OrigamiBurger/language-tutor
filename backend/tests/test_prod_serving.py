"""T-6a-3: prod /static/ + /media/ serving (6a decisions 3/4; 2c's URL keys resolve in prod).

A test URLConf composed from prod.py's SERVING_URLPATTERNS with MEDIA_ROOT/
STATIC_ROOT overridden to tmp dirs: fixture files serve with their bytes; a
missing file 404s (not the SPA html). The prod module is imported with a real
secret (its enforcement, T-6a-1) and never becomes the configured settings.
"""

import importlib
import sys
import types

import pytest
from django.test import override_settings

PROD_MODULE = "config.settings.prod"


def _body(response) -> bytes:
    """FileResponse (Django 5.2) exposes streaming_content, not .content."""
    if hasattr(response, "streaming_content"):
        return b"".join(response.streaming_content)
    return response.content


@pytest.fixture
def prod_serving_urlconf(monkeypatch, tmp_path):
    monkeypatch.setenv("DJANGO_SECRET_KEY", "a-real-runtime-secret")
    sys.modules.pop(PROD_MODULE, None)
    try:
        prod = importlib.import_module(PROD_MODULE)

        media = tmp_path / "media"
        media.mkdir()
        (media / "note.txt").write_bytes(b"media-bytes")
        static = tmp_path / "static"
        static.mkdir()
        (static / "app.css").write_bytes(b"static-bytes")

        urlconf = types.ModuleType("prod_serving_urlconf")
        urlconf.urlpatterns = prod.SERVING_URLPATTERNS
        with override_settings(
            ROOT_URLCONF=urlconf, MEDIA_ROOT=str(media), STATIC_ROOT=str(static)
        ):
            yield
    finally:
        sys.modules.pop(PROD_MODULE, None)


def test_media_and_static_served_in_prod(client, prod_serving_urlconf) -> None:
    response = client.get("/media/note.txt")
    assert response.status_code == 200
    assert _body(response) == b"media-bytes"

    response = client.get("/static/app.css")
    assert response.status_code == 200
    assert _body(response) == b"static-bytes"

    # Missing files 404 — the SPA catch-all is not in this URLConf, and no
    # other surface answers.
    assert client.get("/media/missing.png").status_code == 404
    assert client.get("/static/missing.js").status_code == 404
