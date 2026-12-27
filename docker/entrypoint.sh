#!/bin/sh
# Slice 6a decision 7: mkdir the data dirs, migrate (idempotent — re-runs
# cleanly on every start), then exec uvicorn so signals reach it and
# `docker stop` is clean. Single process, single worker (0b decision 1).
#
# The 0.0.0.0 bind is the recorded exception to 0a's no---host rule: a
# container binding inside its own network namespace leaks nothing by itself —
# exposure is decided entirely by the publish step, which 6b/6c pin to
# 127.0.0.1 (COMPAT-2's "no LAN serving" is honored at publish).
#
# Data-path defaults (decision 6): absolute values of 0a's reserved names;
# runtime env overrides pass through untouched (0b decision 5 resolves only
# relative paths). The entrypoint logs nothing beyond shell errors.
set -e

export DATABASE_PATH="${DATABASE_PATH:-/data/tutor.sqlite3}"
export MEDIA_ROOT="${MEDIA_ROOT:-/data/media}"

mkdir -p "$(dirname "$DATABASE_PATH")" "$MEDIA_ROOT"

cd /app/backend
.venv/bin/python manage.py migrate --noinput
exec .venv/bin/python -m uvicorn config.asgi:application --host 0.0.0.0 --port "${BACKEND_PORT:-8000}"