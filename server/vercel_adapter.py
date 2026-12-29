"""Tiny adapter: expose a stateless API function as a Vercel Python function.

Vercel maps each file in /api to a function and looks for a module-level
`handler` that subclasses BaseHTTPRequestHandler. `make_handler` wraps one of
the request handlers from stateless_api into that shape.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable

HandlerFn = Callable[[str, Any, Any], tuple[int, dict[str, Any]]]

MAX_BODY_BYTES = 5_000_000


def make_handler(fn: HandlerFn) -> type[BaseHTTPRequestHandler]:
    class PehleHandler(BaseHTTPRequestHandler):
        server_version = "Pehle24/2.0"

        def log_message(self, fmt: str, *args: Any) -> None:  # logs must stay PII-free
            return

        def _send_json(self, status: int, obj: dict[str, Any]) -> None:
            if status == 204:
                self.send_response(204)
                self.send_header("cache-control", "no-store")
                self.end_headers()
                return
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("content-type", "application/json; charset=utf-8")
            self.send_header("content-length", str(len(data)))
            self.send_header("cache-control", "no-store")
            self.send_header("x-content-type-options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _handle(self, method: str) -> None:
            if method == "OPTIONS":
                self._send_json(204, {})
                return
            try:
                length = int(self.headers.get("content-length") or 0)
            except ValueError:
                length = 0
            if length > MAX_BODY_BYTES:
                self._send_json(413, {"error": "too_large", "message": "The upload is too large. Use up to 4 screenshots."})
                return
            body = self.rfile.read(length) if length > 0 else b""
            headers = {k.lower(): v for k, v in self.headers.items()}
            try:
                status, obj = fn(method, headers, body)
            except Exception:  # noqa: BLE001 — never leak internals
                status, obj = 500, {"error": "server_error", "message": "Something went wrong on our side. Please try again."}
            self._send_json(int(status), obj)

        def do_GET(self) -> None:  # noqa: N802
            self._handle("GET")

        def do_HEAD(self) -> None:  # noqa: N802
            self._handle("HEAD")

        def do_POST(self) -> None:  # noqa: N802
            self._handle("POST")

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._handle("OPTIONS")

    return PehleHandler
