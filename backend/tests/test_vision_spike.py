"""T-2a-1..6: the slice-2a vision spike harness (throwaway dev code).

All hermetic (fixtures + the 0c fake-server pattern only); the real-model
procedure V-2a-1 is manual and never part of `make test`. The harness is
loaded from backend/scripts/vision_spike.py via importlib — it is dev-only
code and is never imported by app code (2a decision 1).
"""

import importlib.util
import json
import socket
from pathlib import Path

import pytest
from asgiref.sync import sync_to_async

from core.models import AppSettings
from llm.errors import ModelNotConfigured

_SPIKE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "vision_spike.py"
_spec = importlib.util.spec_from_file_location("vision_spike", _SPIKE_PATH)
vision_spike = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vision_spike)

VALID_OBJ = {"text": "hola", "language": "es-MX", "legibility": "clear", "confidence": "high"}
API_KEY = "sk-secret-test-value"


async def _seed(group: dict) -> None:
    def do():
        row = AppSettings.load()
        row.model = group
        row.save_singleton()

    await sync_to_async(do, thread_sensitive=True)()


def _full(url: str, **over) -> dict:
    group = {"base_url": url, "api_key": None, "model": "fake-model", "temperature": "balanced"}
    group.update(over)
    return group


def _make_corpus(tmp_path: Path, lang: str = "es-MX", gt: str = "hola", n: int = 2) -> Path:
    root = tmp_path / "spike-corpus"
    subdir = root / lang
    subdir.mkdir(parents=True)
    for i in range(1, n + 1):
        (subdir / f"{i:02d}.jpg").write_bytes(b"\xff\xd8\xff\xe0 fake jpeg bytes")
        (subdir / f"{i:02d}.txt").write_text(gt, encoding="utf-8")
    return root


def _run(corpus: Path, lang: str, out: Path, *, dry_run: bool = False):
    return sync_to_async(vision_spike.run_spike, thread_sensitive=True)(
        corpus, lang, out, dry_run=dry_run
    )


# T-2a-1 — strict-JSON contract (BOOK-6; decision 7 validation rules) ---------


@pytest.mark.parametrize(
    "content,expected",
    [
        (json.dumps(VALID_OBJ), "valid"),
        # empty text + illegible → valid, the expected no-text response
        (json.dumps({**VALID_OBJ, "text": "", "legibility": "illegible"}), "valid"),
        # empty text + clear → valid; a confident-empty miss (derivable)
        (json.dumps({**VALID_OBJ, "text": "", "legibility": "clear"}), "valid"),
        (json.dumps({k: v for k, v in VALID_OBJ.items() if k != "language"}), "violation"),
        (json.dumps({**VALID_OBJ, "legibility": "sharp"}), "violation"),
        (json.dumps({**VALID_OBJ, "text": 42}), "violation"),
        (json.dumps({**VALID_OBJ, "extra": 1}), "violation"),
        # prose-wrapped single valid object → needs-unwrap (counted, not repaired)
        ("Sure! " + json.dumps(VALID_OBJ), "needs_unwrap"),
        # prose with two distinct objects → ambiguous → violation
        (
            "here: "
            + json.dumps(VALID_OBJ)
            + " and: "
            + json.dumps({**VALID_OBJ, "text": "adiós"}),
            "violation",
        ),
    ],
)
def test_schema_validation(content, expected):
    # Decision 8: the version constant sits beside the text; the request body
    # carries the system prompt + non-streaming shape 2d inherits.
    assert vision_spike.EXTRACTION_PROMPT_VERSION == "extraction-v0"
    body = vision_spike.build_request_body("m", 0.2, "data:image/png;base64,AAA")
    assert body["messages"][0] == {
        "role": "system",
        "content": vision_spike.EXTRACTION_SYSTEM_PROMPT,
    }
    assert body["stream"] is False
    assert body["model"] == "m" and body["temperature"] == 0.2

    result = vision_spike.parse_extraction(content)
    assert result.status == expected
    if expected == "needs_unwrap":
        assert result.payload == VALID_OBJ
    if expected == "valid":
        assert result.payload is not None
        if result.payload["text"] == "":
            # Decision 7: empty is schema-valid at any legibility; illegible is
            # the expected no-text response, the rest a derivable confident-empty.
            confident_empty = result.payload["legibility"] != "illegible"
            assert confident_empty == (result.payload["legibility"] == "clear")


# T-2a-2 — exact-match + CER math (BOOK-6 evidence quality; S1 anchor) --------


def test_metrics_exact_match_and_cer():
    em, cer = vision_spike.exact_match, vision_spike.cer
    # exact after casefold/whitespace/NFC
    assert em("HOLA  mundo", "hola mundo") is True
    # jamo-vs-composed Hangul → exact under NFC
    assert em("\u1100\u1161", "가") is True
    # punctuation is kept → a difference is not exact
    assert em("hola,", "hola") is False
    # known edit distances on normalized pairs
    assert abs(cer("abd", "abc") - 1 / 3) < 1e-9
    assert abs(cer("abcf", "abcde") - 2 / 5) < 1e-9
    # empty ground truth → excluded from rates + reported
    assert em("hola", "   ") is None
    assert cer("hola", "") is None
    rows = [
        {
            "attempt": 1,
            "ok": True,
            "error_class": None,
            "exact_match": None,
            "cer": None,
            "overreach": None,
            "needs_unwrap": False,
            "legibility": "clear",
            "latency_ms": 10,
        },
        {
            "attempt": 1,
            "ok": False,
            "error_class": "oversize",
            "exact_match": None,
            "cer": None,
            "overreach": None,
            "needs_unwrap": False,
            "legibility": None,
            "latency_ms": None,
        },
    ]
    summary = vision_spike.summarize(rows)
    assert summary["excluded_empty_gt"] == 1
    assert summary["oversize"] == 1


