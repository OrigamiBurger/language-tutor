"""Slice 1f backend: T-1f-1..T-1f-4 (registry: condensation rule).

Post-terminal trigger on 1b's assistant-write points (done/stop): the
len//4 heuristic over non-superseded rows, the rolling fold through 1a's
summary columns with a keep-tail, the monotonic guarded write, and silent
failure + natural retry (1e's title-hook pattern). Message rows are never
touched (1a T-1a-3 / G-7). The title hook is disarmed per test with a
manual title so the recorded non-stream requests are condensation's only.
"""

import asyncio

import httpx
import pytest
from asgiref.sync import sync_to_async
from chat_api_helpers import create_session, fetch_rows, read_sse, seed_model, send_url

from prompts.condense import CONDENSE_PROMPT_VERSION
from prompts.condense import SYSTEM_PROMPT as CONDENSE_SYSTEM
from sessions.condensation import _guarded_write
from sessions.models import Message, Session

pytestmark = pytest.mark.django_db(transaction=True)


async def fetch_summary(session_id: int) -> tuple[str, int]:
    def do():
        s = Session.objects.filter(pk=session_id).first()
        return (s.summary_text, s.summary_upto)

    return await sync_to_async(do, thread_sensitive=True)()


async def poll_summary(session_id: int, *, above: int = 0, timeout: float = 5.0):
    """Poll with a generous timeout (the risk table's anti-flake rule)
    until `summary_upto` advances past `above`."""
    async with asyncio.timeout(timeout):
        while True:
            text, upto = await fetch_summary(session_id)
            if upto > above:
                return text, upto
            await asyncio.sleep(0.02)


async def disarm_title_hook(client, session_id: int) -> None:
    """A manual title makes 1e's state guard skip — the only non-stream
    chat() calls left are condensation's."""
    r = await client.patch(f"/api/sessions/{session_id}", json={"title": "seeded"})
    assert r.status_code == 200, r.text


async def seed_turns(
    session_id: int, turns: int, *, first_seq: int, first_marker: int, pad: int = 493
):
    """Seed `turns` user+assistant pairs directly (ORM); marker texts are
    MSG<nnn> + padding so every message is individually findable. Returns
    the last seq."""

    def do():
        seq = first_seq
        n = first_marker
        for _ in range(turns):
            for role in (Message.Role.USER, Message.Role.ASSISTANT):
                text = f"MSG{n:03d}" + "y" * pad
                Message.objects.create(session_id=session_id, seq=seq, role=role, text=text)
                seq += 1
                n += 1
        return seq - 1, n

    return await sync_to_async(do, thread_sensitive=True)()


def non_stream_bodies(fake) -> list:
    """The `messages` bodies of the fake server's NON-streaming requests
    (condensation's chat() calls — titles are disarmed per test)."""
    return [
        r["body"]["messages"]
        for r in fake.requests
        if r["path"] == "/v1/chat/completions" and r["body"].get("stream") is False
    ]


def fold_markers(bodies: list, lo: int, hi: int) -> list[str]:
    """The MSG markers expected inside the fold input (inclusive range)."""
    return [f"MSG{n:03d}" for n in range(lo, hi + 1)]


async def test_trigger_below_threshold_is_noop(api_server, fake_llm):
    """T-1f-1: 30 short turns — the terminal write completes, no chat()
    call reaches the fake server, the summary columns stay at their
    never-condensed values."""
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["ok"]
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        await disarm_title_hook(client, sid)
        last_seq, _ = await seed_turns(sid, 29, first_seq=1, first_marker=1, pad=0)
        assert last_seq == 58
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        await asyncio.sleep(0.3)  # the hook's window — nothing may fire
        assert non_stream_bodies(fake_llm) == []
        assert await fetch_summary(sid) == ("", 0)


async def test_condensation_folds_and_never_touches_rows(api_server, fake_llm):
    """T-1f-2: turns over the trigger — the terminal write fires
    condensation; the recorded chat() input holds the old summary (""
    first) + the condensed turns, not the kept tail; the guarded write
    lands; every message row stays readable in full (G-7)."""
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["ok"]
    fake_llm.completion = "FOLDED-SUMMARY"
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        await disarm_title_hook(client, sid)
        last_seq, _ = await seed_turns(sid, 29, first_seq=1, first_marker=1)
        assert last_seq == 58
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        # 60 rows (58 seeded + the turn); max_seq 60, keep-tail 20 →
        # cut = 40, fold = seq 1..40.
        text, upto = await poll_summary(sid)
        assert text == "FOLDED-SUMMARY"
        assert upto == 40

        bodies = non_stream_bodies(fake_llm)
        assert len(bodies) == 1
        messages = bodies[0]
        assert messages[0] == {"role": "system", "content": CONDENSE_SYSTEM}
        user = messages[1]["content"]
        assert "Existing summary:\n\n" in user  # first condensation: "" input
        for marker in fold_markers(bodies, 1, 40):
            assert marker in user
        for marker in fold_markers(bodies, 41, 60):
            assert marker not in user  # the kept tail stays out
        assert CONDENSE_PROMPT_VERSION  # versioned code-side (decision 4)

        # G-7: the transcript read path is unchanged — every row in full.
        r = await client.get(f"/api/sessions/{sid}")
        detail = r.json()
        assert detail["message_count"] == 60
        assert len(detail["messages"]) == 60
        assert detail["messages"][0]["text"].startswith("MSG001")
        assert detail["messages"][-1]["text"] == "ok"
        rows = await fetch_rows(sid)
        assert [row["seq"] for row in rows] == list(range(1, 61))
        assert all(row["role"] in ("user", "assistant") for row in rows)


