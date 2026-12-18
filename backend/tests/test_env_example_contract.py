"""T-0a-5: §5.3 contract — model credentials never land in env (SET-1 boundary).

Every key in .env.example must be in the reserved set, and no value may look
like a credential beyond the dev-only placeholder for DJANGO_SECRET_KEY.
"""

import re
from pathlib import Path

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"

# The reserved names from the slice doc §5.3; 0b implements the loader against them.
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

# Credential shapes that must never appear as a value in .env.example.
CREDENTIAL_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9]{8,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}"),  # JWT
    re.compile(r"(?i)\b(password|passwd|token|secret|api[_-]?key)\s*[=:]\s*\S+"),
]


def parse_env_example(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def test_no_credentials_in_env_example() -> None:
    values = parse_env_example(ENV_EXAMPLE.read_text(encoding="utf-8"))

    # Every key is reserved (and none of the reserved set is missing).
    assert set(values) == RESERVED_KEYS, (
        f"unexpected keys: {sorted(set(values) - RESERVED_KEYS)}; "
        f"missing keys: {sorted(RESERVED_KEYS - set(values))}"
    )

    for key, value in values.items():
        if key == "DJANGO_SECRET_KEY":
            assert value == DEV_SECRET_PLACEHOLDER, (
                "DJANGO_SECRET_KEY must carry the dev-only placeholder verbatim"
            )
        for pattern in CREDENTIAL_PATTERNS:
            assert not pattern.search(value), f"{key} value looks like a credential"
