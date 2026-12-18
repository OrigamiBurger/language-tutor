"""Data migration: seed the settings singleton row (decision 7).

get_or_create(pk=1) is idempotent — safe on re-run and on fresh DBs
(T-0b-7 asserts the re-run).
"""

from django.db import migrations


def seed_settings(apps, schema_editor):
    AppSettings = apps.get_model("core", "AppSettings")
    AppSettings.objects.get_or_create(pk=1)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_settings),
    ]
