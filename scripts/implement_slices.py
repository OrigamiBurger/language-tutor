#!/usr/bin/env python3
"""Implement every slice in order, one fresh opencode session per attempt.

The runner is the only writer of implement-state.json. A slice is marked done
only when the runner can confirm it independently:

1. the implementation session exits and leaves a truthful outcome record;
2. the slice doc says built and the project checks pass (deterministic gate);
3. a fresh read-only verifier session returns a passing semantic verdict.

Failures are fed into a bounded repair loop (fresh implementation session with
the findings). If a slice remains unbuilt, the runner records blocked/failed and
continues with other slices whose hard prerequisites are already built. A slice
whose prerequisites are not built is skipped rather than launched into a
guaranteed preflight stop.

Usage:
  ./implement_slices.py                 # implement all pending/blocked/failed slices
  ./implement_slices.py --force 1b 3a   # re-run specific slices even if done
  ./implement_slices.py --reset 1b      # forget state for a slice (does not delete code)
  ./implement_slices.py --list          # show state and exit
  ./implement_slices.py --through-phase 1  # stop after the last slice of phase 1 (inclusive)
  ./implement_slices.py --through-slice 1f # stop after slice 1f (inclusive)
  ./implement_slices.py --only 2b         # consider only these slices

By default each verified slice is committed and pushed. Use --no-commit to
disable both, or --no-push to commit locally without pushing. A commit-enabled
run requires a clean working tree (the runner's state file is exempt).
"""

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = Path(__file__).resolve().parent / "implement-state.json"
RESULTS_DIR = Path(__file__).resolve().parent / "implement-results"

OPENCODE_CMD = shlex.split(os.environ.get("OPENCODE_CMD", "opencode run"))
OPENCODE_ARGS = shlex.split(os.environ.get("OPENCODE_ARGS", ""))
CHECK_CMD = shlex.split(os.environ.get("CHECK_CMD", "make check"))
DEFAULT_MAX_ATTEMPTS = 3
MAX_VERIFIER_TRIES = 2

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

# Hard prerequisites used by the scheduler. These are the slices whose
# artifacts must exist before a slice can be implemented at all; inherited
# contracts, precedents, and verification environments are left to the slice's
# own preflight and to the independent verifier. In particular, 6a-c are
# allowed to run against the built subset because they import nothing from the
# unbuilt UI slices (6a's own preflight records this).
DEPENDS_ON = {
    "0a": [],
    "0b": ["0a"],
    "0c": ["0a", "0b"],
    "0d": ["0a", "0b", "0c"],
    "0e": ["0a", "0b", "0c", "0d"],
    "0f": ["0a", "0b", "0c", "0d"],
    "1a": ["0a", "0b"],
    "1b": ["0b", "0c", "1a"],
    "1c": ["0d", "0f", "1a", "1b"],
    "1d": ["1a", "1b", "1c"],
    "1e": ["1a", "1b", "1c", "1d"],
    "1f": ["0e", "1a", "1b", "1c", "1d", "1e"],
    "2a": ["0a", "0b", "0c", "0e"],
    "2b": ["0a", "0b", "0d", "1a"],
    "2c": ["0a", "0b", "0d", "1a", "2b"],
    "2d": ["0a", "0b", "0c", "0d", "1a", "2b", "2c"],
    "2e": ["0a", "0b", "0d", "1a", "1e", "2b", "2c", "2d"],
    "2f": ["1c", "1d", "1e", "1f", "2b", "2c", "2d", "2e"],
    "3a": ["1c", "1d", "1f", "2f"],
    "3b": ["1d", "1e", "1f", "2b", "2c", "2e"],
    "3c": ["0e", "1c", "1d", "1e", "1f", "2c", "2d", "2e", "2f", "3a", "3b"],
    "3d": ["1c", "1f", "2b", "2c", "2e", "3b", "3c"],
    "3e": ["1f", "3d"],
    "3f": ["1f", "2b", "2e", "2f", "3a", "3b", "3c", "3d", "3e"],
    "3g": ["1b", "1c", "1e", "1f", "2e", "2f", "3a", "3b", "3c", "3d", "3e", "3f"],
    "4a": ["0a", "0d"],
    "4b": ["0e", "0f", "1c", "1e", "2f", "4a"],
    "4c": ["1c", "3d", "3e", "4a", "4b"],
    "4d": ["1c", "1f", "2f", "3a", "4a", "4b", "4c"],
    "4e": ["1c", "1d", "1f", "4b", "4c", "4d"],
    "4f": ["1c", "1f", "2e", "3d", "3e", "4a", "4b", "4c", "4d"],
    "5a": ["1c", "1d", "1e", "1f", "2b", "2c", "2e", "3b", "3c", "3d", "3g", "4c", "4f"],
    "5b": ["1c", "1d", "1e", "1f", "2e", "3b", "3c", "3d", "4b", "4c", "4e", "4f", "5a"],
    "5c": ["1c", "1e", "1f", "2b", "2e", "3a", "3b", "3c", "3d", "3e", "3f", "4f", "5b"],
    "5d": ["0e", "1c", "1d", "1f", "2b", "2c", "3a", "3c", "4b", "4c", "4d", "4e", "5a", "5b"],
    "5e": ["0e", "1c", "1e", "1f", "2b", "2c", "2e", "3b", "3c", "3d", "3e", "4f", "5a", "5b", "5c", "5d"],
    "5f": ["0e", "1c", "1e", "1f", "2b", "2c", "3c", "3d", "3e", "3f", "4b", "4f", "5a", "5b", "5c", "5d", "5e"],
    "6a": ["0a", "0b", "0d"],
    "6b": ["6a"],
    "6c": ["6a", "6b"],
}

