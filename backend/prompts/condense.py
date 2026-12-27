"""Condense prompt v0 (slice 1f): the one small non-streaming prompt — the
rolling summarizer (registry: condensation rule). Lives in the prompts app
(1d decision 1's owning-app rule); versioned code-side (1d decision 2 /
1e decision 4's precedent): bump on any wording change; not sent to the
model, not stored.

Inputs are the stored summary + the newly condensed turns only — no
profile, no stance, no depth (the summary is context, not behavior; the
bundle carries behavior). No repair loop: empty output is a failure (the
caller keeps the previous summary) and the natural retry is the next
assistant write.
"""

CONDENSE_PROMPT_VERSION = "1f-v0"

# Prompt-contract bounds (tunable; the cap bounds the prefill even if the
# model ignores the word limit). TURN_MAX per folded message, SUMMARY_MAX
# at the caller's write.
TURN_MAX = 2000
SUMMARY_MAX = 4000

SYSTEM_PROMPT = (
    "You maintain a rolling summary of a language-tutoring conversation for "
    "reuse as context. Summarize the OLD PART of the conversation below, "
    "merging it with the existing summary. Keep: the learner's goal and "
    "topics, decisions and corrections made, commitments and exercises in "
    "progress, and anything the learner asked not to forget. Drop: small "
    "talk, repeated hints, formatting artifacts. Write in English, past "
    "tense, at most 300 words, no preamble."
)


def _turn_line(role: str, text: str, stopped: bool) -> str:
    """One folded turn as a "User: …" / "Assistant: …" line — whitespace-
    collapsed, truncated to TURN_MAX; a stopped partial keeps its label
    (the archived design's condensed-region edge)."""
    speaker = "User" if role == "user" else "Assistant"
    collapsed = " ".join(text.split())[:TURN_MAX]
    line = f"{speaker}: {collapsed}"
    if stopped:
        line += " (stopped)"
    return line


def build_condense_messages(summary_text: str, turns: list[tuple[str, str, bool]]) -> list[dict]:
    """The two-message prompt for one condensation call (system + user).

    `turns` is (role, text, stopped) tuples, oldest first — the newly
    condensed region only; the existing summary is interpolated verbatim
    ("" on first condensation).
    """
    lines = "\n".join(_turn_line(role, text, stopped) for role, text, stopped in turns)
    user = (
        "Existing summary:\n"
        f"{summary_text}\n\n"
        "Conversation turns to fold in (oldest first):\n"
        f"{lines}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
