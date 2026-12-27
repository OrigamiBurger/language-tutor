"""T-0e-1/T-0e-2: the settings `model` group write contract + key secrecy.

transaction=True per 1b's pattern: the views' ORM runs on asgiref's
worker-thread connection, so only committed data is visible across it.
"""

import logging

import httpx
import pytest
from asgiref.sync import sync_to_async

from core.models import AppSettings

pytestmark = pytest.mark.django_db(transaction=True)

KEY = "sk-ascii-test-key-only"


async def stored_group() -> dict:
    def do():
        return dict(AppSettings.load().model)

    return await sync_to_async(do, thread_sensitive=True)()


async def test_get_patch_roundtrip_and_validation(api_server):
    """T-0e-1: GET/PATCH roundtrip, normalization (both accepted forms),
    decision 12's key semantics, and 400 `validation` with
    `details.field` for every bad input."""
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # Empty group → nulls + api_key_set false.
        response = await client.get("/api/settings/model")
        assert response.status_code == 200
        assert response.json() == {
            "base_url": None,
            "api_key_set": False,
            "model": None,
            "temperature": None,
        }

        # PATCH full set (base_url without /v1) → 200 GET-shape; the
        # stored group is exactly the four keys with a canonical base_url.
        response = await client.patch(
            "/api/settings/model",
            json={
                "base_url": "http://127.0.0.1:11434",
                "api_key": KEY,
                "model": "llama3.1:8b",
                "temperature": "balanced",
            },
        )
        assert response.status_code == 200
        assert response.json() == {
            "base_url": "http://127.0.0.1:11434/v1",
            "api_key_set": True,
            "model": "llama3.1:8b",
            "temperature": "balanced",
        }
        group = await stored_group()
        assert set(group) == {"base_url", "api_key", "model", "temperature"}
        assert group["base_url"] == "http://127.0.0.1:11434/v1"

        # The /v1 form stays canonical (no double suffix).
        response = await client.patch(
            "/api/settings/model", json={"base_url": "http://127.0.0.1:11434/v1"}
        )
        assert response.status_code == 200
        assert (await stored_group())["base_url"] == "http://127.0.0.1:11434/v1"

        # Omitting api_key keeps the stored key (decision 12).
        response = await client.patch("/api/settings/model", json={"model": "qwen2.5:7b"})
        assert response.status_code == 200
        assert response.json()["api_key_set"] is True
        assert (await stored_group())["api_key"] == KEY

        # api_key "" clears (decision 12).
        response = await client.patch("/api/settings/model", json={"api_key": ""})
        assert response.status_code == 200
        assert response.json()["api_key_set"] is False
        assert (await stored_group())["api_key"] is None

        # Bad inputs → 400 validation with details.field; nothing stored.
        before = await stored_group()
        for payload, field in [
            ({"temperature": "wild"}, "temperature"),
            ({"model": ""}, "model"),
            ({"model": "   "}, "model"),
            ({"base_url": "   "}, "base_url"),
            ({"base_url": "http://127.0.0.1:11434/v1/chat/completions"}, "base_url"),
            ({"api_key": 5}, "api_key"),
        ]:
            response = await client.patch("/api/settings/model", json=payload)
            assert response.status_code == 400, payload
            error = response.json()["error"]
            assert error["code"] == "validation"
            assert error["details"] == {"field": field}
        assert await stored_group() == before


async def test_key_never_returned_or_logged(api_server, fake_llm, caplog):
    """T-0e-2: the key value never appears in any response body and never
    reaches the log (caplog at root DEBUG across PATCH/fetch/test); the
    fake server still receives it as a Bearer header (0c's contract)."""
    caplog.set_level(logging.DEBUG)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        response = await client.patch(
            "/api/settings/model",
            json={
                "base_url": fake_llm.url,
                "api_key": KEY,
                "model": "fake-model",
                "temperature": "balanced",
            },
        )
        assert response.status_code == 200
        assert KEY not in response.text

        response = await client.get("/api/settings/model")
        assert KEY not in response.text
        assert response.json()["api_key_set"] is True

        # fetch + test exercise the stored key server-side; neither body
        # nor the log may carry it.
        response = await client.post("/api/model-connection/fetch", json={})
        assert response.status_code == 200
        assert KEY not in response.text
        response = await client.post("/api/model-connection/test", json={})
        assert response.status_code == 200
        assert KEY not in response.text
        assert any(r["headers"].get("authorization") == f"Bearer {KEY}" for r in fake_llm.requests)

    assert KEY not in caplog.text
    assert "Bearer" not in caplog.text
