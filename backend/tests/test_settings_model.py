"""T-0b-7: the settings singleton (decision 7) — protects 0e.

After migrations exactly one row exists, pk == 1, all six groups default
to {}, load() twice returns the same row; the seeding migration re-runs
cleanly (idempotent get_or_create).
"""

import importlib

import pytest
from django.apps import apps

from core.models import AppSettings

GROUPS = ["model", "voice", "learning", "textbook", "appearance", "onboarding"]


@pytest.mark.django_db
def test_singleton_row_and_group_defaults():
    assert AppSettings.objects.count() == 1

    row = AppSettings.objects.get(pk=1)
    for group in GROUPS:
        assert getattr(row, group) == {}

    first = AppSettings.load()
    second = AppSettings.load()
    assert first.pk == 1
    assert first == second

    # Seeding migration re-run: get_or_create(pk=1) is idempotent.
    migration = importlib.import_module("core.migrations.0002_seed_settings")
    seed = migration.Migration.operations[0].code
    seed(apps, None)
    assert AppSettings.objects.count() == 1
