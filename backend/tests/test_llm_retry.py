"""T-0c-4 / T-0c-5 / T-0c-14: the retry policy (decision 5).

Transient failures (connect-class / 502-504 / 429) are retried up to 2
times with bounded jittered backoff; 429 respects a seconds-form
Retry-After (capped); an HTTP-date Retry-After falls back to the default
backoff; nothing is retried after the first delta; cancelling during
backoff propagates CancelledError with no further attempts.
"""

import asyncio
import time

import pytest

from llm.client import LLMClient
from llm.errors import ModelError
from llm.settings import ModelSettings, normalize_base_url

MESSAGES = [{"role": "user", "content": "hi"}]


def _settings(url: str) -> ModelSettings:
    return ModelSettings(
        base_url=normalize_base_url(url), api_key=None, model="fake-model", temperature=0.7
    )


def _fast_backoff(monkeypatch):
    monkeypatch.setattr("llm.client.BACKOFF_BASE", 0.01)
    monkeypatch.setattr("llm.client.BACKOFF_CAP", 0.02)


async def test_transient_failures_retried_then_success(fake_llm, monkeypatch):
    _fast_backoff(monkeypatch)
    fake_llm.fail_first_n = 2  # two 503s, then the stream is fine
    fake_llm.chunks = ["ok"]

    client = LLMClient(_settings(fake_llm.url))
    deltas = [d async for d in client.stream_chat(MESSAGES)]

    assert deltas == ["ok"]
    assert fake_llm.chat_attempts == 3

    # Cancelling during retry backoff: CancelledError, no further attempts.
    fake_llm.reset()
    fake_llm.fail_first_n = 99
    monkeypatch.setattr("llm.client.random.uniform", lambda a, b: b)  # deterministic
    monkeypatch.setattr("llm.client.BACKOFF_BASE", 2.0)
    monkeypatch.setattr("llm.client.BACKOFF_CAP", 2.0)

    async def consume():
        async for _ in client.stream_chat(MESSAGES):
            pass

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.05)  # land inside the first backoff sleep
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert fake_llm.chat_attempts == 1  # no further attempts after cancel


async def test_no_retry_after_first_delta(fake_llm, monkeypatch):
    _fast_backoff(monkeypatch)
    fake_llm.chunks = ["only"]
    fake_llm.mid_error = True  # corrupt chunk after the first delta

    client = LLMClient(_settings(fake_llm.url))
    collected = []
    with pytest.raises(ModelError):
        async for delta in client.stream_chat(MESSAGES):
            collected.append(delta)

    assert collected == ["only"]  # no duplicate text
    assert fake_llm.chat_attempts == 1  # decision 5: no post-delta retry


async def test_429_retry_after(fake_llm, monkeypatch):
    _fast_backoff(monkeypatch)
    fake_llm.fail_status = 429
    fake_llm.chunks = ["fine"]
    client = LLMClient(_settings(fake_llm.url))

    # Seconds form: retried after the hint (two 429s → two waits).
    fake_llm.fail_first_n = 2
    fake_llm.response_headers = {"Retry-After": "0.05"}
    started = time.monotonic()
    deltas = [d async for d in client.stream_chat(MESSAGES)]
    elapsed = time.monotonic() - started
    assert deltas == ["fine"]
    assert fake_llm.chat_attempts == 3
    assert elapsed >= 0.09  # both hints honored

    # HTTP-date form: falls back to the default backoff (still succeeds).
    fake_llm.reset()
    fake_llm.response_headers = {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}
    deltas = [d async for d in client.stream_chat(MESSAGES)]
    assert deltas == ["fine"]
    assert fake_llm.chat_attempts == 3

    # The cap: a huge hint is clamped to RETRY_AFTER_CAP, not honored.
    fake_llm.reset()
    monkeypatch.setattr("llm.client.RETRY_AFTER_CAP", 0.05)
    fake_llm.response_headers = {"Retry-After": "99999"}
    started = time.monotonic()
    deltas = [d async for d in client.stream_chat(MESSAGES)]
    assert deltas == ["fine"]
    assert fake_llm.chat_attempts == 3
    assert time.monotonic() - started < 2.0  # capped, not 99999 s

    # Persistent 429: ModelError after exactly 3 attempts.
    fake_llm.reset()
    fake_llm.fail_first_n = 99
    fake_llm.response_headers = {}
    with pytest.raises(ModelError) as exc_info:
        [d async for d in client.stream_chat(MESSAGES)]
    assert exc_info.value.default_code == "model_error"
    assert fake_llm.chat_attempts == 3
