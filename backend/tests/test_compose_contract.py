"""T-6b-1/T-6b-2: compose + env-file contract, static parse (6b decisions 1/3/4/5/7/8).

Parses compose.yaml, docker/tutor.env.example, .gitignore, .dockerignore — no
Docker daemon, hermetic inside `make test` (6a's T-6a-5 precedent). YAML via
PyYAML, which uv.lock carries transitively via drf-spectacular: no dependency
change, the lock is untouched.
"""

import re
from fnmatch import fnmatch
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]

# 0a §5.3's closed reserved set (same list T-0a-5/T-6a-5 guard).
RESERVED_ENV_NAMES = {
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

DEV_PLACEHOLDER = "dev-only-not-a-real-secret"


def test_compose_file_contract() -> None:
    doc = yaml.safe_load((REPO_ROOT / "compose.yaml").read_text(encoding="utf-8"))

    # Single service — decision 6 closed dev Compose; the file inventory has
    # no second service.
    services = doc["services"]
    assert len(services) == 1
    (app,) = services.values()

    # COMPAT-2 / decision 8: exactly one published surface, loopback-only.
    assert app["ports"] == ["127.0.0.1:8000:8000"]

    # Decision 1: bridge strategy — host networking rejected; the host-model
    # alias is present for the packaged URL.
    assert app.get("network_mode") != "host"
    assert "host.docker.internal:host-gateway" in app.get("extra_hosts", [])

    # Decision 3: tutor-data is a declared named volume mounted at /data; no
    # bind source anywhere (binds are 6a's predicted uid-mismatch failure).
    assert "tutor-data:/data" in app["volumes"]
    assert "tutor-data" in doc["volumes"]
    for entry in app["volumes"]:
        if isinstance(entry, dict):
            assert entry.get("type", "volume") == "volume", "bind mounts are rejected"
        else:
            assert entry.startswith("tutor-data:"), f"unexpected volume source: {entry!r}"

    # Decisions 4/7: dedicated env file; image ref + self-build context.
    assert app["env_file"] == "docker/tutor.env"
    assert app["image"] == "tutor:${TUTOR_TAG:-local}"
    assert app["build"]["context"] == "."

    # Decision 8: exact restart value (presence alone would also pass
    # `always`); healthcheck inherited from the image — no compose override.
    assert app["restart"] == "unless-stopped"
    assert "healthcheck" not in app

    # Decision 9 / 0a §5.3: the environment block, if any, carries no name
    # outside the reserved set. TUTOR_TAG is interpolation-only (decision 7)
    # and must never appear here.
    for name in app.get("environment") or {}:
        assert name in RESERVED_ENV_NAMES, f"env name outside the reserved set: {name}"


def test_env_file_hygiene() -> None:
    example_path = REPO_ROOT / "docker" / "tutor.env.example"
    assert example_path.exists(), "the committed template is missing"
    text = example_path.read_text(encoding="utf-8")

    # Decisions 4/5: the only uncommented key is DJANGO_SECRET_KEY; commented
    # overrides stay within 0a's reserved names (a commented KEY=VALUE for
    # anything else — e.g. BACKEND_PORT — would be offering it).
    keys: dict[str, tuple[bool, str]] = {}
    for line in text.splitlines():
        match = re.match(r"^\s*#?\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$", line)
        if match:
            keys[match.group(1)] = (not line.lstrip().startswith("#"), match.group(2).strip())
    uncommented = {name for name, (active, _) in keys.items() if active}
    assert uncommented == {"DJANGO_SECRET_KEY"}
    extra = set(keys) - RESERVED_ENV_NAMES
    assert not extra, f"env names outside the reserved set: {sorted(extra)}"

    # Placeholder obviously fake and not 0a's dev placeholder (6a's refusal
    # leg); no settings-module/model/base-url/api-key name anywhere in the
    # file (0b decision 8; 0a §5.3; decision 4's collision impossibility).
    _, value = keys["DJANGO_SECRET_KEY"]
    assert value != DEV_PLACEHOLDER
    assert "CHANGE-ME" in value
    for forbidden in ("DJANGO_SETTINGS_MODULE", "API_KEY", "BASE_URL", "MODEL", "OLLAMA"):
        assert forbidden not in text, f"forbidden name {forbidden!r} in the example"

    # Decision 5: the real file is gitignored; the example is not.
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    entries = [
        line.strip()
        for line in gitignore.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert any(fnmatch("docker/tutor.env", entry) for entry in entries), (
        ".gitignore does not cover docker/tutor.env"
    )
    assert not any(fnmatch("docker/tutor.env.example", entry) for entry in entries), (
        ".gitignore must not ignore the committed example"
    )

    # Decision 5 (review cycle-1): 6a's root-anchored `.env*` does NOT match
    # docker/tutor.env — the explicit .dockerignore entry is load-bearing.
    dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert "docker/tutor.env" in dockerignore.splitlines(), (
        ".dockerignore missing the explicit docker/tutor.env entry"
    )
