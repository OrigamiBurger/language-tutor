"""Slice 0e's `settings` app (0b decision 12 — the owning slice creates it).

App label `settings`: distinct from `config.settings` (the Django settings
module) — different paths, no import collision (0e risk table; `manage.py
check` is the guard). No models/migrations: the app serves the settings
`model` group read/write + the model-connection probe endpoints.
"""
