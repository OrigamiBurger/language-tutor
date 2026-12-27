"""Data migration: seed the learner-profile singleton row (1a decision 10;
0b's pattern — `get_or_create(pk=1)` is idempotent, safe on re-run and on
fresh DBs; T-1a-9 asserts)."""

from django.db import migrations


def seed_profile(apps, schema_editor):
    LearnerProfile = apps.get_model("learners", "LearnerProfile")
    LearnerProfile.objects.get_or_create(pk=1)


class Migration(migrations.Migration):
    dependencies = [
        ("learners", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_profile),
    ]
