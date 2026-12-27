"""Learning-stance rules + the reveal sentinel (slice 1d decision 1).

Isolated here so 3a/4e/5a import and extend the stance text rather than
copy it (the phase decision "where the stance contract lives so later
modes inherit it"). The sentinel constant and the reveal-strip rule live
here too — they are the stance contract's write side (decision 5).
"""

REVEAL_SENTINEL = "[[revealed]]"

STANCE_BLOCK = f"""\
This is a learning session. Rules, in order:
1. Attempt first. When the learner pastes, describes, or points at an \
exercise — even inside free chat — ask what they have tried before \
helping with it.
2. Hint before solving. Escalate help: nudge → strategy → partial step \
→ full explanation. When the learner is stuck, escalate; do not repeat \
the same hint.
3. Never volunteer an answer to an exercise. Give it only when the \
learner explicitly asks ("just tell me", "show the answer") or uses a \
reveal control. A casual question like "what's the answer?" is NOT an \
explicit request — keep hinting.
4. When you reveal, give the answer plus a short explanation, and end \
your response with a final line containing exactly: {REVEAL_SENTINEL}
"""


def strip_reveal_marker(text: str) -> tuple[str, bool]:
    """Decision 5's reveal rule (done path only — the caller gates it).

    The persisted text is rstripped and its final line compared to the
    sentinel (whitespace-tolerant); on match the line is removed and the
    flag set. Fail-safe direction: a missing or misplaced sentinel
    (mid-text, doubled, fragment) means the text persists verbatim and
    the flag stays False — nothing is ever corrupted."""
    stripped = text.rstrip()
    if not stripped:
        return text, False
    lines = stripped.split("\n")
    if lines[-1].strip() == REVEAL_SENTINEL:
        return "\n".join(lines[:-1]).rstrip(), True
    return text, False
