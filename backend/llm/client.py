"""The LLM client (0c): async httpx against one OpenAI-compatible `/v1` endpoint.

Per-call `httpx.AsyncClient` (decision 2); timeouts as module constants,
never env vars (decision 6 — tests monkeypatch them); retry only before
any response content is consumed (decision 5); cancellation propagates
and the connection closes promptly (decision 15). Logs carry method,
path, status, attempt number, and duration only — never request bodies,
header values, keys, or model output text (0b decision 15).
"""

import asyncio
import logging
import random
import time
from urllib.parse import urlparse

import httpx

from .errors import LLMError, ModelError, ModelTimeout, ModelUnreachable
from .settings import ModelSettings
from .sse import DONE, SSEParser

logger = logging.getLogger("llm.client")

# Timeout constants (decision 6). httpx's read timeout is an inter-byte
# idle timeout — the right semantics for a slow-but-alive model. The total
# deadlines bound a trickling stream/response; neither timeout is retried.
CONNECT_TIMEOUT = 10.0
READ_IDLE_TIMEOUT = 30.0
TOTAL_STREAM_TIMEOUT = 600.0
TOTAL_REQUEST_TIMEOUT = 120.0

# Retry policy (decision 5): only before any response content is consumed.
# Retryable: connect errors, HTTP 502/503/504, 429 (respecting Retry-After,
# capped); max 2 retries (3 attempts), exponential backoff with full
# jitter. Never retried: timeouts, non-429 4xx, anything after the first
# delta (retrying a half-streamed answer would duplicate text).
MAX_RETRIES = 2
BACKOFF_BASE = 0.5
BACKOFF_CAP = 4.0
RETRY_AFTER_CAP = 60.0
RETRY_STATUSES = frozenset({502, 503, 504})


def _backoff(attempt: int) -> float:
    """Full jitter under an exponential ceiling (attempt is 1-based)."""
    ceiling = min(BACKOFF_CAP, BACKOFF_BASE * (2 ** (attempt - 1)))
    return random.uniform(0, ceiling)


def _retry_after_seconds(response: httpx.Response) -> float | None:
    """Seconds-form Retry-After; HTTP-date form (or absent) → None."""
    value = response.headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        return None


def _retry_delay(exc: LLMError, attempt: int) -> float | None:
    """Seconds to wait before the next attempt, or None → do not retry."""
    if isinstance(exc, ModelUnreachable):
        return _backoff(attempt)
    if isinstance(exc, ModelError):
        status = exc.details.get("status")
        if status == 429:
            hint = exc.details.get("retry_after")
            if hint is not None:
                return min(hint, RETRY_AFTER_CAP)
            return _backoff(attempt)
        if status in RETRY_STATUSES:
            return _backoff(attempt)
    return None


