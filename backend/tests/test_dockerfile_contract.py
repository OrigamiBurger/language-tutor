"""T-6a-5: image hygiene + guards, static parse (6a decisions 1/6/7/8/9/11/12; G-1).

Parses Dockerfile, docker/entrypoint.sh, .dockerignore: runtime USER non-root;
HEALTHCHECK on /api/health; frozen lockfiles; base images match 0a §5.4
(node 22 / python 3.13); .dockerignore hygiene; entrypoint migrates before
exec-ing uvicorn; no env name outside 0a §5.3's reserved set. Build-time ARG
/ FROM references (e.g. UV_VERSION) are not runtime env names and are not
scanned — only ENV directives, ${...}/$... in RUN/CMD/HEALTHCHECK lines, and
the entrypoint's shell variables are.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# 0a §5.3's closed reserved set (same list T-0a-5 guards for .env.example).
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


def test_image_hygiene_and_guards() -> None:
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    entrypoint = (REPO_ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")

    # Decision 8: non-root runtime user, switched before ENTRYPOINT; stable uid 10001.
    user_lines = [line for line in dockerfile.splitlines() if re.match(r"^USER\s+", line)]
    assert user_lines, "no USER directive in the Dockerfile"
    user_value = user_lines[-1].split(None, 1)[1].strip()
    assert user_value not in {"0", "root"}, "runtime user must not be root"
    assert dockerfile.index("USER ") < dockerfile.index("ENTRYPOINT")
    assert "10001" in dockerfile

    # Decision 11: healthcheck targets 0b's /api/health.
    assert "HEALTHCHECK" in dockerfile
    assert "/api/health" in dockerfile

    # Decision 1: lockfiles authoritative in both stages.
    assert "--frozen" in dockerfile
    assert "--frozen-lockfile" in dockerfile

    # 0a §5.4 base images: Node 22 build stage, Python 3.13 runtime stage.
    assert re.search(r"^FROM node:22", dockerfile, re.MULTILINE)
    assert re.search(r"^FROM python:3\.13", dockerfile, re.MULTILINE)

    # Decision 9 hygiene: secrets, learner data, build artifacts stay out.
    for entry in (".env*", "*.sqlite3", "media", "logs", "node_modules", ".git"):
        assert entry in dockerignore, f".dockerignore missing {entry!r}"

    # Decision 7: migrate before exec-ing uvicorn (code lines, not comments).
    migrate = re.search(r"manage\.py migrate --noinput", entrypoint)
    run = re.search(r"^exec\b[^\n]*uvicorn", entrypoint, re.MULTILINE)
    assert migrate and run, "entrypoint must migrate and exec uvicorn"
    assert migrate.start() < run.start()

    # Decision 12: no env name outside 0a §5.3's reserved set.
    used = set(re.findall(r"^ENV\s+([A-Za-z_][A-Za-z0-9_]*)=", dockerfile, re.MULTILINE))
    for line in dockerfile.splitlines():
        if re.match(r"^(RUN|CMD|HEALTHCHECK)\s", line):
            used |= set(re.findall(r"\$(?!\()\{?([A-Za-z_][A-Za-z0-9_]*)\}?", line))
    used |= set(re.findall(r"\$(?!\()\{?([A-Za-z_][A-Za-z0-9_]*)\}?", entrypoint))
    extra = used - RESERVED_ENV_NAMES
    assert not extra, f"env names outside the reserved set: {sorted(extra)}"
