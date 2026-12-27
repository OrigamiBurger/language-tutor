"""Incremental SSE parser (0c parser contract).

Rules: split on `\n`, accept `\r\n`; ignore comment lines (`:` prefix,
keep-alive) and blank lines; accept `data:` with no space after the
colon; `data: [DONE]` terminates cleanly; `finish_reason` and unknown
fields (usage, etc.) are ignored; corrupt data — bad JSON in a `data:`
line, a mid-stream `{"error": …}` — raises ModelError, because skipping
silently hides corruption (decision 7). EOF without `[DONE]` is flagged
by the client via the `.done` flag, not here.
"""

import json

from .errors import ModelError

# Sentinel yielded by feed()/feed_eof() when `data: [DONE]` is seen.
DONE = object()


class SSEParser:
    """Feed decoded text chunks; get text deltas (str) and the DONE sentinel."""

    def __init__(self):
        self._buffer = ""
        self.done = False

    def feed(self, chunk: str) -> list:
        """Add a chunk; return the deltas parsed so far (str) plus DONE once."""
        self._buffer += chunk
        out = []
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            event = self._handle_line(line)
            if event is not None:
                out.append(event)
        return out

    def feed_eof(self) -> list:
        """Process a trailing line that arrived without a newline (e.g. DONE)."""
        out = []
        if self._buffer:
            line, self._buffer = self._buffer, ""
            event = self._handle_line(line)
            if event is not None:
                out.append(event)
        return out

    def _handle_line(self, line: str):
        line = line.rstrip("\r")  # CRLF tolerance
        if not line or line.startswith(":"):
            return None  # blank separator / comment keep-alive
        if not line.startswith("data:"):
            return None  # unknown field (event:, id:, retry:) — ignored
        payload = line[len("data:") :]
        if payload.startswith(" "):
            payload = payload[1:]  # one optional space after the colon
        if payload == "[DONE]":
            self.done = True
            return DONE
        try:
            obj = json.loads(payload)
        except ValueError:
            raise ModelError("The model returned a malformed stream chunk.") from None
        if not isinstance(obj, dict):
            raise ModelError("The model returned a malformed stream chunk.") from None
        if "error" in obj:
            raise ModelError("The model reported an error mid-stream.") from None
        return self._delta_text(obj)

    @staticmethod
    def _delta_text(obj: dict):
        choices = obj.get("choices")
        if not isinstance(choices, list) or not choices:
            return None  # no choices — nothing to yield (ignored)
        choice = choices[0]
        if not isinstance(choice, dict):
            return None
        delta = choice.get("delta")
        if not isinstance(delta, dict):
            return None
        content = delta.get("content")
        if isinstance(content, str):
            return content
        return None  # finish_reason-only deltas and unknown fields — ignored
