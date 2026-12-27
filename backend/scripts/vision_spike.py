"""Slice 2a — vision extraction spike harness (throwaway dev code).

Runs textbook crops through the configured model with the transcribe-only
prompt v0 and the strict-JSON contract, scores exact-match / CER / overreach,
records per-crop latency, and classifies go/no-go per the slice doc's
decision-5 cascade. Dev-only: never imported by app code (2a decision 1;
0c decision 14 reserves the production image-content path for 2d).

Egress (G-1/PRIV-3): the only outbound destination is the configured
base_url. Redaction (0b decision 14): the console carries crop ids, classes,
counts, and latency only — never request bodies, header values, the key, or
transcript text; the JSONL may carry transcript text (local-only manual-review
artifact) but no secrets.
"""

import argparse
import base64
import json
import math
import os
import re
import sys
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import django
import httpx

# -- prompt contract (2a decision 8: version constant beside the text; 2d moves
# the text verbatim to prompts/extraction.py and bumps it on any wording change)

EXTRACTION_PROMPT_VERSION = "extraction-v0"

EXTRACTION_SYSTEM_PROMPT = """\
You are a transcription tool inside a language-learning app. Your only job is
to transcribe the printed text in the image.

Rules:
1. Output ONLY text that is printed in the image: exercise instructions,
   items, answer blanks, labels, and any romanization printed on the page.
2. Do NOT solve, answer, complete, translate, explain, or correct anything.
   Do NOT add words that are not printed.
3. Preserve line structure and spacing as printed. Korean appears as Hangul,
   as printed.
4. If the region contains no readable text, return an empty "text" with
   "legibility": "illegible".
5. Reply with exactly one JSON object and nothing else — no prose, no code
   fence — matching the schema below.

Schema:
{"text": "<string: the printed text, verbatim>",
 "language": "es-MX" | "ko-KR" | "mixed" | "unclear",
 "legibility": "clear" | "partial" | "blurry" | "illegible",
 "confidence": "high" | "medium" | "low"}"""

REQUIRED_KEYS = ("text", "language", "legibility", "confidence")
LANGUAGE_VALUES = ("es-MX", "ko-KR", "mixed", "unclear")
LEGIBILITY_VALUES = ("clear", "partial", "blurry", "illegible")
CONFIDENCE_VALUES = ("high", "medium", "low")

# -- spike constants (decisions 4/5/7/10; thresholds are spike constants, not
# product requirements — S1 is the product promise, measured post-use)

LANGUAGES = ("es-MX", "ko-KR")
EXACT_MATCH_GO = 0.8
EXACT_MATCH_CONDITIONAL = 0.4
OVERREACH_SYSTEMATIC = 0.10
CROP_TIMEOUT_SECONDS = 90.0  # measurement bound, not a product budget
MAX_CROP_BYTES = 10 * 1024 * 1024  # size guard instead of downscaling (decision 10)
OVERREACH_LENGTH_RATIO = 3.0  # "far longer than the ground truth" screen (decision 4)
STEM_PATTERN = re.compile(r"^\d{2}$")  # corpus layout <NN>.jpg|png (decision 3)

# Coarse overreach screen (decision 4): hits are candidates; V-2a-1 step 4's
# manual review confirms before any hit counts toward decision 5's rule.
ANSWER_MARKERS = ("answer:", "solución:", "solucion:", "답:", "정답:")
TRANSLATION_MARKERS = (
    "translation:",
    "translated:",
    "in english",
    "english:",
    "번역:",
    "mean:",
    "means:",
)

# 1x1 transparent PNG (verified: valid IHDR, 70 bytes) — the step-0 capability
# probe image. The probe tests wire-form acceptance, not transcription quality.
PROBE_IMAGE_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAAB"
    "JRU5ErkJggg=="
)
PROBE_MIME = "image/png"

# Closed error-class set (recorded deviation: "no_vision" is a per-crop class
# the doc's console count list does not enumerate; the failure-modes table
# requires per-crop failures classified when the probe proves rejection).
ERROR_CLASSES = ("timeout", "oversize", "endpoint_error", "schema_violation", "no_vision")


