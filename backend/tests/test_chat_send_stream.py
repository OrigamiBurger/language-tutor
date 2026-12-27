"""Slice 1b send-stream tests: T-1b-4..T-1b-6, T-1b-10, T-1b-11.

Abort is simulated with a client-side request cancellation (read_sse
breaking mid-stream closes the connection) — the pytest-client path that
drives the same CancelledError a browser abort does (observed under
uvicorn: CancelledError in the view's generator, finally runs).
"""

import asyncio

import httpx
import pytest
from chat_api_helpers import (
    clear_model,
    create_session,
    fetch_rows,
    fetch_updated_at,
    read_sse,
    regenerate_url,
    seed_model,
    send_url,
)

from core.envelope import CLOSED_CODES

pytestmark = pytest.mark.django_db(transaction=True)

ALLOWED_CODES = CLOSED_CODES | {"model_not_configured"}


async def test_send_streams_and_persists_turn(api_server, fake_llm):
    """T-1b-4: wire order metadata → 5 deltas → done; the user row is
    committed before the first delta reaches the client; after done
    exactly one assistant row with the concatenated text, correct seqs,
    updated_at touched."""
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["alpha", " ", "beta", " ", "gamma"]
    fake_llm.chunk_delay = 0.05
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        before = await fetch_updated_at(sid)
        seen_at_first_delta: dict = {}

        async def on_event(name, data):
            if name == "delta" and not seen_at_first_delta:
                # The wire's first delta: the user row must already be
                # committed (decision 2) and no assistant row yet.
                rows = await fetch_rows(sid)
                seen_at_first_delta["user"] = sum(1 for r in rows if r["role"] == "user")
                seen_at_first_delta["assistant"] = sum(1 for r in rows if r["role"] == "assistant")

        status, headers, events = await read_sse(
            client, "POST", send_url(sid), json_body={"text": "hola"}, on_event=on_event
        )
        assert status == 200
        assert headers["content-type"].startswith("text/event-stream")
        assert [e[0] for e in events] == ["metadata"] + ["delta"] * 5 + ["done"]
        assert events[0][1] == {"model": "fake-model"}
        assert "".join(e[1]["text"] for e in events if e[0] == "delta") == "alpha beta gamma"
        assert events[-1][1] == {"finish": "complete"}
        assert seen_at_first_delta == {"user": 1, "assistant": 0}

        rows = await fetch_rows(sid)
        assert [(r["role"], r["text"], r["seq"]) for r in rows] == [
            ("user", "hola", 1),
            ("assistant", "alpha beta gamma", 2),
        ]
        assert sum(1 for r in rows if r["role"] == "assistant") == 1  # written once
        after = await fetch_updated_at(sid)
        assert after > before  # decision 9: touched on each committed write


async def test_abort_keeps_partial_stopped(api_server, fake_llm):
    """T-1b-5 (1b exit check — partial-stream persistence): client aborts
    mid-stream; the assistant row exists with exactly the deltas collected
    so far and stopped=True; no further writes; the lock is released (a
    subsequent send succeeds)."""
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["a", "b", "c", "d", "e"]
    fake_llm.chunk_delay = 0.1
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        status, _, events = await read_sse(
            client, "POST", send_url(sid), json_body={"text": "hola"}, stop_after=3
        )
        assert status == 200
        partial = "".join(e[1]["text"] for e in events if e[0] == "delta")
        assert partial == "ab"  # metadata + 2 deltas, then the client broke

        async def wait_for_assistant():
            async with asyncio.timeout(5):
                while True:
                    rows = await fetch_rows(sid)
                    if any(r["role"] == "assistant" for r in rows):
                        return rows
                    await asyncio.sleep(0.01)

        rows = await wait_for_assistant()
        assistant = next(r for r in rows if r["role"] == "assistant")
        assert assistant["stopped"] is True
        assert assistant["text"].startswith(partial)  # collected so far
        assert len(assistant["text"]) <= len("abcde")

        # No further writes after the cancellation.
        await asyncio.sleep(0.3)
        rows = await fetch_rows(sid)
        assert len(rows) == 2

        # Lock released: a subsequent send on the same session succeeds.
        fake_llm.chunk_delay = 0
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "otra"})
        assert events[-1][0] == "done"
        rows = await fetch_rows(sid)
        assert len(rows) == 4
        assert rows[-1]["text"] == "abcde"
        assert rows[-1]["stopped"] is False


async def test_model_error_writes_no_row_and_regenerate_retries(api_server, fake_llm):
    """T-1b-6: the fake server dies after 1 delta (EOF without [DONE]) →
    terminal error event, no assistant row; Regenerate retries the same
    user row, writing the answer at the next seq with nothing else
    changed."""
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["x"]
    fake_llm.done = False  # truncated stream → ModelError (never retried post-delta)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        status, _, events = await read_sse(
            client, "POST", send_url(sid), json_body={"text": "hola"}
        )
        assert status == 200
        assert [e[0] for e in events] == ["metadata", "delta", "error"]
        assert events[-1][1]["code"] == "model_error"
        assert events[-1][1]["message"]  # user-safe detail
        rows = await fetch_rows(sid)
        assert [(r["role"], r["text"]) for r in rows] == [("user", "hola")]  # no row on error

        # Regenerate is the retry path (decision 3's user-last case).
        fake_llm.done = True
        fake_llm.chunks = ["retry-ok"]
        _, _, events = await read_sse(client, "POST", regenerate_url(sid))
        assert events[-1][0] == "done"
        rows = await fetch_rows(sid)
        assert [(r["role"], r["text"], r["seq"]) for r in rows] == [
            ("user", "hola", 1),
            ("assistant", "retry-ok", 2),
        ]
        assert rows[0]["stopped"] is False  # user row untouched


