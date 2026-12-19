"""Pehle 24 HTTP API — pure router over a small Services interface.

Adapters:
  * server/aws_services.py  -> real AWS (Lambda, DynamoDB, S3, Bedrock, SES, Step Functions, Polly)
  * server/local_server.py  -> file-backed local dev server

The router has no AWS imports so it can be unit tested with a fake Services.
"""

from __future__ import annotations

import base64
import hmac
import json
import re
import time
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from engine import (
    build_pack,
    build_playbook,
    build_public_case,
    initial_steps_state,
    apply_step_toggle,
    case_status,
    deadline_for,
    format_inr,
    new_case_id,
    new_token,
    now_utc,
    speak_text,
    urgency_for,
    iso_utc,
    validate_details,
    validate_email,
)
from emails import build_case_link, pack_email
from extract import MAX_IMAGES, decode_image


class BaseServices:
    """Configuration + interface. Subclasses implement the methods."""

    frontend_url: str = "http://localhost:5173"
    wait_seconds_call: int = 600
    wait_seconds_portal: int = 3600
    max_reminders: int = 5
    retention_days: int = 30
    capabilities: dict[str, bool] = {"extract": False, "email": False, "voice": False, "workflow": False}

    def now(self) -> datetime:
        return now_utc()

    # storage
    def put_case(self, item: dict[str, Any]) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def get_case(self, case_id: str) -> dict[str, Any] | None:  # pragma: no cover
        raise NotImplementedError

    def delete_case(self, case_id: str) -> None:  # pragma: no cover
        raise NotImplementedError

    # evidence
    def put_evidence(self, key: str, data: bytes, content_type: str) -> None:  # pragma: no cover
        raise NotImplementedError

    def delete_evidence(self, keys: list[str]) -> None:  # pragma: no cover
        raise NotImplementedError

    # integrations
    def send_email(self, to: str, subject: str, html: str, text: str) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def start_workflow(self, case_id: str, wait1: int, wait2: int) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def send_task_success(self, task_token: str, output: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def stop_workflow(self, execution_arn: str) -> None:  # pragma: no cover
        raise NotImplementedError

    def synthesize_voice(self, text: str, lang: str) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def extract_fields(self, images: list[tuple[str, bytes]], now: datetime) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError


def json_resp(status: int, obj: Any) -> dict[str, Any]:
    return {"status": status, "json": obj}


def err(status: int, code: str, message: str, **extra: Any) -> dict[str, Any]:
    body = {"error": code, "message": message}
    body.update(extra)
    return json_resp(status, body)


def _parse_body(body: Any) -> dict[str, Any] | None:
    if body is None:
        return {}
    if isinstance(body, (bytes, bytearray)):
        if not body:
            return {}
        try:
            body = body.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if isinstance(body, str):
        if not body.strip():
            return {}
        try:
            data = json.loads(body)
        except ValueError:
            return None
    else:
        data = body
    return data if isinstance(data, dict) else None


def _norm_headers(headers: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(headers, dict):
        for k, v in headers.items():
            out[str(k).lower()] = str(v)
    return out


def _load_case(services: BaseServices, case_id: str, headers: dict[str, str]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    item = services.get_case(case_id)
    token = headers.get("x-case-token") or ""
    # Same response for missing case and wrong token — do not reveal which cases exist.
    if not item or not token or not hmac.compare_digest(str(item.get("token") or ""), token):
        return None, err(404, "not_found", "Case not found. Check that you opened the full private link.")
    return item, None


def mask_email(email: str) -> str:
    try:
        local, domain = email.split("@", 1)
    except ValueError:
        return "•••"
    if len(local) < 2:
        shown = local[:1] + "•"
    else:
        shown = local[:2] + "•••"
    return f"{shown}@{domain}"


_STEP_PATH_RE = re.compile(r"^/cases/([a-z0-9\-]{3,40})/steps/([a-z0-9_]{2,40})$")
_CASE_PATH_RE = re.compile(r"^/cases/([a-z0-9\-]{3,40})$")
_SUBPATH_RE = re.compile(r"^/cases/([a-z0-9\-]{3,40})/([a-z\-]+)$")

MAX_BODY_BYTES = 5_000_000  # keep under the 6 MB Function URL payload cap


def handle_api(
    services: BaseServices,
    method: str,
    path: str,
    headers: Any = None,
    query: Any = None,
    body: Any = None,
) -> dict[str, Any]:
    """Route one API request. Returns {"status": int, "json": obj} or {"status", "bytes", "contentType"}."""
    method = (method or "GET").upper()
    path = urlparse(path or "/").path.rstrip("/") or "/"
    hdrs = _norm_headers(headers)
    t0 = time.monotonic()

    def done(resp: dict[str, Any]) -> dict[str, Any]:
        resp.setdefault("meta", {})["ms"] = int((time.monotonic() - t0) * 1000)
        return resp

    if method == "OPTIONS":
        return done({"status": 204, "empty": True})

    if isinstance(body, (bytes, bytearray)) and len(body) > MAX_BODY_BYTES:
        return done(err(413, "too_large", "The upload is too large. Use up to 4 screenshots."))

    try:
        if path == "/health" and method == "GET":
            now = services.now()
            return done(json_resp(200, {
                "ok": True,
                "service": "pehle24",
                "version": "1.0.0",
                "time": iso_utc(now),
                "capabilities": services.capabilities,
            }))

        if path == "/" and method == "GET":
            return done(json_resp(200, {"service": "Pehle 24 API", "health": "/health"}))

        # ---- extraction draft -------------------------------------------------
        if path == "/extract" and method == "POST":
            payload = _parse_body(body)
            if payload is None:
                return done(err(400, "bad_json", "Could not read the request."))
            imgs_raw = payload.get("images")
            if not isinstance(imgs_raw, list) or not imgs_raw:
                return done(err(400, "no_images", "Add at least one screenshot."))
            if len(imgs_raw) > MAX_IMAGES:
                return done(err(400, "too_many_images", "Add up to 4 screenshots."))
            images: list[tuple[str, bytes]] = []
            try:
                for entry in imgs_raw:
                    if not isinstance(entry, dict):
                        raise ValueError("bad image entry")
                    images.append(decode_image(entry.get("dataBase64") or entry.get("data"), entry.get("mediaType")))
            except ValueError as e:
                return done(err(400, "bad_image", f"One of the screenshots could not be read ({e})."))
            if not services.capabilities.get("extract", False):
                return done(json_resp(200, {
                    "ok": False,
                    "error": "extract_unavailable",
                    "message": "Automatic reading isn’t available right now. Enter the details below.",
                }))
            result = services.extract_fields(images, services.now())
            # Never echo model raw text, only the validated draft.
            out = {
                "ok": bool(result.get("ok")),
                "fields": result.get("fields"),
                "recognized": result.get("recognized") or [],
                "model": result.get("model"),
                "ms": result.get("ms"),
            }
            if not out["ok"]:
                out["error"] = "extraction_failed"
                out["message"] = "We couldn’t read the screenshots. Enter the details below — it takes 30 seconds."
            return done(json_resp(200, out))

        # ---- create case -------------------------------------------------------
        if path == "/cases" and method == "POST":
            payload = _parse_body(body)
            if payload is None:
                return done(err(400, "bad_json", "Could not read the request."))
            now = services.now()
            details, errors, warnings = validate_details(payload.get("details"), now)

            email_raw = payload.get("email")
            email = None
            if email_raw is not None and str(email_raw).strip():
                email = validate_email(email_raw)
                if email is None:
                    errors.append({"field": "email", "code": "invalid", "message": "Enter a valid email address, or leave it blank."})
            if errors:
                return done(err(400, "validation", "Please check the highlighted details.", errors=errors, warnings=warnings))

            case_id = new_case_id()
            token = new_token()
            steps_meta = build_playbook(details)
            steps_state = initial_steps_state(steps_meta)
            created_at = iso_utc(now)

            # Evidence — best effort: a failed upload never blocks the plan.
            evidence_keys: list[str] = []
            imgs_raw = payload.get("images") or []
            if isinstance(imgs_raw, list):
                for i, entry in enumerate(imgs_raw[:MAX_IMAGES]):
                    if not isinstance(entry, dict):
                        continue
                    try:
                        fmt, raw = decode_image(entry.get("dataBase64") or entry.get("data"), entry.get("mediaType"))
                    except ValueError as e:
                        warnings.append({"field": "images", "code": "skipped", "message": f"A screenshot was skipped ({e})."})
                        continue
                    ext = "jpg" if fmt == "jpeg" else fmt
                    key = f"cases/{case_id}/evidence/{i + 1}.{ext}"
                    ctype = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[fmt]
                    try:
                        services.put_evidence(key, raw, ctype)
                        evidence_keys.append(key)
                    except Exception:  # noqa: BLE001
                        warnings.append({"field": "images", "code": "not_saved", "message": "A screenshot could not be saved with the case."})

            model_used = payload.get("modelUsed")
            model_used = str(model_used)[:80] if isinstance(model_used, str) and model_used.strip() else None

            item: dict[str, Any] = {
                "caseId": case_id,
                "token": token,
                "createdAt": created_at,
                "updatedAt": created_at,
                "details": details,
                "steps": steps_state,
                "status": "active",
                "email": email,
                "evidenceKeys": evidence_keys,
                "taskTokens": {},
                "reminders": {},
                "workflowActive": False,
                "executionArn": None,
                "waitSecondsCall": int(services.wait_seconds_call),
                "waitSecondsPortal": int(services.wait_seconds_portal),
                "maxReminders": int(services.max_reminders),
                "isSample": bool(payload.get("isSample")),
                "modelUsed": model_used,
                "ttl": int((now + timedelta(days=services.retention_days)).timestamp()),
            }
            services.put_case(item)

            # Start the first-24-hours workflow only when there is an email to remind.
            if email:
                try:
                    wf = services.start_workflow(case_id, int(services.wait_seconds_call), int(services.wait_seconds_portal))
                    if wf.get("ok"):
                        item["workflowActive"] = True
                        item["executionArn"] = wf.get("executionArn")
                        item["updatedAt"] = iso_utc(services.now())
                        services.put_case(item)
                    else:
                        warnings.append({"field": "reminders", "code": "unavailable", "message": "Reminder emails could not be scheduled. Your checklist still works."})
                except Exception:  # noqa: BLE001
                    warnings.append({"field": "reminders", "code": "unavailable", "message": "Reminder emails could not be scheduled. Your checklist still works."})

            public = build_public_case(item, services.now())
            return done(json_resp(201, {"caseId": case_id, "token": token, "case": public, "warnings": warnings}))

        # ---- step toggle -------------------------------------------------------
        m = _STEP_PATH_RE.match(path)
        if m and method == "POST":
            case_id, step_id = m.group(1), m.group(2)
            item, e = _load_case(services, case_id, hdrs)
            if e:
                return done(e)
            assert item is not None
            payload = _parse_body(body)
            if payload is None or not isinstance(payload.get("done"), bool):
                return done(err(400, "bad_request", "Send { done: true | false }."))
            now = services.now()
            steps_meta = build_playbook(item["details"])
            try:
                new_state = apply_step_toggle(item.get("steps") or {}, steps_meta, step_id, payload["done"], payload.get("note"), now)
            except KeyError:
                return done(err(404, "unknown_step", "That step is not part of this case."))
            item["steps"] = new_state
            merged_steps = [dict(s) for s in build_public_case(item, now)["steps"]]
            item["status"] = case_status(merged_steps)
            item["updatedAt"] = iso_utc(now)

            # Resume the Step Functions wait state for milestone steps (best effort).
            tokens = item.get("taskTokens") or {}
            if step_id in ("call_1930", "portal_complaint") and payload["done"] and tokens.get(step_id):
                token_val = tokens[step_id]
                try:
                    res = services.send_task_success(token_val, {"caseId": case_id, "stepId": step_id})
                except Exception:  # noqa: BLE001
                    res = {"ok": False}
                # Whether or not the callback landed, drop the token. If the task had
                # already timed out, the next wait_state registration sees the step
                # is done and completes immediately.
                tokens.pop(step_id, None)
                item["taskTokens"] = tokens
                if not res.get("ok"):
                    item.setdefault("workflowNotes", []).append("callback_retry_pending")

            services.put_case(item)
            return done(json_resp(200, {"case": build_public_case(item, now)}))

        # ---- case fetch / delete -------------------------------------------------
        m = _CASE_PATH_RE.match(path)
        if m and method == "GET":
            item, e = _load_case(services, m.group(1), hdrs)
            if e:
                return done(e)
            assert item is not None
            return done(json_resp(200, {"case": build_public_case(item, services.now())}))

        if m and method == "DELETE":
            item, e = _load_case(services, m.group(1), hdrs)
            if e:
                return done(e)
            assert item is not None
            keys = item.get("evidenceKeys") or []
            if keys:
                try:
                    services.delete_evidence(keys)
                except Exception:  # noqa: BLE001
                    pass
            if item.get("executionArn"):
                try:
                    services.stop_workflow(item["executionArn"])
                except Exception:  # noqa: BLE001
                    pass
            services.delete_case(item["caseId"])
            return done(json_resp(200, {"ok": True}))

        # ---- case sub-actions ----------------------------------------------------
        m = _SUBPATH_RE.match(path)
        if m and method == "POST":
            case_id, action = m.group(1), m.group(2)
            item, e = _load_case(services, case_id, hdrs)
            if e:
                return done(e)
            assert item is not None
            now = services.now()

            if action == "email-pack":
                email = item.get("email")
                if not email:
                    return done(err(400, "no_email", "This case has no email. Start a case with an email to get reminders and the pack."))
                last = item.get("lastEmailAt")
                if last:
                    try:
                        elapsed = (now - datetime.fromisoformat(last.replace("Z", "+00:00"))).total_seconds()
                    except ValueError:
                        elapsed = 999
                    if elapsed < 10:
                        return done(err(429, "rate_limited", "Please wait a few seconds before sending again."))
                public = build_public_case(item, now)
                link = build_case_link(services.frontend_url, case_id, item["token"])
                subject, html, text = pack_email(item, public["pack"], link)
                res = services.send_email(email, subject, html, text)
                if not res.get("ok"):
                    return done(err(502, "send_failed", "The email could not be sent right now. You can still copy or print your pack."))
                item["lastEmailAt"] = iso_utc(now)
                item["updatedAt"] = iso_utc(now)
                services.put_case(item)
                return done(json_resp(200, {"ok": True, "sentTo": mask_email(email)}))

            if action == "voice":
                payload = _parse_body(body) or {}
                lang = payload.get("lang") if isinstance(payload.get("lang"), str) else "hi"
                lang = "en" if lang == "en" else "hi"
                public = build_public_case(item, now)
                text = speak_text(public["nextStepId"], lang, public["details"], public["status"])
                if not services.capabilities.get("voice", False):
                    return done(err(503, "voice_unavailable", "Voice isn’t available right now."))
                res = services.synthesize_voice(text, lang)
                if not res.get("ok") or not res.get("audio"):
                    return done(err(502, "voice_failed", "Voice couldn’t be prepared right now. Read the step on screen instead."))
                return done(json_resp(200, {
                    "ok": True,
                    "lang": lang,
                    "text": text,
                    "contentType": "audio/mpeg",
                    "audioBase64": base64.b64encode(res["audio"]).decode("ascii"),
                }))

            return done(err(404, "not_found", "Unknown action."))

        return done(err(404, "not_found", "Not found."))
    except Exception as e:  # noqa: BLE001 — never leak internals to clients
        return done(err(500, "server_error", "Something went wrong on our side. Please try again."))


# ---------------------------------------------------------------------------
# AWS Lambda entry point glue (see server/lambda_handlers.py)
# ---------------------------------------------------------------------------

def lambda_response(resp: dict[str, Any]) -> dict[str, Any]:
    """Convert a router response into a Lambda Function URL response (format 2.0)."""
    status = int(resp.get("status", 200))
    headers: dict[str, str] = {"x-content-type-options": "nosniff", "cache-control": "no-store"}
    if "json" in resp:
        headers["content-type"] = "application/json; charset=utf-8"
        return {"statusCode": status, "headers": headers, "body": json.dumps(resp["json"], ensure_ascii=False)}
    if resp.get("empty"):
        return {"statusCode": status, "headers": headers, "body": ""}
    if "bytes" in resp:
        headers["content-type"] = resp.get("contentType", "application/octet-stream")
        return {"statusCode": status, "headers": headers, "body": base64.b64encode(resp["bytes"]).decode("ascii"), "isBase64Encoded": True}
    return {"statusCode": status, "headers": headers, "body": ""}
