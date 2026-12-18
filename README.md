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