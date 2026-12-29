"""Stateless API tests: health, extraction gating, and client-owned case state."""

import json
import os
from datetime import datetime, timezone
from unittest import mock

import pytest

import stateless_api
from engine import iso_utc, now_utc

NOW = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)
GOOD_DETAILS = {
    "incident_type": "upi",
    "amount": 49000,
    "occurred_at": "2026-12-19T15:10:00+05:30",
    "utr": "618234567890",
    "payee": "cbi.verify@okmock",
    "bank": "MockBank",
    "suspects": ["+91 90000 00001"],
    "channel": "call",
    "credential_compromised": False,
}

NO_ENV = {"GEMINI_API_KEY": "", "OPENAI_API_KEY": ""}


def post_json(payload, headers=None):
    return json.dumps(payload).encode("utf-8"), headers or {}


def test_health_reports_no_server_key():
    with mock.patch.dict(os.environ, NO_ENV, clear=False):
        status, body = stateless_api.api_health("GET")
    assert status == 200 and body["ok"] is True
    assert body["capabilities"]["serverKey"] is False
    assert body["capabilities"]["clientKey"] is True
    assert body["capabilities"]["providers"] == ["gemini", "openai"]


def test_health_reports_server_key_and_method_guard():
    env = {"GEMINI_API_KEY": "g-key", "OPENAI_API_KEY": ""}
    with mock.patch.dict(os.environ, env, clear=False):
        status, body = stateless_api.api_health("GET")
    assert status == 200 and body["capabilities"]["serverKey"] is True
    status, body = stateless_api.api_health("POST")
    assert status == 405


def test_extract_without_key_is_unavailable_but_ok():
    body, headers = post_json({"images": [{"mediaType": "image/jpeg", "dataBase64": "AAAA"}]})
    with mock.patch.dict(os.environ, NO_ENV, clear=False):
        status, out = stateless_api.api_extract("POST", headers, body)
    assert status == 200
    assert out["ok"] is False and out["error"] == "extract_unavailable"
    assert out["fields"] is None


def test_extract_uses_client_key_header():
    body, _ = post_json({"images": [{"mediaType": "image/jpeg", "dataBase64": "AAAA"}]})
    headers = {"X-AI-Provider": "gemini", "X-AI-Key": "client-key"}
    captured = {}

    def fake_extract(provider, key, images, **kwargs):
        captured.update({"provider": provider, "key": key, "model": kwargs.get("model"), "base": kwargs.get("base_url")})
        return {"ok": True, "fields": {"amount": 100}, "recognized": ["amount"], "model": "m", "ms": 5}

    with mock.patch.dict(os.environ, NO_ENV, clear=False), \
         mock.patch.object(stateless_api, "extract_fields", side_effect=fake_extract):
        status, out = stateless_api.api_extract("POST", headers, body)
    assert status == 200 and out["ok"] is True and out["fields"]["amount"] == 100
    assert captured == {"provider": "gemini", "key": "client-key", "model": stateless_api.DEFAULT_GEMINI_MODEL, "base": None}


def test_extract_uses_server_key_when_no_client_key():
    body, _ = post_json({"images": [{"mediaType": "image/jpeg", "dataBase64": "AAAA"}]})
    captured = {}

    def fake_extract(provider, key, images, **kwargs):
        captured.update({"provider": provider, "key": key})
        return {"ok": True, "fields": {}, "recognized": [], "model": "m"}

    with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "server-key", "OPENAI_API_KEY": ""}, clear=False), \
         mock.patch.object(stateless_api, "extract_fields", side_effect=fake_extract):
        status, out = stateless_api.api_extract("POST", {}, body)
    assert status == 200 and out["ok"] is True
    assert captured == {"provider": "gemini", "key": "server-key"}


def test_extract_rejects_ssrf_base_url():
    assert stateless_api._safe_base_url("https://api.openai.com/v1") is True
    assert stateless_api._safe_base_url("http://api.openai.com/v1") is False
    assert stateless_api._safe_base_url("https://localhost:8080/v1") is False
    assert stateless_api._safe_base_url("https://127.0.0.1/v1") is False
    assert stateless_api._safe_base_url("https://169.254.169.254/latest") is False
    assert stateless_api._safe_base_url("https://10.0.0.5/v1") is False
    assert stateless_api._safe_base_url("https://internal.local/v1") is False


def test_extract_validation_errors():
    with mock.patch.dict(os.environ, NO_ENV, clear=False):
        status, out = stateless_api.api_extract("POST", {}, b"")
        assert status == 400 and out["error"] == "no_images"
        body, _ = post_json({"images": [{"mediaType": "image/gif", "dataBase64": "AAAA"}]})
        status, out = stateless_api.api_extract("POST", {}, body)
        assert status == 400 and out["error"] == "bad_image"
        body, _ = post_json({"images": [{"mediaType": "image/jpeg", "dataBase64": "AAAA"}] * 5})
        status, out = stateless_api.api_extract("POST", {}, body)
        assert status == 400 and out["error"] == "too_many_images"


