"""Slice 1b session API tests: T-1b-1..T-1b-3 (REST surface).

transaction=True per 0c's pattern: the views' ORM runs on asgiref's
worker-thread connection, so only committed data is visible across it.
"""

import httpx
import pytest
from asgiref.sync import sync_to_async
from chat_api_helpers import (
    create_session,
    fetch_message,
    fetch_rows,
    read_sse,
    seed_model,
    send_url,
    set_profile_language,
    tag_count,
)

from sessions.models import Message, Session

pytestmark = pytest.mark.django_db(transaction=True)

SESSION_KEYS = {
    "id",
    "mode",
    "title",
    "title_is_manual",
    "target_language",
    "origin",
    "learning_stance",
    "pinned",
    "summary_text",
    "summary_upto",
    "created_at",
    "updated_at",
    "tags",
    "message_count",
    "depth",  # 1c's additive amendment (contracts registry: Session.depth row)
}

MESSAGE_KEYS = {
    "id",
    "seq",
    "role",
    "text",
    "origin",
    "stopped",
    "revealed",
    "superseded",
    "created_at",
}

# 1c's additive amendment: assistant messages in the detail payload carry
# `versions`; user messages and the by-id payload (unchanged) never do.
MESSAGE_KEYS_ASSISTANT = MESSAGE_KEYS | {"versions"}


async def test_create_defaults_tags_and_profile_snapshot(api_server):
    """T-1b-1: defaults, profile snapshot (1a decision 10's read), tag
    normalization + reuse (1a decision 6), explicit fields honored, and
    the documented shape."""
    await set_profile_language("ko-KR")
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        response = await client.post("/api/sessions")
        assert response.status_code == 201
        default = response.json()
        assert default["mode"] == "chat"
        assert default["learning_stance"] is True
        assert default["target_language"] == "ko-KR"  # profile snapshot
        assert default["tags"] == []
        assert default["title"] == ""
        assert default["title_is_manual"] is False
        assert default["origin"] == "typed"
        assert default["pinned"] is False
        assert default["summary_text"] == ""
        assert default["summary_upto"] == 0
        assert default["message_count"] == 0
        assert set(default) == SESSION_KEYS

        # Tags: "Verbs" → one lowercased row, reused on a second create.
        first = (await client.post("/api/sessions", json={"tags": ["Verbs"]})).json()
        assert first["tags"] == ["verbs"]
        assert await tag_count("verbs") == 1
        second = (await client.post("/api/sessions", json={"tags": ["VERBS"]})).json()
        assert second["tags"] == ["verbs"]
        assert await tag_count("verbs") == 1

        # Explicit target_language / learning_stance honored.
        third = (
            await client.post(
                "/api/sessions", json={"target_language": "es-MX", "learning_stance": False}
            )
        ).json()
        assert third["target_language"] == "es-MX"
        assert third["learning_stance"] is False


async def test_list_and_detail_shapes(api_server):
    """T-1b-2: list (-updated_at order, derived message_count, tags) and
    detail (non-superseded messages in seq order, documented fields)."""

    def setup():
        from datetime import timedelta

        from django.utils import timezone

        from sessions.models import Tag

        older = Session.objects.create()
        newer = Session.objects.create()
        Session.objects.filter(pk=older.pk).update(updated_at=timezone.now() - timedelta(hours=1))
        tag, _ = Tag.objects.get_or_create(name="verbs")
        older.tags.add(tag)
        newer.tags.add(tag)
        Message.objects.create(session=older, seq=1, role="user", text="hola")
        Message.objects.create(session=older, seq=2, role="assistant", text="hola!")
        Message.objects.create(session=older, seq=3, role="assistant", text="old", superseded=True)
        Message.objects.create(session=newer, seq=1, role="user", text="hi")
        return older.id, newer.id

    older_id, newer_id = await sync_to_async(setup, thread_sensitive=True)()
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        listing = (await client.get("/api/sessions")).json()
        assert isinstance(listing, list)
        ids = [s["id"] for s in listing]
        assert older_id in ids and newer_id in ids
        assert ids.index(newer_id) < ids.index(older_id)  # -updated_at
        by_id = {s["id"]: s for s in listing}
        assert by_id[older_id]["message_count"] == 2  # derived COUNT, superseded excluded
        assert by_id[newer_id]["message_count"] == 1
        assert by_id[older_id]["tags"] == ["verbs"]
        assert set(by_id[older_id]) == SESSION_KEYS  # list items = session object

        detail = (await client.get(f"/api/sessions/{older_id}")).json()
        assert set(detail) == SESSION_KEYS | {"messages"}
        assert [m["seq"] for m in detail["messages"]] == [1, 2]  # seq order
        assert [m["text"] for m in detail["messages"]] == ["hola", "hola!"]
        for m in detail["messages"]:
            expected = MESSAGE_KEYS_ASSISTANT if m["role"] == "assistant" else MESSAGE_KEYS
            assert set(m) == expected
        assert detail["message_count"] == 2

        missing = await client.get("/api/sessions/999999")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"


async def test_message_by_id_reaches_superseded(api_server, fake_llm):
    """T-1b-3: after a supersede (via T-1b-7's flow — send + regenerate),
    the by-id endpoint reaches the superseded version; unknown id → 404."""
    await seed_model(fake_llm.url)
    fake_llm.chunks = ["uno"]
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        rows = await fetch_rows(sid)
        superseded_id = next(r["id"] for r in rows if r["role"] == "assistant")

        fake_llm.chunks = ["dos"]
        _, _, events = await read_sse(client, "POST", f"/api/sessions/{sid}/regenerate")
        assert events[-1][0] == "done"

        reached = await fetch_message(superseded_id)
        assert reached is not None
        response = await client.get(f"/api/messages/{superseded_id}")
        assert response.status_code == 200
        body = response.json()
        assert body["superseded"] is True
        assert body["text"] == "uno"
        assert body["session_id"] == sid

        missing = await client.get("/api/messages/999999")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"
