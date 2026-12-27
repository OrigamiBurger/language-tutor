"""Slice 1f backend: T-1f-5 (registry: condensation rule — seam leg).

After condensation, a send's recorded context is the single system
message carrying 1d's bundle AND the summary block, with the transcript
part starting after `summary_upto` (condensed messages absent, kept tail
present, seq order); no system role is ever stored; a never-condensed
session gets 1d's exact bundle unchanged.
"""

import httpx
import pytest
from asgiref.sync import sync_to_async
from chat_api_helpers import chat_bodies, create_session, fetch_rows, read_sse, seed_model, send_url

from learners.models import LearnerProfile
from prompts.bundle import build_system_prompt
from sessions.models import Message, Session

pytestmark = pytest.mark.django_db(transaction=True)


async def seed_rows(session_id: int) -> None:
    """Six rows (3 turns, seq 1..6) with findable marker texts."""

    def do():
        for seq in range(1, 7):
            role = Message.Role.USER if seq % 2 else Message.Role.ASSISTANT
            Message.objects.create(session_id=session_id, seq=seq, role=role, text=f"row{seq}")

    await sync_to_async(do, thread_sensitive=True)()


async def set_summary(session_id: int, text: str, upto: int) -> None:
    def do():
        Session.objects.filter(pk=session_id).update(summary_text=text, summary_upto=upto)

    await sync_to_async(do, thread_sensitive=True)()


async def bundle_of(session_id: int) -> str:
    def do():
        return build_system_prompt(Session.objects.get(pk=session_id), LearnerProfile.load())

    return await sync_to_async(do, thread_sensitive=True)()


async def test_bundle_includes_summary_and_drops_condensed(api_server, fake_llm):
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["ok"]
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # -- condensed session: the summary rides the single system message --
        sid = await create_session(client)
        await seed_rows(sid)
        await set_summary(sid, "GOAL-SUMMARY", 3)
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"})
        assert events[-1][0] == "done"

        bodies = chat_bodies(fake_llm)
        assert len(bodies) == 1
        messages = bodies[0]
        assert sum(1 for m in messages if m["role"] == "system") == 1
        expected = f"{await bundle_of(sid)}\nSummary of earlier conversation: GOAL-SUMMARY\n"
        assert messages[0] == {"role": "system", "content": expected}
        # The transcript part starts after summary_upto: condensed rows
        # absent, kept tail + the new user row present, seq order (the
        # assistant row is written after the request — the model never
        # sees its own current answer).
        assert [m["content"] for m in messages[1:]] == [
            "row4",
            "row5",
            "row6",
            "hola",
        ]
        assert [m["role"] for m in messages[1:]] == [
            "assistant",
            "user",
            "assistant",
            "user",
        ]

        # No system role is ever stored (1a's Message role note).
        rows = await fetch_rows(sid)
        assert all(row["role"] in ("user", "assistant") for row in rows)

        # -- never-condensed session: 1d's exact bundle unchanged ----------
        sid_b = await create_session(client)
        await seed_rows(sid_b)
        assert await bundle_of(sid_b)  # sanity: the bundle is non-empty
        fake_llm.reset()
        _, _, events = await read_sse(client, "POST", send_url(sid_b), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        bodies = chat_bodies(fake_llm)
        assert len(bodies) == 1
        messages = bodies[0]
        assert messages[0] == {"role": "system", "content": await bundle_of(sid_b)}
        assert "Summary of earlier conversation" not in messages[0]["content"]
        assert [m["content"] for m in messages[1:]] == [
            "row1",
            "row2",
            "row3",
            "row4",
            "row5",
            "row6",
            "hola",
        ]
