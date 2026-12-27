"""Title auto-generation (slice 1e): the post-terminal hook on 1b's
assistant-write points (registry: title auto-generation rule). Scheduled
after the SSE terminal event is yielded and never awaited by a stream path,
so stream latency is untouched by construction (PERF-2). Guarded by state
(`title == ""` and not manual), so a task that dies re-triggers on the next
retained assistant write; the persisted write is guarded
(`title_is_manual=False` filter), so a rename racing the task wins
permanently (HIST-5). On any failure — resolution, model, empty output —
the deterministic fallback (first user message, stripped, whitespace-
collapsed, 60-char truncation) is written; failures are silent to the
stream (already terminal) and logged at code level only (0b decision 14 —
never learner content in logs)."""

import asyncio
import logging

from asgiref.sync import sync_to_async

from llm.client import LLMClient
from llm.errors import LLMError
from llm.settings import resolve_model_settings
from prompts.titles import build_title_messages

from .models import Message, Session

logger = logging.getLogger("sessions.titles")

# 1a's title column bound; the fallback's truncation (decision 3).
TITLE_MAX = 200
FALLBACK_MAX = 60

# Fire-and-forget tasks: asyncio keeps only weak references, so the set
# holds each task until done (the done callback discards it).
_tasks: set[asyncio.Task] = set()


def schedule_title_generation(session_id: int) -> None:
    """Attach the hook at a retained assistant write (the done/stop paths).
    Schedules only — never blocks the stream."""
    task = asyncio.create_task(maybe_generate_title(session_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def _state(session_id: int):
    """The state guard's inputs in one read: the session row + the first
    retained user and assistant texts (non-superseded, seq order)."""
    session = Session.objects.filter(pk=session_id).first()
    if session is None:
        return None, "", ""
    user_row = (
        Message.objects.filter(session_id=session_id, superseded=False, role=Message.Role.USER)
        .order_by("seq")
        .first()
    )
    assistant_row = (
        Message.objects.filter(session_id=session_id, superseded=False, role=Message.Role.ASSISTANT)
        .order_by("seq")
        .first()
    )
    return session, user_row.text if user_row else "", assistant_row.text if assistant_row else ""


def fallback_title(user_text: str) -> str:
    """Decision 3's deterministic fallback: stripped, whitespace-collapsed,
    truncated to 60 chars."""
    return " ".join(user_text.split())[:FALLBACK_MAX]


def _guarded_write(session_id: int, title: str) -> None:
    """The rename race pins at the write: only while not manual. No
    updated_at touch — last activity stays learner-driven (1a decision 9)."""
    Session.objects.filter(pk=session_id, title_is_manual=False).update(title=title)


async def maybe_generate_title(session_id: int) -> None:
    """The hook body (callable directly in tests — the risk table's
    direct-call leg). Every failure path lands on the fallback or on a
    silent skip; nothing propagates to any stream."""
    try:
        session, user_text, assistant_text = await sync_to_async(_state, thread_sensitive=True)(
            session_id
        )
        if session is None or session.title != "" or session.title_is_manual:
            return  # state guard: already titled or manual — nothing to do
        title = ""
        try:
            settings = await sync_to_async(resolve_model_settings, thread_sensitive=True)()
            raw = await LLMClient(settings).chat(build_title_messages(user_text, assistant_text))
            title = raw.strip()[:TITLE_MAX]
        except LLMError as exc:
            # Code-level only: the code, never content (0b decision 14).
            logger.info("Title generation fell back: %s", exc.default_code)
        if title == "":
            title = fallback_title(user_text)
        if title == "":
            return  # no user text at all — unreachable on the stream paths
        await sync_to_async(_guarded_write, thread_sensitive=True)(session_id, title)
    except Exception as exc:  # the hook never surfaces (decision 3)
        logger.error("Title generation failed", exc_info=exc)
