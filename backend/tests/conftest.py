"""Shared fixtures (0c decision 13): a tiny stdlib ASGI fake OpenAI-compatible
server under uvicorn on 127.0.0.1:0 — real HTTP, real SSE bytes, real
timeouts, real connection-close-on-cancel (which a mocked transport would
not exercise). No new dev dependency: uvicorn is already pinned by 0b.

The fixture yields a mutable FakeLLM: tests set the knobs, the server reads
them; every request is recorded (path, headers, body) for assertions.
"""

import asyncio
import contextlib
import json
import socket
import sqlite3

import pytest
import uvicorn


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _sse_delta(text: str) -> str:
    return (
        "data: "
        + json.dumps({"choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]})
        + "\n\n"
    )


class FakeLLM:
    """Behavior knobs + recorded requests for the fake server."""

    def __init__(self):
        self.url = ""
        self.requests = []  # {"path", "headers", "body"}
        # Chat behavior.
        self.chunks = ["ok"]
        self.raw_lines = None  # raw wire strings, one per HTTP chunk (if set)
        self.chunk_delay = 0.0
        self.status = 200
        self.response_headers = {}
        self.content_type = "text/event-stream"
        self.fail_first_n = 0  # first N chat requests fail with fail_status
        self.fail_status = 503
        self.mid_error = False  # data: {"error": ...} after the chunks
        self.bad_json = False  # first data line is corrupt
        self.done = True  # send [DONE] at the end (False → truncated EOF)
        self.stall_seconds = 0.0  # send headers, then stall (idle-timeout leg)
        # Non-stream behavior.
        self.completion = "hello"
        self.raw_body = None  # bytes/str sent verbatim (malformed leg)
        # /v1/models behavior.
        self.models_status = 200
        self.models_body = {"data": [{"id": "fake-model"}]}
        self.models_raw = None  # bytes/str sent verbatim (bad_response leg)
        # Disconnect observation (T-0c-2, best-effort per the risk table).
        self.watch_disconnect = False
        self.disconnect_after = 0
        self.disconnect_timeout = 2.0
        self.disconnects = 0
        self.server_finished = False

    @property
    def chat_attempts(self) -> int:
        return sum(1 for r in self.requests if r["path"] == "/v1/chat/completions")

    def reset(self):
        self.requests = []
        self.disconnects = 0
        self.server_finished = False


async def _start(send, status, headers):
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(k.lower().encode(), str(v).encode()) for k, v in headers.items()],
        }
    )


async def _end(send):
    # Client already gone (disconnect observation).
    with contextlib.suppress(ConnectionError, RuntimeError):
        await send({"type": "http.response.body", "body": b"", "more_body": False})


async def _respond(send, status, headers, chunks):
    await _start(send, status, headers)
    for chunk in chunks:
        await send({"type": "http.response.body", "body": chunk, "more_body": True})
    await _end(send)


async def _handle_models(fake, send):
    if fake.models_status != 200:
        await _respond(
            send,
            fake.models_status,
            {"content-type": "application/json"},
            [b'{"error": {"message": "fake"}}'],
        )
        return
    payload = fake.models_raw
    if payload is None:
        payload = json.dumps(fake.models_body).encode()
    elif isinstance(payload, str):
        payload = payload.encode()
    await _respond(send, 200, {"content-type": "application/json"}, [payload])


async def _handle_chat(fake, send, receive, body):
    if fake.chat_attempts >= 1 and fake.chat_attempts <= fake.fail_first_n:
        await _respond(
            send,
            fake.fail_status,
            {"content-type": "application/json", **fake.response_headers},
            [b'{"error": {"message": "fake failure"}}'],
        )
        return
    if fake.status != 200:
        await _respond(
            send,
            fake.status,
            {"content-type": "application/json", **fake.response_headers},
            [b'{"error": {"message": "fake failure"}}'],
        )
        return

    # Non-streaming completion.
    if body.get("stream") is False:
        if fake.raw_body is not None:
            payload = fake.raw_body if isinstance(fake.raw_body, bytes) else fake.raw_body.encode()
        else:
            payload = json.dumps({"choices": [{"message": {"content": fake.completion}}]}).encode()
        await _respond(send, 200, {"content-type": "application/json"}, [payload])
        return

    # Idle-timeout leg: headers first, then a long stall.
    if fake.stall_seconds:
        await _start(send, 200, {"content-type": fake.content_type, **fake.response_headers})
        await asyncio.sleep(fake.stall_seconds)
        await _end(send)
        return

    wire = fake.raw_lines
    if wire is None:
        wire = []
        if fake.bad_json:
            wire.append("data: {oops}")
        wire.extend(_sse_delta(text) for text in fake.chunks)
        if fake.mid_error:
            wire.append('data: {"error": {"message": "boom"}}')
        if fake.done:
            wire.append("data: [DONE]")

    await _start(send, 200, {"content-type": fake.content_type, **fake.response_headers})
    for i, line in enumerate(wire):
        if fake.watch_disconnect and i == fake.disconnect_after:
            # Observe the client disconnect (bounded, best-effort).
            try:
                while True:
                    msg = await asyncio.wait_for(receive(), timeout=fake.disconnect_timeout)
                    if msg.get("type") == "http.disconnect":
                        fake.disconnects += 1
                        break
            except (TimeoutError, ConnectionError, RuntimeError):
                pass
            break
        try:
            await send({"type": "http.response.body", "body": line.encode(), "more_body": True})
        except (ConnectionError, RuntimeError):
            break
        if fake.chunk_delay:
            await asyncio.sleep(fake.chunk_delay)
    fake.server_finished = True
    await _end(send)


