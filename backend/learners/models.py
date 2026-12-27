"""Learner profile skeleton (slice 1a decision 10): singleton with only the
fields Phase 1 needs; 5b adds MEM-1's remaining fields via a forward
migration. The `es-MX` default is a decision, not a requirement (MEM-2's
setup is skippable, so sessions always have a value). Singleton discipline
copies 0b's AppSettings pattern: load()/save_singleton() are the only
accessors; no code path constructs LearnerProfile() directly."""

from django.db import models


class LearnerProfile(models.Model):
    class Language(models.TextChoices):
        ES_MX = "es-MX", "Spanish (Mexico)"
        KO_KR = "ko-KR", "Korean"

    class CefrLevel(models.TextChoices):
        A1 = "A1", "A1"
        A2 = "A2", "A2"
        B1 = "B1", "B1"
        B2 = "B2", "B2"

    # Fixed (A3): the product serves English speakers.
    native_language = models.CharField(max_length=5, default="en")
    # A1: read by 1b at session creation.
    active_target_language = models.CharField(
        max_length=5, choices=Language, default=Language.ES_MX
    )
    # A9: read by 1d for the prompt bundle.
    cefr_level = models.CharField(max_length=2, choices=CefrLevel, default=CefrLevel.A1)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def load(cls):
        row, _created = cls.objects.get_or_create(pk=1)
        return row

    def save_singleton(self, *args, **kwargs):
        self.pk = 1
        return self.save(*args, **kwargs)
