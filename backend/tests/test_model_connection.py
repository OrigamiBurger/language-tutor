"""T-0e-3..T-0e-6: the model-connection endpoints over the fake server.

The probe (0c) returns a status vocabulary rather than raising, and it
collapses timeouts to "unreachable" (deviation 2 — T-0c-10 pins it), so a
probe timeout surfaces as 503 `model_unreachable`, never 504.
"""

import socket

import httpx
import pytest
from chat_api_helpers import clear_model, seed_model

from core.envelope import CLOSED_CODES

pytestmark = pytest.mark.django_db(transaction=True)

ALLOWED_CODES = CLOSED_CODES | {"model_not_configured", "model_unreachable", "model_error"}


def closed_url() -> str:
    """A bound-then-released loopback port → connect refused."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


async def test_fetch_models_paths(api_server, fake_llm):
    """T-0e-3: fetch ok / refused / 401 / malformed; unconfigured 409 vs
    body-override 200; bad body URL → 400 before any probe; key semantics
    (stored / body override / "" → no auth header); empty data → 200 []."""
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # ok → the models list.
        await seed_model(fake_llm.url)
        response = await client.post("/api/model-connection/fetch", json={})
        assert response.status_code == 200
        assert response.json() == {"models": ["fake-model"]}

        # refused → 503 model_unreachable.
        await seed_model(closed_url())
        response = await client.post("/api/model-connection/fetch", json={})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "model_unreachable"

        # 401 → 502 model_error + details.reason auth_failed.
        await seed_model(fake_llm.url)
        fake_llm.models_status = 401
        response = await client.post("/api/model-connection/fetch", json={})
        assert response.status_code == 502
        error = response.json()["error"]
        assert error["code"] == "model_error"
        assert error["details"] == {"reason": "auth_failed"}

        # malformed payload → 502 + reason bad_response.
        fake_llm.models_status = 200
        fake_llm.models_raw = b"{oops"
        response = await client.post("/api/model-connection/fetch", json={})
        assert response.status_code == 502
        assert response.json()["error"]["details"] == {"reason": "bad_response"}
        fake_llm.models_raw = None

        # unconfigured with no override → 409 model_not_configured.
        await clear_model()
        response = await client.post("/api/model-connection/fetch", json={})
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "model_not_configured"

        # override with nothing stored → 200 (no 409).
        response = await client.post("/api/model-connection/fetch", json={"base_url": fake_llm.url})
        assert response.status_code == 200

        # bad body base_url → 400 validation before any probe.
        fake_llm.reset()
        response = await client.post(
            "/api/model-connection/fetch",
            json={"base_url": "http://127.0.0.1:11434/v1/chat/completions"},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"] == {"field": "base_url"}
        assert fake_llm.requests == []

        # key semantics: stored key used when omitted; body override wins;
        # "" → no Authorization header at all.
        await seed_model(fake_llm.url)

        def _write_key(key):
            from asgiref.sync import sync_to_async

            from core.models import AppSettings

            async def do():
                def write():
                    row = AppSettings.load()
                    group = dict(row.model)
                    group["api_key"] = key
                    row.model = group
                    row.save_singleton()

                return await sync_to_async(write, thread_sensitive=True)()

            return do()

        await _write_key("sk-stored")
        fake_llm.reset()
        await client.post("/api/model-connection/fetch", json={})
        assert fake_llm.requests[-1]["headers"].get("authorization") == "Bearer sk-stored"

        await client.post("/api/model-connection/fetch", json={"api_key": "sk-body"})
        assert fake_llm.requests[-1]["headers"].get("authorization") == "Bearer sk-body"

        await client.post("/api/model-connection/fetch", json={"api_key": ""})
        assert "authorization" not in fake_llm.requests[-1]["headers"]

        # empty data array → 200 with an empty list (valid).
        fake_llm.models_body = {"data": []}
        response = await client.post("/api/model-connection/fetch", json={})
        assert response.status_code == 200
        assert response.json() == {"models": []}


async def test_status_states(api_server, fake_llm):
    """T-0e-4: status never errors — unconfigured/partial → configured
    false + unknown with zero probes; ok / refused / 401 / absent-model
    map to the chip vocabulary."""
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # unconfigured → 200, no probe.
        await clear_model()
        fake_llm.reset()
        response = await client.get("/api/model-connection/status")
        assert response.status_code == 200
        assert response.json() == {"configured": False, "status": "unknown"}
        assert fake_llm.requests == []

        # partially configured group (base_url only) → same shape, zero probes.
        from asgiref.sync import sync_to_async

        from core.models import AppSettings

        def write_partial():
            row = AppSettings.load()
            row.model = {"base_url": fake_llm.url}
            row.save_singleton()

        await sync_to_async(write_partial, thread_sensitive=True)()
        fake_llm.reset()
        response = await client.get("/api/model-connection/status")
        assert response.status_code == 200
        assert response.json() == {"configured": False, "status": "unknown"}
        assert fake_llm.requests == []

        # ok → status ok, model_present true.
        await seed_model(fake_llm.url)
        response = await client.get("/api/model-connection/status")
        assert response.status_code == 200
        body = response.json()
        assert body["configured"] is True
        assert body["status"] == "ok"
        assert body["model"] == "fake-model"
        assert body["model_present"] is True

        # refused → 200 unreachable (a state, not an error).
        await seed_model(closed_url())
        response = await client.get("/api/model-connection/status")
        assert response.status_code == 200
        assert response.json()["status"] == "unreachable"

        # 401 → auth_failed.
        await seed_model(fake_llm.url)
        fake_llm.models_status = 401
        response = await client.get("/api/model-connection/status")
        assert response.status_code == 200
        assert response.json()["status"] == "auth_failed"

        # configured model absent from the list → ok + model_present false.
        fake_llm.models_status = 200
        await seed_model(fake_llm.url, model="other-model")
        response = await client.get("/api/model-connection/status")
        body = response.json()
        assert body["status"] == "ok"
        assert body["model_present"] is False


async def test_connection_test_result(api_server, fake_llm, monkeypatch):
    """T-0e-5: test ok → the result shape; bad key → 502 key-specific;
    unreachable → 503; probe timeout collapses to 503 model_unreachable
    (deviation 2 — 504 is unreachable from the built probe)."""
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # ok → 200 {status, model_present, latency_ms, message}.
        await seed_model(fake_llm.url)
        response = await client.post("/api/model-connection/test", json={})
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["model_present"] is True
        assert isinstance(body["latency_ms"], int)
        assert "fake-model" in body["message"]

        # bad key → 502 with a key-specific message.
        fake_llm.models_status = 401
        response = await client.post("/api/model-connection/test", json={})
        assert response.status_code == 502
        error = response.json()["error"]
        assert error["code"] == "model_error"
        assert "key" in error["message"].lower()
        assert error["details"] == {"reason": "auth_failed"}

        # unreachable → 503.
        fake_llm.models_status = 200
        await seed_model(closed_url())
        response = await client.post("/api/model-connection/test", json={})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "model_unreachable"

        # timeout → collapses to 503 model_unreachable: patch the probe's
        # total budget to ~0 and stall the fake models endpoint past it.
        fake_llm.reset()
        await seed_model(fake_llm.url)
        monkeypatch.setattr("llm.health.PROBE_TOTAL_TIMEOUT", 0.0)
        response = await client.post("/api/model-connection/test", json={})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "model_unreachable"


async def test_envelope_codes_from_closed_set(api_server, fake_llm):
    """T-0e-6: every 0e error path emits the envelope shape with a code
    from the closed set plus 0c's model codes (no new code), and no
    trace/paths/secrets appear in any body."""
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        await seed_model(closed_url())
        fake_llm.models_status = 401
        paths = [
            ("post", "/api/model-connection/fetch", {"json": {}}),
            ("post", "/api/model-connection/test", {"json": {}}),
        ]
        bodies = []
        for method, url, kwargs in paths:
            response = await client.request(method, url, **kwargs)
            assert response.status_code in (502, 503)
            bodies.append(response.json()["error"])
        # validation path.
        response = await client.patch("/api/settings/model", json={"temperature": "wild"})
        bodies.append(response.json()["error"])
        # unconfigured path.
        await clear_model()
        response = await client.post("/api/model-connection/fetch", json={})
        bodies.append(response.json()["error"])

        secret = "sk-…only"
        for error in bodies:
            assert set(error) == {"code", "message", "details"}
            assert error["code"] in ALLOWED_CODES
            text = str(error)
            assert "Traceback" not in text
            assert "backend/" not in text and "/home/" not in text
            assert secret not in text
