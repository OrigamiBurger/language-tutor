"""Shared helpers for slice 1b's endpoint tests.

DB discipline: the views' ORM runs on asgiref's thread-sensitive worker
thread (0c decision 17), i.e. a different connection than the test's — so
these tests use `django_db(transaction=True)` (0c's pattern: committed
data is visible across connections) and every ORM access here is
offloaded with sync_to_async (Django's async_unsafe check fires on direct
sync ORM inside a running loop).
"""

import json

import httpx
from asgiref.sync import sync_to_async

from core.models import AppSettings
from sessions.models import Message, Session


async def seed_model(base_url: str, model: str = "fake-model") -> None:
    """Point the settings `model` group at the fake server (0e persists
    this group in production; tests seed it directly — 0c's test
    pattern)."""

    def do():
        row = AppSettings.load()
        row.model = {
            "base_url": base_url,
            "api_key": None,
            "model": model,
            "temperature": "balanced",
        }
        row.save_singleton()

    await sync_to_async(do, thread_sensitive=True)()


async def clear_model() -> None:
    """Empty the `model` group → resolve raises ModelNotConfigured."""

    def do():
        row = AppSettings.load()
        row.model = {}
        row.save_singleton()

    await sync_to_async(do, thread_sensitive=True)()


async def create_session(client: httpx.AsyncClient, **body) -> int:
    response = await client.post("/api/sessions", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def send_url(session_id: int) -> str:
    return f"/api/sessions/{session_id}/messages"


def regenerate_url(session_id: int) -> str:
    return f"/api/sessions/{session_id}/regenerate"


def edit_url(session_id: int, message_id: int) -> str:
    return f"/api/sessions/{session_id}/messages/{message_id}/edit"


async def read_sse(client, method, url, *, json_body=None, stop_after=None, on_event=None):
    """Consume an SSE response → (status, headers, events); events are
    (event-name, data) pairs. Breaks at a terminal event or after
    stop_after events — breaking mid-stream closes the connection, which
    is the browser-abort path (observed: CancelledError server-side).
    on_event is an async callable invoked per event (ordering checks)."""
    events = []
    async with client.stream(method, url, json=json_body) as response:
        name = None
        async for line in response.aiter_lines():
            if line.startswith("event: "):
                name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
                events.append((name, data))
                if on_event is not None:
                    await on_event(name, data)
                if name in ("done", "error"):
                    break
                if stop_after is not None and len(events) >= stop_after:
                    break
    return response.status_code, dict(response.headers), events


async def fetch_rows(session_id: int) -> list[dict]:
    """The session's message rows in seq order (superseded included)."""

    def do():
        return [
            {
                "id": m.id,
                "seq": m.seq,
                "role": m.role,
                "text": m.text,
                "stopped": m.stopped,
                "superseded": m.superseded,
            }
            for m in Message.objects.filter(session_id=session_id).order_by("seq")
        ]

    return await sync_to_async(do, thread_sensitive=True)()


async def fetch_message(message_id: int) -> dict | None:
    def do():
        m = Message.objects.filter(pk=message_id).first()
        if m is None:
            return None
        return {
            "id": m.id,
            "seq": m.seq,
            "role": m.role,
            "text": m.text,
            "stopped": m.stopped,
            "superseded": m.superseded,
            "session_id": m.session_id,
        }

    return await sync_to_async(do, thread_sensitive=True)()


async def fetch_updated_at(session_id: int):
    def do():
        row = Session.objects.filter(pk=session_id).first()
        return row.updated_at if row else None

    return await sync_to_async(do, thread_sensitive=True)()


async def tag_count(name: str) -> int:
    from sessions.models import Tag

    def do():
        return Tag.objects.filter(name=name).count()

    return await sync_to_async(do, thread_sensitive=True)()


async def set_profile_language(language: str) -> None:
    from learners.models import LearnerProfile

    def do():
        profile = LearnerProfile.load()
        profile.active_target_language = language
        profile.save_singleton()

    await sync_to_async(do, thread_sensitive=True)()


def chat_bodies(fake) -> list:
    """The `messages` bodies of the fake server's streaming chat requests, in
    order (context assertions). 1e's title hook adds non-streaming `chat()`
    requests to the same path — they are not turn context, so they are
    excluded (the stream flag is the discriminator: turns stream, titles
    don't)."""
    return [
        r["body"]["messages"]
        for r in fake.requests
        if r["path"] == "/v1/chat/completions" and r["body"].get("stream") is True
    ]
