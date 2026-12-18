"""T-0b-8: the OpenAPI stub (decision 9).

GET /api/schema/ → 200, valid OpenAPI document containing /api/health.
"""


def test_schema_endpoint_serves_stub(client):
    response = client.get("/api/schema/?format=json")

    assert response.status_code == 200
    document = response.json()
    assert document["openapi"].startswith("3.")
    assert "/api/health" in document["paths"]
    assert document["info"]["title"] == "Tutor API"
    assert document["info"]["version"]
