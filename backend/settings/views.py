"""Settings `model` group + the model-connection endpoints (slice 0e).

Plain async Django views + core.envelope directly (1b precedent — DRF
APIView.dispatch is sync-only and the probe is async; 0e deviation 1).
The API key lives only in the AppSettings `model` row: it is never
returned by any endpoint (decision 2 — `api_key_set` only) and never
logged (0b decision 14 — request bodies are not logged here at all).

Validation details use the 1b shape `{"field": name}` (0e deviation 3).
Probe failures map to 0c's codes without new envelope codes (decision 7);
the built probe collapses timeouts to "unreachable" (deviation 2), so a
probe timeout surfaces as 503 `model_unreachable`, never 504.
"""

import json
from dataclasses import replace

from asgiref.sync import sync_to_async
from django.db import OperationalError
from django.http import JsonResponse

from core.envelope import error_response
from core.models import AppSettings
from llm.errors import ModelNotConfigured
from llm.health import probe
from llm.settings import PRESETS, ModelSettings, normalize_base_url, resolve_model_settings

# Probe status → user-facing message (status endpoint + test connection).
_STATUS_MESSAGES = {
    "ok": "Connected.",
    "unreachable": "The model endpoint is not reachable.",
    "auth_failed": "The endpoint rejected the API key.",
    "bad_response": "The endpoint did not return a model list.",
}


# -- request helpers -------------------------------------------------------------


