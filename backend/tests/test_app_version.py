"""T-6a-4: VERSION file is the single APP_VERSION source (6a decision 10).

The repo-root VERSION file exists and is one non-empty line; settings.APP_VERSION
equals its content (not the "0.0.0" placeholder); /api/health's version matches —
5d's diagnostics version row stays truthful under packaging.
"""

from pathlib import Path

import pytest
from django.conf import settings

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.django_db
def test_version_file_single_source(client) -> None:
    version_file = REPO_ROOT / "VERSION"
    assert version_file.is_file(), "repo-root VERSION file missing (6a decision 10)"

    lines = [line.strip() for line in version_file.read_text(encoding="utf-8").splitlines()]
    non_empty = [line for line in lines if line]
    assert len(non_empty) == 1, f"VERSION must be one non-empty line, got {lines!r}"
    expected = non_empty[0]

    assert expected == settings.APP_VERSION
    assert settings.APP_VERSION != "0.0.0"

    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["version"] == expected