# Phase 7 runs against the whole built application (phases 0-6).
_APP_SLICES = [sid for sid, _ in SLICES if not sid.startswith("7")]
DEPENDS_ON["7a"] = _APP_SLICES
DEPENDS_ON["7b"] = _APP_SLICES + ["1f"]
DEPENDS_ON["7c"] = _APP_SLICES
DEPENDS_ON["7d"] = _APP_SLICES + ["7a", "7b", "7c"]

SLICE_BY_ID = dict(SLICES)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(message: str) -> None:
    print(message, flush=True)


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}


def serialize_state(state: dict) -> str:
    return json.dumps(state, indent=2, sort_keys=True) + "\n"


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_name(STATE_FILE.name + ".tmp")
    tmp.write_text(serialize_state(state))
    tmp.replace(STATE_FILE)


def restore_state_if_child_changed(state: dict) -> None:
    """The runner owns state.json; undo any child session's accidental edit."""
    expected = state
    actual = None
    if STATE_FILE.exists():
        try:
            actual = json.loads(STATE_FILE.read_text())
        except json.JSONDecodeError:
            actual = None
    elif not expected:
        return
    if actual != expected:
        log("[guard] implement-state.json changed by a child session; restoring runner state")
        save_state(state)


def doc_path(slice_id: str) -> Path:
    return REPO_ROOT / "docs" / "design" / "slices" / SLICE_BY_ID[slice_id]


def doc_status(doc: Path) -> str:
    for line in doc.read_text().splitlines():
        if line.startswith("**Status:**"):
            body = line.split("**Status:**", 1)[1].strip().lower()
            for candidate in ("design ready", "built", "building", "blocked", "stale"):
                if body.startswith(candidate):
                    return candidate
            return body.split()[0] if body else ""
    return ""


def truncate(text: str, limit: int = 4000) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated]"


def run_process(cmd: list[str]) -> tuple[int, str]:
    try:
        result = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            text=True,
            capture_output=True,
        )
        return result.returncode, (result.stdout or "") + (result.stderr or "")
    except FileNotFoundError as exc:
        return 127, str(exc)
    except OSError as exc:
        return 126, str(exc)


