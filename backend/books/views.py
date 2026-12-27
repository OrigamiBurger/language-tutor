"""Book library API (slice 2b): /api/books + /api/series.

Plain async Django views + core.envelope directly (1b/0e built pattern —
DRF APIView.dispatch is sync-only and these handlers must await; the ORM
offload rule, 0c decision 17). Validation details use the built
`{"field": "<name>"}` shape (drift finding 5); bounds and the PATCH ≥1-field
rule follow 1b/1e (drift findings 5/6). No settings reads and no model calls
anywhere (decision 13) — the library works with the model unconfigured
(BOOK-11, T-2b-8). Codes stay inside 0b's closed set: validation 400,
not_found 404, conflict 409, method_not_allowed 405 (+ the passthrough
db_unavailable/storage_full/internal via the middleware on unhandled
failures)."""

import json

from asgiref.sync import sync_to_async
from django.db import IntegrityError
from django.http import HttpResponse, JsonResponse

from core.envelope import error_response

from . import services
from .models import Book

# Decision 10 bounds (tunable constants, Session.title/Tag.name precedents).
TITLE_MAX = 200
SERIES_NAME_MAX = 80
DESCRIPTION_MAX = 2000
Q_MAX = 200  # 1e's precedent (decision 9)

_LANGUAGES = frozenset(Book.Language.values)
_LEVELS = frozenset(Book.CefrLevel.values)


# -- request helpers -------------------------------------------------------------


