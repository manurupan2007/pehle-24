"""API router tests with a fake services layer — no AWS needed."""

import base64
import json

from app import handle_api
from fakes import FAKE_JPEG_B64, FakeServices, api_payload, stored_case


def call(svc, method, path, body=None, token=None, headers=None):
    h = dict(headers or {})
    if token:
        h["X-Case-Token"] = token
    raw = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
    return handle_api(svc, method, path, h, None, raw)


def create(svc, **over):
    payload = api_payload(**over)
    resp = call(svc, "POST", "/cases", payload)
    assert resp["status"] == 201, resp
    data = resp["json"]
    return data["caseId"], data["token"], data["case"], data


# ------------------------------------------------------------------ health

def test_health():
    svc = FakeServices()
    resp = handle_api(svc, "GET", "/health")
    assert resp["status"] == 200
    j = resp["json"]
    assert j["ok"] is True and j["service"] == "pehle24"
    assert set(j["capabilities"]) == {"extract", "email", "voice", "workflow"}


def test_unknown_route_and_options():
    svc = FakeServices()
    assert handle_api(svc, "GET", "/nope")["status"] == 404
    assert handle_api(svc, "OPTIONS", "/cases")["status"] == 204
    assert handle_api(svc, "POST", "/cases", {}, None, b"{not json")["status"] == 400


# ----------------------------------------------------------------- /extract

def test_extract_happy_path_returns_only_draft():
    svc = FakeServices()
    payload = {"images": [{"mediaType": "image/jpeg", "dataBase64": FAKE_JPEG_B64}]}
    resp = call(svc, "POST", "/extract", payload)
    assert resp["status"] == 200
    j = resp["json"]
    assert j["ok"] is True
    assert j["fields"]["amount"] == 49000
    assert "extract_calls" in dir(svc)
    assert svc.extract_calls[0]["count"] == 1
    assert svc.extract_calls[0]["formats"] == ["jpeg"]


def test_extract_validation_errors():
    svc = FakeServices()
    assert call(svc, "POST", "/extract", {"images": []})["status"] == 400
    assert call(svc, "POST", "/extract", {"images": "x"})["status"] == 400
    assert call(svc, "POST", "/extract", {"images": [{"mediaType": "image/gif", "dataBase64": "AAAA"}]})["status"] == 400
    assert call(svc, "POST", "/extract", {"images": [{"mediaType": "image/jpeg", "dataBase64": "!!!"}]})["status"] == 400
    five = [{"mediaType": "image/jpeg", "dataBase64": FAKE_JPEG_B64}] * 5
    assert call(svc, "POST", "/extract", {"images": five})["status"] == 400


def test_extract_unavailable_returns_friendly_fallback():
    svc = FakeServices()
    svc.capabilities["extract"] = False
    resp = call(svc, "POST", "/extract", {"images": [{"mediaType": "image/jpeg", "dataBase64": FAKE_JPEG_B64}]})
    assert resp["status"] == 200
    assert resp["json"]["ok"] is False
    assert resp["json"]["error"] == "extract_unavailable"


def test_extract_model_failure_is_200_with_ok_false():
    svc = FakeServices()
    svc.extract_result = {"ok": False, "fields": None, "recognized": [], "model": None, "ms": 5, "error": "extraction_failed"}
    resp = call(svc, "POST", "/extract", {"images": [{"mediaType": "image/jpeg", "dataBase64": FAKE_JPEG_B64}]})
    assert resp["status"] == 200
    assert resp["json"]["ok"] is False
    assert "message" in resp["json"]


# ------------------------------------------------------------------- /cases

