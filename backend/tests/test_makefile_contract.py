"""T-6c-1: the one-command `make run` contract, static parse (6c decisions 1/2/3/4/5/8).

Parses the Makefile: `run` is .PHONY with no prerequisites (independent of
setup/check — the clean-machine premise is Docker + Ollama + make only); the
VERSION guard leads the recipe (a bare `cat` failure would not propagate);
the tag export is `$$`-escaped (a bare `$(cat` would expand to empty under
make); `docker compose up -d --build --wait` gates on 6a's healthcheck; the
env self-heal references example + real file, generates the secret locally
(openssl → /dev/urandom fallback), never echoes it, checks non-empty before
substituting and removes the half-created file on failure; no destructive
compose command anywhere; the `docker compose` v2 form only. No Docker daemon
— hermetic inside `make test` (6a's T-6a-5 / 6b's T-6b-1 precedent).
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_run_target_contract() -> None:
    text = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    lines = text.splitlines()

    # Decision 1: `run` is declared .PHONY and has no prerequisites.
    phony = [line for line in lines if line.startswith(".PHONY:")]
    assert phony and any(re.search(r"(^|\s)run(\s|$)", line) for line in phony), (
        "`run` is not declared .PHONY"
    )
    run_line = [line for line in lines if re.match(r"^run\s*:", line)]
    assert run_line, "no `run` target in the Makefile"
    assert re.match(r"^run:\s*$", run_line[0]), "`run` must have no prerequisites"

    # The recipe: tab-indented lines after `run:` (make's recipe boundary).
    idx = lines.index(run_line[0])
    recipe_lines: list[str] = []
    for line in lines[idx + 1 :]:
        if line.startswith("\t"):
            recipe_lines.append(line)
        elif recipe_lines:
            break
    assert recipe_lines, "`run` has an empty recipe"
    recipe = "\n".join(recipe_lines)

    # Decision 3 / failure modes: the VERSION guard leads, before compose.
    assert "test -f VERSION" in recipe_lines[0], "the VERSION guard must lead the recipe"
    assert recipe.index("test -f VERSION") < recipe.index("docker compose up")

    # Decision 3: the versioned tag export, `$$`-escaped. Decision 1's review
    # finding: every `$(cat` occurrence is `$$`-escaped — a bare one would be
    # expanded to empty by make's variable expansion (no parse error).
    assert "TUTOR_TAG=$$(cat VERSION)" in recipe
    assert not re.search(r"(?<!\$)\$\(cat", text), "bare `$(cat` — make would expand it to empty"

    # Decision 4: the --wait gate (6a's healthcheck is the predicate).
    assert "docker compose up -d --build --wait" in recipe

    # Decision 2: self-heal only when absent; both files referenced.
    assert "[ ! -f docker/tutor.env ]" in recipe
    assert "cp docker/tutor.env.example docker/tutor.env" in recipe

    # Decision 1: secret generator chain + non-empty check + cleanup.
    assert "openssl rand -hex 32" in recipe
    assert "/dev/urandom" in recipe
    assert 'if [ -z "$$secret" ]' in recipe
    assert "rm -f docker/tutor.env" in recipe

    # Security: the secret is substituted via sed and never echoed.
    assert re.search(r"sed .*DJANGO_SECRET_KEY=\$\$secret", recipe)
    for line in recipe.splitlines():
        if re.search(r"\b(echo|printf)\b", line):
            assert not re.search(r"\$\$?secret\b", line), (
                "an echo/printf line references the secret variable"
            )

    # Decision 5: no destructive compose command anywhere in the Makefile.
    for forbidden in ("down -v", "volume rm", "volume prune"):
        assert forbidden not in text, f"destructive command {forbidden!r} in the Makefile"

    # The v2 plugin form only (never the hyphenated v1 binary).
    assert "docker compose" in text
    assert "docker-compose" not in text
