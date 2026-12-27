"""Session/message API (slice 1b): create/list/detail, send/regenerate/edit
over 0f's SSE event schema, stop-with-partial, and version storage.

Plain async Django views, not DRF: DRF 3.18's APIView.dispatch is
sync-only and these handlers must await (0c's async client; the ORM
offload rule — 0c decision 17). 0b's envelope is honored via
core.envelope directly — the same helper the catch-all uses; codes stay
inside 0b's closed set plus 0c's model_not_configured.

Write order (1a decision 2, implemented here): the user row commits
pre-stream (before the first byte); the assistant row is written exactly
once — at done, or at abort with the collected partial and stopped=True;
an errored turn writes no assistant row (G-8 honesty). The per-session
lock (decision 5) is acquired in the view and released in the generator's
finally on every terminal path incl. abort.
"""

import asyncio
import json
import logging

from asgiref.sync import sync_to_async
from django.db import IntegrityError, OperationalError
from django.http import JsonResponse, StreamingHttpResponse

from core.envelope import MESSAGES, error_response
from llm.client import LLMClient
from llm.errors import LLMError
from llm.settings import resolve_model_settings

from . import condensation, services, titles
from .models import Message, Session

logger = logging.getLogger("sessions.api")

# Decision 11 bounds (tunable constants, 0f decision 7's precedent).
MAX_TEXT = 32_000
MAX_TAGS = 20
TAG_MAX = 80  # 1a's Tag.name bound

_MODES = frozenset(Session.Mode.values)
_LANGUAGES = frozenset(Session.Language.values)
_DEPTHS = frozenset(Session.Depth.values)  # 1c decision 6


# -- request helpers -------------------------------------------------------------