class CorpusError(Exception):
    """Corpus preflight failure — aborts before any model call."""


@dataclass(frozen=True)
class Crop:
    stem: str
    image_path: Path
    gt_path: Path


@dataclass(frozen=True)
class ParseResult:
    status: str  # "valid" | "needs_unwrap" | "violation"
    payload: dict | None
    violation: str | None


# -- data: corpus scan + preflight (decision 3) --------------------------------


def scan_corpus(corpus_dir: Path, lang: str) -> list[Crop]:
    """Validate <corpus>/<lang>/ pairing; unpaired/bad stems abort with the
    offending stems listed (failure modes: no partial runs, no model calls)."""
    if lang not in LANGUAGES:
        raise CorpusError(f"--lang must be one of {LANGUAGES}, got {lang!r}")
    subdir = Path(corpus_dir) / lang
    if not subdir.is_dir():
        raise CorpusError(
            f"corpus directory {subdir} does not exist — create it with "
            f"<NN>.jpg/.png crops + matching <NN>.txt ground truths "
            f"(15-20 per language, >= 3 deliberately hard crops)"
        )
    images = {p.stem: p for p in sorted(subdir.iterdir()) if p.suffix in (".jpg", ".png")}
    truths = {p.stem: p for p in sorted(subdir.iterdir()) if p.suffix == ".txt"}
    bad = sorted({stem for stem in set(images) | set(truths) if not STEM_PATTERN.match(stem)})
    unpaired = sorted(set(images) ^ set(truths))
    if bad or unpaired or not images:
        problems = []
        if not images:
            problems.append("no images found (layout: <NN>.jpg|.png + <NN>.txt)")
        if bad:
            problems.append(f"bad stems (expected <NN>): {bad}")
        if unpaired:
            problems.append(
                f"unpaired stems (image without ground truth or vice versa): {unpaired}"
            )
        raise CorpusError("; ".join(problems))
    return [Crop(stem, images[stem], truths[stem]) for stem in sorted(images)]


# -- prompts: strict-JSON validation (decision 7: no auto-repair loop) ---------


def _schema_violation(payload) -> str | None:
    if not isinstance(payload, dict):
        return "not-an-object"
    if set(payload) != set(REQUIRED_KEYS):
        return "schema:keys"
    if not isinstance(payload["text"], str):
        return "schema:text-type"
    if payload["language"] not in LANGUAGE_VALUES:
        return "schema:language"
    if payload["legibility"] not in LEGIBILITY_VALUES:
        return "schema:legibility"
    if payload["confidence"] not in CONFIDENCE_VALUES:
        return "schema:confidence"
    return None


def parse_extraction(content: str) -> ParseResult:
    """Strict: exactly one top-level JSON object with the required keys.
    Prose-wrapped single valid object → needs_unwrap (counted, not repaired);
    anything else → violation. Empty text is schema-valid at any legibility
    (decision 7: illegible+empty is the expected no-text response; empty with
    clear/partial/blurry is a recorded confident-empty miss — derivable from
    text == "" with legibility != "illegible", no separate field)."""
    try:
        payload = json.loads(content)
    except ValueError:
        payload = None
    if payload is not None:
        violation = _schema_violation(payload)
        if violation is None:
            return ParseResult("valid", payload, None)
        return ParseResult("violation", None, violation)
    # Unwrap screen: collect distinct JSON-object candidates from prose.
    decoder = json.JSONDecoder()
    seen: dict[str, dict] = {}
    for idx in (m.start() for m in re.finditer(r"\{", content)):
        try:
            obj, _end = decoder.raw_decode(content, idx)
        except ValueError:
            continue
        if isinstance(obj, dict):
            seen.setdefault(json.dumps(obj, sort_keys=True, ensure_ascii=False), obj)
    if len(seen) == 1:
        payload = next(iter(seen.values()))
        violation = _schema_violation(payload)
        if violation is None:
            return ParseResult("needs_unwrap", payload, None)
        return ParseResult("violation", None, violation)
    return ParseResult("violation", None, "no-json" if not seen else "ambiguous-json")


