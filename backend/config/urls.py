"""Root URLconf (decision 3): every backend route lives under /api/."""

from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

urlpatterns = [
    # OpenAPI stub (decision 9) — must precede the core include so the
    # catch-all 404 inside it does not swallow it.
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    # App routes + the enveloped catch-all 404.
    path("api/", include("core.urls")),
]
