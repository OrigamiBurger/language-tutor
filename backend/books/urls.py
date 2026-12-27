"""Slice 2b routes under /api/ (wired in config/urls.py before core's
catch-all include — 0b decision 3's prefix; unmatched paths still fall
through to the enveloped catch-all)."""

from django.urls import path

from . import views

urlpatterns = [
    path("books", views.books_view),
    path("books/<int:book_id>", views.book_detail),
    path("series", views.series_view),
    path("series/<int:series_id>", views.series_detail),
]
