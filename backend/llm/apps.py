"""App config for the llm app (0c decision 12).

ready() pins the httpx/httpcore loggers to WARNING (0c security section):
httpx logs request/response details at DEBUG level, which would violate
the redaction rule (never keys, bodies, or header values in logs) even
though this app logs only method, path, status, attempt, and duration.
"""

import logging

from django.apps import AppConfig


class LlmConfig(AppConfig):
    name = "llm"

    def ready(self):
        for name in ("httpx", "httpcore"):
            logging.getLogger(name).setLevel(logging.WARNING)
