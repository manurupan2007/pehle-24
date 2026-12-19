#!/usr/bin/env python3
"""Local development server for Pehle 24 — same router, file-backed services.

Run:  .venv/bin/python server/local_server.py
API:  http://127.0.0.1:8787/api/...   (Vite dev server proxies /api here)

No AWS account needed. Emails are written to .local/outbox/ instead of being sent.
If you have AWS credentials and set PEHLE_LOCAL_BEDROCK=1, /extract calls real
Bedrock; otherwise the UI falls back to manual entry.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "server") not in sys.path:
    sys.path.insert(0, str(ROOT / "server"))

from app import BaseServices, handle_api  # noqa: E402
from engine import now_utc, validate_email  # noqa: E402
from extract import extract_with_converse  # noqa: E402

LOCAL_DIR = Path(os.environ.get("PEHLE_LOCAL_DIR") or (ROOT / ".local"))
DB_FILE = LOCAL_DIR / "db.json"
EVIDENCE_DIR = LOCAL_DIR / "evidence"
OUTBOX_DIR = LOCAL_DIR / "outbox"


class LocalServices(BaseServices):
    def __init__(self) -> None:
        self.frontend_url = os.environ.get("FRONTEND_URL") or "http://localhost:5173"
        self.wait_seconds_call = 600
        self.wait_seconds_portal = 3600
        self.max_reminders = 5
        self.retention_days = 30
        self._lock = threading.Lock()
        self._bedrock_client = None
        LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
        if not DB_FILE.exists():
            DB_FILE.write_text(json.dumps({"cases": {}}))
        self.capabilities = {
            "extract": os.environ.get("PEHLE_LOCAL_BEDROCK") == "1",
            "email": True,
            "voice": os.environ.get("PEHLE_LOCAL_VOICE") == "1",
            "workflow": False,
        }

    def now(self) -> datetime:
        return now_utc()

    # ---- storage -----------------------------------------------------------
    def _read_db(self) -> dict[str, Any]:
        try:
            return json.loads(DB_FILE.read_text())
        except (ValueError, FileNotFoundError):
            return {"cases": {}}

    def _write_db(self, db: dict[str, Any]) -> None:
        tmp = DB_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(db, ensure_ascii=False, indent=1))
        tmp.replace(DB_FILE)

    def put_case(self, item: dict[str, Any]) -> None:
        with self._lock:
            db = self._read_db()
            db.setdefault("cases", {})[item["caseId"]] = item
            self._write_db(db)

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self._lock:
            db = self._read_db()
            return db.get("cases", {}).get(case_id)

    def delete_case(self, case_id: str) -> None:
        with self._lock:
            db = self._read_db()
            db.get("cases", {}).pop(case_id, None)
            self._write_db(db)

    # ---- evidence ----------------------------------------------------------
    def put_evidence(self, key: str, data: bytes, content_type: str) -> None:
        target = EVIDENCE_DIR / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def delete_evidence(self, keys: list[str]) -> None:
        for k in keys:
            try:
                (EVIDENCE_DIR / k).unlink()
            except FileNotFoundError:
                pass

    # ---- integrations ------------------------------------------------------
    def send_email(self, to: str, subject: str, html: str, text: str) -> dict[str, Any]:
        if validate_email(to) is None:
            return {"ok": False, "error": "bad_email"}
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = OUTBOX_DIR / f"{stamp}-{to.replace('@', '_at_').replace('.', '_')}"
        base.with_suffix(".html").write_text(html, encoding="utf-8")
        base.with_suffix(".txt").write_text(f"Subject: {subject}\nTo: {to}\n\n{text}", encoding="utf-8")
        print(f"[local-email] to={to} subject={subject!r} file={base}.html", flush=True)
        return {"ok": True, "messageId": f"local-{stamp}"}

    def start_workflow(self, case_id: str, wait1: int, wait2: int) -> dict[str, Any]:
        return {"ok": False, "error": "local_mode"}

    def send_task_success(self, task_token: str, output: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "error": "local_mode"}

    def stop_workflow(self, execution_arn: str) -> None:
        return None

    def synthesize_voice(self, text: str, lang: str) -> dict[str, Any]:
        if not self.capabilities.get("voice"):
            return {"ok": False, "error": "voice_unavailable"}
        try:
            import boto3

            region = os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION") or "ap-south-1"
            polly = boto3.client("polly", region_name=region)
            resp = polly.synthesize_speech(
                Text=text,
                OutputFormat="mp3",
                VoiceId=os.environ.get("POLLY_VOICE") or "Kajal",
                Engine=os.environ.get("POLLY_ENGINE") or "neural",
                LanguageCode="hi-IN" if lang == "hi" else "en-IN",
            )
            audio = resp["AudioStream"].read()
            return {"ok": bool(audio), "audio": audio}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": type(e).__name__}

    def extract_fields(self, images: list[tuple[str, bytes]], now: datetime) -> dict[str, Any]:
        if not self.capabilities.get("extract"):
            return {"ok": False, "error": "extract_unavailable", "fields": None, "recognized": []}
        try:
            if self._bedrock_client is None:
                import boto3

                region = os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION") or "ap-south-1"
                self._bedrock_client = boto3.client("bedrock-runtime", region_name=region)
            models = [m.strip() for m in (os.environ.get("BEDROCK_MODEL_IDS") or "apac.amazon.nova-lite-v1:0").split(",") if m.strip()]
            return extract_with_converse(self._bedrock_client.converse, models, images, now=now)
        except Exception as e:  # noqa: BLE001
            print(f"[local-extract] error: {type(e).__name__}", flush=True)
            return {"ok": False, "error": "extraction_failed", "fields": None, "recognized": []}


SERVICES = LocalServices()


class LocalHandler(BaseHTTPRequestHandler):
    server_version = "Pehle24Local/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter logs
        return

    def _send(self, status: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store")
        self.send_header("access-control-allow-origin", "*")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _cors_preflight(self) -> None:
        self.send_response(204)
        self.send_header("access-control-allow-origin", "*")
        self.send_header("access-control-allow-methods", "GET,POST,DELETE,OPTIONS")
        self.send_header("access-control-allow-headers", "content-type,x-case-token")
        self.send_header("access-control-max-age", "600")
        self.end_headers()

    def _handle(self, method: str) -> None:
        started = time.monotonic()
        parsed = urlparse(self.path)
        path = parsed.path
        if method == "OPTIONS":
            self._cors_preflight()
            return
        if path == "/__dev/outbox" and method == "GET":
            items = []
            for p in sorted(OUTBOX_DIR.glob("*.html"), reverse=True)[:10]:
                txt = p.with_suffix(".txt")
                head = txt.read_text(encoding="utf-8").splitlines()[:2] if txt.exists() else []
                items.append({"file": p.name, "subject": head[0] if head else "", "to": head[1] if len(head) > 1 else "", "html": p.read_text(encoding="utf-8")})
            self._send(200, json.dumps({"emails": items}).encode(), "application/json; charset=utf-8")
            return
        if not path.startswith("/api"):
            self._send(404, json.dumps({"error": "not_found"}).encode(), "application/json")
            return
        api_path = path[len("/api") :] or "/"
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length) if length else b""
        headers = {k.lower(): v for k, v in self.headers.items()}
        resp = handle_api(SERVICES, method, api_path, headers, {}, body)
        status = int(resp.get("status", 200))
        if "json" in resp:
            payload = json.dumps(resp["json"], ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif "bytes" in resp:
            payload = resp["bytes"]
            ctype = resp.get("contentType", "application/octet-stream")
        else:
            payload = b""
            ctype = "text/plain; charset=utf-8"
        self._send(status, payload, ctype)
        print(f"[api] {method} {api_path} -> {status} ({int((time.monotonic() - started) * 1000)} ms)", flush=True)

    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._handle("OPTIONS")

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle("GET")


def main() -> None:
    port = int(os.environ.get("PEHLE_PORT") or 8787)
    host = os.environ.get("PEHLE_HOST") or "127.0.0.1"
    srv = ThreadingHTTPServer((host, port), LocalHandler)
    print(f"Pehle 24 local API on http://{host}:{port}/api  (data: {LOCAL_DIR})", flush=True)
    print(f"capabilities: {json.dumps(SERVICES.capabilities)}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