def _json_body(request):
    if not request.body:
        return {}
    try:
        data = json.loads(request.body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _invalid(field):
    return error_response("validation", 400, details={"field": field})


def _conflict_position():
    """Decision 5's backstop: (series, series_position) taken — the atomic
    block already rolled back; loud, never silent (1b's built pattern)."""
    return error_response("conflict", 409, details={"field": "series_position"})


def _clean_text(value, maximum):
    """Decision 10: string, 1..maximum chars after strip. Returns the
    stripped text (what gets stored) or None."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not 1 <= len(stripped) <= maximum:
        return None
    return stripped


def _clean_description(value):
    """Optional blurb (decision 10): ≤ 2000 after strip; whitespace-only
    normalizes to "". None on a non-string or over-length."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if len(stripped) > DESCRIPTION_MAX:
        return None
    return stripped


def _clean_position(value):
    """Integer ≥ 1 (bools are not positions)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


# -- views ---------------------------------------------------------------------------


async def books_view(request):
    """GET /api/books (list; `language`/`level`/`series`/`q` filters —
    decision 9's 1e-mirrored semantics) / POST /api/books (create — decision
    3's required series fields, decision 2's implicit series, decision 11's
    one transaction)."""
    if request.method == "GET":
        q = request.GET.get("q", "").strip()
        if len(q) > Q_MAX:
            return _invalid("q")
        language = request.GET.get("language", "")
        if language and language not in _LANGUAGES:
            return _invalid("language")
        level = request.GET.get("level", "")
        if level and level not in _LEVELS:
            return _invalid("level")
        series_raw = request.GET.get("series", "")
        series_id = None
        if series_raw:
            if not series_raw.isdigit():
                return _invalid("series")
            series_id = int(series_raw)
            exists = await sync_to_async(services.series_exists, thread_sensitive=True)(series_id)
            if not exists:
                return _invalid("series")
        payload = await sync_to_async(services.list_books_worker, thread_sensitive=True)(
            language=language, level=level, series_id=series_id, q=q
        )
        return JsonResponse(payload, safe=False)
    if request.method != "POST":
        return error_response("method_not_allowed", 405)
    body = _json_body(request)
    if body is None:
        return _invalid("body")
    title = _clean_text(body.get("title"), TITLE_MAX)
    if title is None:
        return _invalid("title")
    language = body.get("target_language")
    if not isinstance(language, str) or language not in _LANGUAGES:
        return _invalid("target_language")
    level = body.get("cefr_level")
    if not isinstance(level, str) or level not in _LEVELS:
        return _invalid("cefr_level")
    series_name = _clean_text(body.get("series_name"), SERIES_NAME_MAX)
    if series_name is None:
        return _invalid("series_name")
    position = _clean_position(body.get("series_position"))
    if position is None:
        return _invalid("series_position")
    description = _clean_description(body.get("description", ""))
    if description is None:
        return _invalid("description")
    try:
        payload = await sync_to_async(services.create_book_worker, thread_sensitive=True)(
            title=title,
            target_language=language,
            cefr_level=level,
            series_name=series_name,
            series_position=position,
            description=description,
        )
    except IntegrityError:
        return _conflict_position()
    return JsonResponse(payload, status=201)


async def book_detail(request, book_id):
    """GET /api/books/{id} (detail), PATCH (edit — decision 6's accepted set,
    `target_language` ignored; decision 11's atomic move), DELETE (204; the
    series survives, decision 4)."""
    if request.method == "PATCH":
        body = _json_body(request)
        if body is None:
            return _invalid("body")
        fields: dict = {}
        if "title" in body:
            title = _clean_text(body["title"], TITLE_MAX)
            if title is None:
                return _invalid("title")
            fields["title"] = title
        if "cefr_level" in body:
            level = body["cefr_level"]
            if not isinstance(level, str) or level not in _LEVELS:
                return _invalid("cefr_level")
            fields["cefr_level"] = level
        if "description" in body:
            description = _clean_description(body["description"])
            if description is None:
                return _invalid("description")
            fields["description"] = description
        if "series_name" in body:
            series_name = _clean_text(body["series_name"], SERIES_NAME_MAX)
            if series_name is None:
                return _invalid("series_name")
            fields["series_name"] = series_name
        if "series_position" in body:
            position = _clean_position(body["series_position"])
            if position is None:
                return _invalid("series_position")
            fields["series_position"] = position
        if not fields:
            return _invalid("body")  # ≥1 accepted field (drift finding 6)
        try:
            payload = await sync_to_async(services.patch_book_worker, thread_sensitive=True)(
                book_id, fields
            )
        except IntegrityError:
            return _conflict_position()
        if payload is None:
            return error_response("not_found", 404)
        return JsonResponse(payload)
    if request.method == "DELETE":
        deleted = await sync_to_async(services.delete_book_worker, thread_sensitive=True)(book_id)
        if not deleted:
            return error_response("not_found", 404)
        return HttpResponse(status=204)
    if request.method != "GET":
        return error_response("method_not_allowed", 405)
    payload = await sync_to_async(services.book_detail_worker, thread_sensitive=True)(book_id)
    if payload is None:
        return error_response("not_found", 404)
    return JsonResponse(payload)


async def series_view(request):
    """GET /api/series — array with the annotated `book_count`, ordered by
    name_key."""
    if request.method != "GET":
        return error_response("method_not_allowed", 405)
    payload = await sync_to_async(services.list_series_worker, thread_sensitive=True)()
    return JsonResponse(payload, safe=False)


async def series_detail(request, series_id):
    """PATCH /api/series/{id} (rename — `{"name"}`, 1-80 after strip) /
    DELETE (204 when empty; 409 with `details.series` carrying the count
    otherwise — §8's "deletable only when empty", decision 4)."""
    if request.method == "PATCH":
        body = _json_body(request)
        if body is None:
            return _invalid("body")
        name = _clean_text(body.get("name"), SERIES_NAME_MAX)
        if name is None:
            return _invalid("name")
        try:
            payload = await sync_to_async(services.rename_series_worker, thread_sensitive=True)(
                series_id, name
            )
        except services.SeriesNotFound:
            return error_response("not_found", 404)
        except services.SeriesNameTaken:
            return error_response("conflict", 409)
        return JsonResponse(payload)
    if request.method == "DELETE":
        try:
            await sync_to_async(services.delete_series_worker, thread_sensitive=True)(series_id)
        except services.SeriesNotFound:
            return error_response("not_found", 404)
        except services.SeriesNotEmpty as exc:
            return error_response("conflict", 409, details={"series": str(exc)})
        return HttpResponse(status=204)
    return error_response("method_not_allowed", 405)
