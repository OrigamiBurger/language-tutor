"""T-0b-1 / T-0b-2: the health probe and its db-failure leg.

T-0b-1: GET /api/health → 200, status ok, version present, db probe ok.
T-0b-2: db connection sabotaged → 503 with the db_unavailable envelope
(REL-3 partial; 0b exit check).
"""

import pytest
from django.db import connections
from django.db.utils import OperationalError


@pytest.mark.django_db
def test_health_ok(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["version"]
    assert data["components"]["db"] == "ok"
    assert data["components"]["media"] == "ok"


def test_health_db_failure_returns_503_envelope(client, monkeypatch):
    def explode(*args, **kwargs):
        raise OperationalError("database is locked")

    monkeypatch.setattr(connections["default"], "cursor", explode)

    response = client.get("/api/health")

    assert response.status_code == 503
    data = response.json()
    assert set(data) == {"error"}
    error = data["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == "db_unavailable"
    assert error["message"]
    assert error["details"] == {}
