"""Test doubles for the Pehle 24 services interface."""

from __future__ import annotations

import base64
import copy
import json
from datetime import datetime, timedelta, timezone

from app import BaseServices
from engine import build_playbook, initial_steps_state, validate_details

NOW = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)  # 3:30 PM IST

SAMPLE_RAW = {
    "incident_type": "upi",
    "amount": 49000,
    "occurred_at": "2026-12-19T09:40:00Z",
    "utr": "618234567890",
    "payee": "cbi.verify@okmock",
    "bank": "MockBank",
    "suspects": ["+91 90000 00001"],
    "channel": "call",
    "credential_compromised": False,
}

FAKE_JPEG_B64 = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 120).decode()


class FakeServices(BaseServices):
    def __init__(self, now: datetime | None = None) -> None:
        self._now = now or NOW
        self.frontend_url = "https://pehle24.example"
        self.wait_seconds_call = 600
        self.wait_seconds_portal = 3600
        self.max_reminders = 5
        self.retention_days = 30
        self.capabilities = {"extract": True, "email": True, "voice": True, "workflow": True}

        self.cases: dict[str, dict] = {}
        self.evidence: dict[str, dict] = {}
        self.emails: list[dict] = []
        self.workflow_starts: list[dict] = []
        self.task_successes: list[dict] = []
        self.stopped: list[str] = []
        self.voices: list[dict] = []
        self.extract_calls: list[dict] = []

        self.fail_workflow = False
        self.fail_email = False
        self.fail_voice = False
        self.extract_result = {
            "ok": True,
            "fields": {
                "incident_type": "upi",
                "amount": 49000,
                "occurred_at": "2026-12-19T09:40:00Z",
                "utr": "618234567890",
                "payee": "cbi.verify@okmock",
                "bank": "MockBank",
                "suspects": ["+91 90000 00001"],
                "channel": "call",
                "credential_compromised": False,
                "evidence_notes": "Mock bank SMS and video-call chat.",
            },
            "recognized": ["incident_type", "amount", "occurred_at", "utr", "payee", "bank", "suspects", "channel"],
            "model": "fake-nova-lite",
            "ms": 12,
        }

    # ---- time ----
    def now(self) -> datetime:
        return self._now

    def advance(self, **kwargs) -> None:
        self._now = self._now + timedelta(**kwargs)

    # ---- storage ----
    def put_case(self, item: dict) -> None:
        self.cases[item["caseId"]] = copy.deepcopy(item)

    def get_case(self, case_id: str):
        it = self.cases.get(case_id)
        return copy.deepcopy(it) if it is not None else None

    def delete_case(self, case_id: str) -> None:
        self.cases.pop(case_id, None)

    # ---- evidence ----
    def put_evidence(self, key: str, data: bytes, content_type: str) -> None:
        self.evidence[key] = {"data": data, "content_type": content_type}

    def delete_evidence(self, keys: list[str]) -> None:
        for k in keys:
            self.evidence.pop(k, None)

    # ---- integrations ----
    def send_email(self, to: str, subject: str, html: str, text: str) -> dict:
        if self.fail_email:
            return {"ok": False, "error": "MessageRejected"}
        rec = {"to": to, "subject": subject, "html": html, "text": text}
        self.emails.append(rec)
        return {"ok": True, "messageId": f"fake-{len(self.emails)}"}

    def start_workflow(self, case_id: str, wait1: int, wait2: int) -> dict:
        if self.fail_workflow:
            return {"ok": False, "error": "AccessDeniedException"}
        self.workflow_starts.append({"caseId": case_id, "wait1": wait1, "wait2": wait2})
        return {"ok": True, "executionArn": f"arn:aws:states:ap-south-1:000000000000:execution:pehle24:{case_id}-abc"}

    def send_task_success(self, task_token: str, output: dict) -> dict:
        self.task_successes.append({"taskToken": task_token, "output": output})
        return {"ok": True}

    def stop_workflow(self, execution_arn: str) -> None:
        self.stopped.append(execution_arn)

    def synthesize_voice(self, text: str, lang: str) -> dict:
        if self.fail_voice:
            return {"ok": False, "error": "PollyUnavailable"}
        self.voices.append({"text": text, "lang": lang})
        return {"ok": True, "audio": b"ID3-fake-mp3-bytes"}

    def extract_fields(self, images, now) -> dict:
        self.extract_calls.append({"count": len(images), "formats": [f for f, _ in images], "now": now})
        return self.extract_result


def api_payload(**overrides) -> dict:
    payload = {
        "details": dict(SAMPLE_RAW),
        "email": "me@example.com",
        "images": [{"mediaType": "image/jpeg", "dataBase64": FAKE_JPEG_B64}],
    }
    email = overrides.pop("email", "__keep__")
    if email != "__keep__":
        payload["email"] = email
    payload.update(overrides)
    return payload


def stored_case(services: FakeServices, payload: dict | None = None, case_id: str = "p24-testcase01", token: str = "tok-test-123") -> dict:
    """Insert a case item directly (bypassing HTTP) for workflow tests."""
    payload = payload or api_payload()
    details, errors, _ = validate_details(payload["details"], now=services.now())
    assert not errors, errors
    steps = build_playbook(details)
    item = {
        "caseId": case_id,
        "token": token,
        "createdAt": "2026-12-19T10:00:00Z",
        "updatedAt": "2026-12-19T10:00:00Z",
        "details": details,
        "steps": initial_steps_state(steps),
        "status": "active",
        "email": payload.get("email"),
        "evidenceKeys": [],
        "taskTokens": {},
        "reminders": {},
        "workflowActive": True,
        "executionArn": f"arn:aws:states:ap-south-1:000000000000:execution:pehle24:{case_id}-abc",
        "waitSecondsCall": 600,
        "waitSecondsPortal": 3600,
        "maxReminders": 5,
        "isSample": False,
        "modelUsed": None,
        "ttl": 1797000000,
    }
    services.put_case(item)
    return item