def test_create_case_happy_path_starts_workflow_and_saves_evidence():
    svc = FakeServices()
    case_id, token, case, data = create(svc)
    assert case_id.startswith("p24-") and len(token) > 30
    assert data["warnings"] == []
    # stored item
    item = svc.cases[case_id]
    assert item["token"] == token
    assert item["details"]["amount"] == 49000
    assert item["email"] == "me@example.com"
    assert item["workflowActive"] is True
    assert item["executionArn"].startswith("arn:aws:states:")
    assert item["evidenceKeys"] == [f"cases/{case_id}/evidence/1.jpg"]
    assert svc.evidence[item["evidenceKeys"][0]]["content_type"] == "image/jpeg"
    assert item["ttl"] > 0
    # workflow started with configured waits
    assert svc.workflow_starts == [{"caseId": case_id, "wait1": 600, "wait2": 3600}]
    # public case
    assert case["nextStepId"] == "call_1930"
    assert case["emailSet"] is True and case["workflowActive"] is True
    assert case["evidenceCount"] == 1
    assert case["status"] == "active" and case["totalCount"] == 5
    blob = json.dumps(case)
    assert token not in blob and "me@example.com" not in blob


def test_create_case_without_email_does_not_start_workflow():
    svc = FakeServices()
    case_id, _, case, _ = create(svc, email=None)
    assert svc.workflow_starts == []
    assert case["emailSet"] is False and case["workflowActive"] is False
    assert svc.cases[case_id]["email"] is None


def test_create_case_with_workflow_failure_still_succeeds_with_warning():
    svc = FakeServices()
    svc.fail_workflow = True
    case_id, _, case, data = create(svc)
    assert case["workflowActive"] is False
    assert any(w["field"] == "reminders" for w in data["warnings"])
    assert svc.cases[case_id]["workflowActive"] is False


def test_create_case_validation_errors():
    svc = FakeServices()
    payload = api_payload()
    payload["details"] = {"incident_type": "upi", "amount": "", "occurred_at": ""}
    resp = call(svc, "POST", "/cases", payload)
    assert resp["status"] == 400
    fields = {e["field"] for e in resp["json"]["errors"]}
    assert fields == {"amount", "occurred_at"}
    assert svc.cases == {}


def test_create_case_invalid_email_is_a_field_error():
    svc = FakeServices()
    resp = call(svc, "POST", "/cases", api_payload(email="not-an-email"))
    assert resp["status"] == 400
    assert any(e["field"] == "email" for e in resp["json"]["errors"])


def test_create_case_card_incident_includes_block_card_step():
    svc = FakeServices()
    payload = api_payload()
    payload["details"].update({"incident_type": "card", "credential_compromised": True})
    case_id, token, case, _ = create(svc, **{k: v for k, v in payload.items() if k != "details"}, details=payload["details"])
    assert case["steps"][0]["id"] == "block_card"
    assert case["totalCount"] == 6


def test_create_case_skips_bad_image_but_creates_case():
    svc = FakeServices()
    payload = api_payload()
    payload["images"] = [
        {"mediaType": "image/jpeg", "dataBase64": FAKE_JPEG_B64},
        {"mediaType": "image/gif", "dataBase64": "AAAA"},
    ]
    resp = call(svc, "POST", "/cases", payload)
    assert resp["status"] == 201
    assert resp["json"]["case"]["evidenceCount"] == 1
    assert any(w["field"] == "images" for w in resp["json"]["warnings"])


def test_case_get_requires_the_private_token():
    svc = FakeServices()
    case_id, token, case, _ = create(svc)
    assert call(svc, "GET", f"/cases/{case_id}")["status"] == 404
    assert call(svc, "GET", f"/cases/{case_id}", token="wrong-token")["status"] == 404
    assert call(svc, "GET", "/cases/p24-doesnotexist", token=token)["status"] == 404
    ok = call(svc, "GET", f"/cases/{case_id}", token=token)
    assert ok["status"] == 200
    assert ok["json"]["case"]["caseId"] == case_id
    assert token not in json.dumps(ok["json"])


# --------------------------------------------------------------- step toggle

