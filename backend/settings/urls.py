"""Slice 0e routes under /api/ (wired in config/urls.py before core's
catch-all include — 0b decision 3's prefix; unmatched paths still fall
through to the enveloped catch-all)."""

from django.urls import path

from . import views

urlpatterns = [
    path("settings/model", views.settings_model_view),
    path("model-connection/status", views.model_connection_status),
    path("model-connection/fetch", views.model_connection_fetch),
    path("model-connection/test", views.model_connection_test),
]
