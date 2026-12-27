"""T-0c-6: the error taxonomy (G-8) — every condition maps to its code.

Completes 0b's reserved `model_*` namespace + the one new code
(model_not_configured, 409). Parametrized over the wire conditions and
the settings leg (empty `model` group → ModelNotConfigured, details.field).
"""

import pytest
from asgiref.sync import sync_to_async

from core.models import AppSettings
from llm.client import LLMClient
from llm.errors import ModelError, ModelNotConfigured
from llm.settings import ModelSettings, normalize_base_url, resolve_model_settings

MESSAGES = [{"role": "user", "content": "hi"}]

# (knobs, expected message fragment); {"settings_empty": True} runs the
# settings leg instead of a wire round-trip.
CASES = [
    ({"status": 401}, "API key"),
    ({"status": 403}, "API key"),
    ({"status": 404}, "model or path"),
    ({"status": 500}, None),  # 5xx outside {502,503,504} is not retried (decision 5)
    ({"content_type": "application/json"}, "stream"),
    ({"bad_json": True, "chunks": ["x"]}, "malformed"),
    ({"chunks": ["x"], "done": False}, "truncated"),
    ({"settings_empty": True}, None),
]

CASE_IDS = [
    "401",
    "403",
    "404",
    "500",
    "non_sse_content_type",
    "bad_json",
    "eof_no_done",
    "settings",
]


def _settings(url: str) -> ModelSettings:
    return ModelSettings(
        base_url=normalize_base_url(url), api_key=None, model="fake-model", temperature=0.7
    )


@pytest.mark.parametrize("knobs,fragment", CASES, ids=CASE_IDS)
@pytest.mark.django_db(transaction=True)
async def test_error_code_mapping(fake_llm, knobs, fragment):
    if knobs.get("settings_empty"):
        # The seeded row defaults to an empty `model` group (0b).
        def seed():
            row = AppSettings.load()
            row.model = {}
            row.save_singleton()

        await sync_to_async(seed, thread_sensitive=True)()
        with pytest.raises(ModelNotConfigured) as exc_info:
            await sync_to_async(resolve_model_settings, thread_sensitive=True)()
        assert exc_info.value.default_code == "model_not_configured"
        assert exc_info.value.status_code == 409
        assert exc_info.value.details.get("field")  # names the offending key
        return

    for key, value in knobs.items():
        setattr(fake_llm, key, value)

    client = LLMClient(_settings(fake_llm.url))
    with pytest.raises(ModelError) as exc_info:
        async for _ in client.stream_chat(MESSAGES):
            pass

    assert exc_info.value.default_code == "model_error"
    assert exc_info.value.status_code == 502
    if fragment:
        assert fragment in str(exc_info.value)
    if knobs.get("status") == 500:
        assert fake_llm.chat_attempts == 1  # not retried