def test_tick_non_milestone_step_and_persist():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    svc.advance(minutes=5)
    resp = call(svc, "POST", f"/cases/{case_id}/steps/bank_report", {"done": True, "note": "SR-8891204"}, token=token)
    assert resp["status"] == 200
    c = resp["json"]["case"]
    step = next(s for s in c["steps"] if s["id"] == "bank_report")
    assert step["done"] is True and step["note"] == "SR-8891204"
    assert step["doneAt"] == "2026-12-19T10:05:00Z"
    assert c["nextStepId"] == "call_1930"
    assert c["doneCount"] == 1
    assert svc.task_successes == []
    # stored
    assert svc.cases[case_id]["steps"]["bank_report"]["done"] is True


def test_tick_milestone_resumes_step_function_with_task_token():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    # Simulate the workflow reaching WaitAt1930 and registering its task token.
    item = svc.cases[case_id]
    item["taskTokens"] = {"call_1930": "task-token-abc"}
    svc.put_case(item)

    svc.advance(minutes=4)
    resp = call(svc, "POST", f"/cases/{case_id}/steps/call_1930", {"done": True, "note": "ACK-778899"}, token=token)
    assert resp["status"] == 200
    assert svc.task_successes == [{"taskToken": "task-token-abc", "output": {"caseId": case_id, "stepId": "call_1930"}}]
    item = svc.cases[case_id]
    assert "call_1930" not in item["taskTokens"]
    step = next(s for s in resp["json"]["case"]["steps"] if s["id"] == "call_1930")
    assert step["done"] is True and step["note"] == "ACK-778899"


def test_tick_milestone_without_token_just_updates_state():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    resp = call(svc, "POST", f"/cases/{case_id}/steps/call_1930", {"done": True}, token=token)
    assert resp["status"] == 200
    assert svc.task_successes == []
    assert svc.cases[case_id]["steps"]["call_1930"]["done"] is True


def test_untick_and_complete_status():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    for sid in ("call_1930", "bank_report", "portal_complaint", "preserve_evidence", "beware_recovery"):
        resp = call(svc, "POST", f"/cases/{case_id}/steps/{sid}", {"done": True}, token=token)
        assert resp["status"] == 200
    c = resp["json"]["case"]
    assert c["status"] == "complete" and c["nextStepId"] is None and c["doneCount"] == c["totalCount"]
    # un-tick the last one
    resp = call(svc, "POST", f"/cases/{case_id}/steps/beware_recovery", {"done": False}, token=token)
    c = resp["json"]["case"]
    assert c["status"] == "active" and c["nextStepId"] == "beware_recovery"


def test_step_toggle_errors():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    assert call(svc, "POST", f"/cases/{case_id}/steps/not_a_step", {"done": True}, token=token)["status"] == 404
    assert call(svc, "POST", f"/cases/{case_id}/steps/call_1930", {"done": "yes"}, token=token)["status"] == 400
    assert call(svc, "POST", f"/cases/{case_id}/steps/call_1930", {"done": True})["status"] == 404  # no token
    assert call(svc, "POST", f"/cases/{case_id}/steps/call_1930", b"oops", token=token)["status"] == 400


# ---------------------------------------------------------------- email pack

def test_email_pack_sends_and_is_rate_limited():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    resp = call(svc, "POST", f"/cases/{case_id}/email-pack", {}, token=token)
    assert resp["status"] == 200
    assert resp["json"]["ok"] is True
    assert resp["json"]["sentTo"] == "me•••@example.com"
    assert len(svc.emails) == 1
    em = svc.emails[0]
    assert em["to"] == "me@example.com"
    assert "₹49,000" in em["subject"]
    assert "cbi.verify@okmock" in em["html"] and "cbi.verify@okmock" in em["text"]
    assert f"https://pehle24.example/case/{case_id}#t={token}" in em["html"]
    assert "not legal or financial advice" in em["text"]

    # immediate resend is rate-limited
    again = call(svc, "POST", f"/cases/{case_id}/email-pack", {}, token=token)
    assert again["status"] == 429
    svc.advance(seconds=11)
    assert call(svc, "POST", f"/cases/{case_id}/email-pack", {}, token=token)["status"] == 200