async def test_second_condensation_merges_and_advances(api_server, fake_llm):
    """T-1f-3: condense once, add turns past the trigger again — the new
    chat() input carries the previous summary + only the newly condensed
    turns; summary_upto advances; the kept tail is excluded again."""
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["ok"]
    fake_llm.completion = "SUMMARY-ONE"
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        await disarm_title_hook(client, sid)
        await seed_turns(sid, 29, first_seq=1, first_marker=1)  # seq 1..58
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "x"})
        assert events[-1][0] == "done"
        text, upto = await poll_summary(sid)
        assert (text, upto) == ("SUMMARY-ONE", 40)  # max_seq 60 → cut 40

        # 12 more turns (seq 61..84) + one more send (85/86): max_seq 86,
        # cut 66 → fold = seq 41..66 (MSG041..MSG064), tail 67..86.
        fake_llm.completion = "SUMMARY-TWO"
        await seed_turns(sid, 12, first_seq=61, first_marker=59)
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "y"})
        assert events[-1][0] == "done"
        text, upto = await poll_summary(sid, above=40)
        assert text == "SUMMARY-TWO"
        assert upto == 66 > 40  # monotonic advance

        bodies = non_stream_bodies(fake_llm)
        assert len(bodies) == 2
        user = bodies[1][1]["content"]
        assert "SUMMARY-ONE" in user  # the previous summary merges in
        for marker in fold_markers(bodies, 41, 64):
            assert marker in user  # the newly condensed region only
        for marker in fold_markers(bodies, 65, 86):
            assert marker not in user  # the kept tail is excluded again
        for marker in fold_markers(bodies, 1, 40):
            assert marker not in user  # already covered by the summary


async def test_failure_keeps_previous_summary_and_retries(api_server, fake_llm):
    """T-1f-4: the chat path errors during condensation — the stream's
    terminal event was already yielded unaffected, the previous summary
    stands, and the next terminal assistant write re-attempts and
    succeeds; a stale guarded write against a newer stored summary_upto
    is a no-op (monotonic guard)."""
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["ok"]
    fake_llm.raw_body = b'{"oops"'  # malformed non-stream body → ModelError
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        await disarm_title_hook(client, sid)
        await seed_turns(sid, 29, first_seq=1, first_marker=1)
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "x"})
        assert events[-1][0] == "done"  # stream honesty (G-8)
        await asyncio.sleep(0.4)  # the hook runs and fails silently
        assert await fetch_summary(sid) == ("", 0)

        # The next assistant write re-attempts and succeeds.
        fake_llm.raw_body = None
        fake_llm.completion = "RETRIED-SUMMARY"
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "y"})
        assert events[-1][0] == "done"
        text, upto = await poll_summary(sid)
        assert text == "RETRIED-SUMMARY"
        assert upto > 0

        # Stale guard: pre-computed writes against the stored summary_upto
        # are no-ops (equal or older — never a rewind).
        async def stale_write(new_upto: int) -> None:
            await sync_to_async(_guarded_write, thread_sensitive=True)(sid, "stale", new_upto)

        await stale_write(upto - 1)
        await stale_write(upto)
        await asyncio.sleep(0.1)
        assert await fetch_summary(sid) == ("RETRIED-SUMMARY", upto)

        # The errored-turn path never triggers the hook: no assistant row
        # → no re-attempt (the state guard keys on the write points).
        fake_llm.completion = "NEVER"
        fake_llm.done = False  # truncated stream → error terminal, no row
        sid_b = await create_session(client)
        await disarm_title_hook(client, sid_b)
        await seed_turns(sid_b, 29, first_seq=1, first_marker=1)
        _, _, events = await read_sse(client, "POST", send_url(sid_b), json_body={"text": "x"})
        assert events[-1][0] == "error"
        await asyncio.sleep(0.3)
        assert await fetch_summary(sid_b) == ("", 0)