def test_create_case_then_build_roundtrip():
    body, _ = post_json({"action": "create", "details": GOOD_DETAILS})
    status, out = stateless_api.api_cases("POST", {}, body)
    assert status == 201
    assert out["caseId"].startswith("p24-")
    state = out["state"]
    assert out["case"]["totalCount"] == 5
    assert state["caseId"] == out["caseId"]
    # Build from the same state reproduces the plan.
    body, _ = post_json({"action": "build", "state": state})
    status2, out2 = stateless_api.api_cases("POST", {}, body)
    assert status2 == 200 and out2["case"]["caseId"] == out["caseId"]
    assert out2["case"]["doneCount"] == 0
    assert out2["case"]["pack"]["narrative"]


def test_create_case_validation_errors():
    bad = dict(GOOD_DETAILS, amount=None, incident_type="nope")
    body, _ = post_json({"action": "create", "details": bad})
    status, out = stateless_api.api_cases("POST", {}, body)
    assert status == 400 and out["error"] == "validation"
    fields = {e["field"] for e in out["errors"]}
    assert {"incident_type", "amount"} <= fields


def test_toggle_step_updates_status_and_note():
    body, _ = post_json({"action": "create", "details": dict(GOOD_DETAILS, incident_type="card")})
    _, created = stateless_api.api_cases("POST", {}, body)
    state = created["state"]
    assert "block_card" in state["steps"]
    body, _ = post_json({"action": "toggle", "state": state, "stepId": "call_1930", "done": True, "note": "Ack 123"})
    status, out = stateless_api.api_cases("POST", {}, body)
    assert status == 200
    assert out["state"]["steps"]["call_1930"]["done"] is True
    assert out["state"]["steps"]["call_1930"]["note"] == "Ack 123"
    assert out["case"]["doneCount"] == 1
    # Unknown step
    body, _ = post_json({"action": "toggle", "state": out["state"], "stepId": "nope", "done": True})
    status, err = stateless_api.api_cases("POST", {}, body)
    assert status == 404 and err["error"] == "unknown_step"
    # Missing done flag
    body, _ = post_json({"action": "toggle", "state": out["state"], "stepId": "call_1930"})
    status, err = stateless_api.api_cases("POST", {}, body)
    assert status == 400 and err["error"] == "bad_request"


def test_toggle_can_complete_all_steps():
    body, _ = post_json({"action": "create", "details": GOOD_DETAILS})
    _, created = stateless_api.api_cases("POST", {}, body)
    state = created["state"]
    case = created["case"]
    for step_id in list(state["steps"].keys()):
        body, _ = post_json({"action": "toggle", "state": state, "stepId": step_id, "done": True})
        _, out = stateless_api.api_cases("POST", {}, body)
        state, case = out["state"], out["case"]
    assert case["status"] == "complete"
    assert case["doneCount"] == case["totalCount"]
    assert case["nextStepId"] is None


def test_build_sanitizes_tampered_state():
    body, _ = post_json({"action": "create", "details": GOOD_DETAILS})
    _, created = stateless_api.api_cases("POST", {}, body)
    state = created["state"]
    tampered = {**state, "caseId": "../../etc", "steps": {"call_1930": {"done": True, "note": "OTP 123456 should be masked", "bogus": 1}, "ghost_step": {"done": True}}}
    body, _ = post_json({"action": "build", "state": tampered})
    status, out = stateless_api.api_cases("POST", {}, body)
    assert status == 200
    assert out["state"]["caseId"].startswith("p24-")
    assert "ghost_step" not in out["state"]["steps"]
    note = out["state"]["steps"]["call_1930"]["note"]
    assert note is not None and "123456" not in note
    assert out["state"]["steps"]["call_1930"]["done"] is True


def test_build_rejects_invalid_state():
    for bad in [{"action": "build", "state": "nope"}, {"action": "build", "state": {"details": {}}}, {"action": "build"}]:
        body, _ = post_json(bad)
        status, out = stateless_api.api_cases("POST", {}, body)
        assert status == 400 and out["error"] == "validation"


def test_bad_json_and_unknown_action():
    status, out = stateless_api.api_cases("POST", {}, b"{not json")
    assert status == 400 and out["error"] == "bad_json"
    body, _ = post_json({"action": "explode"})
    status, out = stateless_api.api_cases("POST", {}, body)
    assert status == 400 and out["error"] == "bad_request"
    status, out = stateless_api.api_cases("GET", {}, b"")
    assert status == 405


def test_optional_fields_null_and_empty_suspects():
    details = {"incident_type": "upi", "amount": 100, "occurred_at": "2026-12-29T10:00:00+05:30", "suspects": []}
    body, _ = post_json({"action": "create", "details": details})
    status, out = stateless_api.api_cases("POST", {}, body)
    assert status == 201
    assert out["case"]["details"]["utr"] is None
    assert out["case"]["details"]["suspects"] == []
