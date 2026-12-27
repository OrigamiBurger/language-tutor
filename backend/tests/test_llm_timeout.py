"""T-0c-3 / T-0c-15 (0c exit check): timeouts — real idle stall and a
trickling stream past the total deadline. Both are never retried
(decision 5) and both raise ModelTimeout (model_timeout, 504).
"""

import pytest

from llm.client import LLMClient
from llm.errors import ModelTimeout
from llm.settings import ModelSettings, normalize_base_url

MESSAGES = [{"role": "user", "content": "hi"}]


def _settings(url: str) -> ModelSettings:
    return ModelSettings(
        base_url=normalize_base_url(url), api_key=None, model="fake-model", temperature=0.7
    )


async def test_idle_timeout_raises_model_timeout_no_retry(fake_llm, monkeypatch):
    monkeypatch.setattr("llm.client.READ_IDLE_TIMEOUT", 0.2)
    fake_llm.stall_seconds = 1.5  # headers sent, then silence

    client = LLMClient(_settings(fake_llm.url))
    with pytest.raises(ModelTimeout) as exc_info:
        async for _ in client.stream_chat(MESSAGES):
            pass

    assert exc_info.value.default_code == "model_timeout"
    assert exc_info.value.status_code == 504
    assert fake_llm.chat_attempts == 1  # decision 5: timeouts are never retried


async def test_total_deadline(fake_llm, monkeypatch):
    monkeypatch.setattr("llm.client.TOTAL_STREAM_TIMEOUT", 0.3)
    fake_llm.chunks = [f"c{i}" for i in range(30)]
    fake_llm.chunk_delay = 0.02  # ~0.6 s of trickle >> the 0.3 s deadline

    client = LLMClient(_settings(fake_llm.url))
    collected = []
    with pytest.raises(ModelTimeout):
        async for delta in client.stream_chat(MESSAGES):
            collected.append(delta)

    assert fake_llm.chat_attempts == 1  # decision 6: never retried
    assert collected  # it did trickle, then the deadline hit
