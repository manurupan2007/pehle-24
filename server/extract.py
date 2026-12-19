"""Bedrock (Nova Lite) screenshot extraction.

The model's only job is a JSON draft. parse_extraction() validates it and the
UI makes the user confirm every field before anything is saved as fact.
"""

from __future__ import annotations

import base64
import binascii
import json
import time
from datetime import datetime
from typing import Any, Callable

from engine import parse_extraction

MAX_IMAGES = 4
MAX_IMAGE_BYTES = 1_500_000
ALLOWED_FORMATS = {"jpeg", "png", "webp"}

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


def converse_kwargs(images: list[tuple[str, bytes]], max_tokens: int = 700) -> dict[str, Any]:
    content: list[dict[str, Any]] = [
        {"text": "These screenshots are all from one cyber-fraud incident. Extract the facts and return the JSON object only."}
    ]
    for fmt, raw in images:
        content.append({"image": {"format": fmt, "bytes": raw}})
    return {
        "system": [{"text": SYSTEM_PROMPT}],
        "messages": [{"role": "user", "content": content}],
        "inferenceConfig": {"maxTokens": max_tokens, "temperature": 0.0, "topP": 0.1},
    }


def _model_error_name(err: Exception) -> str:
    resp = getattr(err, "response", None)
    if isinstance(resp, dict):
        code = resp.get("Error", {}).get("Code")
        if code:
            return str(code)
    return type(err).__name__


def extract_with_converse(
    converse: Callable[..., dict[str, Any]],
    model_ids: list[str],
    images: list[tuple[str, bytes]],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Call the model(s) in order until one returns parseable JSON.

    `converse` is boto3's bedrock-runtime.converse (or a fake in tests).
    """
    kwargs = converse_kwargs(images)
    started = time.monotonic()
    attempts: list[dict[str, str]] = []
    for model_id in model_ids:
        try:
            resp = converse(modelId=model_id, **kwargs)
            text = ""
            try:
                parts = resp["output"]["message"]["content"]
                for p in parts:
                    if isinstance(p, dict) and isinstance(p.get("text"), str):
                        text += p["text"]
            except (KeyError, TypeError):
                text = ""
            parsed = parse_extraction(text, now=now)
            if parsed["parsed"]:
                return {
                    "ok": True,
                    "fields": parsed["fields"],
                    "recognized": parsed["recognized"],
                    "model": model_id,
                    "attempts": attempts + [{"model": model_id, "result": "ok"}],
                    "ms": int((time.monotonic() - started) * 1000),
                }
            attempts.append({"model": model_id, "error": "unparseable"})
        except Exception as e:  # noqa: BLE001 — never let a model error crash the request
            attempts.append({"model": model_id, "error": _model_error_name(e)})
            continue
    return {
        "ok": False,
        "fields": None,
        "recognized": [],
        "model": None,
        "attempts": attempts,
        "ms": int((time.monotonic() - started) * 1000),
        "error": "extraction_failed",
    }


def parse_request_images(payload: Any) -> list[tuple[str, bytes]]:
    if not isinstance(payload, dict):
        raise ValueError("bad request")
    return prepare_images(payload.get("images"))


def as_text(value: Any) -> str:
    try:
        return json.dumps(value)
    except (TypeError, ValueError):
        return "{}"