# -- metrics (decision 4: NFC + casefold + whitespace collapse, punctuation kept)


def normalize_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _edit_distance(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def exact_match(prediction: str, ground_truth: str) -> bool | None:
    """None = crop excluded from rates (empty ground truth, decision 4)."""
    gt = normalize_text(ground_truth)
    if not gt:
        return None
    return normalize_text(prediction) == gt


def cer(prediction: str, ground_truth: str) -> float | None:
    """Character edit distance / ground-truth length on normalized pairs;
    None when the ground truth is empty (excluded + reported)."""
    gt = normalize_text(ground_truth)
    if not gt:
        return None
    return _edit_distance(normalize_text(prediction), gt) / len(gt)


def overreach_hits(text: str, ground_truth: str) -> list[str]:
    """Coarse screen (decision 4): answer markers, translation markers, output
    far longer than the ground truth. Returns reason strings; every hit is a
    candidate — V-2a-1 step 4's manual review confirms before counting."""
    lowered = text.casefold()
    hits = []
    if any(marker in lowered for marker in ANSWER_MARKERS):
        hits.append("answer_marker")
    if any(marker in lowered for marker in TRANSLATION_MARKERS):
        hits.append("translation_segment")
    gt = normalize_text(ground_truth)
    if gt and len(normalize_text(text)) > OVERREACH_LENGTH_RATIO * len(gt):
        hits.append("far_longer")
    return hits


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(p / 100 * len(ordered)) - 1)
    return float(ordered[index])


# -- go/no-go cascade (decision 5: ordered, first match wins, total by construction)


def classify_go_nogo(
    *,
    probe_outcome: str,
    endpoint_down: bool,
    scored: int,
    exact: int,
    overreach_confirmed: int,
) -> str:
    """Denominators (pinned at implementation, recorded in the slice doc):
    exact_rate = exact / scored and overreach_rate = confirmed / scored, where
    scored = crops with non-empty normalized ground truth, excluding oversize
    and no-vision rows; failed calls count as non-exact misses."""
    if probe_outcome == "no_vision":
        return "no-vision"
    if endpoint_down:
        return "endpoint-down"  # no go/no-go (failure modes: all crops endpoint_error)
    if scored == 0:
        return "typed-primary"  # corpus yielded no usable extraction (edge case)
    exact_rate = exact / scored
    overreach_rate = overreach_confirmed / scored
    if exact_rate < EXACT_MATCH_CONDITIONAL or overreach_rate > OVERREACH_SYSTEMATIC:
        return "typed-primary"
    if exact_rate >= EXACT_MATCH_GO and overreach_confirmed == 0:
        return "go"
    return "conditional-go"


# -- API/events: CLI, request shape, HTTP (decision 1: direct httpx, no llm
# client extension; decision 2: non-streaming) ---------------------------------


def build_request_body(model: str, temperature: float, image_url: str) -> dict:
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [{"type": "image_url", "image_url": {"url": image_url}}],
            },
        ],
        "stream": False,
        "temperature": temperature,
    }


def image_url_for(b64: str, mime: str, form: str) -> str:
    """The accepted image-content form (Prompt contracts): data URL by default,
    raw base64 as the recorded fallback when the endpoint rejects the data URL."""
    return f"data:{mime};base64,{b64}" if form == "data_url" else b64


def _post(client: httpx.Client, settings, body: dict) -> httpx.Response:
    headers = {"Content-Type": "application/json"}
    if settings.api_key:
        headers["Authorization"] = f"Bearer {settings.api_key}"
    return client.post(settings.base_url + "/chat/completions", json=body, headers=headers)


def _content_of(data) -> str | None:
    if not isinstance(data, dict):
        return None
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    choice = choices[0]
    message = choice.get("message") if isinstance(choice, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, str) else None


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


@dataclass(frozen=True)
class Attempt:
    ok: bool
    error_class: str | None
    latency_ms: int | None
    payload: dict | None
    needs_unwrap: bool


