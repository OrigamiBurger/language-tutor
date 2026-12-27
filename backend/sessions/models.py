"""Sessions domain: Session, Message, Tag (slice 1a; contracts.md row
2026-12-13). Settles the Phase-1 data decisions: assistant-row write order
(decision 2 — written once at completion/stop, by 1b), stop/regenerate
version storage (decisions 3-4), app-assigned `seq` (decision 5), first-class
tags with lowercase normalization (decision 6), creation-time language/mode
snapshots (decision 7), title precedence (decision 8), no exercise FK (decision
9 — 2e adds it), full mode choices now (decision 11), and exactly two indexes
(decision 12). No audio column ever (DATA-1/PRIV-3; T-1a-5 asserts).
"""

from django.db import models


class Session(models.Model):
    """One tutoring conversation/activity (§8); autosaved, resumable."""

    class Mode(models.TextChoices):
        CHAT = "chat", "Chat"
        VOICE = "voice", "Voice"
        LESSON = "lesson", "Lesson"
        QUIZ = "quiz", "Quiz"
        EXERCISE = "exercise", "Exercise"

    class Language(models.TextChoices):
        ES_MX = "es-MX", "Spanish (Mexico)"
        KO_KR = "ko-KR", "Korean"

    class Origin(models.TextChoices):
        TYPED = "typed", "Typed"
        VOICE = "voice", "Voice"

    class Depth(models.TextChoices):
        # 1c decision 6: labels per LESSON-1; 1d reads depth at 1b's seam.
        INTRO = "intro", "Intro"
        STANDARD = "standard", "Standard"
        DEEP = "deep", "Deep"

    # decision 11: the full glossary set now; only `chat` is written in Phase 1.
    mode = models.CharField(max_length=8, choices=Mode, default=Mode.CHAT)
    # decision 8: auto-generation (1b/1e) writes title only while
    # title_is_manual is False; rename sets it True permanently (HIST-5).
    title = models.CharField(max_length=200, default="")
    title_is_manual = models.BooleanField(default=False)
    # decision 7: snapshot at creation; a profile language switch never
    # rewrites history (A1).
    target_language = models.CharField(max_length=5, choices=Language, default=Language.ES_MX)
    origin = models.CharField(max_length=5, choices=Origin, default=Origin.TYPED)
    # G-5/SET-3: per-session stance override, persisted here (behavior is 1d).
    learning_stance = models.BooleanField(default=True)
    # 1c decision 6: depth persists here; a mid-session PATCH shapes the next
    # turn's context only (1d reads it at 1b's build_model_messages seam).
    depth = models.CharField(max_length=8, choices=Depth, default=Depth.STANDARD)
    pinned = models.BooleanField(default=False)
    # G-7: rolling condensation summary (written by 1f); ""/0 = never condensed.
    summary_text = models.TextField(default="")
    summary_upto = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    # Doubles as "last activity" (HIST-1).
    updated_at = models.DateTimeField(auto_now=True)

    tags = models.ManyToManyField("Tag", related_name="sessions")

    class Meta:
        ordering = ["-updated_at"]
        # decision 12: exactly two indexes across 1a — this one (history
        # ordering) plus Message's (session, seq) unique constraint.
        indexes = [models.Index(fields=["updated_at"])]


class Message(models.Model):
    """One transcript entry (§8). `text` is written once and never edited in
    place (decision 4); metadata flags are mutable. System prompts are
    ephemeral (1d) and never stored — no `system` role."""

    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    class Origin(models.TextChoices):
        TYPED = "typed", "Typed"
        VOICE = "voice", "Voice"

    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="messages")
    # decision 5: app-assigned per session; collision fails loudly via the
    # unique constraint (1b's concern).
    seq = models.PositiveIntegerField()
    role = models.CharField(max_length=9, choices=Role)
    text = models.TextField(default="")
    # VOICE-14 marker (Phase 4 writes it).
    origin = models.CharField(max_length=5, choices=Origin, default=Origin.TYPED)
    # G-3: partial retained and labeled (0f's stop semantics).
    stopped = models.BooleanField(default=False)
    # §8 "reveal marker" (G-5/SOC-5; 1d writes it).
    revealed = models.BooleanField(default=False)
    # CHAT-2 version storage (decision 3): superseded rows stay reachable by id.
    superseded = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["seq"]
        constraints = [
            models.UniqueConstraint(fields=["session", "seq"], name="unique_session_seq"),
        ]


class TagManager(models.Manager):
    """Normalization lives here (decision 6 + Risks): one code path lowercases
    and strips, so "Verbos"/"verbos" collapse to a single row (T-1a-7)."""

    @staticmethod
    def normalize(name: str) -> str:
        return name.strip().lower()

    def get_or_create(self, defaults=None, **kwargs):
        if "name" in kwargs:
            kwargs["name"] = self.normalize(kwargs["name"])
        return super().get_or_create(defaults=defaults, **kwargs)


class Tag(models.Model):
    """Topic tag (§8 Session "topic tags"); stored lowercase-normalized by the
    app layer (decision 6). Deleting a Tag removes only through-rows —
    sessions survive (Django M2M default)."""

    name = models.CharField(max_length=80, unique=True)

    objects = TagManager()
