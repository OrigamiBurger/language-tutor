"""Core app config: wires the SQLite durability pragmas (decision 6)."""

from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self) -> None:
        from django.db.backends.signals import connection_created

        from .db import configure_connection

        connection_created.connect(configure_connection)
