# Tutor — command surface (slice 0a §5.1). One command for the phase exit: make check.

.PHONY: setup check lint format format-check typecheck test build dev dev-backend doctor clean

setup:
	uv --directory backend sync
	pnpm --dir frontend install --frozen-lockfile
	cp -n .env.example .env

check: setup lint format-check typecheck test

lint:
	uv --directory backend run ruff check .
	pnpm --dir frontend lint

format:
	uv --directory backend run ruff format .
	pnpm --dir frontend format

format-check:
	uv --directory backend run ruff format --check .
	pnpm --dir frontend format:check

typecheck:
	pnpm --dir frontend typecheck

test:
	uv --directory backend run pytest
	pnpm --dir frontend test

build:
	pnpm --dir frontend build

dev:
	pnpm --dir frontend dev

# Slice 0b: guard lives in the recipe, not at parse time (decision 13) —
# a top-level missing-.env error would break `make check` on a fresh clone.
# Sourcing + migrate + uvicorn share one shell (make runs each recipe line
# separately), so BACKEND_PORT survives from the sourced .env.
# Slice 1f: additive E2E target (decision 7) — deliberately NOT in `check`
# (fast/hermetic preserved; the harness installs a browser, binds fixed
# ports, and kills processes). globalSetup owns the lifecycle.
.PHONY: e2e
e2e:
	pnpm --dir frontend exec playwright install chromium
	pnpm --dir frontend test:e2e

dev-backend:
	@test -f .env || { echo ".env missing — run \`make setup\` first" >&2; exit 1; }
	set -a; . ./.env; set +a; \
	uv --directory backend run python manage.py migrate --noinput; \
	uv --directory backend run uvicorn config.asgi:application --host 127.0.0.1 --port "$$BACKEND_PORT"

doctor:
	@echo "uv:     $$(uv --version)"
	@echo "python: $$(uv --directory backend run python --version 2>&1)"
	@echo "node:   $$(node --version)"
	@echo "pnpm:   $$(pnpm --dir frontend --version 2>&1 | tail -1) (pinned via packageManager)"

clean:
	rm -rf backend/.pytest_cache backend/.ruff_cache frontend/dist frontend/node_modules/.vite

# Slice 6c: one-command packaged run (decision 1's recipe verbatim — the `$$`
# escaping and the VERSION guard are load-bearing; T-6c-1 pins the shape).
.PHONY: run
run:
	@test -f VERSION || { echo "VERSION file missing — the tutor:<VERSION> image tag needs it (6a decision 10)." >&2; exit 1; }
	@if [ ! -f docker/tutor.env ]; then \
	  if ! command -v openssl >/dev/null 2>&1 && [ ! -r /dev/urandom ]; then \
	    echo "No secret generator available (openssl or /dev/urandom). Copy docker/tutor.env.example to docker/tutor.env and set DJANGO_SECRET_KEY to a random 64-hex value manually." >&2; exit 1; \
	  fi; \
	  cp docker/tutor.env.example docker/tutor.env; \
	  secret=$$(command -v openssl >/dev/null 2>&1 && openssl rand -hex 32 || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'); \
	  if [ -z "$$secret" ]; then \
	    rm -f docker/tutor.env; \
	    echo "Secret generation failed. Copy docker/tutor.env.example to docker/tutor.env and set DJANGO_SECRET_KEY to a random 64-hex value manually." >&2; exit 1; \
	  fi; \
	  sed -i.bak "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$$secret|" docker/tutor.env && rm -f docker/tutor.env.bak; \
	  echo "Created docker/tutor.env with a generated secret."; \
	fi
	TUTOR_TAG=$$(cat VERSION) docker compose up -d --build --wait
	@echo "Tutor is up at http://localhost:8000 — next: Settings → Model connection → enter http://host.docker.internal:11434/v1"
