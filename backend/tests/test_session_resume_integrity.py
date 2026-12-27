"""Slice 1e backend: T-1e-5 (HIST-4 read path; G-6 echo).

Crash shape: turns committed via the fake server, then a fourth turn's
user row committed with the assistant row absent (1a decision 2's write
order — a killed process leaves exactly the committed rows; 1b's
client-abort path persists a labeled partial — T-1b-5 — so the no-row
shape is constructed at the write layer, a recorded deviation). Connection
closed and reopened: the list shows the session; detail returns all
committed rows in seq order — the transcript is intact up to the last
completed turn.
"""

import asyncio

import httpx
import pytest
from asgiref.sync import sync_to_async
from chat_api_helpers import create_session, read_sse, seed_model, send_url

from sessions.models import Message

pytestmark = pytest.mark.django_db(transaction=True)


async def test_resume_after_crash_shows_committed_turns(api_server, fake_llm):
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["ok"]
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        for i in range(3):
            _, _, events = await read_sse(
                client, "POST", send_url(sid), json_body={"text": f"q{i}"}
            )
            assert events[-1][0] == "done"
        await asyncio.sleep(0.2)  # let the first turn's title task settle

        # The fourth turn: the user row commits; the process dies before
        # the assistant write (simulated at the write layer).
        def seed_fourth():
            Message.objects.create(session_id=sid, seq=7, role=Message.Role.USER, text="q3")

        await sync_to_async(seed_fourth, thread_sensitive=True)()
    # Connection closed and reopened.
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        listing = (await client.get("/api/sessions")).json()
        assert sid in [s["id"] for s in listing]
        detail = (await client.get(f"/api/sessions/{sid}")).json()
        rows = detail["messages"]
        assert [m["seq"] for m in rows] == [1, 2, 3, 4, 5, 6, 7]
        assert [m["role"] for m in rows] == ["user", "assistant"] * 3 + ["user"]
        assert rows[-1]["text"] == "q3"  # the committed user row survives
        assert sum(1 for m in rows if m["role"] == "assistant") == 3  # killed turn absent
        assert detail["message_count"] == 7
