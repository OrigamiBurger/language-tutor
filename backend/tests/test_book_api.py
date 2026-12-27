"""Slice 2b book API tests: T-2b-2 (ordering/grouping/query budget),
T-2b-3 (filters + search), T-2b-5 (PATCH editable fields, immutable
language, move conflict + atomic rollback), T-2b-6 (delete isolation),
T-2b-8 (library works without model configuration).

Built 1b/1e pattern: `transaction=True`, httpx against `api_server`,
seeding via `sync_to_async`. Query-budget pins (T-2b-2, T-2b-7) call the
workers directly on the main thread — a worker-thread query would not be
captured by `CaptureQueriesContext`.
"""

import httpx
import pytest
from asgiref.sync import sync_to_async
from django.db import connection
from django.test.utils import CaptureQueriesContext

from books import services
from books.models import Book, Series
from core.models import AppSettings

pytestmark = pytest.mark.django_db(transaction=True)

BOOK_KEYS = {
    "id",
    "title",
    "target_language",
    "cefr_level",
    "series_id",
    "series_name",
    "series_position",
    "description",
    "page_count",
    "last_used_at",
    "created_at",
    "updated_at",
}


async def test_list_ordering_grouping_and_query_budget(api_server, monkeypatch):
    """T-2b-2: seed two series with ordered books (incl. the same position
    across series); GET /api/books returns the total order (series name_key,
    position, level, title); every book carries series_name for client
    grouping and the page_count/last_used_at keys; assertNumQueries bounded
    (one select_related query — no per-book series-fetch N+1)."""

    def setup():
        alpha = Series.objects.create(name="Alpha", name_key="alpha", target_language="es-MX")
        beta = Series.objects.create(name="beta", name_key="beta", target_language="es-MX")

        def mk(series, pos, level, title):
            return Book.objects.create(
                title=title,
                target_language="es-MX",
                cefr_level=level,
                series=series,
                series_position=pos,
            )

        # Same positions across the two series (alpha/2 and beta/2 coexist).
        a1 = mk(alpha, 1, "B1", "Zed")
        a2 = mk(alpha, 2, "A2", "Able")
        b1 = mk(beta, 1, "A1", "Cato")
        b2 = mk(beta, 2, "B2", "Delta")
        return [a1.pk, a2.pk, b1.pk, b2.pk]

    expected = await sync_to_async(setup, thread_sensitive=True)()
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        listing = (await client.get("/api/books")).json()
        assert [b["id"] for b in listing] == expected  # total order
        for b in listing:
            assert set(b) == BOOK_KEYS
            assert b["series_name"] in {"Alpha", "beta"}  # client grouping
            assert b["page_count"] == 0  # decision 7 placeholders
            assert b["last_used_at"] is None
            assert b["created_at"].endswith("Z")
            assert b["updated_at"].endswith("Z")

        # Query budget: the worker on the main thread, one SELECT.
        # (CaptureQueriesContext reads the thread-local connection's query
        # log, so the worker must run here — DJANGO_ALLOW_ASYNC_UNSAFE lifts
        # the sync-only guard for this async test, monkeypatch-restored.)
        monkeypatch.setenv("DJANGO_ALLOW_ASYNC_UNSAFE", "1")
        with CaptureQueriesContext(connection) as ctx:
            rows = services.list_books_worker()
        assert len(ctx) == 1
        assert [b["id"] for b in rows] == expected


