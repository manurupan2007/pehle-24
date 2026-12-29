"""Screenshot extraction via a vision LLM (Google Gemini or an OpenAI-compatible API).

The model's only job is a JSON draft. parse_extraction() validates and masks it,
and the UI makes the user confirm every field before anything is saved as fact.

No third-party packages: plain urllib calls to the provider's REST API.
"""

from __future__ import annotations

import base64
import binascii
import json
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any, Callable

from engine import parse_extraction

MAX_IMAGES = 4
MAX_IMAGE_BYTES = 1_500_000
ALLOWED_FORMATS = {"jpeg", "png", "webp"}

DEFAULT_GEMINI_MODEL = "gemini-flash-latest"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_OPENAI_BASE = "https://api.openai.com/v1"

SYSTEM_PROMPT = """You are a careful data-entry assistant for an Indian cyber-fraud helpline. \
You read screenshots of payment confirmations, bank SMS alerts, and chat or call screenshots, \
and return the facts as strict JSON. You never give advice.

Return ONLY a JSON object, no markdown, no commentary, with exactly these keys:
{
  "incident_type": "upi" | "bank_transfer" | "card" | "other" | null,
  "amount": number | null,
  "occurred_at": string | null,
  "utr": string | null,
  "payee": string | null,
  "bank": string | null,
  "suspects": string[],
  "channel": "call" | "whatsapp" | "sms" | "app" | "link" | "other" | null,
  "credential_compromised": true | false | null,
  "evidence_notes": string | null
}

Rules:
- amount: the rupee amount that LEFT the account, as a plain number without commas or the rupee symbol. If several amounts appear, choose the debited or paid amount.
- occurred_at: the date and time the money left, in ISO 8601 with the +05:30 offset, for example "2026-12-19T15:10:00+05:30". If the time is not clearly visible, use null.
- utr: the UTR / RRN / UPI reference number (6 to 30 letters and digits) only if clearly visible.
- payee: who received the money — UPI ID, merchant name or account holder name as printed.
- bank: the bank name printed in the screenshot. Do not guess from app names.
- suspects: phone numbers, UPI IDs used to receive money, links or URLs, and chat handles of the fraudster. Include the country code if shown. Maximum 6.
- channel: how the fraudster reached the victim. Use "call" for phone or video calls (including "digital arrest" calls), "whatsapp", "sms", "app", "link" or "other".
- credential_compromised: true only if the screenshots clearly indicate the victim shared an OTP, PIN, CVV or password; false if clearly not; otherwise null.
- evidence_notes: one short sentence, at most 25 words, describing what the screenshots show.
- NEVER output OTPs, PINs, CVVs, passwords, full card numbers or full bank account numbers anywhere in your JSON. Write "[REDACTED]" instead.
- Do not guess. If a value is not clearly visible, use null (or [] for suspects). Better null than wrong."""

USER_PROMPT = "These screenshots are all from one cyber-fraud incident. Extract the facts and return the JSON object only."

# http_post(url, headers, payload, timeout) -> (status_code, parsed_json_or_text)
HttpPost = Callable[[str, dict[str, str], dict[str, Any], float], tuple[int, Any]]


def decode_image(data_base64: Any, media_type: Any) -> tuple[str, bytes]:
    """Validate and decode a base64 image. Raises ValueError with a safe message."""
    if not isinstance(data_base64, str) or not data_base64:
        raise ValueError("empty image")
    if isinstance(media_type, str) and "/" in media_type:
        fmt = media_type.split("/", 1)[1].lower().replace("jpg", "jpeg")
    else:
        fmt = "jpeg"
    if fmt not in ALLOWED_FORMATS:
        raise ValueError("unsupported image type")
    raw_b64 = data_base64.split(",", 1)[1] if data_base64.startswith("data:") else data_base64
    try:
        raw = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("image is not valid base64")
    if not raw:
        raise ValueError("empty image")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("image too large")
    return fmt, raw


def prepare_images(images: Any) -> list[tuple[str, bytes]]:
    """Validate the request's image list -> [(format, bytes)]. Raises ValueError."""
    if images is None:
        return []
    if not isinstance(images, list):
        raise ValueError("images must be a list")
    if len(images) > MAX_IMAGES:
        raise ValueError("too many images")
    out: list[tuple[str, bytes]] = []
    for item in images:
        if not isinstance(item, dict):
            raise ValueError("bad image entry")
        fmt, raw = decode_image(item.get("dataBase64") or item.get("data"), item.get("mediaType"))
        out.append((fmt, raw))
    return out


def _mime(fmt: str) -> str:
    return "image/jpeg" if fmt == "jpeg" else f"image/{fmt}"


