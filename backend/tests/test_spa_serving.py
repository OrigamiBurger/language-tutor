"""T-6a-2: SPA catch-all + /api/ precedence (6a decision 2; COMPAT-2 serving shape).

With STATIC_ROOT overridden to a tmp dir holding an index.html fixture: GET /
and a deep link serve it (200 text/html, no-store); an unknown /api/ path
stays the enveloped 404 (catch-all precedence); POST to a non-api path is not
200; /media/ and /static/ are not served by the SPA view (the catch-all
excludes those prefixes — decision 2).
"""

import pytest
from django.test import override_settings

FIXTURE_BODY = "<!doctype html><title>tutor-spa-fixture</title>"


def _body(response) -> bytes:
    """FileResponse (Django 5.2) exposes streaming_content, not .content."""
    if hasattr(response, "streaming_content"):
        return b"".join(response.streaming_content)
    return response.content


@pytest.fixture
def spa_root(tmp_path):
    (tmp_path / "index.html").write_text(FIXTURE_BODY, encoding="utf-8")
    return tmp_path


def test_spa_catchall_and_api_precedence(client, spa_root) -> None:
    with override_settings(STATIC_ROOT=str(spa_root)):
        # The SPA itself and a deep link (0d's route-map shape) both serve index.html.
        for path in ("/", "/chat/abc-123"):
            response = client.get(path)
            assert response.status_code == 200, path
            assert response["Content-Type"].startswith("text/html"), path
            assert FIXTURE_BODY in _body(response).decode(), path
            assert response["Cache-Control"] == "no-store", path

        # Unknown /api/* keeps 0b's enveloped 404 — the SPA view never shadows it.
        response = client.get("/api/definitely-unknown")
        assert response.status_code == 404
        assert set(response.json()) == {"error"}
        assert response.json()["error"]["code"] == "not_found"

        # Non-GET/HEAD to an unknown non-/api/ path: Django's plain 405.
        assert client.post("/foo").status_code != 200

        # /media/ and /static/ are not served by the SPA view (decision 2's
        # prefix exclusion; prod serving patterns are composed separately — T-6a-3).
        for path in ("/media/x", "/static/y"):
            response = client.get(path)
            assert response.status_code != 200, path
            assert FIXTURE_BODY not in _body(response).decode(), path