async def test_pre_stream_errors(api_server, fake_llm):
    """T-1b-10: missing session → 404 (send/regenerate/edit); bad text →
    400 with details.field and nothing written; second send while
    streaming → 409 conflict; unconfigured settings → 409
    model_not_configured; every code inside the accepted closed set."""
    codes: set[str] = set()
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # Missing session on all three streaming endpoints.
        for url, body in [
            ("/api/sessions/999999/messages", {"text": "hi"}),
            ("/api/sessions/999999/regenerate", None),
            ("/api/sessions/999999/messages/1/edit", {"text": "hi"}),
        ]:
            response = await client.post(url, json=body)
            assert response.status_code == 404
            codes.add(response.json()["error"]["code"])

        # Bad text: whitespace-only and 32,001 chars → 400, nothing written.
        sid = await create_session(client)
        for bad in ["   ", "x" * 32_001]:
            response = await client.post(send_url(sid), json={"text": bad})
            assert response.status_code == 400
            payload = response.json()["error"]
            assert payload["code"] == "validation"
            assert payload["details"]["field"] == "text"
            codes.add(payload["code"])
        assert await fetch_rows(sid) == []

        # Unconfigured settings → 409 model_not_configured, no rows written.
        await clear_model()
        response = await client.post(send_url(sid), json={"text": "hola"})
        assert response.status_code == 409
        payload = response.json()["error"]
        assert payload["code"] == "model_not_configured"
        assert "field" in payload["details"]
        codes.add(payload["code"])
        assert await fetch_rows(sid) == []

        # Second send while a stream is in flight → 409 conflict, before
        # any write; the in-flight stream is untouched.
        await seed_model(fake_llm.url)
        fake_llm.chunks = ["a", "b"]
        fake_llm.chunk_delay = 0.2
        started = asyncio.Event()

        async def on_metadata(name, data):
            if name == "metadata":
                started.set()

        task = asyncio.create_task(
            read_sse(
                client, "POST", send_url(sid), json_body={"text": "hola"}, on_event=on_metadata
            )
        )
        async with asyncio.timeout(5):
            while not started.is_set():
                await asyncio.sleep(0.01)
        response = await client.post(send_url(sid), json={"text": "segundo"})
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "conflict"
        codes.add("conflict")
        status, _, events = await task
        assert status == 200
        assert events[-1][0] == "done"  # the in-flight stream completed untouched
        assert [r["text"] for r in await fetch_rows(sid) if r["role"] == "user"] == ["hola"]

    assert codes <= ALLOWED_CODES


async def test_zero_delta_completion_and_terminal_once(api_server, fake_llm):
    """T-1b-11: zero deltas is valid (metadata → done; assistant row ""
    with stopped=False); an abort racing the terminal write produces
    exactly one assistant row whichever path wins; the lock is released
    after each terminal path (the follow-up send completes)."""
    await seed_model(fake_llm.url)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # Zero-delta completion.
        fake_llm.chunks = []
        sid = await create_session(client)
        status, headers, events = await read_sse(
            client, "POST", send_url(sid), json_body={"text": "hola"}
        )
        assert status == 200
        assert headers["content-type"].startswith("text/event-stream")
        assert [e[0] for e in events] == ["metadata", "done"]  # exactly one terminal
        rows = await fetch_rows(sid)
        assert [(r["role"], r["text"], r["stopped"]) for r in rows] == [
            ("user", "hola", False),
            ("assistant", "", False),
        ]

        # Abort racing the terminal write: exactly one assistant row.
        fake_llm.chunks = ["x"]
        fake_llm.chunk_delay = 0.05
        sid2 = await create_session(client)
        await read_sse(client, "POST", send_url(sid2), json_body={"text": "otra"}, stop_after=1)
        async with asyncio.timeout(5):
            while True:
                rows = await fetch_rows(sid2)
                if any(r["role"] == "assistant" for r in rows):
                    break
                await asyncio.sleep(0.01)
        assistants = [r for r in rows if r["role"] == "assistant"]
        assert len(assistants) == 1  # written exactly once, whichever path won
        assert assistants[0]["text"] in ("", "x")  # the collected partial

        # Lock released after the terminal path: a follow-up send completes.
        fake_llm.chunk_delay = 0
        _, _, events = await read_sse(client, "POST", send_url(sid2), json_body={"text": "mas"})
        assert events[-1][0] == "done"
        rows = await fetch_rows(sid2)
        assert len([r for r in rows if r["role"] == "assistant"]) == 2
        assert rows[-1]["text"] == "x"
        assert rows[-1]["stopped"] is False
