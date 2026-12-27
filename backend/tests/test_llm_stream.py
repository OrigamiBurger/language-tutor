"""T-0c-1 / T-0c-2 (0c exit check): a streamed fake response and a
cancellation — real HTTP under uvicorn (decision 13).

T-0c-1 also pins PERF-2's no-buffering claim: the first delta is yielded
before the server finishes. T-0c-2 pins decision 15: CancelledError
propagates, the caller keeps collected deltas, the server observes the
client disconnect, nothing hangs.
"""

import asyncio

import pytest

from llm.client import LLMClient
from llm.settings import ModelSettings, normalize_base_url

MESSAGES = [{"role": "user", "content": "hi"}]


def _settings(url: str) -> ModelSettings:
    return ModelSettings(
        base_url=normalize_base_url(url), api_key=None, model="fake-model", temperature=0.7
    )


async def test_streamed_fake_response_yields_deltas_in_order(fake_llm):
    fake_llm.chunks = ["alpha", " ", "beta", " ", "gamma"]
    fake_llm.chunk_delay = 0.05
    client = LLMClient(_settings(fake_llm.url))

    deltas = []
    async for delta in client.stream_chat(MESSAGES):
        deltas.append(delta)
        if len(deltas) == 1:
            # PERF-2: first delta arrives before the server finishes.
            assert fake_llm.server_finished is False

    assert "".join(deltas) == "alpha beta gamma"
    assert fake_llm.server_finished is True
    assert fake_llm.chat_attempts == 1


async def test_cancel_mid_stream_closes_connection(fake_llm):
    fake_llm.chunks = ["x", "y", "z", "w"]
    fake_llm.chunk_delay = 0.1
    fake_llm.watch_disconnect = True
    fake_llm.disconnect_after = 2
    client = LLMClient(_settings(fake_llm.url))

    collected = []

    async def consume():
        async for delta in client.stream_chat(MESSAGES):
            collected.append(delta)

    task = asyncio.create_task(consume())
    async with asyncio.timeout(5):
        while len(collected) < 2:
            await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    # The caller keeps the partial it collected (0f/1b persists it later).
    assert collected == ["x", "y"]
    # The server observes the client disconnect (best-effort, risk table).
    async with asyncio.timeout(5):
        while not fake_llm.disconnects:
            await asyncio.sleep(0.01)
    assert fake_llm.disconnects >= 1
