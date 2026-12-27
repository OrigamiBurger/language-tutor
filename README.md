# Tutor — Language Learning App

A local-first language tutor for English speakers learning **Mexican Spanish** or **Korean** (CEFR A1–B2), built around real textbook exercises, voice conversation, and deliberate practice.

**Status:** Phase 0 implementation in progress. Slice 0a (repo + toolchain) is built; the Django backend, React shell, and model connection arrive with slices 0b–0f.

**Start here:** [docs/README.md](docs/README.md)

## Prerequisites

- [uv](https://docs.astral.sh/uv/) — Python toolchain; Python 3.13 is pinned via `backend/.python-version`
- Node.js ≥ 22.12 (`.nvmrc` = `22`; `nvm use` picks it up)
- pnpm 12 — pinned exactly via `frontend/package.json` `packageManager`; pnpm switches to it automatically
- `make`, `git`

## Quickstart

```sh
make check   # the one command: installs deps, then lint + format-check + typecheck + tests
make dev     # frontend dev server at http://localhost:5173 (loopback only)
make doctor  # print uv/python/node/pnpm versions
```

`make check` depends on `make setup` (dependency install + `.env` created from `.env.example`), so a fresh clone runs the whole check suite with the single command above. `make` with no target prints the target list; `make clean` removes caches and build artifacts.

The backend dev server (`make dev-backend`) lands with slice 0b.

## Run with Docker

The packaged app: one command on a machine with Docker and a host Ollama — no Python, no Node, no pnpm. The app serves its own assets and talks only to the model endpoint you configure — nothing else leaves the machine.

**Prerequisites:** Docker with the compose v2 plugin (`docker compose version`); a host Ollama (or any OpenAI-compatible `/v1` endpoint); `make`. Nothing else.

### 1. Start Ollama beyond loopback — first

The container reaches the host model over the Docker bridge, so Ollama must listen beyond `127.0.0.1`:

```sh
OLLAMA_HOST=0.0.0.0:11434 ollama serve   # or the service equivalent
ollama pull qwen2.5:14b                  # illustrative (the A5 7–14B class); any chat model works
```

A vision-capable model also covers textbook page extraction. **LAN-exposure note:** `0.0.0.0` makes the model API reachable from your LAN with no authentication. The narrow option is a host-firewall rule allowing only the Docker bridge subnet to port 11434.

### 2. One command

```sh
make run
```

First run builds the image (tagged `tutor:<VERSION>` from the repo-root `VERSION` file), creates `docker/tutor.env` with a locally generated secret when it is absent, and returns only when the container reports healthy — then prints the URL and the next step.

### 3. Connect the model

Open `http://localhost:8000` → **Settings → Model connection** → enter `http://host.docker.internal:11434/v1` → **Fetch Available Models** → select your model → **Save** → **Test connection**. If the endpoint needs an API key, enter it in the panel — never in an env file or any environment variable.

Two cosmetic surprises, neither a bug:

- The **remote-endpoint warning** fires for `host.docker.internal`: traffic genuinely leaves the container's network namespace — the endpoint is still on this machine.
- The panel's empty-state example names the dev URL `127.0.0.1:11434` — dev-oriented copy; use the packaged URL above.

### 4. Data and lifecycle

Learner data (SQLite + page images) lives on the named volume `tutor-data` — local disk, outside the image. It survives `docker compose restart` and full recreate.

- Safe stop: `docker compose down` (**without** `-v`).
- **Warning: `docker compose down -v` destroys all learner data.**
- Do not run `docker compose config` on a shared screen — it echoes the env file, secret included.

### 5. Troubleshooting

- **Model unreachable:** check the Ollama **bind** first (`OLLAMA_HOST` beyond loopback), then the host firewall (bridge → 11434), then Docker ≥ 20.10 for `host-gateway`.
- **Port 8000 busy:** free it or adjust the publish mapping (host-side; `BACKEND_PORT` is deliberately not offered in `docker/tutor.env`).
- **Container exits with a secret error:** `docker/tutor.env` still holds the placeholder — set a real value with `openssl rand -hex 32`.
- **`make run` errors:** Docker engine running? compose v2 present?