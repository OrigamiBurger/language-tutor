"""Slice 1b routes under /api/ (wired in config/urls.py before core's
catch-all include — 0b decision 3's prefix; unmatched paths still fall
through to the enveloped catch-all)."""

from django.urls import path

from . import views

urlpatterns = [
    path("sessions", views.sessions_view),
    path("sessions/<int:session_id>", views.session_detail),
    path("sessions/<int:session_id>/messages", views.send_message),
    path("sessions/<int:session_id>/regenerate", views.regenerate),
    path("sessions/<int:session_id>/messages/<int:message_id>/edit", views.edit_message),
    path("messages/<int:message_id>", views.message_by_id),
]
