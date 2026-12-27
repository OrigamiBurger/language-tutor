"""Slice 1b regenerate tests: T-1b-7, T-1b-8 (decision 3's targeting
table and CHAT-2's "two regenerations, earlier versions still viewable").
"""

import httpx
import pytest
from chat_api_helpers import (
    chat_bodies,
    create_session,
    fetch_rows,
    read_sse,
    regenerate_url,
    seed_model,
    send_url,
)

pytestmark = pytest.mark.django_db(transaction=True)


async def test_two_regenerations_versions_reachable(api_server, fake_llm):
    """T-1b-7: send, regenerate, regenerate → three assistant rows, the
    first two superseded, the third current; detail shows only the
    current; all three reachable by id; the 2nd/3rd streams' model
    context contains no superseded text."""
    await seed_model(fake_llm.url)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        fake_llm.chunks = ["uno"]
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        fake_llm.chunks = ["dos"]
        _, _, events = await read_sse(client, "POST", regenerate_url(sid))
        assert events[-1][0] == "done"
        fake_llm.chunks = ["tres"]
        _, _, events = await read_sse(client, "POST", regenerate_url(sid))
        assert events[-1][0] == "done"

        rows = await fetch_rows(sid)
        assert [(r["role"], r["seq"], r["text"], r["superseded"]) for r in rows] == [
            ("user", 1, "hola", False),
            ("assistant", 2, "uno", True),
            ("assistant", 3, "dos", True),
            ("assistant", 4, "tres", False),
        ]
        ids = [r["id"] for r in rows if r["role"] == "assistant"]

        # Detail: only the current version.
        detail = (await client.get(f"/api/sessions/{sid}")).json()
        assert [m["seq"] for m in detail["messages"]] == [1, 4]

        # All three versions reachable by id (CHAT-2).
        for message_id, text in zip(ids, ["uno", "dos", "tres"], strict=True):
            body = (await client.get(f"/api/messages/{message_id}")).json()
            assert body["text"] == text
            assert body["session_id"] == sid
        assert (await client.get(f"/api/messages/{ids[0]}")).json()["superseded"] is True
        assert (await client.get(f"/api/messages/{ids[2]}")).json()["superseded"] is False

        # Model context: each regenerate ran over the transcript without
        # the answer being replaced (superseded text never reaches the
        # model — decision 7's seam). 1d prepends the system bundle at
        # this seam; the transcript part after it is 1b's verbatim.
        bodies = chat_bodies(fake_llm)
        assert len(bodies) == 3
        for body in bodies:
            assert body[0]["role"] == "system"
            assert body[1:] == [{"role": "user", "content": "hola"}]
        for body in bodies[1:]:
            assert "uno" not in str(body)
            assert "dos" not in str(body)


async def test_regenerate_targeting(api_server, fake_llm):
    """T-1b-8: empty session → 409 conflict, nothing written; user-last
    (post-error state) → retry writes exactly one assistant row, the user
    row untouched; assistant-last → supersedes exactly that row."""
    await seed_model(fake_llm.url)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # Empty session → 409, nothing written.
        sid = await create_session(client)
        response = await client.post(regenerate_url(sid))
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "conflict"
        assert await fetch_rows(sid) == []

        # User-last: reproduce the post-error state (send errors, no row).
        fake_llm.chunks = ["x"]
        fake_llm.done = False
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"})
        assert events[-1][0] == "error"
        rows = await fetch_rows(sid)
        assert [(r["role"], r["text"]) for r in rows] == [("user", "hola")]
        user_id, user_seq = rows[0]["id"], rows[0]["seq"]

        # Retry: exactly one assistant row, user row untouched.
        fake_llm.done = True
        fake_llm.chunks = ["ok"]
        _, _, events = await read_sse(client, "POST", regenerate_url(sid))
        assert events[-1][0] == "done"
        rows = await fetch_rows(sid)
        assert [(r["role"], r["text"], r["seq"]) for r in rows] == [
            ("user", "hola", 1),
            ("assistant", "ok", 2),
        ]
        assert rows[0]["id"] == user_id and rows[0]["seq"] == user_seq

        # Assistant-last: supersedes exactly that row.
        fake_llm.chunks = ["ok2"]
        _, _, events = await read_sse(client, "POST", regenerate_url(sid))
        assert events[-1][0] == "done"
        rows = await fetch_rows(sid)
        assert [(r["role"], r["text"], r["superseded"]) for r in rows] == [
            ("user", "hola", False),
            ("assistant", "ok", True),
            ("assistant", "ok2", False),
        ]
