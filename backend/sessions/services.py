"""Session API services (slice 1b): the per-session stream lock, seq
assignment, the write-timing workers (1a decision 2's order as code), and
the `build_model_messages()` seam (1b decision 7 — 1d owns its body).

Everything here is synchronous by design: the views are async and offload
with `sync_to_async(..., thread_sensitive=True)` per 0c decision 17.
"""

import asyncio

from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from learners.models import LearnerProfile

from .models import Message, Session, Tag

# Decision 5: one in-flight stream per session — an in-process dict keyed by
# session id (single uvicorn worker premise, 0b decision 1). The view does
# the locked() check + acquire atomically (no await between); the streaming
# generator releases in its finally on every terminal path incl. abort.
_STREAM_LOCKS: dict[int, asyncio.Lock] = {}


def session_lock(session_id: int) -> asyncio.Lock:
    return _STREAM_LOCKS.setdefault(session_id, asyncio.Lock())


class EmptySession(Exception):
    """Regenerate on a session with no visible messages (decision 3 → 409)."""


class TargetNotFound(Exception):
    """Edit target missing from the session (decision 4 → 404)."""


class BadTarget(Exception):
    """Edit target is not a non-superseded user row (decision 4 → 409)."""


def build_model_messages(session) -> list[dict]:
    """The one seam for model context (1b decision 7; 1d owns the body).

    Non-superseded messages in seq order as {"role", "content"} dicts — no
    system prompt in 1b (1d's bundle prepends it here).
    """
    rows = Message.objects.filter(session_id=session.id, superseded=False).order_by("seq")
    return [{"role": m.role, "content": m.text} for m in rows]


def context_for_session(session_id: int) -> list[dict]:
    return build_model_messages(Session.objects.get(pk=session_id))


def next_seq(session_id: int) -> int:
    """Max(seq over ALL rows in the session) + 1 (decision 6). Superseded
    rows keep their old seq; gaps are legal; the UniqueConstraint stays as
    the loud backstop — under the lock it should be unreachable."""
    maxed = Message.objects.filter(session_id=session_id).aggregate(m=Max("seq"))["m"]
    return (maxed or 0) + 1


def touch_session(session_id: int) -> None:
    """Decision 9: updated_at is last activity — every committed write
    touches it via an explicit update (auto_now only fires on a row's own
    save)."""
    Session.objects.filter(pk=session_id).update(updated_at=timezone.now())


def session_exists(session_id: int) -> bool:
    return Session.objects.filter(pk=session_id).exists()


def session_row(session_id: int):
    return Session.objects.filter(pk=session_id).first()


def _iso(dt) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def message_payload(m: Message) -> dict:
    """The documented message shape (1b API section)."""
    return {
        "id": m.id,
        "seq": m.seq,
        "role": m.role,
        "text": m.text,
        "origin": m.origin,
        "stopped": m.stopped,
        "revealed": m.revealed,
        "superseded": m.superseded,
        "created_at": _iso(m.created_at),
    }


def session_payload(session, *, message_count: int, messages: list | None = None) -> dict:
    """The documented session object; list items are the same minus
    `messages` (detail adds it)."""
    payload = {
        "id": session.id,
        "mode": session.mode,
        "title": session.title,
        "title_is_manual": session.title_is_manual,
        "target_language": session.target_language,
        "origin": session.origin,
        "learning_stance": session.learning_stance,
        "pinned": session.pinned,
        "summary_text": session.summary_text,
        "summary_upto": session.summary_upto,
        "created_at": _iso(session.created_at),
        "updated_at": _iso(session.updated_at),
        "tags": [t.name for t in session.tags.all()],
        "message_count": message_count,
    }
    if messages is not None:
        payload["messages"] = messages
    return payload


# -- create/list/detail workers ------------------------------------------------


