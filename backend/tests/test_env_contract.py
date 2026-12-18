"""T-0b-9 / T-0b-10: the 0a §5.3 env contract.

T-0b-9: settings import with no .env present yields working dev defaults
(placeholder key, localhost hosts, project-local paths) — fresh-clone
`make check` (0a phase exit stays true after 0b).
T-0b-10: DATABASE_PATH, MEDIA_ROOT, CORS_ALLOWED_ORIGINS, DJANGO_DEBUG,
DJANGO_ALLOWED_HOSTS each override the default; no env name outside 0a's
reserved set is read anywhere in 0b's code.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

# 0a §5.3 reserved names (the same set T-0a-5 guards); 0b reads none outside it.
RESERVED_KEYS = {
    "DJANGO_SETTINGS_MODULE",
    "DJANGO_SECRET_KEY",
    "DJANGO_DEBUG",
    "DJANGO_ALLOWED_HOSTS",
    "BACKEND_PORT",
    "FRONTEND_PORT",
    "CORS_ALLOWED_ORIGINS",
    "DATABASE_PATH",
    "MEDIA_ROOT",
}

DEV_SECRET_PLACEHOLDER = "dev-only-not-a-real-secret"

# Imports base settings directly (never dev.py — that would load .env) and
# prints the values T-0b-9/10 pin.
PROBE = """
import json

from django.conf import settings

print(json.dumps({
    "SECRET_KEY": settings.SECRET_KEY,
    "ALLOWED_HOSTS": list(settings.ALLOWED_HOSTS),
    "DATABASE_NAME": str(settings.DATABASES["default"]["NAME"]),
    "MEDIA_ROOT": str(settings.MEDIA_ROOT),
    "CORS_ALLOWED_ORIGINS": list(settings.CORS_ALLOWED_ORIGINS),
    "DEBUG": settings.DEBUG,
}))
"""


def run_settings_probe(extra_env):
    env = {k: v for k, v in os.environ.items() if k not in RESERVED_KEYS}
    env.update(extra_env)
    env["DJANGO_SETTINGS_MODULE"] = "config.settings.base"
    proc = subprocess.run(
        [sys.executable, "-c", PROBE],
        capture_output=True,
        text=True,
        env=env,
        cwd=BACKEND_DIR,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_settings_load_without_env_file():
    values = run_settings_probe({})

    assert values["SECRET_KEY"] == DEV_SECRET_PLACEHOLDER
    assert values["ALLOWED_HOSTS"] == ["localhost", "127.0.0.1"]
    assert values["DATABASE_NAME"] == str(BACKEND_DIR / "db.sqlite3")
    assert values["MEDIA_ROOT"] == str(BACKEND_DIR / "media")
    assert values["DEBUG"] is True


def test_env_overrides_and_local_defaults():
    values = run_settings_probe(
        {
            "DATABASE_PATH": "custom.sqlite3",
            "MEDIA_ROOT": "custom-media",
            "CORS_ALLOWED_ORIGINS": "http://example.test:5173",
            "DJANGO_DEBUG": "0",
            "DJANGO_ALLOWED_HOSTS": "example.test,other.test",
        }
    )

    assert values["DATABASE_NAME"] == str(BACKEND_DIR / "custom.sqlite3")
    assert values["MEDIA_ROOT"] == str(BACKEND_DIR / "custom-media")
    assert values["CORS_ALLOWED_ORIGINS"] == ["http://example.test:5173"]
    assert values["DEBUG"] is False
    assert values["ALLOWED_HOSTS"] == ["example.test", "other.test"]

    # No env name outside 0a's reserved set is read in 0b's code.
    read_names = set()
    sources = [
        BACKEND_DIR / "manage.py",
        *sorted((BACKEND_DIR / "config").rglob("*.py")),
        *sorted((BACKEND_DIR / "core").rglob("*.py")),
    ]
    for source in sources:
        text = source.read_text(encoding="utf-8")
        for pattern in (
            r"os\.environ\.get\(\s*[\"']([A-Z0-9_]+)[\"']",
            r"os\.environ\[\s*[\"']([A-Z0-9_]+)[\"']\s*\]",
            r"os\.getenv\(\s*[\"']([A-Z0-9_]+)[\"']",
            r"os\.environ\.setdefault\(\s*[\"']([A-Z0-9_]+)[\"']",
        ):
            read_names.update(re.findall(pattern, text))
    assert read_names, "env scanner found no reads — scanner is broken"
    assert read_names <= RESERVED_KEYS, (
        f"unreserved env names read: {sorted(read_names - RESERVED_KEYS)}"
    )