class LLMClient:
    def __init__(self, settings: ModelSettings):
        self._settings = settings

    async def stream_chat(self, messages: list[dict]):
        """Async generator of text deltas (decision 3).

        Failures are exceptions; a normal generator end means done. No
        buffering: deltas are yielded the moment they parse (PERF-2).
        """
        attempt = 0
        yielded = False
        while True:
            attempt += 1
            try:
                async for delta in self._stream_attempt(messages, attempt):
                    yielded = True
                    yield delta
                return
            except LLMError as exc:
                # Decision 5: no retry after the first delta.
                if yielded:
                    raise
                delay = _retry_delay(exc, attempt)
                if delay is None or attempt > MAX_RETRIES:
                    raise
                await asyncio.sleep(delay)  # cancellable (failure-modes table)

    async def chat(self, messages: list[dict]) -> str:
        """Non-streaming completion (decision 4). Nothing is returned until
        the full answer exists, so the same retry rule applies."""
        attempt = 0
        while True:
            attempt += 1
            try:
                return await self._chat_attempt(messages, attempt)
            except LLMError as exc:
                delay = _retry_delay(exc, attempt)
                if delay is None or attempt > MAX_RETRIES:
                    raise
                await asyncio.sleep(delay)

    # -- one attempt ---------------------------------------------------------

    async def _stream_attempt(self, messages: list[dict], attempt: int):
        settings = self._settings
        url = settings.base_url + "/chat/completions"
        body = {
            "model": settings.model,
            "messages": messages,
            "stream": True,
            "temperature": settings.temperature,
        }
        started = time.monotonic()
        try:
            async with (
                asyncio.timeout(TOTAL_STREAM_TIMEOUT),
                httpx.AsyncClient(timeout=self._timeouts()) as client,
                client.stream("POST", url, json=body, headers=self._headers()) as response,
            ):
                self._log("POST", url, response.status_code, attempt, started)
                if response.status_code != 200:
                    raise self._http_error(response)
                content_type = response.headers.get("content-type", "")
                if not content_type.startswith("text/event-stream"):
                    raise ModelError("The model endpoint did not return a stream.")
                parser = SSEParser()
                async for chunk in response.aiter_text():
                    for item in parser.feed(chunk):
                        if item is DONE:
                            return
                        yield item
                for item in parser.feed_eof():
                    if item is DONE:
                        return
                if not parser.done:
                    # Decision 7: EOF without [DONE] is an error (truncated),
                    # never a silent success.
                    raise ModelError("The model stream ended before [DONE] (truncated).")
        except httpx.ConnectTimeout:
            raise ModelUnreachable(
                "The model endpoint did not accept the connection in time."
            ) from None
        except httpx.ConnectError:
            raise ModelUnreachable("Could not reach the model endpoint.") from None
        except httpx.TimeoutException:
            raise ModelTimeout("The model endpoint stopped responding in time.") from None
        except httpx.HTTPError:
            raise ModelError("The model endpoint returned a bad response.") from None
        except TimeoutError:
            raise ModelTimeout("The model response exceeded the total time budget.") from None

    async def _chat_attempt(self, messages: list[dict], attempt: int) -> str:
        settings = self._settings
        url = settings.base_url + "/chat/completions"
        body = {
            "model": settings.model,
            "messages": messages,
            "stream": False,
            "temperature": settings.temperature,
        }
        started = time.monotonic()
        try:
            async with (
                asyncio.timeout(TOTAL_REQUEST_TIMEOUT),
                httpx.AsyncClient(timeout=self._timeouts()) as client,
            ):
                response = await client.post(url, json=body, headers=self._headers())
            self._log("POST", url, response.status_code, attempt, started)
            if response.status_code != 200:
                raise self._http_error(response)
            try:
                data = response.json()
            except ValueError:
                raise ModelError("The model returned a malformed response.") from None
            return self._completion_text(data)
        except httpx.ConnectTimeout:
            raise ModelUnreachable(
                "The model endpoint did not accept the connection in time."
            ) from None
        except httpx.ConnectError:
            raise ModelUnreachable("Could not reach the model endpoint.") from None
        except httpx.TimeoutException:
            raise ModelTimeout("The model endpoint stopped responding in time.") from None
        except httpx.HTTPError:
            raise ModelError("The model endpoint returned a bad response.") from None
        except TimeoutError:
            raise ModelTimeout("The model response exceeded the total time budget.") from None

    # -- helpers -------------------------------------------------------------

    @staticmethod
    def _completion_text(data) -> str:
        if not isinstance(data, dict):
            raise ModelError("The model returned a malformed response.")
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ModelError("The model returned a malformed response.")
        choice = choices[0]
        message = choice.get("message") if isinstance(choice, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise ModelError("The model returned a malformed response.")
        return content

    def _http_error(self, response: httpx.Response) -> LLMError:
        status = response.status_code
        details = {"status": status}
        if status in (401, 403):
            return ModelError("The model endpoint rejected the API key.", details=details)
        if status == 404:
            return ModelError(
                "The model endpoint does not know the model or path.", details=details
            )
        if status == 429:
            details = {**details, "retry_after": _retry_after_seconds(response)}
            return ModelError("The model endpoint is rate-limiting requests.", details=details)
        return ModelError(f"The model endpoint returned HTTP {status}.", details=details)

    def _timeouts(self) -> httpx.Timeout:
        return httpx.Timeout(
            connect=CONNECT_TIMEOUT,
            read=READ_IDLE_TIMEOUT,
            write=CONNECT_TIMEOUT,
            pool=CONNECT_TIMEOUT,
        )

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        # Empty string == null → no Authorization header (failure-modes edge).
        if self._settings.api_key:
            headers["Authorization"] = f"Bearer {self._settings.api_key}"
        return headers

    @staticmethod
    def _log(method: str, url: str, status: int, attempt: int, started: float) -> None:
        # Redaction rule: method, path, status, attempt, duration only.
        logger.info(
            "llm %s %s status=%s attempt=%d duration_ms=%d",
            method,
            urlparse(url).path,
            status,
            attempt,
            int((time.monotonic() - started) * 1000),
        )
