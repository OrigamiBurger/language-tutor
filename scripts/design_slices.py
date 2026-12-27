#!/usr/bin/env python3
"""Design slice docs at the build frontier, one fresh opencode session per slice.

Project settings come from design.config.json (or the slice-design skill's
defaults): the project name, ordered slice list, document paths, design mode,
state file, and optional depends_on map. A slice is eligible only when every
hard dependency in depends_on has a slice doc whose status is built. Without a
depends_on map, slices are considered in configuration order.

The design mode follows the slice-design skill: `brief` tiers each slice
(compact brief for local slices, full template + independent review for
contract slices), and `full` uses the full template + review for every slice.
This runner only launches sessions and records state; the session owns the
document. A slice is recorded done only after the session exits successfully
and its slice doc reads design ready. Failed or incomplete runs stay pending
and are retried on the next run.

By default one slice is designed per run (the first eligible pending slice).
Use --force to re-design named slices or --all-ready to design every eligible
pending slice in scope.

Usage:
  ./design_slices.py                    # design the next eligible slice
  ./design_slices.py --all-ready        # design all eligible pending slices
  ./design_slices.py --force 1b 3a      # re-design these slices even if done
  ./design_slices.py --reset 1b         # forget state for a slice
  ./design_slices.py --list             # show state and frontier
"""

import argparse
import copy
import json
import os
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_FILE = REPO_ROOT / "design.config.json"

DEFAULT_CONFIG = {
    "name": REPO_ROOT.name,
    "requirements": "docs/product/requirements.md",
    "template": "docs/design/prompts/slice-design.md",
    "phases_dir": "docs/design/phases",
    "slices_dir": "docs/design/slices",
    "contracts_file": "docs/design/contracts.md",
    "state_file": "scripts/.design-state.json",
    "design_mode": "brief",
}

OPENCODE_CMD = shlex.split(os.environ.get("OPENCODE_CMD", "opencode run"))
OPENCODE_ARGS = shlex.split(os.environ.get("OPENCODE_ARGS", ""))


class ConfigError(Exception):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(message: str) -> None:
    print(message, flush=True)


def display_path(path: Path) -> str:
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(path)


def config_path(config: dict, key: str) -> Path:
    return REPO_ROOT / str(config[key])


def load_config(path: Path) -> dict:
    raw = {}
    if path.exists():
        try:
            raw = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"cannot read {display_path(path)}: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError(f"{display_path(path)} must contain a JSON object")
    config = {**DEFAULT_CONFIG, **raw}

    if config["design_mode"] not in ("brief", "full"):
        raise ConfigError("design_mode must be 'brief' or 'full'")

    raw_slices = config.get("slices")
    if not isinstance(raw_slices, list) or not raw_slices:
        raise ConfigError(
            f"{display_path(path)} must define a non-empty slices list "
            'of {"id": "...", "path": "..."} entries'
        )
    slices = []
    ids = set()
    for entry in raw_slices:
        if not isinstance(entry, dict) or not entry.get("id") or not entry.get("path"):
            raise ConfigError('each slice entry needs "id" and "path"')
        slice_id = str(entry["id"])
        if slice_id in ids:
            raise ConfigError(f"duplicate slice id: {slice_id}")
        ids.add(slice_id)
        slices.append({"id": slice_id, "path": str(entry["path"])})
    config["slices"] = slices

    depends_on = config.get("depends_on")
    if depends_on is None:
        depends_on = {}
    if not isinstance(depends_on, dict):
        raise ConfigError("depends_on must be an object mapping slice ids to lists")
    parsed_deps = {}
    for slice_id, deps in depends_on.items():
        slice_id = str(slice_id)
        if slice_id not in ids:
            raise ConfigError(f"depends_on names unknown slice: {slice_id}")
        if not isinstance(deps, list):
            raise ConfigError(f"depends_on[{slice_id}] must be a list")
        dep_ids = [str(dep) for dep in deps]
        for dep in dep_ids:
            if dep not in ids:
                raise ConfigError(f"depends_on[{slice_id}] names unknown slice: {dep}")
        parsed_deps[slice_id] = dep_ids
    config["depends_on"] = parsed_deps
    config["config_file"] = display_path(path)
    return config


def slice_doc(config: dict, slice_id: str) -> Path:
    entry = {s["id"]: s for s in config["slices"]}[slice_id]
    return config_path(config, "slices_dir") / entry["path"]


def doc_status(doc: Path) -> str:
    try:
        text = doc.read_text()
    except OSError:
        return ""
    for line in text.splitlines():
        if line.startswith("**Status:**"):
            body = line.split("**Status:**", 1)[1].strip().lower()
            for candidate in (
                "design ready",
                "design in progress",
                "building",
                "built",
                "blocked",
                "needs_review",
                "stale",
            ):
                if body.startswith(candidate):
                    return candidate
            return body.split()[0] if body else ""
    return ""


