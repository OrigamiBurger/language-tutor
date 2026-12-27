"""Slice 1e backend: T-1e-3 + T-1e-4 (registry: title auto-generation row).

Post-terminal hook after the first retained assistant write (done/stop):
model title via 0c `chat()`, deterministic fallback on any failure
(resolution, model, empty output), guarded write so a manual rename wins
permanently (HIST-5); the errored-turn path (no assistant row) never
triggers the hook. The hook is also called directly for the
resolution-failure branch (the risk table's direct-call leg).
"""

import asyncio

import httpx
import pytest
from asgiref.sync import sync_to_async
from chat_api_helpers import clear_model, create_session, read_sse, seed_model, send_url

from llm.client import LLMClient
from sessions.models import Message, Session
from sessions.titles import maybe_generate_title

pytestmark = pytest.mark.django_db(transaction=True)


async def fetch_title(session_id: int):
    def do():
        s = Session.objects.filter(pk=session_id).first()
        return (s.title, s.title_is_manual)

    return await sync_to_async(do, thread_sensitive=True)()


async def poll_title(session_id: int, *, timeout: float = 5.0):
    """Poll with a generous timeout (the risk table's anti-flake rule)."""
    async with asyncio.timeout(timeout):
        while True:
            title, manual = await fetch_title(session_id)
            if title != "":
                return title, manual
            await asyncio.sleep(0.02)


async def test_auto_title_after_first_exchange(api_server, fake_llm, monkeypatch):
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["hola"]
    fake_llm.completion = "Ordering tacos"
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # -- first send completes → the model title within the poll window --
        sid = await create_session(client)
        _, _, events = await read_sse(
            client, "POST", send_url(sid), json_body={"text": "quiero tacos"}
        )
        assert events[-1][0] == "done"
        title, manual = await poll_title(sid)
        assert title == "Ordering tacos"
        assert manual is False  # auto-generation never sets the manual flag

        # -- a second exchange leaves it unchanged --------------------------
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "otra"})
        assert events[-1][0] == "done"
        await asyncio.sleep(0.3)
        assert await fetch_title(sid) == ("Ordering tacos", False)

        # -- rename racing the title task → manual wins (HIST-5 acceptance) -
        entered = asyncio.Event()
        release = asyncio.Event()

        async def gated_chat(self, messages):
            entered.set()
            await release.wait()
            return "Generated late"

        monkeypatch.setattr(LLMClient, "chat", gated_chat)
        sid2 = await create_session(client)
        _, _, events = await read_sse(client, "POST", send_url(sid2), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        await asyncio.wait_for(entered.wait(), 5)  # the task is mid-chat
        r = await client.patch(f"/api/sessions/{sid2}", json={"title": "Manual wins"})
        assert r.json()["title_is_manual"] is True
        release.set()
        await asyncio.sleep(0.3)  # the guarded write lands — a no-op
        assert await fetch_title(sid2) == ("Manual wins", True)


async def test_title_fallback_on_model_failure(api_server, fake_llm):
    # -- the chat path errors (malformed non-stream body) → fallback; the
    #    stream's terminal event is unaffected. ------------------------------
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["ok"]
    fake_llm.raw_body = b'{"oops"'
    user_text = "  hello   there   " + "x" * 80
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": user_text})
        assert events[-1][0] == "done"
        title, _ = await poll_title(sid)
        assert title == " ".join(user_text.split())[:60]

        # -- model unconfigured (resolution failure) → direct hook call -----
        await clear_model()
        sid_b = await create_session(client)
        fallback_src = "  fallback   text  here"

        def seed_user():
            Message.objects.create(
                session_id=sid_b, seq=1, role=Message.Role.USER, text=fallback_src
            )

        await sync_to_async(seed_user, thread_sensitive=True)()
        await maybe_generate_title(sid_b)  # resolve raises → fallback written
        assert await fetch_title(sid_b) == (" ".join(fallback_src.split())[:60], False)

        # -- the errored-turn path (no assistant row) never triggers it -----
        await seed_model(fake_llm.url)
        fake_llm.raw_body = None
        fake_llm.chunks = ["x"]
        fake_llm.done = False  # truncated → error terminal, no row
        sid_c = await create_session(client)
        _, _, events = await read_sse(client, "POST", send_url(sid_c), json_body={"text": "hola"})
        assert events[-1][0] == "error"
        attempts_after_stream = fake_llm.chat_attempts  # the stream's own request
        await asyncio.sleep(0.3)
        assert await fetch_title(sid_c) == ("", False)
        assert fake_llm.chat_attempts == attempts_after_stream  # no title call
