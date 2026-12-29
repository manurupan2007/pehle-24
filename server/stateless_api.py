"""Stateless HTTP API core for Pehle 24 (standard library only).

No database, no AWS. Every request is self-contained:

  GET  /api/health -> capabilities (whether the server has an AI key)
  POST /api/extract -> {images} + optional X-AI-* headers -> draft fields
  POST /api/cases    -> action: create | build | toggle

The case state (details + per-step done/note flags) is stored in the browser
and travels with each request. The deterministic playbook in engine.py stays
the single source of truth for what the user should do.
"""

from __future__ import annotations

import ipaddress
import json
import os
from typing import Any
from urllib.parse import urlparse

from engine import (
    apply_step_toggle,
    build_playbook,
    build_public_case,
    clean_note,
    initial_steps_state,
    iso_utc,
    new_case_id,
    now_utc,
    parse_iso,
    validate_details,
)
from extract import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_OPENAI_BASE,
    DEFAULT_OPENAI_MODEL,
    MAX_IMAGES,
    extract_fields,
    prepare_images,
)

VERSION = "2.0.0"
_CASE_ID_RE = __import__("re").compile(r"^p24-[a-z0-9]{4,20}$")


def _json_resp(status: int, obj: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    return status, obj


def _err(status: int, code: str, message: str, **extra: Any) -> tuple[int, dict[str, Any]]:
    body: dict[str, Any] = {"error": code, "message": message}
    body.update(extra)
    return status, body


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


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

def _server_keys(env: dict[str, str]) -> tuple[str, str]:
    gemini = (env.get("GEMINI_API_KEY") or "").strip()
    openai = (env.get("OPENAI_API_KEY") or "").strip()
    return gemini, openai


def api_health(method: str, headers: Any = None, body: Any = None) -> tuple[int, dict[str, Any]]:
    if (method or "GET").upper() not in ("GET", "HEAD"):
        return _err(405, "method_not_allowed", "Use GET.")
    gemini, openai = _server_keys(os.environ)
    has_key = bool(gemini or openai)
    return _json_resp(200, {
        "ok": True,
        "service": "pehle24",
        "version": VERSION,
        "time": iso_utc(now_utc()),
        "capabilities": {
            "extract": has_key,
            "serverKey": has_key,
            "clientKey": True,
            "providers": ["gemini", "openai"],
            "defaultProvider": "gemini" if (gemini or not openai) else "openai",
        },
    })


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

def _safe_base_url(url: str) -> bool:
    """Only allow https URLs to public hosts (prevents using the server as an SSRF proxy)."""
    try:
        p = urlparse(url)
    except ValueError:
        return False
    if p.scheme != "https" or not p.hostname:
        return False
    host = p.hostname.lower().rstrip(".")
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified or ip.is_multicast:
            return False
    except ValueError:
        pass
    return True


def _ai_settings(headers: dict[str, str], env: dict[str, str]) -> tuple[str, str, str, str | None]:
    """Pick provider, key, model, base URL from request headers + server env."""
    provider = (headers.get("x-ai-provider") or "").strip().lower()
    key = (headers.get("x-ai-key") or "").strip()
    gemini, openai = _server_keys(env)
    if provider not in ("gemini", "openai"):
        if key:
            provider = "gemini"
        elif gemini:
            provider = "gemini"
        elif openai:
            provider = "openai"
        else:
            provider = "gemini"
    if not key:
        key = gemini if provider == "gemini" else openai
    if provider == "gemini":
        model = (headers.get("x-ai-model") or env.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()[:80]
        return provider, key, model, None
    model = (headers.get("x-ai-model") or env.get("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL).strip()[:80]
    base = (headers.get("x-ai-base-url") or env.get("OPENAI_BASE_URL") or DEFAULT_OPENAI_BASE).strip()
    if not _safe_base_url(base):
        base = DEFAULT_OPENAI_BASE
    return provider, key, model, base.rstrip("/")


def _extract_error_message(code: str) -> str:
    if code == "extract_unavailable":
        return "Add an AI API key to read screenshots automatically, or enter the details below."
    if code == "bad_key":
        return "The API key was rejected. Check the key and try again, or enter the details below."
    if code == "rate_limited":
        return "The AI provider is busy right now. Wait a moment and try again, or enter the details below."
    return "We couldn’t read the screenshots. Enter the details below — it takes 30 seconds."


def api_extract(method: str, headers: Any = None, body: Any = None) -> tuple[int, dict[str, Any]]:
    if (method or "POST").upper() != "POST":
        return _err(405, "method_not_allowed", "Use POST.")
    payload = _parse_body(body)
    if payload is None:
        return _err(400, "bad_json", "Could not read the request.")
    imgs_raw = payload.get("images")
    if not isinstance(imgs_raw, list) or not imgs_raw:
        return _err(400, "no_images", "Add at least one screenshot.")
    if len(imgs_raw) > MAX_IMAGES:
        return _err(400, "too_many_images", "Add up to 4 screenshots.")
    try:
        images = prepare_images(imgs_raw)
    except ValueError as e:
        return _err(400, "bad_image", f"One of the screenshots could not be read ({e}).")

    hdrs = _norm_headers(headers)
    provider, key, model, base_url = _ai_settings(hdrs, os.environ)
    if not key:
        return _json_resp(200, {
            "ok": False,
            "fields": None,
            "recognized": [],
            "model": None,
            "error": "extract_unavailable",
            "message": _extract_error_message("extract_unavailable"),
        })

    result = extract_fields(provider, key, images, now=now_utc(), model=model, base_url=base_url)
    out: dict[str, Any] = {
        "ok": bool(result.get("ok")),
        "fields": result.get("fields"),
        "recognized": result.get("recognized") or [],
        "model": result.get("model"),
        "ms": result.get("ms"),
    }
    if not out["ok"]:
        code = str(result.get("error") or "provider_error")
        out["error"] = code
        out["message"] = _extract_error_message(code)
    return _json_resp(200, out)


# ---------------------------------------------------------------------------
# Case state (client-owned, server only validates + builds the public view)
# ---------------------------------------------------------------------------

def _normalize_state(
    raw: Any, now: Any
) -> tuple[dict[str, Any] | None, list[dict[str, str]], list[dict[str, str]]]:
    if not isinstance(raw, dict):
        return None, [{"field": "form", "code": "invalid", "message": "Case state must be an object."}], []
    details, errors, warnings = validate_details(raw.get("details"), now)
    if errors:
        return None, errors, warnings

    cid = raw.get("caseId")
    cid = cid if isinstance(cid, str) and _CASE_ID_RE.match(cid) else new_case_id()
    created = parse_iso(raw.get("createdAt"))
    created_at = iso_utc(created) if created else iso_utc(now)

    steps_meta = build_playbook(details)
    raw_steps = raw.get("steps") if isinstance(raw.get("steps"), dict) else {}
    steps_state: dict[str, dict[str, Any]] = {}
    for s in steps_meta:
        sid = s["id"]
        cur = raw_steps.get(sid) if isinstance(raw_steps.get(sid), dict) else {}
        done = bool(cur.get("done"))
        done_at = None
        if done:
            d = parse_iso(cur.get("doneAt"))
            done_at = iso_utc(d) if d else iso_utc(now)
        note = clean_note(cur.get("note")) if cur.get("note") is not None else None
        steps_state[sid] = {"done": done, "doneAt": done_at, "note": note}

    state = {
        "caseId": cid,
        "createdAt": created_at,
        "details": details,
        "steps": steps_state,
        "isSample": bool(raw.get("isSample")),
    }
    return state, [], warnings


def _public(state: dict[str, Any], now: Any) -> dict[str, Any]:
    item = {
        "caseId": state["caseId"],
        "createdAt": state["createdAt"],
        "details": state["details"],
        "steps": state["steps"],
        "isSample": state["isSample"],
    }
    return build_public_case(item, now)


def api_cases(method: str, headers: Any = None, body: Any = None) -> tuple[int, dict[str, Any]]:
    if (method or "POST").upper() != "POST":
        return _err(405, "method_not_allowed", "Use POST.")
    payload = _parse_body(body)
    if payload is None:
        return _err(400, "bad_json", "Could not read the request.")
    action = str(payload.get("action") or "create").strip().lower()
    now = now_utc()

    if action == "create":
        details, errors, warnings = validate_details(payload.get("details"), now)
        if errors:
            return _err(400, "validation", "Please check the highlighted details.", errors=errors, warnings=warnings)
        steps_meta = build_playbook(details)
        state = {
            "caseId": new_case_id(),
            "createdAt": iso_utc(now),
            "details": details,
            "steps": initial_steps_state(steps_meta),
            "isSample": bool(payload.get("isSample")),
        }
        return _json_resp(201, {
            "caseId": state["caseId"],
            "case": _public(state, now),
            "state": state,
            "warnings": warnings,
        })

    if action == "build":
        state, errors, warnings = _normalize_state(payload.get("state"), now)
        if errors or state is None:
            return _err(400, "validation", "Please check the highlighted details.", errors=errors, warnings=warnings)
        return _json_resp(200, {"case": _public(state, now), "state": state, "warnings": warnings})

    if action == "toggle":
        state, errors, warnings = _normalize_state(payload.get("state"), now)
        if errors or state is None:
            return _err(400, "validation", "Please check the highlighted details.", errors=errors, warnings=warnings)
        step_id = payload.get("stepId")
        done = payload.get("done")
        if not isinstance(step_id, str) or not isinstance(done, bool):
            return _err(400, "bad_request", "Send { stepId, done: true | false }.")
        steps_meta = build_playbook(state["details"])
        try:
            new_steps = apply_step_toggle(state["steps"], steps_meta, step_id, done, payload.get("note"), now)
        except KeyError:
            return _err(404, "unknown_step", "That step is not part of this case.")
        state["steps"] = new_steps
        return _json_resp(200, {"case": _public(state, now), "state": state, "warnings": warnings})

    return _err(400, "bad_request", "Unknown action.")
