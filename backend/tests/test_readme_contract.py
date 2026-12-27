"""T-6c-2: the README packaged-setup section, static parse (6c decision 6).

Parses the root README.md: the packaged URL + the one command; the bind
prerequisite (6b's risk row leads with it); 0e's panel vocabulary verbatim;
the named volume, safe stop, `down -v` destruction warning, `docker compose
config` echo warning; the LAN-exposure note with the firewall narrow option;
6b decision 2's two copy consequences; no literal 64-hex secret token
(Security); troubleshooting points at the Ollama bind first for
"unreachable". Hermetic inside `make test` (6a/6b precedent).
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_readme_packaged_section() -> None:
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    lines = text.splitlines()

    # Decision 6 / 6b decision 2: the packaged URL and the one command.
    assert "http://host.docker.internal:11434/v1" in text
    assert "make run" in text

    # 6b's risk row: the bind prerequisite (the README leads with it).
    assert "OLLAMA_HOST" in text

    # 0e's panel vocabulary verbatim.
    assert "Fetch Available Models" in text

    # 6b decision 3: the named volume carries the learner data.
    assert "tutor-data" in text

    # 6b's risk row: the safe stop vs the destructive variant.
    assert any("docker compose down" in line and "without" in line for line in lines), (
        "the safe stop (down without -v) is missing"
    )
    assert any(re.search(r"down -v.*(destruct|destroy)", line, re.IGNORECASE) for line in lines), (
        "the `down -v` destruction warning is missing"
    )

    # 6b Security: the config echo warning (secret disclosure).
    assert any(
        "docker compose config" in line and re.search(r"echo|secret", line, re.IGNORECASE)
        for line in lines
    ), "the `docker compose config` echo warning is missing"

    # 6b Security: LAN-exposure note + the firewall narrow option.
    assert "0.0.0.0" in text
    assert "firewall" in text.lower()

    # 6b decision 2's two copy consequences: the remote warning, and the
    # dev-oriented empty-state example naming the dev URL.
    assert any(
        "host.docker.internal" in line and re.search(r"warning|namespace", line, re.IGNORECASE)
        for line in lines
    ), "the remote-warning copy consequence is missing"
    assert "127.0.0.1:11434" in text, "the dev-URL empty-state example is missing"

    # Security: no literal 64-hex secret token anywhere in the README.
    assert not re.search(r"\b[0-9a-fA-F]{64}\b", text)

    # Troubleshooting: "unreachable" → the bind first (before the firewall).
    row = [line for line in lines if re.search(r"unreachable", line, re.IGNORECASE)]
    assert row, "no troubleshooting row for an unreachable model"
    first = row[0]
    assert re.search(r"bind|OLLAMA_HOST", first)
    assert first.index("OLLAMA_HOST") < first.lower().index("firewall")
