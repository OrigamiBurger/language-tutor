"""Core routes under /api/ (decision 3): health + the enveloped catch-all."""

from django.urls import path, re_path

from .views import HealthView, catch_all_404

urlpatterns = [
    path("health", HealthView.as_view(), name="health"),
    # Catch-all last: any unmatched /api/* path is an enveloped 404.
    re_path(r"^", catch_all_404, name="catch-all"),
]
