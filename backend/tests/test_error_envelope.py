"""T-0b-3 / T-0b-4: every /api/ failure carries the envelope (G-8).

Test-only views (T-0b-3) for a validation failure (400), an unknown /api/*
path (404 via the production catch-all), and a wrong verb (405). T-0b-4:
an unhandled exception → 500 internal with no trace/paths/secrets in the
body, under DEBUG=False and again under DEBUG=True; detail in the server log.
"""

from django.http import JsonResponse
from django.test import override_settings
from django.urls import path, re_path
from rest_framework import serializers
from rest_framework.views import APIView

from core.views import catch_all_404

CLOSED_CODES = {
    "validation",
    "not_found",
    "method_not_allowed",
    "conflict",
    "db_unavailable",
    "storage_full",
    "internal",
}

# A deliberately leaky exception message: the body must never contain it.
SECRET_MARKER = "sk-FAKESECRET12345678"
PATH_MARKER = "/home/secret/internal/path"


class ValidationView(APIView):
    def post(self, request):
        raise serializers.ValidationError({"name": ["This field is required."]})


class WrongVerbView(APIView):
    def get(self, request):
        return JsonResponse({})


class BoomView(APIView):
    def get(self, request):
        raise RuntimeError(f"boom {SECRET_MARKER} at {PATH_MARKER}")


urlpatterns = [
    path("api/validate/", ValidationView.as_view()),
    path("api/verb/", WrongVerbView.as_view()),
    path("api/boom/", BoomView.as_view()),
    re_path(r"^api/", catch_all_404),
]


def assert_envelope(data, code):
    assert set(data) == {"error"}
    error = data["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    assert error["code"] in CLOSED_CODES
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["details"], dict)


@override_settings(ROOT_URLCONF="test_error_envelope")
def test_drf_error_paths_use_envelope(client):
    response = client.post("/api/validate/")
    assert response.status_code == 400
    assert_envelope(response.json(), "validation")
    # details maps field → messages
    assert response.json()["error"]["details"]["name"]

    response = client.get("/api/definitely-not-a-route")
    assert response.status_code == 404
    assert_envelope(response.json(), "not_found")

    response = client.post("/api/verb/")
    assert response.status_code == 405
    assert_envelope(response.json(), "method_not_allowed")


@override_settings(ROOT_URLCONF="test_error_envelope")
def test_unhandled_exception_envelope_no_trace(client, caplog):
    # DEBUG=False leg (test settings): 500 internal envelope, no leaks.
    response = client.get("/api/boom/")
    assert response.status_code == 500
    assert_envelope(response.json(), "internal")
    body = response.content.decode()
    assert "Traceback" not in body
    assert SECRET_MARKER not in body
    assert PATH_MARKER not in body
    # The server log holds the detail.
    assert "boom" in caplog.text

    # DEBUG=True leg: the envelope wins over Django's technical 500.
    with override_settings(DEBUG=True):
        response = client.get("/api/boom/")
        assert response.status_code == 500
        assert_envelope(response.json(), "internal")
        body = response.content.decode()
        assert "Traceback" not in body
        assert SECRET_MARKER not in body
        assert PATH_MARKER not in body
