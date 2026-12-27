"""T-0c-11: privacy (G-1 foundation, SET-1/PRIV, 0b decision 8).

With an api_key seeded and root DEBUG enabled: caplog holds no key value,
no request body, no Authorization value; the request carried the Bearer
header. With api_key null/empty, no header is sent.
"""

import logging

from llm.client import LLMClient
from llm.settings import ModelSettings, normalize_base_url

PROMPT = "conjugate the verb ser please"
KEY = "sk-secret-12345678"


def _settings(url: str, api_key) -> ModelSettings:
    return ModelSettings(
        base_url=normalize_base_url(url), api_key=api_key, model="fake-model", temperature=0.7
    )


async def test_key_never_logged_and_header_only_when_set(fake_llm, caplog):
    fake_llm.chunks = ["hola"]
    messages = [{"role": "user", "content": PROMPT}]

    caplog.set_level(logging.DEBUG)
    client = LLMClient(_settings(fake_llm.url, KEY))
    deltas = [d async for d in client.stream_chat(messages)]

    assert deltas == ["hola"]
    # The request carried the header …
    assert fake_llm.requests[-1]["headers"].get("authorization") == f"Bearer {KEY}"
    # … and nothing secret reached the logs: no key, no Authorization
    # value, no request body/prompt text.
    assert KEY not in caplog.text
    assert "Bearer" not in caplog.text
    assert PROMPT not in caplog.text

    # api_key null or empty → no Authorization header (both forms).
    for api_key in (None, ""):
        fake_llm.reset()
        client = LLMClient(_settings(fake_llm.url, api_key))
        [d async for d in client.stream_chat(messages)]
        assert "authorization" not in fake_llm.requests[-1]["headers"]
