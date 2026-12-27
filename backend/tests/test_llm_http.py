"""T-0c-13: the error → envelope mapping over HTTP (decision 10).

Test-only DRF views raise each LLMError; 0b's handler must render the
envelope with the exception's `default_code` (pass-through amendment) and
its status — 502/503/504/409 — with no trace or secret in the body.
"""

import pytest
from django.test import override_settings
from django.urls import path
from rest_framework.views import APIView

from llm.errors import LLMError, ModelError, ModelNotConfigured, ModelTimeout, ModelUnreachable

# A deliberately leaky marker: the body must never contain it.
SECRET_MARKER = "sk-FAKESECRET12345678"

CASES = [
    (
        "api/llm-error/",
        ModelError(f"upstream said no {SECRET_MARKER}", details={"status": 500}),
        502,
        "model_error",
    ),
    ("api/llm-unreachable/", ModelUnreachable(f"down {SECRET_MARKER}"), 503, "model_unreachable"),
    ("api/llm-timeout/", ModelTimeout(f"stalled {SECRET_MARKER}"), 504, "model_timeout"),
    (
        "api/llm-not-configured/",
        ModelNotConfigured(f"incomplete {SECRET_MARKER}", details={"field": "base_url"}),
        409,
        "model_not_configured",
    ),
]


class _RaiseView(APIView):
    error: LLMError

    def get(self, request):
        raise self.error


def _view(error: LLMError):
    return type("View", (_RaiseView,), {"error": error}).as_view()


urlpatterns = [path(route, _view(error)) for route, error, _, _ in CASES]


@override_settings(ROOT_URLCONF="test_llm_http")
@pytest.mark.parametrize("route,error,status,code", CASES, ids=[c[3] for c in CASES])
def test_llm_error_envelope_status(client, route, error, status, code):
    response = client.get(f"/{route}")

    assert response.status_code == status
    data = response.json()
    assert set(data) == {"error"}
    assert data["error"]["code"] == code
    body = response.content.decode()
    assert "Traceback" not in body
    assert SECRET_MARKER not in body