def missing_dependencies(config: dict, slice_id: str) -> list[str]:
    missing = []
    for dep in config["depends_on"].get(slice_id, []):
        if doc_status(slice_doc(config, dep)) != "built":
            missing.append(dep)
    return missing


def load_state(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def restore_state_if_child_changed(expected: dict, path: Path) -> None:
    """The runner owns the design state file; undo a child session's edit."""
    actual = None
    if path.exists():
        try:
            actual = json.loads(path.read_text())
        except json.JSONDecodeError:
            actual = None
    elif not expected:
        return
    if actual != expected:
        log(f"[guard]   {display_path(path)} changed by a child session; restoring runner state")
        save_state(path, expected)


def build_prompt(config: dict, slice_id: str, target: Path) -> str:
    name = config["name"]
    template = display_path(config_path(config, "template"))
    contracts = display_path(config_path(config, "contracts_file"))
    requirements = display_path(config_path(config, "requirements"))
    phases_dir = display_path(config_path(config, "phases_dir"))
    slices_dir = config_path(config, "slices_dir")
    design_dir = display_path(slices_dir.parent)
    archive_dir = display_path(slices_dir.parent / "archive" / slices_dir.name)
    state_file = display_path(config_path(config, "state_file"))
    target_rel = display_path(target)
    mode = config["design_mode"]

    deps = config["depends_on"].get(slice_id)
    if deps is None:
        dep_line = (
            "- Hard dependencies: identify them from the slice doc and the phase map, "
            "then confirm each is built before designing."
        )
    elif not deps:
        dep_line = "- Hard dependencies (design.config.json): none."
    else:
        dep_line = (
            "- Hard dependencies (design.config.json): "
            + ", ".join(deps)
            + ". Confirm each is built."
        )

    if mode == "brief":
        mode_paragraph = (
            "Design mode is `brief`: choose the weight before writing — a compact Slice "
            "brief for a local slice, or a full design for a contract slice."
        )
        weight_block = f"""Weight:
- Contract slice — introduces or changes a shared schema, data model, endpoint, event/SSE contract, prompt contract, wire protocol, security boundary, dependency, or major subsystem, or unlocks several later slices: write a full design using {template}, record every contract it introduces or changes in {contracts} with slice id, date, and supersession, and run the independent fresh-context review. Record the reviewer identity, findings fixed, and unresolved items in the slice doc.
- Local slice — additive UI, one screen/route, a consumer of already-recorded contracts, a contained fix, or a feature that uses only existing interfaces: write the compact Slice brief from the skill. Pre-implementation review is optional when the workflow has a fresh, read-only post-implementation verifier; otherwise run a lightweight fresh-context review.
- When unsure, start as a local brief and reclassify if the implementation will change something another slice depends on."""
        history_paragraph = f"""
If {target_rel} already exists as a historical full design from an earlier design pass, re-plan this slice into a brief before designing: run the `slice-planning` skill first and replace the full design with the brief. Preserve the superseded full design as the project's design workspace requires (see {design_dir}/README.md; this project's archive convention is {archive_dir}/<slice path>, linked as "Full reference").
"""
    else:
        mode_paragraph = (
            "Design mode is `full`: use the full template for every slice and run the "
            "independent review for every slice."
        )
        weight_block = f"""Weight:
- Use the full design template {template} for this slice.
- Record every contract it introduces or changes in {contracts} with slice id, date, and supersession.
- Run the independent fresh-context review and record the reviewer identity, findings fixed, and unresolved items in the slice doc."""
        history_paragraph = ""

    return f"""Design slice {slice_id} for the {name} project.

Load the global `slice-design` skill first (fallback: ~/.agents/skills/slice-design.md) and follow its procedure. {mode_paragraph}

Project configuration: {config["config_file"]}. Document contract: {template}. Contracts registry: {contracts}. Requirements: {requirements}. Phase maps: {phases_dir}. Slice docs: {display_path(slices_dir)}.

Read first — only what this slice needs:
- the skill and {template}
- the phase file under {phases_dir} that lists this slice
- only the rows in {requirements} that this slice cites
- {contracts}: contracts this slice consumes or changes
- dependency slice docs, and the built code, schema, API, events, and tests they name

Frontier and drift check before writing:
{dep_line}
- Confirm the hard dependencies are built. If one is not, stop and report it; do not design around it.
- Compare the slice's premise with the contracts registry and the actual code. If a dependency was renamed, a contract changed, or scope moved, apply the minimal consistency edit and mark affected docs stale, or report the requirements-level decision.

{weight_block}
{history_paragraph}
Write the target file: {target_rel}

Name at least one observable test per requirement ID. Label claims observed, code-derived, or unknown per the skill. Keep edits inside {design_dir}/ — the target file plus minimal consistency-only edits to the design map; list every extra file touched. No code, builds, or tests.

Keep the project's status convention: set the slice status to design ready when complete (not built), and record review provenance when a review ran. The slice is design-ready only when the skill's definition is met for its weight and every required independent review has run and been recorded.

The runner owns {state_file}; do not edit it. Do not pause to ask.
"""


def design_ready(target: Path, slice_id: str) -> bool:
    if not target.exists():
        log(f"[incomplete] {slice_id}: target doc was not written: {display_path(target)}")
        return False
    status = doc_status(target)
    if status != "design ready":
        log(
            f"[incomplete] {slice_id}: slice doc status is "
            f"{status or 'missing'!r}, expected 'design ready'"
        )
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config", metavar="PATH", default=str(DEFAULT_CONFIG_FILE),
                        help="project config (default: design.config.json at the repo root)")
    parser.add_argument("--force", nargs="+", metavar="ID",
                        help="run these slices even if recorded as done")
    parser.add_argument("--reset", nargs="+", metavar="ID",
                        help="forget state for these slices (does not delete files)")
    parser.add_argument("--list", action="store_true",
                        help="show recorded state and frontier eligibility and exit")
    parser.add_argument("--all-ready", action="store_true",
                        help="design every eligible pending slice (default: one slice)")
    parser.add_argument("--through-slice", metavar="ID",
                        help="consider only slices up to and including this slice")
    args = parser.parse_args()

    try:
        config = load_config(Path(args.config).resolve())
    except ConfigError as exc:
        parser.error(str(exc))

    slices = config["slices"]
    slice_by_id = {entry["id"]: entry for entry in slices}
    slice_index = {entry["id"]: index for index, entry in enumerate(slices)}
    state_file = config_path(config, "state_file")
    state = load_state(state_file)

    for sid in (args.reset or []) + (args.force or []):
        if sid not in slice_by_id:
            parser.error(f"unknown slice id: {sid}")

    stop_index = len(slices) - 1
    if args.through_slice:
        if args.through_slice not in slice_by_id:
            parser.error(f"unknown slice id: {args.through_slice}")
        stop_index = slice_index[args.through_slice]
        for sid in args.force or []:
            if slice_index[sid] > stop_index:
                parser.error(
                    f"--force slice {sid} is beyond --through-slice {args.through_slice}"
                )
    scope = slices[:stop_index + 1]
    force = set(args.force or [])

    if args.reset:
        changed = False
        for sid in args.reset:
            if state.pop(sid, None) is not None:
                log(f"[reset]   {sid}")
                changed = True
        if changed:
            save_state(state_file, state)
        return 0

    if args.list:
        for entry in slices:
            sid = entry["id"]
            recorded = state.get(sid, {})
            status = recorded.get("status", "pending")
            missing = missing_dependencies(config, sid)
            ready = "ready" if not missing else "waiting"
            log(
                f"{sid:4} {status:8} {ready:7} "
                f"{display_path(slice_doc(config, sid))}"
            )
            if missing:
                log(f"     needs built: {', '.join(missing)}")
        return 0

    pending = [
        entry for entry in scope
        if state.get(entry["id"], {}).get("status") != "done" or entry["id"] in force
    ]

    if force:
        candidates = [entry for entry in scope if entry["id"] in force]
        blocked = [
            (entry["id"], missing_dependencies(config, entry["id"]))
            for entry in candidates
            if missing_dependencies(config, entry["id"])
        ]
        for sid, missing in blocked:
            log(f"[blocked] {sid}: hard dependencies not built: {', '.join(missing)}")
        if blocked:
            return 1
    else:
        if not pending:
            log("No pending slices in scope; all are recorded done.")
            return 0
        for entry in pending:
            sid = entry["id"]
            missing = missing_dependencies(config, sid)
            if missing:
                log(f"[waiting] {sid}: needs built: {', '.join(missing)}")
        eligible = [
            entry for entry in pending
            if not missing_dependencies(config, entry["id"])
        ]
        if not eligible:
            log("No eligible slice to design; pending slices wait on unbuilt dependencies.")
            return 0
        candidates = eligible if args.all_ready else eligible[:1]

    for entry in candidates:
        slice_id = entry["id"]
        target = slice_doc(config, slice_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        log(f"[design]  {slice_id}  -> {display_path(target)}")

        expected = copy.deepcopy(state)
        try:
            result = subprocess.run(
                [*OPENCODE_CMD, *OPENCODE_ARGS, build_prompt(config, slice_id, target)],
                cwd=REPO_ROOT,
            )
        except FileNotFoundError as exc:
            log(f"[failed]  {slice_id}: {exc}")
            return 127
        restore_state_if_child_changed(expected, state_file)

        if result.returncode != 0:
            log(
                f"[failed]  {slice_id}  (exit {result.returncode}); "
                "state not recorded, will retry on next run"
            )
            return result.returncode
        if not design_ready(target, slice_id):
            log(f"[failed]  {slice_id}: state not recorded, will retry on next run")
            return 1

        state[slice_id] = {"status": "done", "timestamp": now()}
        save_state(state_file, state)
        log(f"[done]    {slice_id}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
