"""Context condensation (slice 1f): the post-terminal hook on 1b's
assistant-write points (registry: condensation rule). Scheduled after the
SSE terminal event is yielded and never awaited by a stream path — the same
attachment points and pattern as 1e's title hook (PERF-2). Trigger
(decision 1): the `len//4` estimated-token heuristic over non-superseded
rows, above a tunable constant; rolling summary (decision 2) folds the
non-superseded messages with `seq <= max_seq - keep-tail` through 1a's
`summary_text`/`summary_upto` columns via 0c `chat()`; the write is
guarded and monotonic (`summary_upto` only advances, never rewinds).
Message rows are never touched (1a T-1a-3 / G-7 readability). Any failure
keeps the previous summary silently — code-level log only (0b decision
14) — and the state-based guard re-triggers on the next assistant write
(decision 6).
"""

import asyncio
import logging

from asgiref.sync import sync_to_async

from llm.client import LLMClient
from llm.errors import LLMError
from llm.settings import resolve_model_settings
from prompts.condense import SUMMARY_MAX, build_condense_messages

from .models import Message, Session

logger = logging.getLogger("sessions.condensation")

# Tunable constants (decisions 1/2 — V-1f-1 observes the real ratio).
CONDENSE_TRIGGER_TOKENS = 6000
CONDENSE_KEEP_TAIL_MESSAGES = 20

# Fire-and-forget tasks: asyncio keeps only weak references, so the set
# holds each task until done (the done callback discards it) — 1e's pattern.
_tasks: set[asyncio.Task] = set()


def schedule_condensation(session_id: int) -> None:
    """Attach the hook at a retained assistant write (the done/stop paths).
    Schedules only — never blocks the stream."""
    task = asyncio.create_task(maybe_condense(session_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def estimated_tokens(rows) -> int:
    """Decision 1's heuristic: 4 chars per token over non-superseded rows
    (an aggregate `len()` over already-loaded rows — no new query work)."""
    return sum(len(m.text) for m in rows) // 4


def _state(session_id: int):
    """Everything the hook reads in one pass: the session row + the
    non-superseded messages (seq, role, text, stopped) in seq order."""
    session = Session.objects.filter(pk=session_id).first()
    if session is None:
        return None, []
    rows = list(Message.objects.filter(session_id=session_id, superseded=False).order_by("seq"))
    return session, rows


def _guarded_write(session_id: int, summary_text: str, upto: int) -> None:
    """Decision 2's monotonic guard: advance `summary_upto` only to `upto`
    and only while the stored value is below it — a stale computation can
    never rewind a newer summary. One atomic single-row update; no
    `updated_at` touch (internal bookkeeping stays off last activity —
    1e's title-hook precedent). Message rows are never touched."""
    Session.objects.filter(pk=session_id, summary_upto__lt=upto).update(
        summary_text=summary_text, summary_upto=upto
    )


async def maybe_condense(session_id: int) -> None:
    """The hook body (callable directly in tests — 1e's direct-call leg).
    Every failure path keeps the previous summary; nothing propagates to
    any stream."""
    try:
        session, rows = await sync_to_async(_state, thread_sensitive=True)(session_id)
        if session is None or not rows:
            return
        if estimated_tokens(rows) <= CONDENSE_TRIGGER_TOKENS:
            return  # decision 1: at or below the trigger — nothing to do
        max_seq = rows[-1].seq  # rows are seq-ordered, non-superseded
        cut = max_seq - CONDENSE_KEEP_TAIL_MESSAGES
        # Decision 2's fold set: only the newly condensed region — rows at
        # or below the stored `summary_upto` are already covered by the
        # existing summary and are not re-fed.
        fold = [m for m in rows if session.summary_upto < m.seq <= cut]
        if not fold:
            return
        turns = [(m.role, m.text, m.stopped) for m in fold]
        try:
            settings = await sync_to_async(resolve_model_settings, thread_sensitive=True)()
            raw = await LLMClient(settings).chat(
                build_condense_messages(session.summary_text, turns)
            )
        except LLMError as exc:
            # Code-level only: the code, never content (0b decision 14).
            logger.info("Condensation kept the stored summary: %s", exc.default_code)
            return
        summary = raw.strip()[:SUMMARY_MAX]
        if summary == "":
            logger.info("Condensation returned empty output — previous summary kept")
            return
        upto = fold[-1].seq
        await sync_to_async(_guarded_write, thread_sensitive=True)(session_id, summary, upto)
    except Exception as exc:  # the hook never surfaces (decision 6)
        logger.error("Condensation failed", exc_info=exc)
