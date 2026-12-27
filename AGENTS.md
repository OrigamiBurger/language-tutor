# Tutor

Phase 0 implementation in progress: the code tree (`backend/`, `frontend/`) lands with implementation slices; 0a (repo + toolchain) built 2026-12-17.

## Working in this repo

- Product requirements: `docs/product/requirements.md`. Requirements are upstream; do not invent behavior.
- Slice map: `docs/design/phases/README.md`. Template: `docs/design/prompts/slice-design.md`. Contracts registry: `docs/design/contracts.md`. Workflow overview: `docs/design/README.md`.
- Use the global skills for the procedure:
  - planning phases/slices from requirements: `slice-planning` (fallback: `~/.agents/skills/slice-planning.md`)
  - designing a slice: `slice-design` (fallback: `~/.agents/skills/slice-design.md`)
  - implementing a slice: `slice-implement` (fallback: `~/.agents/skills/slice-implement.md`)
  - verifying an implemented slice: `slice-verify` (fallback: `~/.agents/skills/slice-verify.md`)
- Slice review runs with the same model as the running session; do not ask for a model choice (this overrides the global ask-before-spawn rule in this repo).
- Design: `./scripts/design_slices.py` designs one slice per run at the build frontier (the next pending slice whose hard dependencies in `design.config.json` are built; `--all-ready` designs every eligible slice). It reads the ordered slice list, paths, design mode, and state file from `design.config.json`, follows the `slice-design` skill's brief/full tiering, and records a slice done in `scripts/design-state.json` only after the session succeeds and the slice doc reads design ready.
- Batch implement: `./scripts/implement_slices.py`; it runs fresh implementation and read-only verification sessions per slice, validates status/checks/verdict, routes failures into bounded repair attempts, records only independently verified slices as done in `scripts/implement-state.json`, and by default commits and pushes each verified slice. Use `--no-commit`/`--no-push` to disable; commit-enabled runs require a clean working tree.
- During a design slice, write the target file under `docs/design/slices/`. Consistency-only edits elsewhere in `docs/design/` are allowed when the slice invalidates something recorded there (stale pointers, dependency lists); list every file touched. No builds or tests.
- During an implementation slice, code and test edits are expected and limited to the slice doc; run the tests it names and label results observed or predicted.
