"""T-0a-4 (G-1 foundation): a telemetry dependency cannot enter silently.

Scans backend/pyproject.toml, frontend/package.json, backend/uv.lock, and
frontend/pnpm-lock.yaml against the deny-list from the slice doc §9
("any name matching *analytics* / *telemetry*"). Lockfile scanning is
name-based: pnpm-lock.yaml also records *declared* peer ranges of third-party
packages (e.g. vitest's optional `@opentelemetry/api` peer, which is not
installed), and a raw whole-file substring scan would false-positive on the
mandated vitest stack.
"""

import json
import re
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Named deny-list entries and wildcard patterns (substring match on package names).
DENY_PATTERNS = [
    "sentry",
    "posthog",
    "gtag",
    "amplitude",
    "mixpanel",
    "segment",
    "analytics",
    "telemetry",
]

# Resolved-package keys in pnpm-lock.yaml sit at exactly two-space indent under
# `packages:`/`snapshots:`; deeper-indented lines are dependency/peer declarations
# of those packages, not package names of our graph.
PNPM_PACKAGE_NAME = re.compile(r"^  '?((?:@[^/']+\/)?[^@'/]+)@", re.MULTILINE)


def pyproject_names(path: Path) -> list[str]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    raw: list[str] = list(data.get("project", {}).get("dependencies", []))
    for group in data.get("dependency-groups", {}).values():
        raw.extend(group)
    for extra in data.get("project", {}).get("optional-dependencies", {}).values():
        raw.extend(extra)
    # PEP 508 entries: strip version specifiers/extras/markers; normalize per PEP 503.
    return [
        re.split(r"[<>=!~\[;]", dep, maxsplit=1)[0].strip().lower().replace("_", "-") for dep in raw
    ]


def package_json_names(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for field in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        names.extend(data.get(field, {}).keys())
    return [name.lower() for name in names]


def uv_lock_names(path: Path) -> list[str]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return [pkg["name"].lower() for pkg in data.get("package", [])]


def pnpm_lock_names(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [match.group(1).lower() for match in PNPM_PACKAGE_NAME.finditer(text)]


SCANNERS = {
    "backend/pyproject.toml": ("backend/pyproject.toml", pyproject_names),
    "frontend/package.json": ("frontend/package.json", package_json_names),
    "backend/uv.lock": ("backend/uv.lock", uv_lock_names),
    "frontend/pnpm-lock.yaml": ("frontend/pnpm-lock.yaml", pnpm_lock_names),
}


def test_no_analytics_or_telemetry_packages() -> None:
    for label, (relpath, scanner) in SCANNERS.items():
        path = REPO_ROOT / relpath
        assert path.exists(), f"{label}: file missing from the scan"
        names = scanner(path)
        assert names, f"{label}: scanner extracted no package names — scanner is broken"
        for name in names:
            for pattern in DENY_PATTERNS:
                assert pattern not in name, f"{label}: {name!r} matches deny-list {pattern!r}"