async def test_filters_and_search(api_server):
    """T-2b-3: language/level/series filters return exactly the right books;
    q matches title OR series name case-insensitively; whitespace q ignored;
    q > 200 chars → 400; bad language/level value or unknown series id → 400
    with details.field."""

    def setup():
        en = Series.objects.create(name="En Marcha", name_key="en marcha", target_language="es-MX")
        cor = Series.objects.create(name="Corridas", name_key="corridas", target_language="es-MX")
        ko = Series.objects.create(name="한국어", name_key="한국어", target_language="ko-KR")
        gram = Book.objects.create(
            title="Gramática",
            target_language="es-MX",
            cefr_level="A2",
            series=en,
            series_position=1,
        )
        cuentos = Book.objects.create(
            title="Cuentos", target_language="es-MX", cefr_level="A1", series=cor, series_position=1
        )
        hola = Book.objects.create(
            title="안녕", target_language="ko-KR", cefr_level="B1", series=ko, series_position=1
        )
        return en.pk, cor.pk, ko.pk, gram.pk, cuentos.pk, hola.pk

    en_id, _cor_id, _ko_id, gram_id, cuentos_id, hola_id = await sync_to_async(
        setup, thread_sensitive=True
    )()
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:

        async def ids(**params):
            return [b["id"] for b in (await client.get("/api/books", params=params)).json()]

        # name_key order: "corridas" < "en marcha" < Korean.
        assert await ids(language="es-MX") == [cuentos_id, gram_id]
        assert await ids(level="A2") == [gram_id]
        assert await ids(series=en_id) == [gram_id]
        assert await ids(language="es-MX", level="A1") == [cuentos_id]

        # q: title OR series name, case-insensitive.
        assert await ids(q="gram") == [gram_id]
        assert await ids(q="MARCHA") == [gram_id]  # series name
        assert await ids(q="안녕") == [hola_id]
        # Whitespace q ignored (decision 9).
        assert await ids(q="   ") == [cuentos_id, gram_id, hola_id]
        assert await ids(q="") == [cuentos_id, gram_id, hola_id]

        # Invalid values → 400 validation with details.field (decision 9).
        for params, field in [
            ({"language": "fr-FR"}, "language"),
            ({"level": "C3"}, "level"),
            ({"series": "999999"}, "series"),
            ({"series": "abc"}, "series"),
            ({"q": "x" * 201}, "q"),
        ]:
            bad = await client.get("/api/books", params=params)
            assert bad.status_code == 400, params
            assert bad.json()["error"]["code"] == "validation"
            assert bad.json()["error"]["details"]["field"] == field


async def test_patch_editable_fields_language_immutable_and_move_conflict(api_server):
    """T-2b-5: PATCH of each accepted field persists; a sent target_language
    is ignored (immutable, decision 6); an empty accepted-field set → 400
    details.field body; moving onto an existing series name reuses it (no
    duplicate); create and PATCH-move onto an occupied position → 409 with
    details.field; a colliding move rolls back atomically (original
    series/position intact)."""

    def setup():
        uno = Series.objects.create(name="Uno", name_key="uno", target_language="es-MX")
        dos = Series.objects.create(name="Dos", name_key="dos", target_language="es-MX")
        b1 = Book.objects.create(
            title="One", target_language="es-MX", cefr_level="A1", series=uno, series_position=1
        )
        b2 = Book.objects.create(
            title="Two", target_language="es-MX", cefr_level="A1", series=dos, series_position=1
        )
        return uno.pk, dos.pk, b1.pk, b2.pk

    uno_id, dos_id, b1_id, _b2_id = await sync_to_async(setup, thread_sensitive=True)()
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:

        async def detail():
            return (await client.get(f"/api/books/{b1_id}")).json()

        # Each accepted field persists (decision 6's set).
        assert (
            await client.patch(f"/api/books/{b1_id}", json={"title": "One renamed"})
        ).status_code == 200
        assert (
            await client.patch(f"/api/books/{b1_id}", json={"cefr_level": "B2"})
        ).status_code == 200
        assert (
            await client.patch(f"/api/books/{b1_id}", json={"description": "a blurb"})
        ).status_code == 200
        d = await detail()
        assert d["title"] == "One renamed"
        assert d["cefr_level"] == "B2"
        assert d["description"] == "a blurb"

        # target_language alongside an accepted field is ignored (decision 6).
        r = await client.patch(
            f"/api/books/{b1_id}", json={"title": "One more", "target_language": "ko-KR"}
        )
        assert r.status_code == 200
        d = await detail()
        assert d["title"] == "One more"
        assert d["target_language"] == "es-MX"  # unchanged

        # Empty accepted-field set → 400 details.field body (drift finding 6).
        for body in [{}, {"target_language": "ko-KR"}]:
            bad = await client.patch(f"/api/books/{b1_id}", json=body)
            assert bad.status_code == 400, body
            assert bad.json()["error"]["code"] == "validation"
            assert bad.json()["error"]["details"]["field"] == "body"

        # Colliding cross-series move → 409; the whole move rolls back
        # (original series AND position intact — decision 11).
        clash = await client.patch(
            f"/api/books/{b1_id}", json={"series_name": "Dos", "series_position": 1}
        )
        assert clash.status_code == 409
        assert clash.json()["error"]["code"] == "conflict"
        assert clash.json()["error"]["details"]["field"] == "series_position"
        d = await detail()
        assert d["series_id"] == uno_id
        assert d["series_position"] == 1

        # Successful move reuses the existing series (no duplicate — decision 2).
        moved = await client.patch(
            f"/api/books/{b1_id}", json={"series_name": "Dos", "series_position": 5}
        )
        assert moved.status_code == 200
        d = await detail()
        assert d["series_id"] == dos_id
        assert d["series_position"] == 5

        def series_count():
            return Series.objects.count()

        assert await sync_to_async(series_count, thread_sensitive=True)() == 2

        # Create onto an occupied position → 409 (decision 5).
        created = await client.post(
            "/api/books",
            json={
                "title": "Clash",
                "target_language": "es-MX",
                "cefr_level": "A1",
                "series_name": "Dos",
                "series_position": 1,
            },
        )
        assert created.status_code == 409
        assert created.json()["error"]["code"] == "conflict"
        assert created.json()["error"]["details"]["field"] == "series_position"