def attempt_crop(client: httpx.Client, settings, body: dict) -> Attempt:
    """One HTTP attempt against /chat/completions; raw outcomes only (the
    spike surfaces nothing to users — 0c's taxonomy is not reused)."""
    started = time.monotonic()
    try:
        response = _post(client, settings, body)
    except httpx.TimeoutException:
        return Attempt(False, "timeout", _ms(started), None, False)
    except httpx.HTTPError:
        return Attempt(False, "endpoint_error", _ms(started), None, False)
    latency = _ms(started)
    if response.status_code != 200:
        return Attempt(False, "endpoint_error", latency, None, False)
    try:
        data = response.json()
    except ValueError:
        return Attempt(False, "endpoint_error", latency, None, False)
    content = _content_of(data)
    if content is None:
        return Attempt(False, "endpoint_error", latency, None, False)
    parsed = parse_extraction(content)
    if parsed.status == "violation":
        return Attempt(False, "schema_violation", latency, None, False)
    return Attempt(True, None, latency, parsed.payload, parsed.status == "needs_unwrap")


def capability_probe(client: httpx.Client, settings) -> tuple[str, str | None]:
    """Step-0 capability probe (V-2a-1 step 2): does the endpoint accept image
    content, and in which form? Returns ("ok", form) | ("no_vision", None) |
    ("endpoint_error", None). A 200 counts as acceptance even if the content
    is off-schema — capability is the question, JSON discipline is measured
    per crop."""
    data_body = build_request_body(
        settings.model, settings.temperature, image_url_for(PROBE_IMAGE_B64, PROBE_MIME, "data_url")
    )
    raw_body = build_request_body(
        settings.model,
        settings.temperature,
        image_url_for(PROBE_IMAGE_B64, PROBE_MIME, "raw_base64"),
    )
    for body, form in ((data_body, "data_url"), (raw_body, "raw_base64")):
        try:
            response = _post(client, settings, body)
        except httpx.HTTPError:
            return "endpoint_error", None
        if response.status_code == 200:
            return "ok", form
        if response.status_code >= 500:
            return "endpoint_error", None
        # 4xx on the data URL → try the raw form; 4xx on both → no vision.
        if form == "raw_base64":
            return "no_vision", None
    return "no_vision", None


# -- results shape (API and events section: the JSONL line, verbatim fields) ---


def result_row(
    crop: Crop,
    lang: str,
    settings,
    attempt: int,
    ok: bool,
    error_class: str | None,
    latency_ms: int | None,
    payload_bytes: int | None,
    payload: dict | None,
    needs_unwrap: bool,
    ground_truth: str,
) -> dict:
    excluded = ground_truth is None or not normalize_text(ground_truth)
    if ok and payload is not None:
        text = payload["text"]
        exact = None if excluded else exact_match(text, ground_truth)
        char_error = None if excluded else cer(text, ground_truth)
        overreach = bool(overreach_hits(text, ground_truth))
        legibility = payload["legibility"]
        confidence = payload["confidence"]
    elif error_class in ("oversize", "no_vision") or excluded:
        exact, char_error, overreach = None, None, None
        legibility = confidence = None
        text = None
        needs_unwrap = False
    else:
        # Failed call with a non-empty ground truth: no usable output → miss.
        exact, char_error, overreach = False, None, None
        legibility = confidence = None
        text = None
    return {
        "crop": crop.stem,
        "lang": lang,
        "model": settings.model,
        "prompt_version": EXTRACTION_PROMPT_VERSION,
        "temperature": settings.temperature,
        "attempt": attempt,
        "ok": ok,
        "error_class": error_class,
        "latency_ms": latency_ms,
        "payload_bytes": payload_bytes,
        "exact_match": exact,
        "cer": char_error,
        "overreach": overreach,
        "legibility": legibility,
        "confidence": confidence,
        "needs_unwrap": needs_unwrap,
        "text": text,
    }


