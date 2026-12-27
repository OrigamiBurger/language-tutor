"""T-0c-10: the health probe (decision 8) — GET /v1/models vocabulary.

ok + model_present | unreachable (connect refused) | auth_failed (401) |
bad_response (malformed/missing `data`); the probe never retries.
"""

import socket

from llm.health import probe
from llm.settings import ModelSettings, normalize_base_url


def _settings(url: str, model: str = "fake-model") -> ModelSettings:
    return ModelSettings(
        base_url=normalize_base_url(url), api_key=None, model=model, temperature=0.7
    )


def _closed_url() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


async def test_probe_ok_unreachable_auth(fake_llm):
    # ok: the configured model appears in the list.
    fake_llm.models_body = {"data": [{"id": "other-model"}, {"id": "fake-model"}]}
    result = await probe(_settings(fake_llm.url))
    assert result.status == "ok"
    assert result.models == ["other-model", "fake-model"]
    assert result.model_present is True
    assert len(fake_llm.requests) == 1  # no retry

    # unreachable: connection refused.
    result = await probe(_settings(_closed_url()))
    assert result.status == "unreachable"
    assert result.models is None and result.model_present is None

    # auth_failed: 401.
    fake_llm.reset()
    fake_llm.models_status = 401
    result = await probe(_settings(fake_llm.url))
    assert result.status == "auth_failed"
    assert len(fake_llm.requests) == 1  # no retry

    # bad_response: malformed JSON, then a missing `data` array.
    fake_llm.reset()
    fake_llm.models_status = 200
    fake_llm.models_raw = b"{oops"
    result = await probe(_settings(fake_llm.url))
    assert result.status == "bad_response"

    fake_llm.reset()
    fake_llm.models_raw = b'{"nope": true}'
    result = await probe(_settings(fake_llm.url))
    assert result.status == "bad_response"
    assert len(fake_llm.requests) == 1  # no retry

    # model_present is False when the list simply lacks the model.
    fake_llm.reset()
    fake_llm.models_raw = None
    fake_llm.models_body = {"data": [{"id": "other-model"}]}
    result = await probe(_settings(fake_llm.url))
    assert result.status == "ok" and result.model_present is False
