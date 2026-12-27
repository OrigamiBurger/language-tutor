"""Slice 2b series API tests: T-2b-7 (rename updates name + name_key and
persists; rename collision → 409; empty-only delete; GET /api/series
book_count via one annotated query). §8 series lifecycle; decisions 2/4;
PERF-1's no-N+1 claim. Query-budget pin calls the worker on the main
thread (CaptureQueriesContext cannot see worker-thread queries)."""

import httpx
import pytest
from asgiref.sync import sync_to_async
from django.db import connection
from django.test.utils import CaptureQueriesContext

from books import services
from books.models import Book, Series

pytestmark = pytest.mark.django_db(transaction=True)

SERIES_KEYS = {"id", "name", "target_language", "book_count"}


async def test_series_rename_and_empty_only_delete(api_server, monkeypatch):
    """T-2b-7: rename updates `name` + `name_key` and persists; rename onto
    an existing pair → 409; delete of an empty series → 204; delete of a
    series with books → 409 with details.series; GET /api/series returns
    book_count via one annotated query."""

    def setup():
        en = Series.objects.create(name="En Marcha", name_key="en marcha", target_language="es-MX")
        cor = Series.objects.create(name="Corridas", name_key="corridas", target_language="es-MX")
        ko = Series.objects.create(name="En Marcha", name_key="en marcha", target_language="ko-KR")
        Book.objects.create(
            title="Uno", target_language="es-MX", cefr_level="A1", series=en, series_position=1
        )
        Book.objects.create(
            title="Dos", target_language="es-MX", cefr_level="A1", series=en, series_position=2
        )
        return en.pk, cor.pk, ko.pk

    async def stored(cor_pk):
        def get():
            s = Series.objects.get(pk=cor_pk)
            return s.name, s.name_key

        return await sync_to_async(get, thread_sensitive=True)()

    en_id, cor_id, ko_id = await sync_to_async(setup, thread_sensitive=True)()
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        # Rename (stripped) updates name + name_key and persists.
        r = await client.patch(f"/api/series/{cor_id}", json={"name": "  Nuevas Historias  "})
        assert r.status_code == 200
        assert r.json()["name"] == "Nuevas Historias"
        assert set(r.json()) == SERIES_KEYS
        assert await stored(cor_id) == ("Nuevas Historias", "nuevas historias")

        # Bounds: whitespace-only name → 400 details.field name.
        bad = await client.patch(f"/api/series/{cor_id}", json={"name": "   "})
        assert bad.status_code == 400
        assert bad.json()["error"]["code"] == "validation"
        assert bad.json()["error"]["details"]["field"] == "name"

        # Collision: case-insensitive name_key within the same language.
        clash = await client.patch(f"/api/series/{cor_id}", json={"name": "EN MARCHA"})
        assert clash.status_code == 409
        assert clash.json()["error"]["code"] == "conflict"

        # Unknown series id → 404 (failure-mode row: stale tab).
        assert (await client.patch("/api/series/999999", json={"name": "X"})).status_code == 404

        # Delete with books → 409 with the count in details.series (decision 4).
        full = await client.delete(f"/api/series/{en_id}")
        assert full.status_code == 409
        assert full.json()["error"]["code"] == "conflict"
        assert full.json()["error"]["details"]["series"] == "Series still has 2 book(s)"

        # Delete of the (renamed) empty series → 204.
        empty = await client.delete(f"/api/series/{cor_id}")
        assert empty.status_code == 204
        assert empty.content == b""

        # Remaining: en (2 books) + ko (0 books); name_key ties are ordered
        # arbitrarily, so assert as a set with the annotated counts.
        listing = (await client.get("/api/series")).json()
        assert {s["id"] for s in listing} == {en_id, ko_id}
        by_id = {s["id"]: s for s in listing}
        assert by_id[en_id]["book_count"] == 2
        assert by_id[ko_id]["book_count"] == 0

        # Query budget: book_count comes from one annotated query (no N+1).
        # Main-thread worker + DJANGO_ALLOW_ASYNC_UNSAFE as in T-2b-2.
        monkeypatch.setenv("DJANGO_ALLOW_ASYNC_UNSAFE", "1")
        with CaptureQueriesContext(connection) as ctx:
            rows = services.list_series_worker()
        assert len(ctx) == 1
        assert {s["id"]: s["book_count"] for s in rows} == {en_id: 2, ko_id: 0}
