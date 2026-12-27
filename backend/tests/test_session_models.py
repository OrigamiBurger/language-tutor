"""Slice 1a model tests: T-1a-1..T-1a-4, T-1a-6, T-1a-8.

Restart simulation per the slice doc: `django.db.connection.close()` +
re-query against the same file-backed temp DB (0b's T-0b-5 file-DB pattern).
pytest-django's default SQLite test DB is in-memory (shared cache), where
close/reopen would prove nothing, so the restart tests repoint NAME at
tmp_path and migrate there; the true process-kill E2E is 1f's harness.
The `file_db` + `memory_db_keepalive` fixtures were module-local here; 2b
lifted them into `conftest.py` (shared with the books restart test T-2b-9).
"""

import sqlite3

import pytest
from django.db import connection

from sessions.models import Message, Session


@pytest.mark.django_db(transaction=True)
def test_session_and_messages_survive_reopen(file_db):
    """T-1a-1: 1a exit check (restart); G-6; G-3 (stopped storage); REL-1; HIST-4."""
    session = Session.objects.create(mode="voice", origin="voice")
    Message.objects.create(session=session, seq=1, role="user", text="hola")
    Message.objects.create(session=session, seq=2, role="assistant", text="¡Hola!", stopped=True)
    Message.objects.create(session=session, seq=3, role="user", text="¿cómo estás?")

    connection.close()  # restart simulation

    reopened = Session.objects.get(pk=session.pk)
    assert reopened.mode == "voice"
    rows = list(Message.objects.filter(session=session).order_by("seq"))
    assert [m.seq for m in rows] == [1, 2, 3]
    assert [m.role for m in rows] == ["user", "assistant", "user"]
    assert [m.text for m in rows] == ["hola", "¡Hola!", "¿cómo estás?"]
    assert [m.stopped for m in rows] == [False, True, False]  # labeled partial persists


@pytest.mark.django_db(transaction=True)
def test_each_message_write_is_immediately_committed(file_db):
    """T-1a-2: G-6 ("saves immediately"); REL-1 — per-row visibility, no deferred batching."""
    session = Session.objects.create()
    reader = sqlite3.connect(file_db)
    try:
        for i in range(1, 4):
            Message.objects.create(session=session, seq=i, role="user", text=f"m{i}")
            count = reader.execute(
                "SELECT COUNT(*) FROM sessions_message WHERE session_id = ?",
                (session.pk,),
            ).fetchone()[0]
            assert count == i
    finally:
        reader.close()


@pytest.mark.django_db
def test_summary_fields_coexist_with_full_transcript():
    """T-1a-3: G-7 — summary storage; the full transcript stays readable."""
    session = Session.objects.create()
    assert session.summary_text == ""  # empty-summary edge: ""/0 = never condensed
    assert session.summary_upto == 0
    for i in range(1, 11):
        role = "user" if i % 2 else "assistant"
        Message.objects.create(session=session, seq=i, role=role, text=f"turn {i}")

    session.summary_text = "primer resumen"
    session.summary_upto = 6
    session.save()
    session.refresh_from_db()
    assert session.summary_text == "primer resumen"
    assert session.summary_upto == 6

    session.summary_text = "resumen más largo"  # updatable without touching rows
    session.save()

    rows = list(Message.objects.filter(session=session).order_by("seq"))
    assert len(rows) == 10
    assert [m.text for m in rows] == [f"turn {i}" for i in range(1, 11)]


@pytest.mark.django_db(transaction=True)
def test_learning_stance_defaults_on_and_persists(file_db):
    """T-1a-4: G-5 — stance survives resume (persistence half; behavior is 1d)."""
    session = Session.objects.create()
    assert session.learning_stance is True
    session.learning_stance = False
    session.save()

    connection.close()  # restart simulation

    assert Session.objects.get(pk=session.pk).learning_stance is False


@pytest.mark.django_db
def test_superseded_keeps_both_versions_reachable():
    """T-1a-6: CHAT-2 — the replaced version stays reachable for the session."""
    session = Session.objects.create()
    Message.objects.create(session=session, seq=1, role="user", text="pregunta")
    old = Message.objects.create(session=session, seq=2, role="assistant", text="versión vieja")
    old.superseded = True
    old.save()
    new = Message.objects.create(session=session, seq=3, role="assistant", text="versión nueva")

    live = Message.objects.filter(session=session, role="assistant", superseded=False)
    assert [m.pk for m in live] == [new.pk]  # default query returns B only
    assert Message.objects.get(pk=old.pk).text == "versión vieja"  # reachable by id
    assert Message.objects.get(pk=new.pk).text == "versión nueva"
    assert Message.objects.filter(session=session).count() == 3  # both versions exist


@pytest.mark.django_db(transaction=True)
def test_rename_and_pin_persist_and_auto_title_respects_manual(file_db):
    """T-1a-8: HIST-3/HIST-5 — actions persist across restart; rename wins permanently."""
    session = Session.objects.create()
    assert session.title == ""
    assert session.title_is_manual is False
    assert session.pinned is False

    # Rename + pin (1b/1e's management ops at the data layer).
    session.title = "Mi sesión"
    session.title_is_manual = True
    session.pinned = True
    session.save()

    connection.close()  # restart simulation

    s = Session.objects.get(pk=session.pk)
    assert s.title == "Mi sesión"
    assert s.title_is_manual is True
    assert s.pinned is True

    # Auto-title write, simulating 1b/1e's guard: never touches a manual title.
    if not s.title_is_manual and s.title == "":
        s.title = "auto-generado"
        s.save()
    connection.close()
    assert Session.objects.get(pk=s.pk).title == "Mi sesión"

    # Negative control: the same guard writes for a fresh (non-manual) session.
    fresh = Session.objects.create()
    if not fresh.title_is_manual and fresh.title == "":
        fresh.title = "auto-generado"
        fresh.save()
    assert Session.objects.get(pk=fresh.pk).title == "auto-generado"
