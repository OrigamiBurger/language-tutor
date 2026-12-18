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
