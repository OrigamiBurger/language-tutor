"""The model health probe (0c decision 8): `GET /v1/models` — cheap and
deterministic; powers 0e's Fetch Available Models and test-connection.

No retry (a probe must answer fast): timeouts 5 s connect / 10 s total.
The vocabulary is closed: ok | unreachable | auth_failed | bad_response.
"""

import asyncio
import time
from dataclasses import dataclass

import httpx

from .settings import ModelSettings

# Probe timeouts (decision 6).
PROBE_CONNECT_TIMEOUT = 5.0
PROBE_TOTAL_TIMEOUT = 10.0


@dataclass(frozen=True)
class ProbeResult:
    status: str  # "ok" | "unreachable" | "auth_failed" | "bad_response"
    models: list[str] | None
    model_present: bool | None  # configured model in the list; None if unavailable
    latency_ms: int


def _latency_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


async def probe(settings: ModelSettings) -> ProbeResult:
    url = settings.base_url + "/models"
    headers = {}
    if settings.api_key:
        headers["Authorization"] = f"Bearer {settings.api_key}"
    started = time.monotonic()
    try:
        async with (
            asyncio.timeout(PROBE_TOTAL_TIMEOUT),
            httpx.AsyncClient(timeout=httpx.Timeout(PROBE_CONNECT_TIMEOUT)) as client,
        ):
            response = await client.get(url, headers=headers)
    except (httpx.HTTPError, TimeoutError):
        # Connect refused/DNS/timeout: the endpoint is not answering.
        return ProbeResult("unreachable", None, None, _latency_ms(started))

    latency = _latency_ms(started)
    if response.status_code in (401, 403):
        return ProbeResult("auth_failed", None, None, latency)
    if response.status_code != 200:
        return ProbeResult("bad_response", None, None, latency)
    try:
        data = response.json()
    except ValueError:
        return ProbeResult("bad_response", None, None, latency)
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return ProbeResult("bad_response", None, None, latency)
    models = [
        item["id"] for item in items if isinstance(item, dict) and isinstance(item.get("id"), str)
    ]
    return ProbeResult("ok", models, settings.model in models, latency)
