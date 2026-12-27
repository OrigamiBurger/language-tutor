"""T-0c-8 / T-0c-9 / T-0c-16: settings resolution (decisions 9/10/11/17).

T-0c-8: seeded row resolves; each preset maps to 0.2/0.7/1.0 and appears
in the request body; missing/unknown → ModelNotConfigured naming the field.
T-0c-9: URL normalization — the three accepted forms all hit
/v1/chat/completions and /v1/models; a full completions URL is rejected.
T-0c-16: the async offload pattern (sync_to_async, thread_sensitive=True)
raises no SynchronousOnlyOperation.
"""

import pytest
from asgiref.sync import sync_to_async

from core.models import AppSettings
from llm.client import LLMClient
from llm.errors import ModelNotConfigured
from llm.health import probe
from llm.settings import PRESETS, ModelSettings, resolve_model_settings

MESSAGES = [{"role": "user", "content": "hi"}]


async def _seed(group: dict):
    def do():
        row = AppSettings.load()
        row.model = group
        row.save_singleton()

    await sync_to_async(do, thread_sensitive=True)()


async def _resolve() -> ModelSettings:
    return await sync_to_async(resolve_model_settings, thread_sensitive=True)()


def _full(url: str, **over) -> dict:
    group = {"base_url": url, "api_key": None, "model": "fake-model", "temperature": "balanced"}
    group.update(over)
    return group


@pytest.mark.django_db(transaction=True)
async def test_settings_resolution_and_preset_map(fake_llm):
    await _seed(_full(fake_llm.url))
    resolved = await _resolve()
    assert resolved.temperature == PRESETS["balanced"] == 0.7

    # Each preset maps to its value and appears in the request body.
    for preset, value in [("precise", 0.2), ("balanced", 0.7), ("creative", 1.0)]:
        await _seed(_full(fake_llm.url, temperature=preset))
        client = LLMClient(await _resolve())
        [d async for d in client.stream_chat(MESSAGES)]
        assert fake_llm.requests[-1]["body"]["temperature"] == value

    # Missing or unknown → ModelNotConfigured naming the field.
    full = _full(fake_llm.url)
    cases = [
        ({k: v for k, v in full.items() if k != "base_url"}, "base_url"),
        ({k: v for k, v in full.items() if k != "model"}, "model"),
        ({k: v for k, v in full.items() if k != "temperature"}, "temperature"),
        (_full(fake_llm.url, temperature="wild"), "temperature"),
        (_full(fake_llm.url, api_key=5), "api_key"),
    ]
    for group, field in cases:
        await _seed(group)
        with pytest.raises(ModelNotConfigured) as exc_info:
            await _resolve()
        assert exc_info.value.details["field"] == field
        assert exc_info.value.status_code == 409


@pytest.mark.django_db(transaction=True)
async def test_url_normalization(fake_llm):
    for form in [fake_llm.url, fake_llm.url + "/", fake_llm.url + "/v1"]:
        await _seed(_full(form))
        settings = await _resolve()
        assert settings.base_url == fake_llm.url + "/v1"

        client = LLMClient(settings)
        [d async for d in client.stream_chat(MESSAGES)]
        assert fake_llm.requests[-1]["path"] == "/v1/chat/completions"

        result = await probe(settings)
        assert result.status == "ok"
        assert fake_llm.requests[-1]["path"] == "/v1/models"

    # A full completions URL is rejected, not silently rewritten (decision 9).
    await _seed(_full(fake_llm.url + "/v1/chat/completions"))
    with pytest.raises(ModelNotConfigured) as exc_info:
        await _resolve()
    assert exc_info.value.details["field"] == "base_url"
    assert exc_info.value.status_code == 409


@pytest.mark.django_db(transaction=True)
async def test_sync_resolution_offloaded():
    # Decision 17: the async path resolves settings through
    # sync_to_async(..., thread_sensitive=True) — no SynchronousOnlyOperation.
    await _seed(_full("http://127.0.0.1:11434"))
    resolved = await _resolve()
    assert resolved.model == "fake-model"
    assert resolved.temperature == 0.7
