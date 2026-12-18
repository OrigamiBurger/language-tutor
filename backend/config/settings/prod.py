"""Prod stub (decision 4): refuses an unset or placeholder DJANGO_SECRET_KEY.
Phase 6 (6a) completes this module per the production-serving contract.
"""

import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

DEBUG = False

_secret_key = os.environ.get("DJANGO_SECRET_KEY")
if not _secret_key or _secret_key == "dev-only-not-a-real-secret":
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a real secret for production; "
        "the dev placeholder is refused (slice 0b decision 4)."
    )
