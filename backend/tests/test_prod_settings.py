"""T-6a-1: prod settings enforcement (6a decision 5; 0b decision 4 stub completed).

(a) DJANGO_SECRET_KEY unset → ImproperlyConfigured; (b) the dev placeholder →
raises; (c) a real key → DEBUG False, ALLOWED_HOSTS parsed from env, serving
patterns present. G-1: a placeholder key can never boot a deployed container.

The prod module is imported fresh per leg (base.py reads env at import time);
it is never Django's configured settings module — pytest runs on test.py.
"""

import importlib
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured

PROD_MODULE = "config.settings.prod"


def _fresh_prod_import():
    # base is popped too: `from .base import *` rebinds the cached module
    # without re-running it, so ALLOWED_HOSTS would keep the session-start
    # env values instead of the monkeypatched ones under test.
    for name in (PROD_MODULE, "config.settings.base"):
        sys.modules.pop(name, None)
    return importlib.import_module(PROD_MODULE)


def test_prod_settings_requires_real_secret(monkeypatch) -> None:
    # (a) unset → loud startup failure.
    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)
    with pytest.raises(ImproperlyConfigured):
        _fresh_prod_import()

    # (b) the dev placeholder → refused.
    monkeypatch.setenv("DJANGO_SECRET_KEY", "dev-only-not-a-real-secret")
    with pytest.raises(ImproperlyConfigured):
        _fresh_prod_import()

    # (c) a real key → module usable: DEBUG off, hosts parsed, patterns present.
    monkeypatch.setenv("DJANGO_SECRET_KEY", "a-real-runtime-secret")
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,tutor.example")
    try:
        prod = _fresh_prod_import()
        assert prod.DEBUG is False
        assert prod.ALLOWED_HOSTS == ["localhost", "127.0.0.1", "tutor.example"]
        assert prod.SERVE_STATIC_MEDIA is True
        pattern_text = "".join(str(p.pattern) for p in prod.SERVING_URLPATTERNS)
        assert "static/" in pattern_text
        assert "media/" in pattern_text
    finally:
        for name in (PROD_MODULE, "config.settings.base"):
            sys.modules.pop(name, None)