def create_session_worker(
    *, mode: str, target_language: str | None, learning_stance: bool, tags: list
) -> dict:
    """POST /api/sessions (input validated in the view). Defaults: mode
    chat, origin typed (model default), stance True, target_language from
    the profile snapshot (1a decision 10's read; decision 7's snapshot),
    title "". Tags via get_or_create — 1a decision 6's normalization."""
    if target_language is None:
        target_language = LearnerProfile.load().active_target_language
    session = Session.objects.create(
        mode=mode,
        target_language=target_language,
        learning_stance=learning_stance,
    )
    for name in tags:
        tag, _created = Tag.objects.get_or_create(name=name)
        session.tags.add(tag)
    return session_payload(session, message_count=0)


def list_sessions_worker() -> list[dict]:
    """Decision 10: all sessions, updated_at descending, no filters.
    message_count is the derived COUNT of non-superseded rows (decision 8's
    read filter; 1a decision 13 — never stored)."""
    rows = (
        Session.objects.annotate(
            message_count=Count("messages", filter=Q(messages__superseded=False))
        )
        .prefetch_related("tags")
        .order_by("-updated_at")
    )
    return [session_payload(s, message_count=s.message_count) for s in rows]


def detail_worker(session_id: int) -> dict | None:
    session = Session.objects.filter(pk=session_id).prefetch_related("tags").first()
    if session is None:
        return None
    messages = [
        message_payload(m)
        for m in Message.objects.filter(session_id=session_id, superseded=False).order_by("seq")
    ]
    return session_payload(session, message_count=len(messages), messages=messages)


def message_by_id_worker(message_id: int) -> dict | None:
    """Any version including superseded (decision 8; CHAT-2's reachable
    versions)."""
    m = Message.objects.filter(pk=message_id).first()
    if m is None:
        return None
    payload = message_payload(m)
    payload["session_id"] = m.session_id
    return payload


# -- write-timing workers (1a decision 2's order) -------------------------------


def write_user_row(session_id: int, text: str) -> Message:
    """The user row commits before the first byte (decision 2)."""
    msg = Message.objects.create(
        session_id=session_id, seq=next_seq(session_id), role=Message.Role.USER, text=text
    )
    touch_session(session_id)
    return msg


def write_assistant_row(session_id: int, text: str, *, stopped: bool) -> Message:
    """Exactly once per turn — the done path (stopped=False) or the abort
    path (stopped=True with the collected partial); never on error."""
    msg = Message.objects.create(
        session_id=session_id,
        seq=next_seq(session_id),
        role=Message.Role.ASSISTANT,
        text=text,
        stopped=stopped,
    )
    touch_session(session_id)
    return msg


# -- regenerate/edit targeting (decisions 3/4) ---------------------------------


def last_visible_row(session_id: int):
    """The last non-superseded row by seq — regenerate's target (decision
    3); None → empty session → 409."""
    return Message.objects.filter(session_id=session_id, superseded=False).order_by("-seq").first()


def supersede_row(message_id: int, session_id: int) -> None:
    Message.objects.filter(pk=message_id, session_id=session_id).update(superseded=True)
    touch_session(session_id)


def edit_target(session_id: int, message_id: int):
    """The view's error ordering (decision 4): 404 missing, 409 wrong
    target kind."""
    target = Message.objects.filter(session_id=session_id, pk=message_id).first()
    if target is None:
        raise TargetNotFound
    if target.role != Message.Role.USER or target.superseded:
        raise BadTarget
    return target


def edit_prep(session_id: int, message_id: int, text: str) -> Message:
    """Decision 4 in one atomic transaction: supersede the target user row,
    delete every row with seq greater than the target's, insert the new user
    row at target.seq + 1 (the slot truncation just freed). Text is written
    once and never edited in place (1a decision 4)."""
    with transaction.atomic():
        target = Message.objects.filter(session_id=session_id, pk=message_id).first()
        if target is None:
            raise TargetNotFound
        if target.role != Message.Role.USER or target.superseded:
            raise BadTarget
        target.superseded = True
        target.save(update_fields=["superseded"])
        Message.objects.filter(session_id=session_id, seq__gt=target.seq).delete()
        new = Message.objects.create(
            session_id=session_id, seq=target.seq + 1, role=Message.Role.USER, text=text
        )
        touch_session(session_id)
    return new
