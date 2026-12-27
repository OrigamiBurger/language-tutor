"""Library domain: Series + Book (slice 2b; contracts.md 2b row accepted
2026-12-15). Settles the Phase-2 modeling decisions: series first-class and
created implicitly by book-add with `name_key` dedupe (decision 2), every
book belongs to a named series with an explicit position (decision 3),
`Book.series` PROTECT (decision 4), unique `(series, series_position)` with
gaps legal (decision 5), immutable book language (decision 6), the flat
export-friendly row shape (decision 8's total ordering lives in Meta). No
audio/file columns ever (DATA-1; T-1a-5's schema assertion keeps this
honest as tables grow)."""

import unicodedata

from django.db import models


class SeriesManager(models.Manager):
    """`name_key` normalization lives here (decision 2, 1a's TagManager
    precedent): NFC + casefold + strip, so "ESPAÑOL EN MARCHA" and a
    decomposed-é variant collapse to one row per language; distinct accents
    (café vs cafe) stay distinct series."""

    @staticmethod
    def normalize(name: str) -> str:
        return unicodedata.normalize("NFC", name.strip().casefold())

    def resolve(self, name: str, target_language: str):
        """get_or_create by (name_key, target_language); `name` stores the
        learner's stripped casing for display (decision 2)."""
        return self.get_or_create(
            name_key=self.normalize(name),
            target_language=target_language,
            defaults={"name": name.strip()},
        )


class Series(models.Model):
    """A named textbook series (§8): created when books are added, editable,
    deletable only when empty (the API enforces emptiness; PROTECT on
    Book.series is the DB-level backstop, decision 4)."""

    class Language(models.TextChoices):
        ES_MX = "es-MX", "Spanish (Mexico)"
        KO_KR = "ko-KR", "Korean"

    # Display name as typed (decision 2 — series names are proper nouns);
    # `name_key` carries the dedupe, `name` the learner's casing.
    name = models.CharField(max_length=80)
    name_key = models.CharField(max_length=80)
    # Immutable (decision 2): derived from the books §8 attaches to it.
    target_language = models.CharField(max_length=5, choices=Language)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = SeriesManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["name_key", "target_language"], name="unique_series_name_key_lang"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.target_language})"


class Book(models.Model):
    """A learner-imported textbook (§8): metadata only in 2b — page photos
    and derivatives are 2c's."""

    class Language(models.TextChoices):
        ES_MX = "es-MX", "Spanish (Mexico)"
        KO_KR = "ko-KR", "Korean"

    class CefrLevel(models.TextChoices):
        A1 = "A1", "A1"
        A2 = "A2", "A2"
        B1 = "B1", "B1"
        B2 = "B2", "B2"

    title = models.CharField(max_length=200)
    # Immutable after create (decision 6): the series carries the language.
    target_language = models.CharField(max_length=5, choices=Language)
    # Same value set as 1a's LearnerProfile.cefr_level (Dependencies 1a).
    cefr_level = models.CharField(max_length=2, choices=CefrLevel)
    series = models.ForeignKey(Series, on_delete=models.PROTECT, related_name="books")
    # Explicit learner-owned position (decision 3/§12); gaps legal (5).
    series_position = models.PositiveIntegerField()
    description = models.TextField(default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # Decision 8: total, deterministic order — series alphabetical (by
        # the dedupe key), then position, then level, then title.
        ordering = ["series__name_key", "series_position", "cefr_level", "title"]
        constraints = [
            models.UniqueConstraint(
                fields=["series", "series_position"], name="unique_book_position"
            ),
        ]

    def __str__(self) -> str:
        return self.title
