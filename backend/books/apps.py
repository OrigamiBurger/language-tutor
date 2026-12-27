"""App config for the books app (2b decision 1: apps are created by their
owning slices; `books` owns Series/Book)."""

from django.apps import AppConfig


class BooksConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "books"
