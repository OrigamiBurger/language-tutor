"""Prompt bundle v0 assembly (slice 1d): the system message prepended at
1b's `build_model_messages()` seam (registry: learning-stance prompt
bundle v0). Assembled per request from the session flags and the profile;
ephemeral — never stored, never returned, never logged (0b decision 14).

`PROMPT_VERSION` is code-side (1d decision 2): bump on any wording
change; not sent to the model, not stored per message. The stance text
lives in `stance.py` so later slices inherit it; the honesty and
language floors are unconditional (decision 4).
"""

from .stance import STANCE_BLOCK

PROMPT_VERSION = "1d-v0"

# Decision 6: budget ~700 tokens for the assembled system prompt
# (tunable; measured in 7a). Later modes extend additively.

# 1a decision 7: the session's target_language snapshot wins over the
# profile's current language.
LANGUAGE_PROFILES = {
    "es-MX": {
        "label": "Mexican Spanish",
        "conventions": "Use Mexican Spanish conventions (ustedes, Mexican vocabulary).",
    },
    "ko-KR": {
        "label": "Korean",
        "conventions": "Use South Korean standard Korean; Hangul is primary.",
    },
}

# 1c decision 6's depth labels; 1d reads the session's depth at the seam
# (a mid-session PATCH shapes the next turn only).
DEPTH_LINES = {
    "intro": "short, simple replies; plain words; one example max.",
    "standard": "balanced explanations; the default.",
    "deep": "thorough explanations, edge cases, extra examples.",
}

# Decision 7: the summarize leg (1c's deferred action) — a fixed
# learner-side template for a future UI action; no button ships here.
SUMMARIZE_TEMPLATE = "Summarize the pasted material briefly, then ask me what I need."

# Decision 8: the decline copy is Phase-1-honest — 2f updates the
# "add a book" pointer when the textbook feature lands.
BEHAVIOR_RULES = """\
Behavior rules:
- Translation ("How do I say X?"): the natural phrase, register \
variants where relevant, and one short usage note. No lecture.
- Errors ("Why is this wrong?"): name the specific error (agreement, \
tense, particle, register, spelling) in English, give the corrected \
phrase, and one example.
- Conversation on request ("Let's practice"): respond in simple target \
language at the learner's level. An English question mid-practice is \
answered in English, then the practice resumes.
- Very long pastes: lead with a brief summary of the material, then \
ask what the learner needs from it.
- File requests (PDFs, documents, other attachments): decline clearly \
— file attachments are not supported. Textbook import is the path for \
book content.
"""

HONESTY_FLOOR = """\
Honesty:
- Never fabricate rules, sources, or citations.
- State uncertainty plainly when unsure about a rule or usage.
- For disputed usage, give the standard textbook version and say it is \
disputed.
"""


def build_system_prompt(session, profile) -> str:
    """Assemble the system message for one request (decision 3's inputs).

    language_label/conventions from `Session.target_language` (snapshot,
    1a decision 7 — the session's column, not the profile's);
    `cefr_level` from `LearnerProfile` (1a decision 10); the stance
    block only when `Session.learning_stance` (decision 4 — honesty and
    language floors are unconditional); the depth line from
    `Session.depth` (1c decision 6).
    """
    language = LANGUAGE_PROFILES[session.target_language]
    parts = [
        f"You are a language tutor for {language['label']} — the learner "
        f"is at CEFR {profile.cefr_level}.",
        f"Explanations are in English. Examples and practice are in {language['label']}.",
        language["conventions"],
    ]
    if session.learning_stance:
        parts.append(STANCE_BLOCK.rstrip())
    parts.append(f"Depth ({session.depth}): {DEPTH_LINES[session.depth]}")
    parts.append(BEHAVIOR_RULES.rstrip())
    parts.append(HONESTY_FLOOR.rstrip())
    return "\n\n".join(parts) + "\n"
