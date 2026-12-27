"""Book library services (slice 2b): the payload builders + the sync workers
the async views offload to (1b's pattern — everything here is synchronous by
design; the views await with `sync_to_async(..., thread_sensitive=True)`).

No settings reads and no model calls anywhere in this module (2b decision 13
— the library is pure metadata; BOOK-11 by construction, T-2b-8 pins)."""

from django.db import transaction
from django.db.models import Count, Q

from .models import Book, Series


class SeriesNotFound(Exception):
    """Series id unknown (→ 404)."""


class SeriesNameTaken(Exception):
    """Rename collides with another series' (name_key, language) pair (→
    409; decision 2's dedupe key)."""


class SeriesNotEmpty(Exception):
    """Delete target still has books (§8 "deletable only when empty";
    decision 4 → 409). Carries the count for the details.series message."""

    def __init__(self, count: int):
        super().__init__(f"Series still has {count} book(s)")
        self.count = count


def _iso(dt) -> str:
    """The built ISO-8601-with-Z form (1b's `_iso`; drift finding 7)."""
    return dt.isoformat().replace("+00:00", "Z")


def book_payload(book: Book) -> dict:
    """The documented book object (2b API section). `page_count`/
    `last_used_at` are decision 7's placeholder keys — 2c/2e/2f fill the
    values with no contract or client-type change."""
    return {
        "id": book.id,
        "title": book.title,
        "target_language": book.target_language,
        "cefr_level": book.cefr_level,
        "series_id": book.series_id,
        "series_name": book.series.name,
        "series_position": book.series_position,
        "description": book.description,
        "page_count": 0,
        "last_used_at": None,
        "created_at": _iso(book.created_at),
        "updated_at": _iso(book.updated_at),
    }


def series_payload(series: Series, book_count: int) -> dict:
    return {
        "id": series.id,
        "name": series.name,
        "target_language": series.target_language,
        "book_count": book_count,
    }


def series_exists(series_id: int) -> bool:
    """The list view's `series` filter validation (decision 9: an unknown
    series id → 400, not an empty 200)."""
    return Series.objects.filter(pk=series_id).exists()


def list_books_worker(
    *,
    language: str = "",
    level: str = "",
    series_id: int | None = None,
    q: str = "",
) -> list[dict]:
    """Decision 8's total order comes from Meta.ordering (series name_key,
    position, level, title); `select_related` keeps it one SELECT (T-2b-2's
    budget — no per-book series-fetch N+1). `q` mirrors 1e: case-insensitive
    substring of title OR series name; empty/whitespace `q` (stripped in the
    view) is no filter."""
    rows = Book.objects.select_related("series")
    if language:
        rows = rows.filter(target_language=language)
    if level:
        rows = rows.filter(cefr_level=level)
    if series_id is not None:
        rows = rows.filter(series_id=series_id)
    if q:
        rows = rows.filter(Q(title__icontains=q) | Q(series__name__icontains=q))
    return [book_payload(b) for b in rows]


def create_book_worker(
    *,
    title: str,
    target_language: str,
    cefr_level: str,
    series_name: str,
    series_position: int,
    description: str,
) -> dict:
    """Decision 2/3/11: the series resolves via get_or_create on name_key
    scoped by target_language; the whole write is one transaction
    (all-or-nothing on a position collision — T-2b-9's restart honesty).
    IntegrityError propagates to the view, which maps it to 409 (decision
    5's backstop; the atomic block already rolled back)."""
    with transaction.atomic():
        series, _created = Series.objects.resolve(series_name, target_language)
        book = Book.objects.create(
            title=title,
            target_language=target_language,
            cefr_level=cefr_level,
            series=series,
            series_position=series_position,
            description=description,
        )
    return book_payload(book)


def book_detail_worker(book_id: int) -> dict | None:
    book = Book.objects.select_related("series").filter(pk=book_id).first()
    return None if book is None else book_payload(book)


def patch_book_worker(book_id: int, fields: dict) -> dict | None:
    """Decision 6/10/11: the accepted set is validated in the view; a series
    move + position change apply together in one transaction — a colliding
    position rolls the whole move back (original series/position intact,
    T-2b-5). None → unknown book. IntegrityError propagates → 409."""
    with transaction.atomic():
        book = Book.objects.select_related("series").filter(pk=book_id).first()
        if book is None:
            return None
        if "series_name" in fields:
            # The book's language is immutable (decision 6), so the move
            # resolves within it — a name from another language simply
            # misses and creates a same-named series in the book's language.
            series, _created = Series.objects.resolve(fields["series_name"], book.target_language)
            book.series = series
        for key in ("title", "cefr_level", "description", "series_position"):
            if key in fields:
                setattr(book, key, fields[key])
        book.save()
    return book_payload(book)


def delete_book_worker(book_id: int) -> bool:
    """Decision 4: the book row goes; its series row survives (PROTECT on
    `Book.series` is the reverse direction's backstop). False → unknown
    book (→ 404)."""
    deleted, _ = Book.objects.filter(pk=book_id).delete()
    return bool(deleted)


def list_series_worker() -> list[dict]:
    """`book_count` via one Count annotation (T-2b-7's no-N+1 claim of the
    performance budget), ordered by name_key."""
    rows = Series.objects.annotate(book_count=Count("books")).order_by("name_key")
    return [series_payload(s, s.book_count) for s in rows]


def rename_series_worker(series_id: int, name: str) -> dict:
    """Decision 2: `name` + `name_key` update together (the display casing is
    the learner's; the key carries the dedupe). SeriesNotFound → 404;
    SeriesNameTaken → 409 (the (name_key, language) pair belongs to another
    series)."""
    series = Series.objects.filter(pk=series_id).first()
    if series is None:
        raise SeriesNotFound
    name_key = Series.objects.normalize(name)
    taken = (
        Series.objects.filter(name_key=name_key, target_language=series.target_language)
        .exclude(pk=series.pk)
        .exists()
    )
    if taken:
        raise SeriesNameTaken
    series.name = name
    series.name_key = name_key
    series.save()
    return series_payload(series, series.books.count())


def delete_series_worker(series_id: int) -> None:
    """§8 "deletable only when empty" (decision 4): SeriesNotFound → 404;
    SeriesNotEmpty → 409 with the count. PROTECT on `Book.series` is the
    DB-level backstop (unreachable here — the count check runs first)."""
    series = Series.objects.filter(pk=series_id).first()
    if series is None:
        raise SeriesNotFound
    count = series.books.count()
    if count:
        raise SeriesNotEmpty(count)
    series.delete()
