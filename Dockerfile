# Tutor release image (slice 6a): two-stage build — Node build stage →
# Python runtime stage; lockfiles authoritative (decision 1). "Reproducible"
# = deterministic from committed lockfiles + pinned base tags; byte-identical
# rebuilds are not guaranteed across base-image tag updates (decision 1's
# recorded reading — digest pinning is the escalation trigger, Risks table).

# uv is a build tool, not a dependency (uv.lock stays the authority); pinned
# exact per 6a Risks ("pin an exact uv version at scaffold"). 0.13.5 is the
# version verified against this repo's uv.lock (0a V-0a-1, observed 2026-12-18).
ARG UV_VERSION=0.13.5

# ---- frontend build stage: exactly 0a's build target (pnpm build → dist) ----
FROM node:22-slim AS frontend
RUN corepack enable
WORKDIR /build
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/.npmrc ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

# uv as its own stage: BuildKit does not expand variables in COPY --from, so
# the pinned uv image is pulled through a FROM using the global ARG (the
# workaround the builder itself prescribes). uv is a build tool, not a
# dependency — uv.lock stays the authority.
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# ---- runtime stage ----
FROM python:3.13-slim AS runtime
COPY --from=uv /uv /usr/local/bin/uv

# Non-root runtime user (decision 8): stable high uid, owns the writable paths.
RUN groupadd --gid 10001 tutor && useradd --uid 10001 --gid 10001 --no-create-home tutor

WORKDIR /app

# Image ENV defaults (decision 9): settings module + debug only. No secrets —
# DJANGO_SECRET_KEY is runtime-supplied (6b's env file); the model API key is
# a DB-only runtime setting (0a §5.3, 0b decision 8), never env/arg/layer.
ENV DJANGO_SETTINGS_MODULE=config.settings.prod
ENV DJANGO_DEBUG=0

# VERSION is the APP_VERSION single source (decision 10) — settings import
# finds it at /app/VERSION.
COPY VERSION ./VERSION
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./backend/
RUN cd backend && uv sync --frozen --no-dev
COPY backend/ ./backend/
COPY docker/entrypoint.sh /app/docker/entrypoint.sh

# The one move joining the stages (decision 1): .dockerignore keeps frontend/dist
# out of the build context, so it enters the runtime image only through this copy.
COPY --from=frontend /build/dist ./frontend/dist

# collectstatic at image build under base settings (decision 3) — deliberately
# not prod, whose secret enforcement (decision 5) must not make the build
# depend on a runtime secret.
RUN cd backend && DJANGO_SETTINGS_MODULE=config.settings.base \
    .venv/bin/python manage.py collectstatic --noinput

# Decision 6: /data is the container data path root (DATABASE_PATH/MEDIA_ROOT
# defaults are the entrypoint's); owned by the runtime user so named volumes
# seed from it (V-6a-1).
RUN mkdir -p /data && chown -R tutor:tutor /app /data

EXPOSE 8000

# Decision 11: health on 0b's /api/health via stdlib urllib (no curl/wget in
# slim; no new dependency). 200 (ok/degraded) = healthy; 503 or refused raises
# → unhealthy. start-period covers cold start + migrate.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('BACKEND_PORT', '8000') + '/api/health', timeout=5)"

USER tutor
ENTRYPOINT ["/app/docker/entrypoint.sh"]