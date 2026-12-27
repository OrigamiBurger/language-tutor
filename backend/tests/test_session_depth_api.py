"""Slice 1c backend amendments: T-1c-12 (contracts registry rows —
Session.depth + assistant-message versions).

depth: create-body field persists (list/detail); PATCH validates choices
(400 validation, details.field), 404s unknown ids, and succeeds during a
streamed turn (decision 6 — shapes the next turn only). versions:
assistant messages carry prior superseded ids oldest-first (live rows
only); user messages carry no key; ids deleted by edit-truncation are
filtered at read time.

transaction=True per 0c's pattern: the views' ORM runs on asgiref's
worker-thread connection, so only committed data is visible across it.
"""

import httpx
import pytest
from asgiref.sync import sync_to_async
from chat_api_helpers import (
    create_session,
    edit_url,
    fetch_rows,
    read_sse,
    regenerate_url,
    seed_model,
    send_url,
)
from test_session_api import MESSAGE_KEYS, MESSAGE_KEYS_ASSISTANT, SESSION_KEYS

from sessions.models import Message

pytestmark = pytest.mark.django_db(transaction=True)


async def test_depth_and_versions_amendments(api_server, fake_llm):
    """T-1c-12: pins both additive amendments (registry rows 34-35)."""
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["ok"]
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # -- depth: create persists; list/detail carry it --------------------
        sid = await create_session(client, depth="deep", tags=["verbs"])
        sid_default = await create_session(client)
        listing = {s["id"]: s for s in (await client.get("/api/sessions")).json()}
        assert listing[sid]["depth"] == "deep"
        assert listing[sid_default]["depth"] == "standard"  # default when omitted
        detail = (await client.get(f"/api/sessions/{sid}")).json()
        assert detail["depth"] == "deep"
        assert set(detail) == SESSION_KEYS | {"messages"}

        # invalid depth on create → 400 validation, details.field
        bad = await client.post("/api/sessions", json={"depth": "shallow"})
        assert bad.status_code == 400
        assert bad.json()["error"]["code"] == "validation"
        assert bad.json()["error"]["details"]["field"] == "depth"

        # -- PATCH: valid → 200 full session; invalid → 400; unknown → 404 ---
        patched = await client.patch(f"/api/sessions/{sid}", json={"depth": "intro"})
        assert patched.status_code == 200
        body = patched.json()
        assert body["depth"] == "intro"
        assert set(body) == SESSION_KEYS  # full session object, no messages key
        assert (await client.get(f"/api/sessions/{sid}")).json()["depth"] == "intro"

        bad = await client.patch(f"/api/sessions/{sid}", json={"depth": "shallow"})
        assert bad.status_code == 400
        assert bad.json()["error"]["details"]["field"] == "depth"
        missing = await client.patch("/api/sessions/999999", json={"depth": "deep"})
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"

        # -- PATCH during a streamed turn (decision 6: no lock interaction) --
        fake_llm.chunks = ["a", "b", "c"]
        fake_llm.chunk_delay = 0.05
        mid: dict = {}

        async def patch_during_stream(name, _data):
            if name == "metadata" and not mid:
                response = await client.patch(f"/api/sessions/{sid}", json={"depth": "deep"})
                mid.update(response.json())

        _, _, events = await read_sse(
            client,
            "POST",
            send_url(sid),
            json_body={"text": "hola"},
            on_event=patch_during_stream,
        )
        assert events[-1][0] == "done"
        assert mid["depth"] == "deep"  # allowed mid-stream
        assert (await client.get(f"/api/sessions/{sid}")).json()["depth"] == "deep"
        fake_llm.chunk_delay = 0

        # -- versions: the streamed turn above is a1; two regenerations give
        # the newest live assistant versions [a1, a2] oldest-first -----------
        rows = await fetch_rows(sid)
        a1 = next(r["id"] for r in rows if r["role"] == "assistant")

        fake_llm.chunks = ["dos"]
        await read_sse(client, "POST", regenerate_url(sid))
        rows = await fetch_rows(sid)
        a2 = next(r["id"] for r in rows if r["role"] == "assistant" and not r["superseded"])

        fake_llm.chunks = ["tres"]
        await read_sse(client, "POST", regenerate_url(sid))

        detail = (await client.get(f"/api/sessions/{sid}")).json()
        live = {m["seq"]: m for m in detail["messages"]}
        for m in detail["messages"]:  # user rows carry no versions key
            expected = MESSAGE_KEYS_ASSISTANT if m["role"] == "assistant" else MESSAGE_KEYS
            assert set(m) == expected
        assert live[max(live)]["versions"] == [a1, a2]

        # -- read-time filtering: a superseded id deleted (as edit-truncation
        # deletes rows — the truncation path itself cannot leave a live
        # assistant whose superseded predecessor was deleted, so the row
        # deletion is simulated directly) drops out of versions -------------
        def drop(message_id: int):
            Message.objects.filter(pk=message_id).delete()

        await sync_to_async(drop, thread_sensitive=True)(a1)
        detail = (await client.get(f"/api/sessions/{sid}")).json()
        live = {m["seq"]: m for m in detail["messages"]}
        assert live[max(live)]["versions"] == [a2]

        # -- the real edit-truncation endpoint recomputes cleanly ------------
        user_row = next(r for r in await fetch_rows(sid) if r["role"] == "user")
        fake_llm.chunks = ["editado"]
        await read_sse(client, "POST", edit_url(sid, user_row["id"]), json_body={"text": "nuevo"})
        detail = (await client.get(f"/api/sessions/{sid}")).json()
        roles = [m["role"] for m in detail["messages"]]
        assert roles == ["user", "assistant"]  # slot truncated; no dangling versions