def test_email_pack_without_email_or_when_ses_fails():
    svc = FakeServices()
    case_id, token, _, _ = create(svc, email=None)
    resp = call(svc, "POST", f"/cases/{case_id}/email-pack", {}, token=token)
    assert resp["status"] == 400 and resp["json"]["error"] == "no_email"

    svc2 = FakeServices()
    cid, tok, _, _ = create(svc2)
    svc2.fail_email = True
    resp = call(svc2, "POST", f"/cases/{cid}/email-pack", {}, token=tok)
    assert resp["status"] == 502 and resp["json"]["error"] == "send_failed"
    assert "lastEmailAt" not in svc2.cases[cid]


# --------------------------------------------------------------------- voice

def test_voice_returns_mp3_and_next_step_script():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    resp = call(svc, "POST", f"/cases/{case_id}/voice", {"lang": "hi"}, token=token)
    assert resp["status"] == 200
    j = resp["json"]
    assert j["ok"] is True and j["lang"] == "hi" and j["contentType"] == "audio/mpeg"
    assert base64.b64decode(j["audioBase64"]) == b"ID3-fake-mp3-bytes"
    assert "1930" in j["text"] and "रुपये" in j["text"]
    assert svc.voices[0]["lang"] == "hi"

    # after ticking 1930, the voice moves to the next incomplete step
    svc.advance(minutes=2)
    call(svc, "POST", f"/cases/{case_id}/steps/call_1930", {"done": True}, token=token)
    resp = call(svc, "POST", f"/cases/{case_id}/voice", {"lang": "en"}, token=token)
    assert "bank" in resp["json"]["text"].lower()


def test_voice_unavailable_and_failure():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    svc.capabilities["voice"] = False
    assert call(svc, "POST", f"/cases/{case_id}/voice", {"lang": "hi"}, token=token)["status"] == 503
    svc.capabilities["voice"] = True
    svc.fail_voice = True
    assert call(svc, "POST", f"/cases/{case_id}/voice", {"lang": "hi"}, token=token)["status"] == 502
    assert call(svc, "POST", f"/cases/{case_id}/voice", {"lang": "hi"})["status"] == 404


# -------------------------------------------------------------------- delete

def test_delete_case_removes_evidence_stops_workflow_and_forgets_case():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    assert len(svc.evidence) == 1
    item = svc.cases[case_id]
    assert call(svc, "DELETE", f"/cases/{case_id}")["status"] == 404  # token required
    resp = call(svc, "DELETE", f"/cases/{case_id}", token=token)
    assert resp["status"] == 200 and resp["json"]["ok"] is True
    assert svc.evidence == {}
    assert svc.stopped == [item["executionArn"]]
    assert case_id not in svc.cases
    assert call(svc, "GET", f"/cases/{case_id}", token=token)["status"] == 404


# ------------------------------------------------------------------ misc

def test_oversize_body_is_rejected_with_413():
    svc = FakeServices()
    resp = handle_api(svc, "POST", "/cases", {}, None, b"x" * (5_000_001))
    assert resp["status"] == 413


def test_trailing_slash_and_case_insensitive_headers():
    svc = FakeServices()
    case_id, token, _, _ = create(svc)
    resp = handle_api(svc, "GET", f"/cases/{case_id}/", {"x-case-token": token})
    assert resp["status"] == 200


def test_model_used_is_stored_but_bounded():
    svc = FakeServices()
    payload = api_payload(modelUsed="apac.amazon.nova-lite-v1:0")
    resp = call(svc, "POST", "/cases", payload)
    assert svc.cases[resp["json"]["caseId"]]["modelUsed"] == "apac.amazon.nova-lite-v1:0"
    long = api_payload(modelUsed="m" * 500)
    resp2 = call(svc, "POST", "/cases", long)
    assert len(svc.cases[resp2["json"]["caseId"]]["modelUsed"]) == 80
