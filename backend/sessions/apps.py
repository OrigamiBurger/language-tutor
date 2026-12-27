"""App config for the sessions app (1a decision 1: apps are created by their
owning slices; `sessions` owns Session/Message/Tag)."""

from django.apps import AppConfig


class SessionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "sessions"