def _json_body(request):
    if not request.body:
        return {}  # every body field is optional
    try:
        data = json.loads(request.body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _invalid(field):
    return error_response("validation", 400, details={"field": field})


def _public(group: dict) -> dict:
    """The GET/PATCH response shape — the key value never appears (decision 2)."""
    api_key = group.get("api_key")
    return {
        "base_url": group.get("base_url"),
        "api_key_set": isinstance(api_key, str) and api_key != "",
        "model": group.get("model"),
        "temperature": group.get("temperature"),
    }


def _load_group() -> dict:
    return dict(AppSettings.load().model or {})


def _apply_patch(updates: dict) -> dict:
    """Write only the `model` column (decision 8); api_key semantics per
    decision 12 — the caller decides keep/clear/set, this applies."""
    row = AppSettings.load()
    group = dict(row.model or {})
    group.update(updates)
    row.model = group
    row.save_singleton()
    return group


def _validate_patch(body: dict):
    """Decision 12 + decision 5 validation. Returns (updates, None) on
    success or (None, error response); updates only carries provided
    fields — omitted fields are untouched."""
    updates: dict = {}
    if "base_url" in body:
        raw = body["base_url"]
        if not isinstance(raw, str):
            return None, _invalid("base_url")
        try:
            updates["base_url"] = normalize_base_url(raw)
        except ModelNotConfigured:  # bad URL form (decision 5)
            return None, _invalid("base_url")
    if "model" in body:
        model = body["model"]
        if not isinstance(model, str) or not model.strip():
            return None, _invalid("model")
        updates["model"] = model.strip()
    if "temperature" in body:
        temperature = body["temperature"]
        if not isinstance(temperature, str) or temperature not in PRESETS:
            return None, _invalid("temperature")
        updates["temperature"] = temperature
    if "api_key" in body:
        api_key = body["api_key"]
        if api_key is not None and not isinstance(api_key, str):
            return None, _invalid("api_key")
        # "" / null clear; non-empty sets (decision 12).
        updates["api_key"] = api_key if api_key else None
    return updates, None


# -- settings `model` group ------------------------------------------------------


async def settings_model_view(request):
    """GET/PATCH /api/settings/model — read (key masked) / partial write."""
    if request.method == "GET":
        group = await sync_to_async(_load_group, thread_sensitive=True)()
        return JsonResponse(_public(group))
    if request.method != "PATCH":
        return error_response("method_not_allowed", 405)
    body = _json_body(request)
    if body is None:
        return _invalid("body")
    updates, err = _validate_patch(body)
    if err is not None:
        return err
    try:
        group = await sync_to_async(_apply_patch, thread_sensitive=True)(updates)
    except (OperationalError, OSError):
        return error_response("db_unavailable", 503)
    return JsonResponse(_public(group))


# -- model-connection endpoints ---------------------------------------------------


def _probe_error(result):
    """Probe failure → 0b envelope with 0c's codes (decision 7); `details`
    carries the reason for branching — never key material or bodies."""
    if result.status == "unreachable":
        return error_response(
            "model_unreachable",
            503,
            "The model endpoint is not reachable. Check that it is running, then Retry.",
        )
    if result.status == "auth_failed":
        return error_response(
            "model_error",
            502,
            "The endpoint rejected the API key. Check the key, then Retry.",
            {"reason": "auth_failed"},
        )
    return error_response(
        "model_error",
        502,
        "The endpoint did not return a model list. Check that the URL points at an "
        "OpenAI-compatible /v1 endpoint.",
        {"reason": "bad_response"},
    )


async def _effective_settings(body: dict):
    """Decision 6: transient overrides on the stored settings. Body fields
    are already validated. Returns (settings, None) or (None, error)."""
    stored = None
    not_configured = None
    try:
        stored = await sync_to_async(resolve_model_settings, thread_sensitive=True)()
    except ModelNotConfigured as exc:  # a state, resolved below
        stored, not_configured = None, exc

    if "base_url" in body:
        # Validated before any probe (decision 5); the normalizer cannot
        # reject what validation accepted.
        base_url = normalize_base_url(body["base_url"])
    elif stored is not None:
        base_url = stored.base_url
    else:
        details = not_configured.details if not_configured is not None else {"field": "base_url"}
        return None, error_response(
            "model_not_configured", 409, "Model settings are incomplete.", details
        )

    if "api_key" in body:
        # "" / null → explicitly no key; non-empty → the body key.
        api_key = body["api_key"] or None
    elif stored is not None:
        api_key = stored.api_key
    else:
        api_key = None

    if stored is not None:
        return replace(stored, base_url=base_url, api_key=api_key), None
    # Fresh construction with decision 6's placeholders (the probe uses
    # only base_url/api_key).
    return ModelSettings(base_url=base_url, api_key=api_key, model="", temperature=0.7), None


async def model_connection_status(request):
    """GET /api/model-connection/status — chip state; always 200 (decision 3)."""
    if request.method != "GET":
        return error_response("method_not_allowed", 405)
    try:
        settings = await sync_to_async(resolve_model_settings, thread_sensitive=True)()
    except ModelNotConfigured:  # a state, not an error (decision 3)
        return JsonResponse({"configured": False, "status": "unknown"})
    result = await probe(settings)
    return JsonResponse(
        {
            "configured": True,
            "status": result.status,
            "model": settings.model,
            "model_present": result.model_present,
            "latency_ms": result.latency_ms,
            "message": _STATUS_MESSAGES[result.status],
        }
    )


async def model_connection_fetch(request):
    """POST /api/model-connection/fetch — Fetch Available Models."""
    if request.method != "POST":
        return error_response("method_not_allowed", 405)
    body = _json_body(request)
    if body is None:
        return _invalid("body")
    err = _validate_override(body)
    if err is not None:
        return err
    settings, err = await _effective_settings(body)
    if err is not None:
        return err
    result = await probe(settings)
    if result.status != "ok":
        return _probe_error(result)
    return JsonResponse({"models": result.models})


async def model_connection_test(request):
    """POST /api/model-connection/test — test connection (same body)."""
    if request.method != "POST":
        return error_response("method_not_allowed", 405)
    body = _json_body(request)
    if body is None:
        return _invalid("body")
    err = _validate_override(body)
    if err is not None:
        return err
    settings, err = await _effective_settings(body)
    if err is not None:
        return err
    result = await probe(settings)
    if result.status != "ok":
        return _probe_error(result)
    if result.model_present:
        message = f"Connected to {settings.model}."
    elif settings.model:
        message = "Connected, but the configured model is not in the list."
    else:
        message = "Connected."
    return JsonResponse(
        {
            "status": "ok",
            "model_present": result.model_present,
            "latency_ms": result.latency_ms,
            "message": message,
        }
    )


def _validate_override(body: dict):
    """Fetch/test body overrides validate before any probe (decision 5):
    `base_url` in an accepted form, `api_key` a string (""/null → no key)."""
    if "base_url" in body:
        raw = body["base_url"]
        if not isinstance(raw, str):
            return _invalid("base_url")
        try:
            normalize_base_url(raw)
        except ModelNotConfigured:
            return _invalid("base_url")
    if "api_key" in body:
        api_key = body["api_key"]
        if api_key is not None and not isinstance(api_key, str):
            return _invalid("api_key")
    return None
