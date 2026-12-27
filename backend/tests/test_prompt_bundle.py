"""Slice 1d prompt-bundle tests: T-1d-1, T-1d-2, T-1d-3, T-1d-6.

Driven over the fake-server fixture (0c decision 13): the recorded chat
bodies pin the assembled system message and 1b's transcript seam (1d owns
the seam body). T-1d-6 assembles the bundle directly — the rule blocks
are pure text.
"""

from types import SimpleNamespace

import httpx
import pytest
from asgiref.sync import sync_to_async
from chat_api_helpers import (
    chat_bodies,
    create_session,
    fetch_rows,
    read_sse,
    regenerate_url,
    seed_model,
    send_url,
)

from prompts.bundle import PROMPT_VERSION, SUMMARIZE_TEMPLATE, build_system_prompt

pytestmark = pytest.mark.django_db(transaction=True)


def _system(body: list) -> str:
    assert body[0]["role"] == "system"
    return body[0]["content"]


async def test_seam_prepends_system_prompt(api_server, fake_llm):
    """T-1d-1: send in a stance-on session (depth standard, es-MX,
    profile A1): the fake server's recorded first message is a system
    message containing the stance rules, the depth line, the language,
    the CEFR level, and the honesty floor; transcript messages follow in
    seq order; a subsequent regenerate records the same system message;
    no system row is ever stored (ephemeral — 1a's Message role note)."""
    await seed_model(fake_llm.url)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client)
        fake_llm.chunks = ["ok"]
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        _, _, events = await read_sse(client, "POST", regenerate_url(sid))
        assert events[-1][0] == "done"

        bodies = chat_bodies(fake_llm)
        assert len(bodies) == 2
        system = _system(bodies[0])
        # Stance rules (G-5/CHAT-5 mechanics), depth, language, level, honesty.
        assert "Attempt first" in system
        assert "Hint before solving" in system
        assert "[[revealed]]" in system
        assert "Depth (standard)" in system
        assert "Mexican Spanish" in system
        assert "CEFR A1" in system
        assert "Never fabricate rules, sources, or citations" in system
        # The transcript part is 1b's verbatim, in seq order.
        assert bodies[0][1:] == [{"role": "user", "content": "hola"}]
        # Every turn: regenerate records the same system message.
        assert _system(bodies[1]) == system
        assert bodies[1][1:] == [{"role": "user", "content": "hola"}]
        # Ephemeral: no system row is ever stored.
        rows = await fetch_rows(sid)
        assert {r["role"] for r in rows} <= {"user", "assistant"}
        # Decision 2: the version is code-side — present, never in the bundle.
        assert isinstance(PROMPT_VERSION, str) and PROMPT_VERSION
        assert PROMPT_VERSION not in system
        # Decision 6: the budget holds loosely.
        assert len(system) // 4 <= 700


async def test_stance_off_omits_stance_block(api_server, fake_llm):
    """T-1d-2: same flow with learning_stance=False: no attempt-first/
    hint/sentinel instructions in the system message; honesty and
    language floors still present (decision 4 — SET-3 behavior half)."""
    await seed_model(fake_llm.url)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client, learning_stance=False)
        fake_llm.chunks = ["ok"]
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        system = _system(chat_bodies(fake_llm)[0])
        assert "Attempt first" not in system
        assert "Hint before solving" not in system
        assert "[[revealed]]" not in system
        assert "learning session" not in system
        # Unconditional floors.
        assert "Never fabricate rules, sources, or citations" in system
        assert "Explanations are in English" in system


@pytest.mark.parametrize("depth", ["intro", "standard", "deep"])
async def test_depth_level_and_language_interpolation(api_server, fake_llm, depth):
    """T-1d-3: the three depths produce distinct depth lines; setting
    profile cefr_level to B2 changes the bundle; a ko-KR session under
    an es-MX-profile default uses the Korean conventions line (the
    session snapshot wins — 1a decision 7; 1c decision 6's depth read)."""
    depth_lines = {
        "intro": "short, simple replies; plain words; one example max.",
        "standard": "balanced explanations; the default.",
        "deep": "thorough explanations, edge cases, extra examples.",
    }
    await seed_model(fake_llm.url)
    async with httpx.AsyncClient(base_url=api_server, timeout=15) as client:
        sid = await create_session(client, depth=depth, target_language="ko-KR")
        fake_llm.chunks = ["ok"]
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "hola"})
        assert events[-1][0] == "done"
        system = _system(chat_bodies(fake_llm)[0])
        assert f"Depth ({depth})" in system
        assert depth_lines[depth] in system
        for other, line in depth_lines.items():
            if other != depth:
                assert line not in system  # the three lines are distinct
        # Snapshot wins: the session is ko-KR while the profile default is es-MX.
        assert "Hangul" in system
        assert "South Korean standard Korean" in system
        assert "Mexican Spanish" not in system

        # The profile CEFR level is read per request (1a decision 10).
        def set_level():
            from learners.models import LearnerProfile

            profile = LearnerProfile.load()
            profile.cefr_level = "B2"
            profile.save_singleton()

        await sync_to_async(set_level, thread_sensitive=True)()
        fake_llm.reset()
        _, _, events = await read_sse(client, "POST", send_url(sid), json_body={"text": "adios"})
        assert events[-1][0] == "done"
        assert "CEFR B2" in _system(chat_bodies(fake_llm)[0])


def _stub_session(**overrides):
    fields = {
        "target_language": "es-MX",
        "depth": "standard",
        "learning_stance": True,
        **overrides,
    }
    return SimpleNamespace(**fields)


async def test_rule_blocks_cover_requirement_ids(api_server, fake_llm):
    """T-1d-6: the assembled bundle contains a named rule block for each
    of CHAT-3 (translation), CHAT-4 (error), CHAT-6 (conversation +
    English bail-out), CHAT-8 (long-paste summary), CHAT-9 (file
    decline), G-13 (honesty); the summarize template constant exists
    (decisions 7/8/9 — traceability guard)."""
    system = await sync_to_async(
        lambda: build_system_prompt(_stub_session(), SimpleNamespace(cefr_level="A1")),
        thread_sensitive=True,
    )()
    # CHAT-3 — translation.
    assert "How do I say X?" in system
    assert "natural phrase" in system
    assert "usage note" in system
    # CHAT-4 — error explanation.
    assert "Why is this wrong?" in system
    assert "name the specific error" in system
    assert "corrected phrase" in system
    # CHAT-6 — conversation on request + English bail-out.
    assert "Let's practice" in system
    assert "answered in English" in system
    # CHAT-8 — long-paste summary leg.
    assert "brief summary" in system
    # CHAT-9 — file decline (Phase-1-honest copy; 2f updates the pointer).
    assert "decline clearly" in system
    assert "attachments are not supported" in system
    # G-13 — honesty floor.
    assert "Never fabricate rules, sources, or citations" in system
    assert "standard textbook version" in system
    # Decision 7's fixed learner-side template (no UI ships here).
    assert SUMMARIZE_TEMPLATE == "Summarize the pasted material briefly, then ask me what I need."
    # The budget guard also holds for the assembled shape.
    assert len(system) // 4 <= 700
