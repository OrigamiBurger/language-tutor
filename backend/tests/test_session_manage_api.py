"""Slice 1e backend: T-1e-2 (registry: management PATCH fields row).

`title` (persisted stripped; sets `title_is_manual` permanently — HIST-5),
`pinned` toggle, `tags` replace-semantics (1a decision 6's normalization +
`get_or_create` reuse), bounds → 400 `validation` with `details.field`,
unknown id → 404, 1c's `depth` still patches alongside, and a PATCH
during a streamed turn (allowed — no message rows touched).
"""

import httpx
import pytest
from chat_api_helpers import create_session, read_sse, seed_model, send_url, tag_count
from test_session_api import SESSION_KEYS

pytestmark = pytest.mark.django_db(transaction=True)


async def test_rename_pin_tags_patch(api_server, fake_llm):
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["ok"]
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client, tags=["verbs"])

        # -- rename persists and sets the manual flag (HIST-5) -------------
        r = await client.patch(f"/api/sessions/{sid}", json={"title": "Ordering tacos"})
        assert r.status_code == 200
        body = r.json()
        assert body["title"] == "Ordering tacos"
        assert body["title_is_manual"] is True
        assert set(body) == SESSION_KEYS  # full session object
        assert (await client.get(f"/api/sessions/{sid}")).json()["title"] == "Ordering tacos"

        # -- pin toggles ----------------------------------------------------
        r = await client.patch(f"/api/sessions/{sid}", json={"pinned": True})
        assert r.json()["pinned"] is True
        r = await client.patch(f"/api/sessions/{sid}", json={"pinned": False})
        assert r.json()["pinned"] is False

        # -- tags: replace semantics, normalization, reuse ------------------
        r = await client.patch(f"/api/sessions/{sid}", json={"tags": ["Verbs", "Grammar"]})
        assert r.json()["tags"] == ["verbs", "grammar"]  # reused, lowercased
        assert await tag_count("verbs") == 1
        r = await client.patch(f"/api/sessions/{sid}", json={"tags": []})
        assert r.json()["tags"] == []

        # -- 1c's depth still patches alongside -----------------------------
        r = await client.patch(f"/api/sessions/{sid}", json={"depth": "deep", "title": "Both"})
        assert r.json()["depth"] == "deep"
        assert r.json()["title"] == "Both"
        assert r.json()["title_is_manual"] is True

        # -- bounds → 400 validation with details.field ---------------------
        for payload, field in [
            ({"title": ""}, "title"),
            ({"title": "   "}, "title"),
            ({"title": "x" * 201}, "title"),
            ({"pinned": "yes"}, "pinned"),
            ({"tags": ["t" * 81]}, "tags"),
            ({"tags": [f"tag{i}" for i in range(21)]}, "tags"),
            ({"depth": "shallow"}, "depth"),
            ({}, "body"),  # at least one field required
        ]:
            bad = await client.patch(f"/api/sessions/{sid}", json=payload)
            assert bad.status_code == 400, payload
            assert bad.json()["error"]["code"] == "validation"
            assert bad.json()["error"]["details"]["field"] == field

        # -- unknown id → 404 ------------------------------------------------
        missing = await client.patch("/api/sessions/999999", json={"pinned": True})
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"

        # -- PATCH during a streamed turn (allowed — no lock interaction) ---
        fake_llm.chunk_delay = 0.05
        mid: dict = {}

        async def patch_during_stream(name, _data):
            if name == "metadata" and not mid:
                response = await client.patch(f"/api/sessions/{sid}", json={"pinned": True})
                mid.update(response.json())

        _, _, events = await read_sse(
            client,
            "POST",
            send_url(sid),
            json_body={"text": "hola"},
            on_event=patch_during_stream,
        )
        assert events[-1][0] == "done"
        assert mid["pinned"] is True
        fake_llm.chunk_delay = 0