@pytest.fixture
async def fake_llm():
    fake = FakeLLM()

    async def app(scope, receive, send):
        body = b""
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body", False):
                break
        headers = {k.decode(): v.decode() for k, v in scope.get("headers", [])}
        fake.requests.append(
            {"path": scope["path"], "headers": headers, "body": json.loads(body) if body else None}
        )
        if scope["path"] == "/v1/models":
            await _handle_models(fake, send)
        elif scope["path"] == "/v1/chat/completions":
            await _handle_chat(fake, send, receive, json.loads(body) if body else {})
        else:
            await _respond(send, 404, {"content-type": "application/json"}, [b"{}"])

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    async with asyncio.timeout(10):
        while not server.started:
            await asyncio.sleep(0.01)
    fake.url = f"http://127.0.0.1:{port}"
    try:
        yield fake
    finally:
        server.should_exit = True
        await task


@pytest.fixture
async def api_server():
    """The Django app itself under uvicorn on 127.0.0.1:0 (same pattern as
    fake_llm): real routing, real ASGI stack, real SSE bytes, and real
    client-abort semantics (observed: CancelledError in the view's
    generator, finally runs, awaits inside complete). Yields the base URL.
    Slice 1b's endpoint tests."""
    from config.asgi import application

    port = _free_port()
    config = uvicorn.Config(
        application, host="127.0.0.1", port=port, log_level="warning", lifespan="off"
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    async with asyncio.timeout(10):
        while not server.started:
            await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task


@pytest.fixture(scope="session")
def memory_db_keepalive(django_db_setup):
    """Hold pytest-django's shared-cache in-memory test DB open all session.

    The SQLite test DB (`file:memorydb_default?mode=memory&cache=shared`) is
    destroyed when its last connection closes, and pytest-django's
    session-scoped `django_db_setup` never recreates it. `file_db` closes
    Django's connection (to repoint it at the tmp file DB); the restart
    tests close it again to simulate restarts. Without a keepalive those
    closes destroy the session test DB for every later test — observed as
    T-1a-10 failing with "no such table" in the first combined run (it runs
    last; the in-memory DB was already gone). Lifted from
    test_session_models.py into conftest by 2b (shared with T-2b-9).
    """
    from django.conf import settings

    name = settings.DATABASES["default"]["NAME"]
    keep = sqlite3.connect(name, uri=True) if name.startswith("file:") else None
    yield keep
    if keep is not None:
        keep.close()


@pytest.fixture
def file_db(settings, tmp_path, memory_db_keepalive):
    """A file-backed temp DB for restart-persistence tests (slice doc, Tests).

    The settings fixture tracks attribute assignment, not item mutation, so
    NAME is restored by hand on teardown. `transaction=True` on the tests
    keeps Django in autocommit — no implicit atomic wrapper to interfere
    with close/reopen (T-1a-2 needs per-row commits visible to a second
    connection). Lifted from test_session_models.py into conftest by 2b.
    """
    from django.core.management import call_command
    from django.db import connection

    db = settings.DATABASES["default"]
    old_name = db["NAME"]
    db_path = tmp_path / "tutor-restart.sqlite3"
    db["NAME"] = str(db_path)
    connection.close()
    call_command("migrate", verbosity=0, interactive=False)
    try:
        yield db_path
    finally:
        connection.close()
        db["NAME"] = old_name
