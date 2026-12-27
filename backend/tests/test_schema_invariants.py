"""Slice 1a schema invariants: T-1a-5 (DATA-1 cascade + audio-never),
T-1a-9 (decision 10 singleton seed idempotency), T-1a-10 (decisions 5/12:
seq uniqueness + the two indexes)."""

import importlib

import pytest
from django.apps import apps as django_apps
from django.db import IntegrityError, connection, models

from learners.models import LearnerProfile
from sessions.models import Message, Session, Tag

# DATA-1/PRIV-3: audio never persists — no 1a table may carry any of these.
FORBIDDEN_FIELD_TYPES = (
    models.BinaryField,
    models.FileField,
    models.ImageField,
    models.FilePathField,
)


@pytest.mark.django_db
def test_delete_session_cascades_and_no_audio_columns():
    """T-1a-5: DATA-1 (cascade + audio-never); 1a exit check (cascades)."""
    keep = Session.objects.create(title="keep")
    drop = Session.objects.create(title="drop")
    Message.objects.create(session=drop, seq=1, role="user", text="gone with it")
    Message.objects.create(session=keep, seq=1, role="user", text="stays")
    topic, _ = Tag.objects.get_or_create(name="topic")
    keep.tags.add(topic)
    drop.tags.add(topic)

    through = Tag.sessions.through
    assert through.objects.count() == 2

    # Django's collector resets the deleted instance's pk to None, so the
    # post-delete assertions use the captured pk.
    drop_pk = drop.pk
    drop.delete()  # ORM collector enforces on_delete=CASCADE

    assert not Message.objects.filter(session_id=drop_pk).exists()  # messages cascaded
    assert through.objects.filter(session_id=drop_pk).count() == 0  # through-rows gone
    assert Session.objects.filter(pk=keep.pk).exists()  # other session untouched
    assert list(keep.tags.all()) == [topic]  # and its tags
    assert Tag.objects.filter(pk=topic.pk).exists()  # Tag row survives (M2M default)

    # Schema assertion: no audio/blob/file field anywhere across the four models.
    for model in (Session, Message, Tag, LearnerProfile):
        for field in model._meta.get_fields():
            assert not isinstance(field, FORBIDDEN_FIELD_TYPES), (
                f"{model.__name__}.{field.name}: audio/blob/file field violates DATA-1"
            )


@pytest.mark.django_db
def test_profile_singleton_seed_idempotent():
    """T-1a-9: decision 10; 0b singleton pattern honored."""
    assert LearnerProfile.objects.count() == 1  # seeded exactly once by migrations
    profile = LearnerProfile.objects.get()
    assert profile.pk == 1
    assert profile.native_language == "en"
    assert profile.active_target_language == "es-MX"
    assert profile.cefr_level == "A1"

    # Seed re-run (fresh or restored DB): RunPython is not reversible, so the
    # idempotency pin calls the migration function directly.
    seed = importlib.import_module("learners.migrations.0002_seed_profile").seed_profile
    seed(django_apps, None)
    assert LearnerProfile.objects.count() == 1

    # load() is the only accessor and returns the same row twice.
    assert LearnerProfile.load().pk == LearnerProfile.load().pk == 1


@pytest.mark.django_db(transaction=True)
def test_seq_unique_constraint_and_indexes():
    """T-1a-10: decisions 5/12 — seq collision fails loudly; the two indexes exist.

    transaction=True: the constraint check runs in autocommit (production
    reality); the non-transactional atomic wrapper would mark the transaction
    broken after the caught IntegrityError and block the introspection reads.
    """
    session = Session.objects.create()
    Message.objects.create(session=session, seq=1, role="user", text="first")
    with pytest.raises(IntegrityError):
        Message.objects.create(session=session, seq=1, role="assistant", text="collision")

    with connection.cursor() as cursor:
        message_constraints = connection.introspection.get_constraints(cursor, "sessions_message")
    unique = [
        c
        for c in message_constraints.values()
        if c["unique"] and set(c["columns"]) == {"session_id", "seq"}
    ]
    assert len(unique) == 1

    with connection.cursor() as cursor:
        session_constraints = connection.introspection.get_constraints(cursor, "sessions_session")
    indexed = [
        c for c in session_constraints.values() if c["index"] and c["columns"] == ["updated_at"]
    ]
    assert len(indexed) == 1
