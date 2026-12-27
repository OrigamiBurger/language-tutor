"""T-0c-12: non-streaming chat() (decision 4).

Returns choices[0].message.content verbatim; malformed body → model_error;
503 → retried then succeeds (same retry rule as streaming).
"""

import pytest

from llm.client import LLMClient
from llm.errors import ModelError
from llm.settings import ModelSettings, normalize_base_url

MESSAGES = [{"role": "user", "content": "hi"}]


def _settings(url: str) -> ModelSettings:
    return ModelSettings(
        base_url=normalize_base_url(url), api_key=None, model="fake-model", temperature=0.7
    )


async def test_nonstream_content_and_failure_mapping(fake_llm, monkeypatch):
    monkeypatch.setattr("llm.client.BACKOFF_BASE", 0.01)
    monkeypatch.setattr("llm.client.BACKOFF_CAP", 0.02)

    # Verbatim content, including newlines and non-ASCII.
    fake_llm.completion = "héllo\nwörld — ✓"
    client = LLMClient(_settings(fake_llm.url))
    assert await client.chat(MESSAGES) == "héllo\nwörld — ✓"
    assert fake_llm.requests[-1]["body"]["stream"] is False

    # Malformed body → model_error.
    fake_llm.reset()
    fake_llm.raw_body = b"{oops"
    with pytest.raises(ModelError) as exc_info:
        await client.chat(MESSAGES)
    assert exc_info.value.default_code == "model_error"
    assert exc_info.value.status_code == 502

    # 503 → retried then succeeds.
    fake_llm.reset()
    fake_llm.raw_body = None
    fake_llm.completion = "hello"
    fake_llm.fail_first_n = 2
    fake_llm.fail_status = 503
    assert await client.chat(MESSAGES) == "hello"
    assert fake_llm.chat_attempts == 3
