"""App config for the prompts app (1d decision 1): versioned prompt text
only — no models, no migrations (0c's llm app precedent)."""

from django.apps import AppConfig


class PromptsConfig(AppConfig):
    name = "prompts"
