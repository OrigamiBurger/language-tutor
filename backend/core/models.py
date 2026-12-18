"""The settings home (decision 7; registry row 2026-12-13): one row, JSON
group columns. Each group's internal shape is owned by the slice that first
persists it (model: 0e; voice: 4b; learning: 3c; textbook/appearance: 5d;
onboarding: 5b); 0b ships empty-dict defaults.

Singleton discipline: load()/save_singleton() are the only accessors (T-0b-7
pins single-row behavior); no code path constructs AppSettings() directly.
There is no delete path for the row in v1.
"""

from django.db import models


class AppSettings(models.Model):
    model = models.JSONField(default=dict)
    voice = models.JSONField(default=dict)
    learning = models.JSONField(default=dict)
    textbook = models.JSONField(default=dict)
    appearance = models.JSONField(default=dict)
    onboarding = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def load(cls):
        row, _created = cls.objects.get_or_create(pk=1)
        return row

    def save_singleton(self, *args, **kwargs):
        self.pk = 1
        return self.save(*args, **kwargs)