def default_http_post(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float = 60.0) -> tuple[int, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                return int(resp.status), json.loads(raw)
            except ValueError:
                return int(resp.status), raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return int(e.code), json.loads(raw)
        except ValueError:
            return int(e.code), raw
    except Exception as e:  # noqa: BLE001 — network error becomes a normal failure result
        return 0, {"error": type(e).__name__}


def _extract_gemini_text(body: Any) -> str:
    """Pull plain text out of a Gemini Interactions response (or legacy generateContent)."""
    if not isinstance(body, dict):
        return ""
    if isinstance(body.get("output_text"), str):
        return body["output_text"]
    texts: list[str] = []
    # Interactions API: steps -> model_output -> content -> text
    for step in body.get("steps") or []:
        if not isinstance(step, dict):
            continue
        if step.get("type") not in (None, "model_output"):
            continue
        for block in step.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                texts.append(block["text"])
    # Legacy generateContent: candidates -> content -> parts -> text
    if not texts:
        for cand in body.get("candidates") or []:
            if not isinstance(cand, dict):
                continue
            content = cand.get("content") or {}
            for part in content.get("parts") or []:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    texts.append(part["text"])
    return "".join(texts)


def _error_status(status: int) -> str:
    if status in (401, 403):
        return "bad_key"
    if status == 429:
        return "rate_limited"
    return "provider_error"


def extract_gemini(
    api_key: str,
    model: str,
    images: list[tuple[str, bytes]],
    now: datetime | None = None,
    http_post: HttpPost | None = None,
) -> dict[str, Any]:
    """Call Gemini's Interactions API, falling back to legacy generateContent."""
    post = http_post or default_http_post
    model = (model or DEFAULT_GEMINI_MODEL).strip()
    started = time.monotonic()
    base = "https://generativelanguage.googleapis.com/v1beta"
    parts: list[dict[str, Any]] = [{"type": "text", "text": USER_PROMPT}]
    for fmt, raw in images:
        parts.append({"type": "image", "mime_type": _mime(fmt), "data": base64.b64encode(raw).decode("ascii")})
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
        "Api-Revision": "2026-05-20",
    }
    payload = {
        "model": model,
        "store": False,
        "system_instruction": SYSTEM_PROMPT,
        "input": parts,
        "generation_config": {"max_output_tokens": 800, "thinking_level": "low"},
    }
    status, body = post(f"{base}/interactions", headers, payload, 60.0)
    text = _extract_gemini_text(body) if status == 200 else ""
    # Legacy endpoint fallback (older keys/models that only expose generateContent).
    if status in (400, 404) or (status == 200 and not text):
        legacy_parts: list[dict[str, Any]] = [{"text": USER_PROMPT}]
        for fmt, raw in images:
            legacy_parts.append({"inline_data": {"mime_type": _mime(fmt), "data": base64.b64encode(raw).decode("ascii")}})
        legacy_payload = {
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": legacy_parts}],
            "generationConfig": {"maxOutputTokens": 800, "temperature": 0.0, "responseMimeType": "application/json"},
        }
        legacy_headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
        status2, body2 = post(f"{base}/models/{model}:generateContent", legacy_headers, legacy_payload, 60.0)
        if status2 == 200:
            status, body = status2, body2
            text = _extract_gemini_text(body2)
    ms = int((time.monotonic() - started) * 1000)
    if status != 200:
        return {
            "ok": False, "fields": None, "recognized": [], "model": model, "ms": ms,
            "error": _error_status(status), "status": status,
        }
    parsed = parse_extraction(text, now=now)
    if not parsed["parsed"]:
        return {
            "ok": False, "fields": None, "recognized": [], "model": model, "ms": ms,
            "error": "unparseable", "status": status,
        }
    return {
        "ok": True, "fields": parsed["fields"], "recognized": parsed["recognized"],
        "model": model, "ms": ms,
    }


def _extract_openai_text(body: Any) -> str:
    if not isinstance(body, dict):
        return ""
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict) and isinstance(p.get("text"), str))
    return ""


def extract_openai(
    api_key: str,
    base_url: str,
    model: str,
    images: list[tuple[str, bytes]],
    now: datetime | None = None,
    http_post: HttpPost | None = None,
) -> dict[str, Any]:
    """Call any OpenAI-compatible /chat/completions endpoint (OpenAI, OpenRouter, Groq…)."""
    post = http_post or default_http_post
    model = (model or DEFAULT_OPENAI_MODEL).strip()
    base = (base_url or DEFAULT_OPENAI_BASE).strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        base = DEFAULT_OPENAI_BASE
    started = time.monotonic()
    user_content: list[dict[str, Any]] = [{"type": "text", "text": USER_PROMPT}]
    for fmt, raw in images:
        b64 = base64.b64encode(raw).decode("ascii")
        user_content.append({"type": "image_url", "image_url": {"url": f"data:{_mime(fmt)};base64,{b64}"}})
    payload = {
        "model": model,
        "temperature": 0.0,
        "max_tokens": 800,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    status, body = post(f"{base}/chat/completions", headers, payload, 60.0)
    ms = int((time.monotonic() - started) * 1000)
    if status != 200:
        return {
            "ok": False, "fields": None, "recognized": [], "model": model, "ms": ms,
            "error": _error_status(status), "status": status,
        }
    parsed = parse_extraction(_extract_openai_text(body), now=now)
    if not parsed["parsed"]:
        return {
            "ok": False, "fields": None, "recognized": [], "model": model, "ms": ms,
            "error": "unparseable", "status": status,
        }
    return {
        "ok": True, "fields": parsed["fields"], "recognized": parsed["recognized"],
        "model": model, "ms": ms,
    }


def extract_fields(
    provider: str,
    api_key: str,
    images: list[tuple[str, bytes]],
    now: datetime | None = None,
    model: str | None = None,
    base_url: str | None = None,
    http_post: HttpPost | None = None,
) -> dict[str, Any]:
    """Dispatch to the chosen vision provider. Never raises."""
    started = time.monotonic()
    if not api_key or not api_key.strip():
        return {
            "ok": False, "fields": None, "recognized": [], "model": None,
            "ms": int((time.monotonic() - started) * 1000), "error": "extract_unavailable",
        }
    try:
        if (provider or "gemini").lower() == "openai":
            return extract_openai(api_key.strip(), base_url or DEFAULT_OPENAI_BASE, model or DEFAULT_OPENAI_MODEL, images, now=now, http_post=http_post)
        return extract_gemini(api_key.strip(), model or DEFAULT_GEMINI_MODEL, images, now=now, http_post=http_post)
    except Exception as e:  # noqa: BLE001 — never let a model error crash the request
        return {
            "ok": False, "fields": None, "recognized": [], "model": None,
            "ms": int((time.monotonic() - started) * 1000), "error": "provider_error",
            "detail": type(e).__name__,
        }
