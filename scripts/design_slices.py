#!/usr/bin/env python3
"""Design every slice in order, one fresh opencode session per slice.

State lives in design-state.json next to this script: a slice is only
recorded as done after its opencode run exits successfully, so re-running
resumes where it stopped and a failed slice is retried (not skipped).

Usage:
  ./design_slices.py                 # design all pending slices
  ./design_slices.py --force 1b 3a   # re-run specific slices even if done
  ./design_slices.py --reset 1b      # forget state for a slice (does not delete file)
  ./design_slices.py --list          # show state and exit
"""

import argparse
import json
import os
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = Path(__file__).resolve().parent / "design-state.json"

OPENCODE_CMD = shlex.split(os.environ.get("OPENCODE_CMD", "opencode run"))
OPENCODE_ARGS = shlex.split(os.environ.get("OPENCODE_ARGS", ""))

SLICES = [
    ("0a", "phase-0/0a-repo-toolchain.md"),
    ("0b", "phase-0/0b-django-core.md"),
    ("0c", "phase-0/0c-llm-client.md"),
    ("0d", "phase-0/0d-react-shell.md"),
    ("0e", "phase-0/0e-model-connection.md"),
    ("0f", "phase-0/0f-sse-slice.md"),
    ("1a", "phase-1/1a-data-model.md"),
    ("1b", "phase-1/1b-chat-api.md"),
    ("1c", "phase-1/1c-chat-ui.md"),
    ("1d", "phase-1/1d-stance-prompts.md"),
    ("1e", "phase-1/1e-history-resume.md"),
    ("1f", "phase-1/1f-condensation-e2e.md"),
    ("2a", "phase-2/2a-extraction-spike.md"),
    ("2b", "phase-2/2b-book-library.md"),
    ("2c", "phase-2/2c-page-import.md"),
    ("2d", "phase-2/2d-extraction-api.md"),
    ("2e", "phase-2/2e-confirmation-exercises.md"),
    ("2f", "phase-2/2f-handoff.md"),
    ("3a", "phase-3/3a-socratic.md"),
    ("3b", "phase-3/3b-quiz-generation.md"),
    ("3c", "phase-3/3c-quiz-ui.md"),
    ("3d", "phase-3/3d-flashcards.md"),
    ("3e", "phase-3/3e-srs.md"),
    ("3f", "phase-3/3f-progress-v1.md"),
    ("3g", "phase-3/3g-regression.md"),
    ("4a", "phase-4/4a-stt-feasibility.md"),
    ("4b", "phase-4/4b-voice-infra.md"),
    ("4c", "phase-4/4c-tts-playback.md"),
    ("4d", "phase-4/4d-handsfree.md"),
    ("4e", "phase-4/4e-roleplay.md"),
    ("4f", "phase-4/4f-pronunciation.md"),
    ("5a", "phase-5/5a-lessons.md"),
    ("5b", "phase-5/5b-profile-memory.md"),
    ("5c", "phase-5/5c-progress-dashboard.md"),
    ("5d", "phase-5/5d-settings.md"),
    ("5e", "phase-5/5e-export-delete.md"),
    ("5f", "phase-5/5f-onboarding-empty.md"),
    ("6a", "phase-6/6a-docker-image.md"),
    ("6b", "phase-6/6b-compose-networking.md"),
    ("6c", "phase-6/6c-one-command.md"),
    ("7a", "phase-7/7a-performance.md"),
    ("7b", "phase-7/7b-accessibility.md"),
    ("7c", "phase-7/7c-failure-paths.md"),
    ("7d", "phase-7/7d-release-gates.md"),
]


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def build_prompt(slice_id: str, target: str) -> str:
    return f"""Design slice {slice_id} for the Tutor project.

Read these first:
- ~/.agents/skills/slice-design.md (procedure, including the mandatory independent review)
- docs/design/prompts/slice-design.md (document template and project constraints)
- docs/design/contracts.md (accepted contracts; inherit them, do not redefine)
- the phase file under docs/design/phases/ that lists this slice
- docs/product/requirements.md (requirements are upstream; cite ids)
- any existing design files under docs/design/slices/ that this slice depends on

Write the target file: {target}

Follow the template exactly, name at least one test for every requirement id in the Tests section, and do not edit outside docs/design/. Minimal consistency-only edits elsewhere in docs/design/ are allowed when this slice invalidates something recorded there; list every extra file touched.

The slice is not complete until the independent review has run and its findings are recorded in the document.

Use the same model as this session for the reviewer; do not pause to ask."""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", nargs="+", metavar="ID",
                        help="run these slices even if recorded as done")
    parser.add_argument("--reset", nargs="+", metavar="ID",
                        help="forget state for these slices (does not delete files)")
    parser.add_argument("--list", action="store_true",
                        help="show recorded state and exit")
    args = parser.parse_args()

    known_ids = {sid for sid, _ in SLICES}
    state = load_state()

    for sid in (args.reset or []) + (args.force or []):
        if sid not in known_ids:
            parser.error(f"unknown slice id: {sid}")

    if args.reset:
        for sid in args.reset:
            if state.pop(sid, None) is not None:
                print(f"[reset]   {sid}")
        save_state(state)
        return 0

    if args.list:
        for sid, file in SLICES:
            entry = state.get(sid)
            status = entry["status"] if entry else "pending"
            when = entry.get("timestamp", "") if entry else ""
            print(f"{sid:4} {status:8} {when:25} docs/design/slices/{file}")
        return 0

    force = set(args.force or [])
    cmd = [*OPENCODE_CMD, *OPENCODE_ARGS]

    for slice_id, file in SLICES:
        target = REPO_ROOT / "docs" / "design" / "slices" / file

        if slice_id not in force and state.get(slice_id, {}).get("status") == "done":
            print(f"[skip]    {slice_id}  ({target.relative_to(REPO_ROOT)})")
            continue

        target.parent.mkdir(parents=True, exist_ok=True)
        print(f"[design]  {slice_id}  -> {target.relative_to(REPO_ROOT)}")

        result = subprocess.run([*cmd, build_prompt(slice_id, str(target))],
                                cwd=REPO_ROOT)
        if result.returncode != 0:
            print(f"[failed]  {slice_id}  (exit {result.returncode}); "
                  "state not recorded, will retry on next run", file=sys.stderr)
            return result.returncode

        state[slice_id] = {
            "status": "done",
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        save_state(state)

    return 0


if __name__ == "__main__":
    sys.exit(main())