def repo_fingerprint() -> str:
    """Hash the working tree's tracked + untracked (non-ignored) file contents."""
    rc, out = run_process(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"])
    if rc != 0:
        return "unavailable"
    digest = hashlib.sha256()
    names = []
    for name in out.split("\0"):
        if not name:
            continue
        if name.startswith(".impl-") or name.startswith("scripts/implement-results/"):
            continue
        names.append(name)
    for name in sorted(names):
        digest.update(name.encode() + b"\0")
        path = REPO_ROOT / name
        try:
            digest.update(path.read_bytes())
        except OSError:
            digest.update(b"<missing>")
        digest.update(b"\0")
    return digest.hexdigest()


def slice_title(slice_id: str) -> str:
    doc = doc_path(slice_id)
    try:
        for line in doc.read_text().splitlines():
            if line.startswith("# "):
                return line[2:].strip()
    except OSError:
        pass
    return f"Slice {slice_id}"


def git_dirty_lines(ignore_state: bool = False) -> list[str]:
    rc, out = run_process(["git", "status", "--porcelain"])
    if rc != 0:
        return [out.strip() or "git status failed"]
    dirty = []
    for line in out.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if ignore_state and path == "scripts/implement-state.json":
            continue
        dirty.append(line)
    return dirty


def git_preflight(push: bool) -> str | None:
    dirty = git_dirty_lines(ignore_state=True)
    if dirty:
        sample = "; ".join(dirty[:8])
        more = f" (+{len(dirty) - 8} more)" if len(dirty) > 8 else ""
        return (
            "working tree has uncommitted changes: "
            + sample
            + more
            + ". Commit or stash them, or use --no-commit."
        )
    if push:
        rc, _ = run_process(
            ["git", "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"]
        )
        if rc != 0:
            return "no upstream branch configured; set one or use --no-push."
    return None


def git_commit_and_push(slice_id: str, push: bool) -> tuple[bool, str]:
    dirty = git_dirty_lines()
    if not dirty:
        return True, "no working-tree changes to commit"
    rc, out = run_process(["git", "add", "-A"])
    if rc != 0:
        return False, "git add failed: " + truncate(out, 1500)
    title = slice_title(slice_id)
    body = "Verified by scripts/implement_slices.py (mechanical gate + slice-verify)."
    rc, out = run_process(["git", "commit", "-m", title, "-m", body])
    if rc != 0:
        return False, "git commit failed: " + truncate(out, 1500)
    rc, hash_out = run_process(["git", "rev-parse", "--short", "HEAD"])
    commit_hash = hash_out.strip() if rc == 0 else "?"
    message = f"committed {commit_hash} ({title})"
    if push:
        rc, out = run_process(["git", "push"])
        if rc != 0:
            return False, message + "; push failed: " + truncate(out, 1500)
        message += "; pushed"
    return True, message


def result_path(slice_id: str, kind: str) -> Path:
    return RESULTS_DIR / f"{slice_id}-{kind}.json"


def clear_result(slice_id: str, kind: str) -> None:
    path = result_path(slice_id, kind)
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def read_result(slice_id: str, kind: str) -> dict | None:
    path = result_path(slice_id, kind)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("slice") != slice_id:
        return None
    return data


def format_findings(findings: list) -> str:
    lines = []
    for finding in findings or []:
        if not isinstance(finding, dict):
            continue
        severity = str(finding.get("severity", "unknown"))
        requirement = str(finding.get("requirement", ""))
        detail = str(finding.get("detail", ""))
        evidence = str(finding.get("evidence", ""))
        lines.append(
            f"  - [{severity}] {requirement}: {detail}"
            + (f" (evidence: {evidence})" if evidence else "")
        )
    return "\n".join(lines)


def build_implement_prompt(
    slice_id: str,
    file: str,
    attempt: int,
    max_attempts: int,
    feedback: str,
) -> str:
    repair = ""
    if feedback:
        repair = f"""
This is repair attempt {attempt} of {max_attempts}. Fix the problems below within this
slice's scope; do not redesign the slice or expand scope:

{truncate(feedback, 5000)}
"""
    else:
        repair = f"\nThis is attempt {attempt} of {max_attempts}.\n"

    return f"""Implement slice {slice_id} for the Tutor project.

Read these first:
- ~/.agents/skills/slice-implement.md (procedure, execution discipline, runner contract)
- docs/design/prompts/slice-implement.md (short project contract)
- docs/design/slices/{file} (the spec and the plan — do not write a separate plan)

Consult only as this slice needs them:
- docs/design/contracts.md (rows this slice consumes or changes)
- the phase file under docs/design/phases/ for this phase
- docs/product/requirements.md (only the requirement IDs this slice cites)
- the existing code and tests the slice names

The slice doc is the plan. Keep preflight focused; after it, begin implementing immediately. Do not write an .impl-*-plan.md or assertion table, and do not narrate the whole implementation before making edits.
{repair}
Implement in the slice doc's order: data -> API/events -> prompts -> UI/state -> failure modes. Add exactly the tests the slice names; no extra scope. If a requirement is impossible as written, stop and escalate — do not invent behavior.

Run the slice's named tests and the project checks. Label every result observed / predicted / unknown. Update the slice doc's status line to building at the start and built at the end, keeping the review provenance; record observed test results, deviations, and contract changes (registry append + stale marks on dependent slice docs) per the skill.

Before finishing, write scripts/implement-results/{slice_id}-implement.json per the skill's Runner contract. Use outcome blocked if a dependency, environment, or human precondition is missing; use needs-work if the slice is incomplete for a code reason; use built only when the implementation, named tests, and make check pass and the slice doc says built.

Do not edit scripts/implement-state.json and do not call implement_slices.py --reset. Do not pause to ask."""


def build_verify_prompt(slice_id: str, file: str, mechanical: str) -> str:
    return f"""Independently verify slice {slice_id} for the Tutor project.

Read the slice doc first:
- ~/.agents/skills/slice-verify.md (the verification procedure and verdict contract)
- docs/design/prompts/slice-verify.md (project verification contract)
- docs/design/slices/{file} (the slice doc — the acceptance criteria)

Then inspect only what the slice requires:
- docs/design/contracts.md (rows this slice consumes or changes)
- docs/design/phases/ (the phase file for this slice)
- docs/product/requirements.md (the requirement IDs this slice cites)
- scripts/implement-results/{slice_id}-implement.json (implementation outcome, if present)
- the current git diff and the files it touches

Do not survey unrelated slices. Focus on falsifying this slice's acceptance criteria. The runner already ran the project checks; do not rerun the full suite unless you need to reproduce a specific failure or verify a targeted test.

Deterministic gate report from the runner:
{truncate(mechanical, 3000)}

This is read-only verification. Do not edit source, tests, docs, configuration, or scripts/implement-state.json. Do not fix findings. Write exactly one file: scripts/implement-results/{slice_id}-verify.json, following the verdict contract in the skill. Use verdict pass only if the feature the slice specifies is actually present, wired, and tested; use needs-work for missing/wrong implementation; use blocked for an external precondition or environment that prevents verification.

Do not pause to ask."""


def run_verification(
    slice_id: str,
    file: str,
    mechanical: str,
    state: dict,
) -> tuple[str, str]:
    """Return (verdict, detail). verdict is pass|needs-work|blocked|failure."""
    last_detail = ""
    for attempt in range(1, MAX_VERIFIER_TRIES + 1):
        clear_result(slice_id, "verify")
        before = repo_fingerprint()
        rc, output = run_process([*OPENCODE_CMD, *OPENCODE_ARGS, build_verify_prompt(slice_id, file, mechanical)])
        restore_state_if_child_changed(state)
        after = repo_fingerprint()
        if after != before:
            return "failure", "Verifier modified the repository; it must be read-only."
        if rc != 0:
            last_detail = f"Verifier session exited {rc}:\n{truncate(output, 2000)}"
            continue
        verdict = read_result(slice_id, "verify")
        if verdict is None:
            last_detail = "Verifier produced no valid verdict file."
            continue
        value = str(verdict.get("verdict", ""))
        if value not in {"pass", "needs-work", "blocked"}:
            last_detail = f"Verifier returned unknown verdict: {value!r}."
            continue
        findings = verdict.get("findings") or []
        blockers = [
            f for f in findings
            if isinstance(f, dict) and str(f.get("severity", "")).lower() in {"blocker", "important"}
        ]
        if value == "pass" and blockers:
            value = "needs-work"
            last_detail = "Verifier said pass but listed blocker/important findings."
        else:
            last_detail = ""

        if value == "pass":
            return "pass", str(verdict.get("summary", "")).strip()
        if value == "blocked":
            unable = verdict.get("unable_to_verify") or []
            detail = str(verdict.get("summary", "")).strip()
            if unable:
                detail += "\nUnable to verify: " + "; ".join(str(x) for x in unable)
            return "blocked", detail
        lines = [str(verdict.get("summary", "")).strip()]
        formatted = format_findings(findings)
        if formatted:
            lines.append(formatted)
        return "needs-work", "\n".join(line for line in lines if line)
    return "failure", last_detail or "Verifier failed without a verdict."


def mechanical_gate(slice_id: str, file: str, before_fp: str) -> tuple[bool, str]:
    doc = doc_path(slice_id)
    status = doc_status(doc)
    lines = [f"slice doc status: {status or 'missing'!s} (required: built)"]
    ok = status == "built"

    after_session_fp = repo_fingerprint()
    changed = after_session_fp != before_fp

    if status == "built" or changed:
        rc, check_output = run_process(CHECK_CMD)
        if rc == 0:
            lines.append(f"project check ({' '.join(CHECK_CMD)}): passed")
        else:
            ok = False
            lines.append(
                f"project check ({' '.join(CHECK_CMD)}): failed (exit {rc})\n"
                + truncate(check_output, 2500)
            )
    else:
        lines.append(
            f"project check ({' '.join(CHECK_CMD)}): skipped "
            "(no working-tree change and slice status is not built)"
        )
    if not changed:
        lines.append(
            "working tree: no tracked/untracked file content changed during this attempt"
        )
    return ok, "\n".join(lines)


def process_slice(
    slice_id: str,
    file: str,
    state: dict,
    max_attempts: int,
) -> tuple[str, str, int]:
    """Run implementation + validation + verification, with bounded repair.

    Returns (status, reason, attempts_used).
    """
    feedback = ""
    last_reason = ""

    for attempt in range(1, max_attempts + 1):
        log(f"[attempt] {slice_id} {attempt}/{max_attempts} (implement)")
        clear_result(slice_id, "implement")
        clear_result(slice_id, "verify")
        before = repo_fingerprint()
        rc, output = run_process(
            [*OPENCODE_CMD, *OPENCODE_ARGS, build_implement_prompt(slice_id, file, attempt, max_attempts, feedback)]
        )
        restore_state_if_child_changed(state)
        outcome = read_result(slice_id, "implement")

        if outcome and str(outcome.get("outcome", "")) == "blocked":
            blockers = outcome.get("blockers") or []
            reason = str(outcome.get("summary", "")).strip()
            if blockers:
                reason += "\nBlockers: " + "; ".join(str(b) for b in blockers)
            return "blocked", reason or "Implementation session reported blocked.", attempt

        if rc != 0:
            last_reason = f"Implementation session exited {rc}:\n{truncate(output, 2000)}"
            feedback = last_reason
            log(f"[failed]  {slice_id} attempt {attempt}: session exit {rc}")
            continue

        if outcome and str(outcome.get("outcome", "")) == "needs-work":
            blockers = outcome.get("blockers") or []
            reason = str(outcome.get("summary", "")).strip()
            if blockers:
                reason += "\nRemaining work: " + "; ".join(str(b) for b in blockers)
            last_reason = reason or "Implementation session reported needs-work."
            feedback = last_reason
            log(f"[retry]   {slice_id} attempt {attempt}: implementation reported needs-work")
            continue

        valid, mechanical = mechanical_gate(slice_id, file, before)
        if not valid:
            last_reason = "Mechanical gate failed:\n" + mechanical
            feedback = last_reason
            log(f"[retry]   {slice_id} attempt {attempt}: mechanical gate failed")
            continue

        log(f"[verify]  {slice_id} attempt {attempt}")
        verdict, detail = run_verification(slice_id, file, mechanical, state)
        if verdict == "pass":
            return "done", detail or "Independent verification passed.", attempt
        if verdict == "blocked":
            return "blocked", detail or "Verifier reported blocked.", attempt
        if verdict == "needs-work":
            last_reason = "Verifier requested changes:\n" + detail
            feedback = last_reason
            log(f"[retry]   {slice_id} attempt {attempt}: verifier found issues")
            continue

        last_reason = "Verification failed:\n" + detail
        feedback = last_reason
        log(f"[retry]   {slice_id} attempt {attempt}: verification infrastructure failed")

    return "failed", last_reason or "Exhausted attempts without a passing verification.", max_attempts


def dependencies_done(state: dict, slice_id: str) -> bool:
    return all(state.get(dep, {}).get("status") == "done" for dep in DEPENDS_ON.get(slice_id, []))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", nargs="+", metavar="ID",
                        help="run these slices even if recorded as done")
    parser.add_argument("--reset", nargs="+", metavar="ID",
                        help="forget state for these slices (does not delete code)")
    parser.add_argument("--list", action="store_true", help="show state and exit")
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS,
                        help=f"implementation/repair attempts per slice per run (default {DEFAULT_MAX_ATTEMPTS})")
    parser.add_argument("--through-phase", type=int, metavar="N",
                        help="stop after the last slice of phase N (inclusive)")
    parser.add_argument("--through-slice", metavar="ID",
                        help="stop after this slice (inclusive)")
    parser.add_argument("--only", nargs="+", metavar="ID",
                        help="consider only these slices (still require their prerequisites)")
    parser.add_argument("--commit", action=argparse.BooleanOptionalAction, default=True,
                        help="commit each verified slice (default: enabled)")
    parser.add_argument("--push", action=argparse.BooleanOptionalAction, default=None,
                        help="push after each slice commit (default: follows --commit)")
    args = parser.parse_args()

    commit = args.commit
    push = commit if args.push is None else args.push
    if push and not commit:
        parser.error("--push requires --commit; use --no-push with --no-commit")

    known_ids = {sid for sid, _ in SLICES}
    slice_index = {sid: index for index, (sid, _) in enumerate(SLICES)}
    state = load_state()

    if args.through_phase is not None and args.through_slice:
        parser.error("use only one of --through-phase and --through-slice")

    for sid in (args.reset or []) + (args.force or []) + (args.only or []):
        if sid not in known_ids:
            parser.error(f"unknown slice id: {sid}")

    if args.max_attempts < 1:
        parser.error("--max-attempts must be at least 1")

    stop_index = len(SLICES) - 1
    stop_label = None
    if args.through_slice:
        if args.through_slice not in known_ids:
            parser.error(f"unknown slice id: {args.through_slice}")
        stop_index = slice_index[args.through_slice]
        stop_label = args.through_slice
    elif args.through_phase is not None:
        phase_indexes = [
            index for index, (sid, _) in enumerate(SLICES)
            if int(sid[0]) == args.through_phase
        ]
        if not phase_indexes:
            parser.error(f"unknown phase: {args.through_phase}")
        stop_index = max(phase_indexes)
        stop_label = SLICES[stop_index][0]

    if stop_label is not None:
        for sid in args.force or []:
            if slice_index[sid] > stop_index:
                parser.error(f"--force slice {sid} is beyond --through limit {stop_label}")

    scope = SLICES[:stop_index + 1]
    only = set(args.only or [])
    if only:
        if stop_label is not None:
            for sid in only:
                if slice_index[sid] > stop_index:
                    parser.error(f"--only slice {sid} is beyond --through limit {stop_label}")
        scope = [entry for entry in scope if entry[0] in only]

    if args.reset:
        for sid in args.reset:
            if state.pop(sid, None) is not None:
                print(f"[reset]   {sid}")
        save_state(state)
        return 0

    if args.list:
        for sid, file in SLICES:
            entry = state.get(sid, {})
            status = entry.get("status", "pending")
            attempts = entry.get("attempts", 0)
            ready = "ready" if dependencies_done(state, sid) else "waiting"
            print(f"{sid:4} {status:8} {ready:7} attempts={attempts}  docs/design/slices/{file}")
            reason = str(entry.get("reason", "")).strip()
            if reason:
                first_line = reason.splitlines()[0]
                print(f"     reason: {truncate(first_line, 160)}")
        return 0

    force = set(args.force or [])
    attempted: set[str] = set()
    has_work = any(
        (state.get(sid, {}).get("status") != "done" or sid in force)
        and dependencies_done(state, sid)
        for sid, _ in scope
    )
    if commit and has_work:
        problem = git_preflight(push)
        if problem:
            log(f"[git]     {problem}")
            return 1
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    if stop_label is not None and stop_index < len(SLICES) - 1:
        log(f"[limit]   stopping after {stop_label} (inclusive)")

    while True:
        ready = None
        for sid, file in scope:
            if sid in attempted:
                continue
            if state.get(sid, {}).get("status") == "done" and sid not in force:
                continue
            if dependencies_done(state, sid):
                ready = (sid, file)
                break

        if ready is None:
            break

        sid, file = ready
        attempted.add(sid)
        log(f"[implement] {sid}  -> docs/design/slices/{file}")

        try:
            status, reason, attempts_used = process_slice(sid, file, state, args.max_attempts)
        except Exception as exc:  # keep the batch running; record the failure
            status, reason, attempts_used = "failed", f"Runner exception: {exc!r}", 0

        state[sid] = {
            "status": status,
            "timestamp": now(),
            "attempts": attempts_used,
            "reason": reason,
        }
        save_state(state)
        log(f"[{status}] {sid}: {truncate(reason.splitlines()[0] if reason else '', 180)}")

        if status == "done":
            if commit:
                ok, detail = git_commit_and_push(sid, push)
                log(f"[git]     {sid}: {truncate(detail, 400)}")
                if not ok:
                    return 1
            continue

        if commit:
            dirty = git_dirty_lines(ignore_state=True)
            if dirty:
                log(
                    f"[git]     stopping: {sid} is {status} and left uncommitted "
                    "changes; resolve them before continuing"
                )
                return 1

    incomplete = [sid for sid, _ in scope if state.get(sid, {}).get("status") != "done"]
    counts: dict[str, int] = {}
    for sid, _ in scope:
        status = state.get(sid, {}).get("status", "pending")
        counts[status] = counts.get(status, 0) + 1
    scope_label = f" through {stop_label}" if stop_label is not None else ""
    log(f"Summary{scope_label}: " + ", ".join(f"{key}={counts[key]}" for key in sorted(counts)))
    if stop_index < len(SLICES) - 1:
        later = [sid for sid, _ in SLICES[stop_index + 1:] if state.get(sid, {}).get("status") != "done"]
        log(f"Stopped before {SLICES[stop_index + 1][0]}; {len(later)} later slice(s) untouched.")
    if incomplete:
        log("Incomplete: " + ", ".join(incomplete))
    return 0 if not incomplete else 1


if __name__ == "__main__":
    sys.exit(main())
