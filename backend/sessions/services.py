"""Session API services (slice 1b): the per-session stream lock, seq
assignment, the write-timing workers (1a decision 2's order as code), and
the `build_model_messages()` seam (1b decision 7 — 1d owns its body, and
did: the system bundle is prepended here and the reveal-strip rule runs
at the done write).

Everything here is synchronous by design: the views are async and offload
with `sync_to_async(..., thread_sensitive=True)` per 0c decision 17.
"""

import asyncio

from django.db import transaction
from django.db.models import Count, Exists, Max, OuterRef, Q
from django.utils import timezone

from learners.models import LearnerProfile
from prompts.bundle import build_system_prompt
from prompts.stance import strip_reveal_marker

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

    `[{"role": "system", "content": <bundle>}, …transcript]` — the system
    message is assembled per request from `Session.learning_stance`,
    `Session.depth`, `Session.target_language`, and
    `LearnerProfile.cefr_level` (prompts/bundle.py) and is ephemeral
    (1a's Message `role` note): never stored, never returned. The
    transcript part is 1b's verbatim (non-superseded, seq-ordered). All
    three streaming paths go through this one seam, so all get the bundle
    with no view changes (all send/regenerate/edit paths).

    1f's condensation amendment (registry: condensation rule — decision
    3): when `summary_upto > 0`, a SUMMARY BLOCK is appended to the same
    single system message and the transcript part starts after
    `summary_upto` (condensed messages are excluded from the transcript
    part only — rows are never touched). No second system message, no
    stored system role.
    """
    rows = Message.objects.filter(session_id=session.id, superseded=False).order_by("seq")
    if session.summary_upto > 0:
        rows = rows.filter(seq__gt=session.summary_upto)
    transcript = [{"role": m.role, "content": m.text} for m in rows]
    bundle = build_system_prompt(session, LearnerProfile.load())
    if session.summary_upto > 0:
        bundle = f"{bundle}\nSummary of earlier conversation: {session.summary_text}\n"
    return [{"role": "system", "content": bundle}, *transcript]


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


def message_payload(m: Message, *, versions: list[int] | None = None) -> dict:
    """The documented message shape (1b API section). 1c's additive
    amendment: assistant rows in the detail payload carry `versions`
    (registry: Assistant-message `versions` field); `None` omits the key —
    user messages and the by-id payload (unchanged) never carry it."""
    payload = {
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
    if versions is not None:
        payload["versions"] = versions
    return payload


def versions_map(session_id: int) -> dict[int, list[int]]:
    """1c decision 5 / CHAT-2: for each live assistant row, the ids of the
    superseded assistant rows earlier in the same answer slot (after the
    preceding user row, before this row), oldest first — live rows only, so
    ids deleted by edit-truncation are filtered at read time. The slot walk
    over ALL rows (superseded included): a user row resets the slot, a
    superseded assistant appends, a live assistant emits and resets."""
    result: dict[int, list[int]] = {}
    pending: list[int] = []
    for m in Message.objects.filter(session_id=session_id).order_by("seq"):
        if m.role == Message.Role.USER:
            pending = []
        elif m.superseded:
            pending.append(m.id)
        else:
            result[m.id] = list(pending)
            pending = []
    return result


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
        "depth": session.depth,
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
    *, mode: str, target_language: str | None, learning_stance: bool, tags: list, depth: str
) -> dict:
    """POST /api/sessions (input validated in the view). Defaults: mode
    chat, origin typed (model default), stance True, target_language from
    the profile snapshot (1a decision 10's read; decision 7's snapshot),
    title "". Tags via get_or_create — 1a decision 6's normalization.
    `depth` is 1c's additive create-body field (validated in the view;
    default "standard" applied there)."""
    if target_language is None:
        target_language = LearnerProfile.load().active_target_language
    session = Session.objects.create(
        mode=mode,
        target_language=target_language,
        learning_stance=learning_stance,
        depth=depth,
    )
    for name in tags:
        tag, _created = Tag.objects.get_or_create(name=name)
        session.tags.add(tag)
    return session_payload(session, message_count=0)


def list_sessions_worker(*, q: str = "", mode: str = "", target_language: str = "") -> list[dict]:
    """Decision 10 + 1e's additive params (registry: session list-query
    row): the filters AND; ordering `-pinned, -updated_at` (1e decision 7);
    no pagination. `q` is a case-insensitive substring of the title OR any
    message text, superseded rows included (1e decision 1 — an Exists subquery
    so the derived COUNT stays un-inflated); empty/whitespace `q` (stripped in
    the view) is no filter. message_count is the derived COUNT of
    non-superseded rows (decision 8's read filter; 1a decision 13 — never
    stored)."""
    rows = Session.objects.annotate(
        message_count=Count("messages", filter=Q(messages__superseded=False))
    )
    if q:
        hits = Message.objects.filter(session_id=OuterRef("pk"), text__icontains=q)
        rows = rows.filter(Q(title__icontains=q) | Exists(hits))
    if mode:
        rows = rows.filter(mode=mode)
    if target_language:
        rows = rows.filter(target_language=target_language)
    rows = rows.prefetch_related("tags").order_by("-pinned", "-updated_at")
    return [session_payload(s, message_count=s.message_count) for s in rows]


def detail_worker(session_id: int) -> dict | None:
    session = Session.objects.filter(pk=session_id).prefetch_related("tags").first()
    if session is None:
        return None
    versions = versions_map(session_id)
    messages = [
        message_payload(
            m, versions=versions.get(m.id) if m.role == Message.Role.ASSISTANT else None
        )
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


def patch_session_worker(session_id: int, fields: dict) -> dict | None:
    """1c decision 6 + 1e's additive management fields (registry rows): one
    endpoint, additive fields — `title` (persisted stripped; sets
    `title_is_manual` permanently, HIST-5), `pinned`, `tags` (replace
    semantics; 1a decision 6's normalization manager + `get_or_create`),
    `depth` (unchanged). Allowed while a stream is in flight (management
    touches no message rows). None → unknown session."""
    session = Session.objects.filter(pk=session_id).prefetch_related("tags").first()
    if session is None:
        return None
    updates: list[str] = []
    if "title" in fields:
        session.title = fields["title"]
        session.title_is_manual = True
        updates += ["title", "title_is_manual"]
    if "pinned" in fields:
        session.pinned = fields["pinned"]
        updates.append("pinned")
    if "depth" in fields:
        session.depth = fields["depth"]
        updates.append("depth")
    if updates:
        session.save(update_fields=updates)
    if "tags" in fields:
        session.tags.clear()
        for name in fields["tags"]:
            tag, _created = Tag.objects.get_or_create(name=name)
            session.tags.add(tag)
    touch_session(session_id)
    message_count = Message.objects.filter(session_id=session_id, superseded=False).count()
    return session_payload(session, message_count=message_count)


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
    path (stopped=True with the collected partial); never on error.
    1d's reveal rule (decision 5) runs at the done write only: a final
    `[[revealed]]` line is stripped and `Message.revealed` set; stop
    partials and errored turns are not checked, and the strip is
    unconditional on stance (defensive)."""
    revealed = False
    if not stopped:
        text, revealed = strip_reveal_marker(text)
    msg = Message.objects.create(
        session_id=session_id,
        seq=next_seq(session_id),
        role=Message.Role.ASSISTANT,
        text=text,
        stopped=stopped,
        revealed=revealed,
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
