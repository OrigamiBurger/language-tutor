"""ASGI entrypoint (decision 1: uvicorn, never runserver — dev and prod)."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

application = get_asgi_application()
