# Tutor

Design phase: no application code yet; code arrives with implementation slices.

## Working in this repo

- Product requirements: `docs/product/requirements.md`. Requirements are upstream; do not invent behavior.
- Slice map: `docs/design/phases/README.md`. Template: `docs/design/prompts/slice-design.md`. Contracts registry: `docs/design/contracts.md`. Workflow overview: `docs/design/README.md`.
- Use the global skills for the procedure:
  - designing a slice: `slice-design` (fallback: `~/.agents/skills/slice-design.md`)
  - implementing a slice: `slice-implement` (fallback: `~/.agents/skills/slice-implement.md`)
- Slice review runs with the same model as the running session; do not ask for a model choice (this overrides the global ask-before-spawn rule in this repo).
- Batch design: `./scripts/design_slices.py`; it composes the per-slice prompt and records completed slices in `scripts/design-state.json`. The ordered slice list is the `SLICES` array in that script.
- During a design slice, write the target file under `docs/design/slices/`. Consistency-only edits elsewhere in `docs/design/` are allowed when the slice invalidates something recorded there (stale pointers, dependency lists); list every file touched. No builds or tests.
- During an implementation slice, code and test edits are expected and limited to the slice doc; run the tests it names and label results observed or predicted.
