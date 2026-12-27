"""Slice 1e backend: T-1e-1 (registry: session list-query params row).

`?q` (title OR message text, superseded rows included, case-insensitive),
`?mode`/`?target_language` exact-match filters, combined AND; invalid
values and a > 200-char `q` → 400 `validation` with `details.field`;
empty/whitespace `q` ignored; ordering `-pinned, -updated_at`; response
shape unchanged (1b's documented object).
"""

import httpx
import pytest
from asgiref.sync import sync_to_async
from test_session_api import SESSION_KEYS

from sessions.models import Message, Session, Tag

pytestmark = pytest.mark.django_db(transaction=True)


async def test_list_search_filter_and_pinned_order(api_server):
    def setup():
        from datetime import timedelta

        from django.utils import timezone

        now = timezone.now()
        food, _ = Tag.objects.get_or_create(name="food")

        def make(title, mode, lang, *, pinned=False, age_hours, messages=(), tags=()):
            s = Session.objects.create(title=title, mode=mode, target_language=lang, pinned=pinned)
            for seq, (role, text, superseded) in enumerate(messages, start=1):
                Message.objects.create(
                    session=s, seq=seq, role=role, text=text, superseded=superseded
                )
            for tag in tags:
                s.tags.add(tag)
            Session.objects.filter(pk=s.pk).update(updated_at=now - timedelta(hours=age_hours))
            return s.id

        # The searchable text of the middle session lives ONLY on a
        # superseded assistant row — the superseded-inclusion branch.
        pinned_id = make(
            "Pinned notes",
            "chat",
            "es-MX",
            pinned=True,
            age_hours=96,
            messages=[("user", "tacos order", False), ("assistant", "resp", False)],
            tags=[food],
        )
        match_id = make(
            "Ordering tacos",
            "chat",
            "es-MX",
            age_hours=48,
            messages=[("user", "order now", False), ("assistant", "check please", True)],
        )
        ko_id = make(
            "Korean greetings",
            "chat",
            "ko-KR",
            age_hours=24,
            messages=[("user", "안녕", False)],
        )
        voice_id = make("", "voice", "ko-KR", age_hours=72)
        return pinned_id, match_id, ko_id, voice_id

    pinned_id, match_id, ko_id, voice_id = await sync_to_async(setup, thread_sensitive=True)()
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # -- shape + default ordering (pinned first, then -updated_at) -----
        listing = (await client.get("/api/sessions")).json()
        assert isinstance(listing, list)
        assert [s["id"] for s in listing] == [pinned_id, ko_id, match_id, voice_id]
        assert all(set(s) == SESSION_KEYS for s in listing)
        by_id = {s["id"]: s for s in listing}
        # Derived COUNT: superseded rows excluded (1 live row in match_id).
        assert by_id[match_id]["message_count"] == 1
        assert by_id[pinned_id]["message_count"] == 2
        assert by_id[pinned_id]["tags"] == ["food"]

        # -- q: title (case-insensitive) and message text, superseded included
        async def by_q(q, **extra):
            params = {"q": q, **extra}
            return [s["id"] for s in (await client.get("/api/sessions", params=params)).json()]

        assert await by_q("ORDERING") == [match_id]  # title, case-insensitive
        assert await by_q("check") == [match_id]  # superseded row's text searched
        assert await by_q("안녕") == [ko_id]

        # -- mode / target_language exact-match; combined AND ---------------
        assert [
            s["id"] for s in (await client.get("/api/sessions", params={"mode": "voice"})).json()
        ] == [voice_id]
        assert await by_q("check", target_language="es-MX") == [match_id]
        assert await by_q("check", target_language="ko-KR") == []

        # -- invalid values → 400 validation with details.field ------------
        for params, field in [
            ({"mode": "bogus"}, "mode"),
            ({"target_language": "fr-FR"}, "target_language"),
            ({"q": "x" * 201}, "q"),
        ]:
            bad = await client.get("/api/sessions", params=params)
            assert bad.status_code == 400, params
            assert bad.json()["error"]["code"] == "validation"
            assert bad.json()["error"]["details"]["field"] == field

        # -- empty/whitespace q ignored (not an error) ---------------------
        assert len((await client.get("/api/sessions", params={"q": ""})).json()) == 4
        assert len((await client.get("/api/sessions", params={"q": "   "})).json()) == 4
