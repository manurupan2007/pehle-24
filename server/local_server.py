#!/usr/bin/env python3
"""Local development server for Pehle 24 — stateless, same handlers as Vercel.

Run:  .venv/bin/python server/local_server.py
API:  http://127.0.0.1:8787/api/...   (Vite dev server proxies /api here)

No database and no AWS: case state lives in the browser. Set GEMINI_API_KEY or
OPENAI_API_KEY (or paste a key in the website's key bar) to enable screenshot
reading; without a key the app still works with manual entry.
"""

from __future__ import annotations

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "server") not in sys.path:
    sys.path.insert(0, str(ROOT / "server"))

from stateless_api import api_cases, api_extract, api_health  # noqa: E402

ROUTES = {
    "/api/health": api_health,
    "/api/extract": api_extract,
    "/api/cases": api_cases,
}

MAX_BODY_BYTES = 5_000_000


class LocalHandler(BaseHTTPRequestHandler):
    server_version = "Pehle24Local/2.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send(self, status: int, obj: dict[str, Any]) -> None:
        if status == 204:
            self.send_response(204)
            self.send_header("access-control-allow-origin", "*")
            self.end_headers()
            return
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(data)))
        self.send_header("cache-control", "no-store")
        self.send_header("access-control-allow-origin", "*")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _cors_preflight(self) -> None:
        self.send_response(204)
        self.send_header("access-control-allow-origin", "*")
        self.send_header("access-control-allow-methods", "GET,POST,OPTIONS")
        self.send_header("access-control-allow-headers", "content-type,x-ai-key,x-ai-provider,x-ai-model,x-ai-base-url")
        self.send_header("access-control-max-age", "600")
        self.end_headers()

    def _handle(self, method: str) -> None:
        started = time.monotonic()
        path = urlparse(self.path).path.rstrip("/") or "/"
        if method == "OPTIONS":
            self._cors_preflight()
            return
        fn = ROUTES.get(path)
        if fn is None:
            self._send(404, {"error": "not_found", "message": "Not found."})
            return
        try:
            length = int(self.headers.get("content-length") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            self._send(413, {"error": "too_large", "message": "The upload is too large. Use up to 4 screenshots."})
            return
        body = self.rfile.read(length) if length else b""
        headers = {k.lower(): v for k, v in self.headers.items()}
        try:
            status, obj = fn(method, headers, body)
        except Exception:  # noqa: BLE001
            status, obj = 500, {"error": "server_error", "message": "Something went wrong on our side. Please try again."}
        self._send(int(status), obj)
        print(f"[api] {method} {path} -> {status} ({int((time.monotonic() - started) * 1000)} ms)", flush=True)

    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._handle("OPTIONS")

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle("HEAD")


def main() -> None:
    port = int(os.environ.get("PEHLE_PORT") or 8787)
    host = os.environ.get("PEHLE_HOST") or "127.0.0.1"
    srv = ThreadingHTTPServer((host, port), LocalHandler)
    print(f"Pehle 24 local API on http://{host}:{port}/api", flush=True)
    key_state = "Gemini key set" if os.environ.get("GEMINI_API_KEY") else ("OpenAI key set" if os.environ.get("OPENAI_API_KEY") else "no server AI key (use the key bar in the app or manual entry)")
    print(f"extract: {key_state}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
