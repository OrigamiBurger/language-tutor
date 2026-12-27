"""Slice 1d reveal-marker tests: T-1d-4, T-1d-5 — decision 5's done-path
rule (§8's reveal marker; G-5's recorded reveal).

The rule lives at 1b's single assistant-write path (send/regenerate/edit
alike), done write only: a final `[[revealed]]` line is stripped and
`Message.revealed` set; anything else persists verbatim with the flag
false (fail-safe). Stop partials and errored turns are not checked.
"""

import asyncio

import httpx
import pytest
from chat_api_helpers import create_session, read_sse, seed_model, send_url

pytestmark = pytest.mark.django_db(transaction=True)


async def _messages(client, sid: int) -> list[dict]:
    """The session's detail payload messages (carry text + revealed + stopped)."""
    response = await client.get(f"/api/sessions/{sid}")
    assert response.status_code == 200
    return response.json()["messages"]


async def test_sentinel_stripped_and_flag_set(api_server, fake_llm):
    """T-1d-4: the fake server's done response ends with a final
    [[revealed]] line: the persisted assistant text has the line stripped
    and revealed=True; a control response without it persists verbatim
    with revealed=False; the API detail response shows the stripped text
    and the flag."""
    await seed_model(fake_llm.url)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        fake_llm.chunks = ["La respuesta es: ir.\n[[revealed]]"]
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "Completa"})
        assert events[-1][0] == "done"
        assistant = (await _messages(client, sid))[-1]
        assert assistant["text"] == "La respuesta es: ir."
        assert "[[revealed]]" not in assistant["text"]
        assert assistant["revealed"] is True

        # Control: no sentinel → verbatim, flag false.
        fake_llm.chunks = ["Sin marcador."]
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "otra"})
        assert events[-1][0] == "done"
        assistant = (await _messages(client, sid))[-1]
        assert assistant["text"] == "Sin marcador."
        assert assistant["revealed"] is False


async def test_sentinel_edge_cases(api_server, fake_llm):
    """T-1d-5: a stopped partial ending in a sentinel fragment is not
    stripped (done-path only); a sentinel mid-text at done is ignored;
    whitespace around the sentinel is tolerated; an errored turn writes
    no assistant row (1b unchanged); a stance-off session whose response
    carries the sentinel is still stripped (defensive, unconditional)."""
    await seed_model(fake_llm.url)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # Stopped partial ending in a sentinel fragment: not stripped.
        fake_llm.chunks = ["x\n[[reve", "led]]"]
        fake_llm.chunk_delay = 0.1
        sid = await create_session(client)
        await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"}, stop_after=2)
        async with asyncio.timeout(5):
            while True:
                rows = await _messages(client, sid)
                if any(m["role"] == "assistant" for m in rows):
                    break
                await asyncio.sleep(0.01)
        partial = next(m for m in rows if m["role"] == "assistant")
        assert partial["stopped"] is True
        assert partial["text"] == "x\n[[reve"  # verbatim fragment, not stripped
        assert partial["revealed"] is False

        # Sentinel mid-text at done: ignored, verbatim.
        fake_llm.chunk_delay = 0
        fake_llm.chunks = ["intro [[revealed]] mid\noutro"]
        sid2 = await create_session(client)
        _, _, events = await read_sse(client, "POST", send_url(sid2), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        assistant = (await _messages(client, sid2))[-1]
        assert assistant["text"] == "intro [[revealed]] mid\noutro"
        assert assistant["revealed"] is False

        # Whitespace around the sentinel: tolerated (decision 5).
        fake_llm.chunks = ["ok\n  [[revealed]]  "]
        sid3 = await create_session(client)
        _, _, events = await read_sse(client, "POST", send_url(sid3), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        assistant = (await _messages(client, sid3))[-1]
        assert assistant["text"] == "ok"
        assert assistant["revealed"] is True

        # Errored turn: no assistant row (1b's rule stands).
        fake_llm.done = False
        fake_llm.chunks = ["x"]
        sid4 = await create_session(client)
        _, _, events = await read_sse(client, "POST", send_url(sid4), json_body={"text": "hola"})
        assert events[-1][0] == "error"
        assert [m["role"] for m in await _messages(client, sid4)] == ["user"]

        # Stance-off session whose response carries the sentinel: still
        # stripped (defensive — the strip is unconditional on stance).
        fake_llm.done = True
        fake_llm.chunks = ["lista.\n[[revealed]]"]
        sid5 = await create_session(client, learning_stance=False)
        _, _, events = await read_sse(client, "POST", send_url(sid5), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        assistant = (await _messages(client, sid5))[-1]
        assert assistant["text"] == "lista."
        assert assistant["revealed"] is True
