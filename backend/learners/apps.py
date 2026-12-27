"""App config for the learners app (1a decision 1: apps are created by their
owning slices; `learners` owns the LearnerProfile skeleton)."""

from django.apps import AppConfig


class LearnersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "learners"