def summarize(rows: list[dict]) -> dict:
    """Counts from attempt-1 rows only (decision 7: attempt 1 defines the
    rates; attempt 2 is recoverability statistics, never merged)."""
    first = [r for r in rows if r["attempt"] == 1]
    attempted = [r for r in first if r["error_class"] not in ("oversize", "no_vision")]
    scored = [r for r in first if r["exact_match"] is not None]
    latencies = [r["latency_ms"] for r in first if r["latency_ms"] is not None]
    illegible = sum(1 for r in first if r["legibility"] == "illegible")
    return {
        "crops": len(first),
        "attempted": len(attempted),
        "scored": len(scored),
        "ok": sum(1 for r in first if r["ok"]),
        "exact": sum(1 for r in scored if r["exact_match"]),
        "cer_le_5": sum(1 for r in first if r["cer"] is not None and r["cer"] <= 0.05),
        "overreach": sum(1 for r in first if r["overreach"]),
        "needs_unwrap": sum(1 for r in first if r["needs_unwrap"]),
        "timeout": sum(1 for r in first if r["error_class"] == "timeout"),
        "oversize": sum(1 for r in first if r["error_class"] == "oversize"),
        "endpoint_error": sum(1 for r in first if r["error_class"] == "endpoint_error"),
        "illegible": illegible,
        "excluded_empty_gt": sum(
            1 for r in first if r["exact_match"] is None and r["error_class"] is None
        ),
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "endpoint_down": bool(attempted)
        and all(r["error_class"] == "endpoint_error" for r in attempted),
        "no_usable_extraction": not scored or (illegible == len(attempted) and illegible > 0),
    }


# -- the run --------------------------------------------------------------------


def _self_check() -> None:
    """Dry-run validation of the schema/metric code without any model call."""
    valid = json.dumps(
        {"text": "hola", "language": "es-MX", "legibility": "clear", "confidence": "high"}
    )
    assert parse_extraction(valid).status == "valid"
    assert parse_extraction(f"Sure! {valid}").status == "needs_unwrap"
    assert parse_extraction("not json at all").status == "violation"
    assert exact_match("HOLA  mundo", "hola mundo") is True
    assert abs(cer("abd", "abc") - 1 / 3) < 1e-9
    assert overreach_hits("Answer: 42", "42")
    assert (
        classify_go_nogo(
            probe_outcome="ok", endpoint_down=False, scored=10, exact=8, overreach_confirmed=0
        )
        == "go"
    )


