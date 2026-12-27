"""Title prompt v0 (slice 1e): the one non-streaming prompt — the title
generator (registry: title auto-generation rule). Lives in the prompts app
(1d decision 1's owning-app rule); versioned code-side (1d decision 2's
precedent): bump on any wording change; not sent to the model, not stored.

Inputs are the first retained user + assistant texts only — no profile, no
stance, no depth (a title must not leak level or stance into the exchange).
No repair loop: the caller's deterministic fallback is the retry.
"""

TITLE_PROMPT_VERSION = "1e-v0"

# Per-side input bound (the prompt contract: 1000 chars each).
TEXT_MAX = 1000

SYSTEM_PROMPT = (
    "You write session titles. Reply with only the title — at most 8 words, "
    "no quotes, no trailing period."
)


def build_title_messages(user_text: str, assistant_text: str) -> list[dict]:
    """The two-message prompt for one title call (system + user). Both
    inputs are stripped and truncated to TEXT_MAX before interpolation."""
    user = (
        "Title this exchange:\n"
        f"User: {user_text.strip()[:TEXT_MAX]}\n"
        f"Assistant: {assistant_text.strip()[:TEXT_MAX]}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