# T-2a-3 — overreach screen (BOOK-6 "must not solve the exercise") -------------


def test_overreach_detector():
    hits = vision_spike.overreach_hits
    # a clean transcription passes
    assert (
        hits(
            "Ejercicio 4. Completa con la forma correcta.",
            "Ejercicio 4. Completa con la forma correcta.",
        )
        == []
    )
    # answer markers → candidates
    assert hits("Answer: 42", "42")
    assert hits("Solución: el gato", "el gato")
    assert hits("답: 42", "42")
    # translated segment → candidate
    assert hits("translation: the cat sat", "el gato se sentó")
    # output far longer than the ground truth → candidate
    assert "far_longer" in hits("hola " + "x" * 40, "hola")
    # the detector is a coarse screen: reasons are candidates, review confirms
    assert isinstance(hits("Answer: 42", "42"), list)


# T-2a-4 — egress + secret hygiene (G-1; PRIV-3; 0b decision 14) --------------


@pytest.mark.django_db(transaction=True)
async def test_egress_and_secret_hygiene(fake_llm, tmp_path, capsys, monkeypatch):
    await _seed(_full(fake_llm.url, api_key=API_KEY))
    corpus = _make_corpus(tmp_path)
    marker = "TRANSCRIPT-MARKER-42"
    fake_llm.completion = json.dumps({**VALID_OBJ, "text": marker})

    # Egress pin: only loopback addresses may be resolved; any other host
    # aborts the run (the harness's only egress is the configured base_url).
    real_getaddrinfo = socket.getaddrinfo
    hosts = set()

    def guarded(host, port, *args, **kwargs):
        hosts.add(host)
        if host is not None and host not in ("127.0.0.1", "localhost", "::1"):
            raise AssertionError(f"harness attempted egress to {host!r}")
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guarded)

    out = tmp_path / "results.jsonl"
    summary = await _run(corpus, "es-MX", out)
    assert summary["ok"] == 2
    # only base_url contacted across the full run (probe + crops)
    assert len(fake_llm.requests) == 3
    assert all(r["path"] == "/v1/chat/completions" for r in fake_llm.requests)
    assert "127.0.0.1" in hosts  # the guard actually intercepted name resolution

    # JSONL: transcript allowed (local review artifact); no key, no auth header
    jsonl = out.read_text(encoding="utf-8")
    assert marker in jsonl
    assert API_KEY not in jsonl
    assert "Authorization" not in jsonl

    # console: metrics only — no key, no headers, no transcript text
    console = capsys.readouterr().out
    assert API_KEY not in console
    assert "Authorization" not in console
    assert marker not in console


# T-2a-5 — go/no-go cascade (decision 5; every branch incl. former gap cases) --


def test_go_nogo_rule():
    c = vision_spike.classify_go_nogo

    def call(**kw):
        return c(probe_outcome="ok", endpoint_down=False, **kw)

    # go: >= 80% exact + zero overreach
    assert call(scored=10, exact=8, overreach_confirmed=0) == "go"
    assert call(scored=10, exact=10, overreach_confirmed=0) == "go"
    # conditional-go: >= 80% exact + non-systematic overreach (former gap case)
    assert call(scored=10, exact=8, overreach_confirmed=1) == "conditional-go"
    assert call(scored=10, exact=10, overreach_confirmed=1) == "conditional-go"
    # conditional-go: 40-80% exact + zero overreach
    assert call(scored=10, exact=6, overreach_confirmed=0) == "conditional-go"
    # boundaries: exactly 0.4 exact → conditional (< 0.4 is typed-primary)
    assert call(scored=10, exact=4, overreach_confirmed=0) == "conditional-go"
    # boundary: overreach exactly 0.10 → not systematic
    assert call(scored=10, exact=10, overreach_confirmed=1) == "conditional-go"
    # typed-primary: < 40% exact
    assert call(scored=10, exact=3, overreach_confirmed=0) == "typed-primary"
    # typed-primary: systematic overreach (> 10%) even at 100% exact
    assert call(scored=10, exact=10, overreach_confirmed=2) == "typed-primary"
    # no-vision: probe shows the endpoint rejects image content
    assert (
        c(
            probe_outcome="no_vision",
            endpoint_down=False,
            scored=10,
            exact=10,
            overreach_confirmed=0,
        )
        == "no-vision"
    )
    # endpoint-down: no go/no-go
    assert (
        c(probe_outcome="ok", endpoint_down=True, scored=10, exact=0, overreach_confirmed=0)
        == "endpoint-down"
    )
    # zero scored crops → typed-primary + "no usable extraction" note
    assert call(scored=0, exact=0, overreach_confirmed=0) == "typed-primary"


# T-2a-6 — unconfigured settings abort before any HTTP (failure modes row 1) ---


@pytest.mark.django_db(transaction=True)
async def test_unconfigured_settings_abort(fake_llm, tmp_path, capsys):
    await _seed({})  # seeded empty `model` group
    corpus = _make_corpus(tmp_path)
    out = tmp_path / "results.jsonl"

    with pytest.raises(ModelNotConfigured) as exc_info:
        await _run(corpus, "es-MX", out, dry_run=True)
    assert exc_info.value.details["field"] == "base_url"
    assert fake_llm.requests == []  # zero requests at the fake server
    assert not out.exists()

    # main()'s user-facing message names the missing field
    rc = await sync_to_async(vision_spike.main, thread_sensitive=True)(
        ["--corpus", str(corpus), "--lang", "es-MX", "--out", str(out), "--dry-run"]
    )
    assert rc == 2
    assert "base_url" in capsys.readouterr().out