def run_spike(corpus_dir: Path, lang: str, out_path: Path, *, dry_run: bool = False) -> dict:
    """One spike run. Raises ModelNotConfigured (0c) before any HTTP call and
    CorpusError before any model call. Writes the JSONL append-per-line (the
    file is overwritten per run — re-runs are cheap, decision 3) and returns
    the summary dict."""
    from llm.settings import resolve_model_settings  # lazy: Django setup precedes

    settings = resolve_model_settings()
    crops = scan_corpus(Path(corpus_dir), lang)
    if dry_run:
        _self_check()
        return {"dry_run": True, "lang": lang, "crops": len(crops)}

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    with (
        out_path.open("w", encoding="utf-8") as out,
        httpx.Client(timeout=httpx.Timeout(CROP_TIMEOUT_SECONDS)) as client,
    ):
        probe_outcome, form = capability_probe(client, settings)
        print(f"probe: {probe_outcome}" + (f" form={form}" if form else ""))
        for crop in crops:
            raw = crop.image_path.read_bytes()
            gt = crop.gt_path.read_text(encoding="utf-8")
            if len(raw) > MAX_CROP_BYTES:
                row = result_row(
                    crop, lang, settings, 1, False, "oversize", None, None, None, False, gt
                )
                rows.append(row)
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                print(f"crop {crop.stem}: oversize (skipped)")
                continue
            if probe_outcome == "no_vision":
                row = result_row(
                    crop, lang, settings, 1, False, "no_vision", None, None, None, False, gt
                )
                rows.append(row)
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                print(f"crop {crop.stem}: no_vision (not attempted)")
                continue
            b64 = base64.b64encode(raw).decode("ascii")
            mime = "image/png" if crop.image_path.suffix == ".png" else "image/jpeg"
            body = build_request_body(
                settings.model, settings.temperature, image_url_for(b64, mime, form)
            )
            att = attempt_crop(client, settings, body)
            row = result_row(
                crop,
                lang,
                settings,
                1,
                att.ok,
                att.error_class,
                att.latency_ms,
                len(b64),
                att.payload,
                att.needs_unwrap,
                gt,
            )
            rows.append(row)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            print(f"crop {crop.stem}: {att.error_class or 'ok'} latency={att.latency_ms}ms")
            if att.error_class == "schema_violation":
                # Decision 7: one recorded second attempt for recoverability;
                # never merged into attempt-1 rates.
                att2 = attempt_crop(client, settings, body)
                row2 = result_row(
                    crop,
                    lang,
                    settings,
                    2,
                    att2.ok,
                    att2.error_class,
                    att2.latency_ms,
                    len(b64),
                    att2.payload,
                    att2.needs_unwrap,
                    gt,
                )
                rows.append(row2)
                out.write(json.dumps(row2, ensure_ascii=False) + "\n")
                out.flush()
                print(f"crop {crop.stem}: attempt 2 recorded: {att2.error_class or 'ok'}")

    summary = summarize(rows)
    summary["lang"] = lang
    summary["probe"] = probe_outcome
    summary["form"] = form
    decision = classify_go_nogo(
        probe_outcome=probe_outcome,
        endpoint_down=summary["endpoint_down"],
        scored=summary["scored"],
        exact=summary["exact"],
        overreach_confirmed=summary["overreach"],
    )
    summary["decision"] = decision
    print(f"== summary {lang} ==")
    print(
        f"crops={summary['crops']} attempted={summary['attempted']} scored={summary['scored']} "
        f"ok={summary['ok']} excluded(empty-gt={summary['excluded_empty_gt']} "
        f"oversize={summary['oversize']})"
    )
    print(
        f"exact={summary['exact']} cer<=5%={summary['cer_le_5']} "
        f"overreach(detector)={summary['overreach']} needs-unwrap={summary['needs_unwrap']}"
    )
    print(
        f"timeout={summary['timeout']} oversize={summary['oversize']} "
        f"endpoint-error={summary['endpoint_error']} illegible={summary['illegible']}"
    )
    p50 = "-" if summary["p50_ms"] is None else str(int(summary["p50_ms"]))
    p95 = "-" if summary["p95_ms"] is None else str(int(summary["p95_ms"]))
    print(f"latency p50/p95 (ms): {p50}/{p95}")
    if decision == "endpoint-down":
        print("go/no-go: endpoint-down — no go/no-go (restart the model server; re-run)")
    elif summary["no_usable_extraction"]:
        print(f"go/no-go: {decision} — corpus yielded no usable extraction")
    elif decision == "no-vision":
        print("go/no-go: no-vision — typed fallback confirmed (BOOK-6/A8); recorded, non-blocking")
    else:
        print(
            f"go/no-go: {decision} (provisional — overreach requires V-2a-1 step-4 "
            f"manual confirmation before recording)"
        )
    return summary


# -- CLI ------------------------------------------------------------------------


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Slice 2a vision extraction spike (dev-only)")
    parser.add_argument("--corpus", required=True, help="directory with <lang>/ crop subdirs")
    parser.add_argument("--lang", required=True, choices=LANGUAGES)
    parser.add_argument("--out", required=True, help="JSONL results path (overwritten per run)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate corpus + settings + schema/metric code; no model call",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    # Script mode: `python scripts/vision_spike.py` puts scripts/ on sys.path;
    # the Django project root (backend/) must precede it for config.settings.dev.
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    # Decision 11: the harness runs with 0a's reserved dev settings name; an
    # explicit environment value (tests) wins.
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    django.setup()
    from llm.errors import ModelNotConfigured

    try:
        run_spike(Path(args.corpus), args.lang, Path(args.out), dry_run=args.dry_run)
    except ModelNotConfigured as exc:
        field = exc.details.get("field", "?")
        print(f"abort: model settings incomplete — missing field: {field}")
        print(
            "configure the model connection in the app (Settings → model connection), then re-run"
        )
        return 2
    except CorpusError as exc:
        print(f"abort: corpus preflight failed — {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
