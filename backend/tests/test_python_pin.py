"""T-0a-2: the Python 3.13 pin is real, not just documented (slice doc §5.4)."""

import sys


def test_interpreter_matches_pin() -> None:
    assert sys.version_info[:2] == (3, 13), (
        f"expected the pinned 3.13 interpreter, got {sys.version_info[:3]}"
    )
