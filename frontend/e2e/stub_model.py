#!/usr/bin/env python3
"""E2E stub model server (slice 1f harness, decision 8): a stdlib HTTP
server standing in for the model — scripted OpenAI-style
``/v1/chat/completions`` (SSE deltas for streaming, plain JSON for
``chat()``), ``/v1/models`` for 0c's probe, and a ``/control`` endpoint
the specs drive (slow mode for the mid-stream kill/stop legs). Requests
are recorded in memory only; nothing leaves 127.0.0.1.
"""

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_lock = threading.Lock()
_state = {
    "tokens": 1,  # delta cycles per stream
    "delta_delay": 0.0,  # seconds between deltas
    "partial_chunks": False,  # slow-mode chunks read differently (spec discriminator)
    "completion": "stub answer",  # non-stream chat() reply (feeds 1e's title hook)
    "requests": 0,
}

_FAST_CHUNKS = ["stub", " reply", " text"]
_PARTIAL_CHUNKS = ["slow", " stream", " text"]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence the request log
        pass

    def handle_error(self, request, client_address):  # mid-stream kills are expected
        pass

    def _json(self, obj, status=200):
        payload = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path == "/v1/models":
            self._json({"data": [{"id": "stub-model"}]})
        elif self.path == "/control":
            with _lock:
                snapshot = {k: v for k, v in _state.items() if k != "requests"}
            self._json(snapshot)
        else:
            self._json({"error": {"message": "not found"}}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = {}
        if self.path == "/v1/chat/completions":
            with _lock:
                _state["requests"] += 1
                tokens = _state["tokens"]
                delay = _state["delta_delay"]
                chunks = _PARTIAL_CHUNKS if _state["partial_chunks"] else _FAST_CHUNKS
                completion = _state["completion"]
            if body.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                try:
                    for _ in range(tokens):
                        for token in chunks:
                            event = {
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": {"content": token},
                                        "finish_reason": None,
                                    }
                                ]
                            }
                            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                            self.wfile.flush()
                            if delay:
                                time.sleep(delay)
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionError, OSError):
                    pass  # client gone (mid-stream kill / stop)
            else:
                self._json({"choices": [{"message": {"content": completion}}]})
        elif self.path == "/control":
            with _lock:
                for key in ("tokens", "delta_delay", "partial_chunks", "completion"):
                    if key in body:
                        _state[key] = body[key]
            self._json({"ok": True})
        else:
            self._json({"error": {"message": "not found"}}, 404)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8213)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()