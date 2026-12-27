"""Slice 2b book model tests: T-2b-1 (implicit series + dedupe), T-2b-4
(position unique + gaps), T-2b-9 (restart persistence).

The dedupe test drives the built create path (`create_book_worker` →
`Series.objects.resolve`), not direct row inserts — that is what proves
`name_key` normalization (decision 2). The restart test uses the lifted
`file_db` fixture (conftest) per the Tests preamble.
"""

import unicodedata

import pytest
from django.db import IntegrityError, connection

from books.models import Book, Series
from books.services import create_book_worker


def _book(title, lang, level, series_name, position, description=""):
    return create_book_worker(
        title=title,
        target_language=lang,
        cefr_level=level,
        series_name=series_name,
        series_position=position,
        description=description,
    )


@pytest.mark.django_db
def test_series_created_implicitly_and_deduped():
    """T-2b-1: POST a book with a new `series_name` creates one `Series`; a
    second book whose name differs only in case or NFC encoding reuses it via
    `name_key`; the same name under the other language creates a second
    series. BOOK-1 (add); §8 "created when books are added"; decision 2."""
    p1 = _book("Marcha 1", "es-MX", "A1", "Español en marcha", 1)
    assert Series.objects.count() == 1
    first = Series.objects.get()
    assert first.name == "Español en marcha"  # display casing as typed
    assert first.name_key == "español en marcha"

    # Case variant ("ESPAÑOL EN MARCHA") reuses via name_key (casefold).
    p2 = _book("Marcha 2", "es-MX", "A2", "ESPAÑOL EN MARCHA", 2)
    assert Series.objects.count() == 1

    # Decomposed variant NFC-unifies to the same key (ñ → n + U+0303);
    # derived from the stored name so the fixture is provably the same
    # string in a different encoding.
    decomposed = unicodedata.normalize("NFD", first.name)
    assert unicodedata.normalize("NFC", decomposed.strip().casefold()) == first.name_key
    p3 = _book("Marcha 3", "es-MX", "B1", decomposed, 3)
    assert Series.objects.count() == 1

    # All three books hang off the one series.
    assert p1["series_id"] == p2["series_id"] == p3["series_id"] == first.pk

    # The same name under the other language creates a second series
    # (name_key is scoped by target_language).
    p4 = _book("Marcha 1 (KO)", "ko-KR", "A1", "Español en marcha", 1)
    assert Series.objects.count() == 2
    ko = Series.objects.get(target_language="ko-KR")
    assert p4["series_id"] == ko.pk
    assert ko.name_key == first.name_key


@pytest.mark.django_db
def test_position_unique_and_gaps():
    """T-2b-4: gaps (1, 3) legal; a duplicate `(series, series_position)`
    insert raises `IntegrityError` (the DB-level backstop; API behavior is
    T-2b-5's). Decision 5 (backstop); BOOK-1 (ordered books unambiguous)."""
    series = Series.objects.create(name="Gaps", name_key="gaps", target_language="es-MX")
    Book.objects.create(
        title="Book 1",
        target_language="es-MX",
        cefr_level="A1",
        series=series,
        series_position=1,
    )
    Book.objects.create(
        title="Book 3",
        target_language="es-MX",
        cefr_level="A1",
        series=series,
        series_position=3,
    )
    assert Book.objects.count() == 2  # the gap (position 2) is legal

    with pytest.raises(IntegrityError):
        Book.objects.create(
            title="Book 1 again",
            target_language="es-MX",
            cefr_level="A1",
            series=series,
            series_position=1,
        )


@pytest.mark.django_db(transaction=True)
def test_book_survives_reopen(file_db):
    """T-2b-9: create series + book, close the connection, reopen against the
    same file-backed temp DB (1a's `file_db` pattern): rows present with all
    fields intact. G-6 partial (immediate persistence)."""
    series = Series.objects.create(name="Restart", name_key="restart", target_language="ko-KR")
    book = Book.objects.create(
        title="Restart Book",
        target_language="ko-KR",
        cefr_level="B2",
        series=series,
        series_position=5,
        description="persisted across the restart",
    )
    series_id, book_id = series.pk, book.pk

    connection.close()  # restart simulation

    reopened = Series.objects.get(pk=series_id)
    reopened_book = Book.objects.get(pk=book_id)
    assert (reopened.name, reopened.name_key, reopened.target_language) == (
        "Restart",
        "restart",
        "ko-KR",
    )
    assert reopened_book.title == "Restart Book"
    assert reopened_book.target_language == "ko-KR"
    assert reopened_book.cefr_level == "B2"
    assert reopened_book.series_id == series_id
    assert reopened_book.series_position == 5
    assert reopened_book.description == "persisted across the restart"
