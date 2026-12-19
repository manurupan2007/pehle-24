"""AWS Lambda entry points for Pehle 24.

  api_handler       — handles Lambda Function URL requests (format 2.0)
  workflow_handler  — handles Step Functions task invocations

Environment variables (set by deploy/deploy.py):
  CASE_TABLE, EVIDENCE_BUCKET, FROM_EMAIL, FRONTEND_URL, WORKFLOW_ARN,
  BEDROCK_REGION, BEDROCK_MODEL_IDS, WAIT_SECONDS_CALL, WAIT_SECONDS_PORTAL,
  MAX_REMINDERS, RETENTION_DAYS, POLLY_VOICE, POLLY_ENGINE
"""

from __future__ import annotations

import base64
import json
import os
import time
from typing import Any

from app import handle_api, lambda_response
from workflow import make_handler

_services = None


def get_services():
    global _services
    if _services is None:
        from aws_services import AwsServices

        _services = AwsServices(os.environ)
    return _services


def api_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:  # noqa: ARG001
    started = time.monotonic()
    services = get_services()
    req_ctx = (event.get("requestContext") or {}).get("http") or {}
    method = req_ctx.get("method") or event.get("httpMethod") or "GET"
    path = event.get("rawPath") or event.get("path") or "/"
    headers = event.get("headers") or {}
    body = event.get("body")
    if event.get("isBase64Encoded") and isinstance(body, str):
        try:
            body = base64.b64decode(body)
        except Exception:  # noqa: BLE001
            body = b""
    resp = handle_api(services, method, path, headers, event.get("queryStringParameters"), body)
    # Structured logs without personal data: route, method, status, timing only.
    print(json.dumps({
        "component": "api",
        "method": method,
        "route": path,
        "status": resp.get("status"),
        "ms": resp.get("meta", {}).get("ms"),
        "totalMs": int((time.monotonic() - started) * 1000),
    }))
    return lambda_response(resp)


workflow_handler = make_handler(get_services)