async def test_delete_book_leaves_others_and_series(api_server):
    """T-2b-6: DELETE → 204, book gone, other books intact; its series
    survives with book_count decremented; second DELETE → 404."""

    def setup():
        uno = Series.objects.create(name="Uno", name_key="uno", target_language="es-MX")
        dos = Series.objects.create(name="Dos", name_key="dos", target_language="es-MX")
        b1 = Book.objects.create(
            title="One", target_language="es-MX", cefr_level="A1", series=uno, series_position=1
        )
        b2 = Book.objects.create(
            title="Two", target_language="es-MX", cefr_level="A1", series=uno, series_position=2
        )
        b3 = Book.objects.create(
            title="Three", target_language="es-MX", cefr_level="A1", series=dos, series_position=1
        )
        return uno.pk, dos.pk, b1.pk, b2.pk, b3.pk

    uno_id, dos_id, b1_id, b2_id, b3_id = await sync_to_async(setup, thread_sensitive=True)()
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        gone = await client.delete(f"/api/books/{b1_id}")
        assert gone.status_code == 204
        assert gone.content == b""  # no content

        again = await client.get(f"/api/books/{b1_id}")
        assert again.status_code == 404
        assert again.json()["error"]["code"] == "not_found"

        # The others are intact; order: dos ("dos") < uno ("uno").
        listing = (await client.get("/api/books")).json()
        assert [b["id"] for b in listing] == [b3_id, b2_id]

        # The series survives with the count decremented (decision 4).
        series_list = (await client.get("/api/series")).json()
        by_id = {s["id"]: s for s in series_list}
        assert set(by_id) == {uno_id, dos_id}
        assert by_id[uno_id]["book_count"] == 1
        assert by_id[dos_id]["book_count"] == 1

        # Second DELETE → 404.
        assert (await client.delete(f"/api/books/{b1_id}")).status_code == 404


async def test_library_works_without_model_configuration(api_server, fake_llm):
    """T-2b-8: with the model group empty (0c's unconfigured state), every
    book/series endpoint returns success and no code path reads settings
    (fake-LLM spy untouched). BOOK-11 partial; decision 13."""

    def model_group():
        return AppSettings.load().model

    assert await sync_to_async(model_group, thread_sensitive=True)() == {}  # unconfigured

    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        assert (await client.get("/api/books")).json() == []
        created = await client.post(
            "/api/books",
            json={
                "title": "No model needed",
                "target_language": "es-MX",
                "cefr_level": "A1",
                "series_name": "Local",
                "series_position": 1,
            },
        )
        assert created.status_code == 201
        book_id = created.json()["id"]
        assert (await client.get(f"/api/books/{book_id}")).status_code == 200
        assert (
            await client.patch(f"/api/books/{book_id}", json={"title": "Still fine"})
        ).status_code == 200
        series_list = (await client.get("/api/series")).json()
        assert len(series_list) == 1
        series_id = series_list[0]["id"]
        assert (
            await client.patch(f"/api/series/{series_id}", json={"name": "Renamed"})
        ).status_code == 200
        assert (await client.delete(f"/api/books/{book_id}")).status_code == 204
        assert (await client.delete(f"/api/series/{series_id}")).status_code == 204

    # Zero egress: the fake LLM never saw a request (decision 13).
    assert fake_llm.requests == []