def _json_body(request):
    if not request.body:
        return {}  # create's body is all-optional; empty == no overrides
    try:
        data = json.loads(request.body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _invalid(field):
    return error_response("validation", 400, details={"field": field})


def _valid_text(body):
    """Decision 11: text is a string, 1-32,000 chars after strip,
    whitespace-only rejected. Returns the stripped text (what gets stored)
    or None."""
    text = body.get("text")
    if not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped or len(stripped) > MAX_TEXT:
        return None
    return stripped


# -- SSE framing (0f decision 2, verbatim) ---------------------------------------


def _sse(event, data):
    """`event:`/`data:` lines, one JSON line (ensure_ascii — newlines/UTF-8
    escaped), blank line between events."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


def _sse_response(gen):
    response = StreamingHttpResponse(gen, content_type="text/event-stream")
    response["Cache-Control"] = "no-store"
    response["X-Accel-Buffering"] = "no"
    return response


# -- error mapping -----------------------------------------------------------------


def _llm_error_response(exc):
    """Pre-stream LLMError → 0b envelope with 0c's code/status/details
    (the default_code pass-through 0c's amendment established, rendered
    here because these views sit outside DRF's handler)."""
    return error_response(exc.default_code, exc.status_code, str(exc.detail), exc.details)


def _error_inner(exc):
    """Post-header model failure → 0b's inner object verbatim (0f)."""
    return {"code": exc.default_code, "message": str(exc.detail), "details": exc.details}


def _disk_full(exc) -> bool:
    """SQLite reports lock timeouts and disk-full as OperationalError, so
    the message is the only discriminator (0b's codes; no test pins the
    mapping — the slice doc's coverage note)."""
    return isinstance(exc, OSError) or "full" in str(exc).lower()


def _db_error_response(exc):
    """Pre-stream write failure (failure modes table): disk full → 507
    storage_full (0b's code, first emitter); otherwise → 503
    db_unavailable."""
    if _disk_full(exc):
        return error_response("storage_full", 507)
    return error_response("db_unavailable", 503)


def _write_error_event(exc):
    """Post-header assistant-write failure: disk full → storage_full;
    anything else (incl. the decision 6 seq backstop) → internal — the
    server log holds it, never the response (0b decision 15)."""
    if _disk_full(exc):
        return {"code": "storage_full", "message": MESSAGES["storage_full"], "details": {}}
    logger.error("Assistant-row write failed", exc_info=exc)
    return {"code": "internal", "message": MESSAGES["internal"], "details": {}}


# -- streaming generator (the one for send/regenerate/edit) ------------------------


async def _stream(session_id, context, settings, lock):
    """metadata → delta* → exactly one terminal (done/error). The assistant
    row is written exactly once — the done path or the abort path, guarded
    by `written`; an errored turn writes no row (G-8 honesty), and a
    cancellation racing an error/failed-write terminal writes none either
    (`terminal`). The lock is released on every terminal path incl. abort
    (finally — a Stop can never wedge the session)."""
    written = False
    terminal = False
    client = LLMClient(settings)
    try:
        yield _sse("metadata", {"model": settings.model})
        collected: list[str] = []
        try:
            async for delta in client.stream_chat(context):
                collected.append(delta)
                yield _sse("delta", {"text": delta})
        except LLMError as exc:
            # Model failure post-header: terminal error event, no row
            # (partial deltas already streamed are not persisted — the
            # turn failed).
            terminal = True
            yield _sse("error", _error_inner(exc))
            return
        try:
            await sync_to_async(services.write_assistant_row, thread_sensitive=True)(
                session_id, "".join(collected), stopped=False
            )
        except (IntegrityError, OperationalError, OSError) as exc:
            terminal = True
            yield _sse("error", _write_error_event(exc))
            return
        written = True
        yield _sse("done", {"finish": "complete"})
        # 1e's title hook: post-terminal (scheduled after the terminal
        # event is yielded; never awaited here — PERF-2). 1f's condensation
        # check attaches at the same points (registry: condensation rule).
        titles.schedule_title_generation(session_id)
        condensation.schedule_condensation(session_id)
    except (asyncio.CancelledError, GeneratorExit):
        # Client abort (observed under uvicorn: CancelledError at the
        # yield): persist the collected partial, labeled (G-3). Awaiting
        # inside the handler is legal under both cancellation and aclose.
        if not written and not terminal:
            try:
                await sync_to_async(services.write_assistant_row, thread_sensitive=True)(
                    session_id, "".join(collected), stopped=True
                )
                # The stop path retains a row too — the hook fires there
                # as well (registry: done/stop write points).
                titles.schedule_title_generation(session_id)
                condensation.schedule_condensation(session_id)
            except Exception:
                logger.error("Partial-row write failed during abort", exc_info=True)
        raise
    finally:
        lock.release()


# -- pre-stream plumbing shared by the three SSE endpoints --------------------------


async def _pre_stream(session_id):
    """Take decision 5's lock + resolve settings. Returns
    (lock, settings, None) or (None, None, error response). The caller
    holds the lock on success and must hand it to _stream."""
    lock = services.session_lock(session_id)
    if lock.locked():
        return None, None, error_response("conflict", 409)
    await lock.acquire()
    try:
        settings = await sync_to_async(resolve_model_settings, thread_sensitive=True)()
    except LLMError as exc:
        lock.release()
        return None, None, _llm_error_response(exc)
    return lock, settings, None


# -- views ---------------------------------------------------------------------------


async def sessions_view(request):
    """GET /api/sessions (list; 1e's additive `q`/`mode`/`target_language`
    params — validation 400 `validation` with details.field, empty/whitespace
    `q` ignored, > 200 chars rejected) / POST /api/sessions (create)."""
    if request.method == "GET":
        q = request.GET.get("q", "").strip()
        if len(q) > 200:
            return _invalid("q")
        mode = request.GET.get("mode", "")
        if mode and mode not in _MODES:
            return _invalid("mode")
        target_language = request.GET.get("target_language", "")
        if target_language and target_language not in _LANGUAGES:
            return _invalid("target_language")
        payload = await sync_to_async(services.list_sessions_worker, thread_sensitive=True)(
            q=q, mode=mode, target_language=target_language
        )
        return JsonResponse(payload, safe=False)
    if request.method != "POST":
        return error_response("method_not_allowed", 405)
    body = _json_body(request)
    if body is None:
        return _invalid("body")
    mode = body.get("mode", "chat")
    if not isinstance(mode, str) or mode not in _MODES:
        return _invalid("mode")
    target_language = body.get("target_language")
    if target_language is not None and (
        not isinstance(target_language, str) or target_language not in _LANGUAGES
    ):
        return _invalid("target_language")
    learning_stance = body.get("learning_stance", True)
    if not isinstance(learning_stance, bool):
        return _invalid("learning_stance")
    tags = body.get("tags", [])
    if not isinstance(tags, list) or len(tags) > MAX_TAGS:
        return _invalid("tags")
    for name in tags:
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= TAG_MAX:
            return _invalid("tags")
    depth = body.get("depth", "standard")  # 1c decision 6
    if not isinstance(depth, str) or depth not in _DEPTHS:
        return _invalid("depth")
    payload = await sync_to_async(services.create_session_worker, thread_sensitive=True)(
        mode=mode,
        target_language=target_language,
        learning_stance=learning_stance,
        tags=tags,
        depth=depth,
    )
    return JsonResponse(payload, status=201)


async def session_detail(request, session_id):
    """GET /api/sessions/{id}: session object + non-superseded messages in
    seq order (decision 8). PATCH: 1c decision 6's `depth` plus 1e's
    management fields (`title`/`pinned`/`tags`) on the same path — at least
    one field required; allowed during a stream (management touches no
    message rows); the response is the full session object."""
    if request.method == "PATCH":
        body = _json_body(request)
        if body is None:
            return _invalid("body")
        fields: dict = {}
        if "depth" in body:
            depth = body["depth"]
            if not isinstance(depth, str) or depth not in _DEPTHS:
                return _invalid("depth")
            fields["depth"] = depth
        if "title" in body:
            title = body["title"]
            if not isinstance(title, str):
                return _invalid("title")
            title = title.strip()
            if not 1 <= len(title) <= 200:
                return _invalid("title")
            fields["title"] = title
        if "pinned" in body:
            pinned = body["pinned"]
            if not isinstance(pinned, bool):
                return _invalid("pinned")
            fields["pinned"] = pinned
        if "tags" in body:
            tags = body["tags"]
            if not isinstance(tags, list) or len(tags) > MAX_TAGS:
                return _invalid("tags")
            for name in tags:
                if not isinstance(name, str) or not 1 <= len(name.strip()) <= TAG_MAX:
                    return _invalid("tags")
            fields["tags"] = tags
        if not fields:
            return _invalid("body")  # at least one field required (1e decision 2)
        payload = await sync_to_async(services.patch_session_worker, thread_sensitive=True)(
            session_id, fields
        )
        if payload is None:
            return error_response("not_found", 404)
        return JsonResponse(payload)
    if request.method != "GET":
        return error_response("method_not_allowed", 405)
    payload = await sync_to_async(services.detail_worker, thread_sensitive=True)(session_id)
    if payload is None:
        return error_response("not_found", 404)
    return JsonResponse(payload)


async def message_by_id(request, message_id):
    """GET /api/messages/{id}: one message by id, any version including
    superseded (decision 8) + session_id."""
    if request.method != "GET":
        return error_response("method_not_allowed", 405)
    payload = await sync_to_async(services.message_by_id_worker, thread_sensitive=True)(message_id)
    if payload is None:
        return error_response("not_found", 404)
    return JsonResponse(payload)


async def send_message(request, session_id):
    """POST /api/sessions/{id}/messages — send over SSE (decision 2's
    order). Pre-stream: 404 → 400 → 409 conflict → 409 model_not_configured;
    then the user row commits before the first byte."""
    if request.method != "POST":
        return error_response("method_not_allowed", 405)
    exists = await sync_to_async(services.session_exists, thread_sensitive=True)(session_id)
    if not exists:
        return error_response("not_found", 404)
    body = _json_body(request)
    if body is None:
        return _invalid("body")
    text = _valid_text(body)
    if text is None:
        return _invalid("text")
    lock, settings, err = await _pre_stream(session_id)
    if err is not None:
        return err
    try:
        await sync_to_async(services.write_user_row, thread_sensitive=True)(session_id, text)
        context = await sync_to_async(services.context_for_session, thread_sensitive=True)(
            session_id
        )
    except IntegrityError:
        # Decision 6's backstop: unreachable under the lock — loud, never
        # silent corruption.
        lock.release()
        return error_response("conflict", 409)
    except (OperationalError, OSError) as exc:
        lock.release()
        return _db_error_response(exc)
    return _sse_response(_stream(session_id, context, settings, lock))


async def regenerate(request, session_id):
    """POST /api/sessions/{id}/regenerate — session-level, targets the last
    turn (decision 3): assistant last → supersede it; user last → retry
    (no rows change); empty session → 409."""
    if request.method != "POST":
        return error_response("method_not_allowed", 405)
    exists = await sync_to_async(services.session_exists, thread_sensitive=True)(session_id)
    if not exists:
        return error_response("not_found", 404)
    last = await sync_to_async(services.last_visible_row, thread_sensitive=True)(session_id)
    if last is None:
        return error_response("conflict", 409)
    lock, settings, err = await _pre_stream(session_id)
    if err is not None:
        return err
    try:
        if last.role == Message.Role.ASSISTANT:
            await sync_to_async(services.supersede_row, thread_sensitive=True)(last.id, session_id)
        context = await sync_to_async(services.context_for_session, thread_sensitive=True)(
            session_id
        )
    except (OperationalError, OSError) as exc:
        lock.release()
        return _db_error_response(exc)
    return _sse_response(_stream(session_id, context, settings, lock))


async def edit_message(request, session_id, message_id):
    """POST /api/sessions/{id}/messages/{mid}/edit — edit-and-resend with
    truncation (decision 4, completing 1a decision 4): one atomic
    transaction first, then stream with decision 2's write order."""
    if request.method != "POST":
        return error_response("method_not_allowed", 405)
    exists = await sync_to_async(services.session_exists, thread_sensitive=True)(session_id)
    if not exists:
        return error_response("not_found", 404)
    try:
        target = await sync_to_async(services.edit_target, thread_sensitive=True)(
            session_id, message_id
        )
    except services.TargetNotFound:
        return error_response("not_found", 404)
    except services.BadTarget:
        return error_response("conflict", 409)
    body = _json_body(request)
    if body is None:
        return _invalid("body")
    text = _valid_text(body)
    if text is None:
        return _invalid("text")
    lock, settings, err = await _pre_stream(session_id)
    if err is not None:
        return err
    try:
        await sync_to_async(services.edit_prep, thread_sensitive=True)(session_id, target.id, text)
        context = await sync_to_async(services.context_for_session, thread_sensitive=True)(
            session_id
        )
    except services.BadTarget:
        # Target changed under the lock (impossible single-user) — loud.
        lock.release()
        return error_response("conflict", 409)
    except IntegrityError:
        lock.release()
        return error_response("conflict", 409)
    except (OperationalError, OSError) as exc:
        lock.release()
        return _db_error_response(exc)
    return _sse_response(_stream(session_id, context, settings, lock))
