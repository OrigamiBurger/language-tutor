"""Slice 1b edit-and-resend test: T-1b-9 (decision 4 — supersede target,
delete later rows, new user row at the freed slot, then stream)."""

import httpx
import pytest
from chat_api_helpers import (
    create_session,
    edit_url,
    fetch_rows,
    read_sse,
    seed_model,
    send_url,
)

pytestmark = pytest.mark.django_db(transaction=True)


async def test_edit_truncates_versions_and_streams(api_server, fake_llm):
    """T-1b-9: session u1 a1 u2 a2; edit u2 → u2 superseded, a2 deleted,
    new user row at u2.seq + 1, streamed answer after it; detail shows
    u1 a1 u_new a_new; u2 reachable by id with superseded: true; editing
    u1 also deletes a1; editing an assistant row or a superseded row →
    409 with nothing deleted."""
    await seed_model(fake_llm.url)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        fake_llm.chunks = ["a1"]
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "p1"})
        assert events[-1][0] == "done"
        fake_llm.chunks = ["a2"]
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "p2"})
        assert events[-1][0] == "done"
        rows = await fetch_rows(sid)
        assert [(r["seq"], r["role"], r["text"]) for r in rows] == [
            (1, "user", "p1"),
            (2, "assistant", "a1"),
            (3, "user", "p2"),
            (4, "assistant", "a2"),
        ]
        u1_id, u2_id, a2_id = rows[0]["id"], rows[2]["id"], rows[3]["id"]

        # Edit u2 → u2 superseded, a2 deleted, new user at seq 4, answer at 5.
        fake_llm.chunks = ["a2n"]
        _, _, events = await read_sse(
            client, "POST", edit_url(sid, u2_id), json_body={"text": "p2n"}
        )
        assert events[-1][0] == "done"
        detail = (await client.get(f"/api/sessions/{sid}")).json()
        assert [(m["seq"], m["role"], m["text"]) for m in detail["messages"]] == [
            (1, "user", "p1"),
            (2, "assistant", "a1"),
            (4, "user", "p2n"),
            (5, "assistant", "a2n"),
        ]
        u2 = (await client.get(f"/api/messages/{u2_id}")).json()
        assert u2["superseded"] is True  # reachable by id
        assert (await client.get(f"/api/messages/{a2_id}")).status_code == 404  # deleted

        # Target rules: assistant row or superseded row → 409, nothing deleted.
        rows_before = await fetch_rows(sid)
        a_new_id = rows_before[-1]["id"]
        for target_id in (u2_id, a_new_id):
            response = await client.post(edit_url(sid, target_id), json={"text": "x"})
            assert response.status_code == 409
            assert response.json()["error"]["code"] == "conflict"
        assert await fetch_rows(sid) == rows_before

        # Edit u1 → truncation deletes a1 (and everything after it).
        fake_llm.chunks = ["a1n"]
        _, _, events = await read_sse(
            client, "POST", edit_url(sid, u1_id), json_body={"text": "p1n"}
        )
        assert events[-1][0] == "done"
        detail = (await client.get(f"/api/sessions/{sid}")).json()
        assert [(m["seq"], m["role"], m["text"]) for m in detail["messages"]] == [
            (2, "user", "p1n"),
            (3, "assistant", "a1n"),
        ]
        assert (await client.get(f"/api/messages/{rows[1]['id']}")).status_code == 404  # a1 gone
