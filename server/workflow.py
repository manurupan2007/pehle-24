"""Step Functions task handlers for the first-24-hours workflow.

The state machine alternates between:
  - waitForTaskToken states (register_wait) — waiting for the user to tick a
    milestone step in the app
  - reminder states (send_reminder) after a wait times out — nudge by email,
    then loop back to waiting, until the deadline / max attempts / step done.

All logic is plain Python over the Services interface so it is unit-testable
without AWS. `make_handler(services)` returns the Lambda entry point.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Any

from app import BaseServices, mask_email
from emails import build_case_link, reminder_email
from engine import build_playbook, deadline_for, merge_steps, to_utc

MILESTONE_STEPS = ("call_1930", "portal_complaint")


def _merged(item: dict[str, Any]) -> list[dict[str, Any]]:
    return merge_steps(build_playbook(item.get("details") or {}), item.get("steps") or {})


def _step_done(item: dict[str, Any], step_id: str) -> bool:
    for s in _merged(item):
        if s["id"] == step_id:
            return bool(s.get("done"))
    return False


def register_wait(services: BaseServices, event: dict[str, Any]) -> dict[str, Any]:
    """Called by the waitForTaskToken state. Stores the task token, or completes at once if already ticked."""
    case_id = str(event.get("caseId") or "")
    step_id = str(event.get("stepId") or "")
    task_token = event.get("taskToken")
    if not case_id or step_id not in MILESTONE_STEPS or not isinstance(task_token, str) or not task_token:
        return {"ok": False, "error": "bad_event"}
    item = services.get_case(case_id)
    if not item:
        return {"ok": True, "missing": True}
    if _step_done(item, step_id):
        # The user ticked this step before the workflow reached this wait.
        try:
            services.send_task_success(task_token, {"caseId": case_id, "stepId": step_id})
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True, "completedImmediately": True}
    tokens = item.get("taskTokens") or {}
    tokens[step_id] = task_token
    item["taskTokens"] = tokens
    item["updatedAt"] = services.now().isoformat()
    services.put_case(item)
    return {"ok": True, "waiting": step_id}


def send_reminder(services: BaseServices, event: dict[str, Any]) -> dict[str, Any]:
    """Called after a wait times out. Sends a reminder email and decides whether to keep waiting."""
    case_id = str(event.get("caseId") or "")
    step_id = str(event.get("stepId") or "")
    if not case_id or step_id not in MILESTONE_STEPS:
        return {"shouldContinue": False}
    item = services.get_case(case_id)
    if not item or item.get("deleted"):
        return {"shouldContinue": False}
    if _step_done(item, step_id):
        return {"shouldContinue": False}
    email = item.get("email")
    if not email:
        return {"shouldContinue": False}

    now = services.now()
    deadline = deadline_for(item.get("details") or {})
    remaining = (to_utc(deadline) - to_utc(now)).total_seconds()

    reminders = item.get("reminders") or {}
    attempts = int(reminders.get(step_id) or 0)
    max_reminders = int(item.get("maxReminders") or services.max_reminders or 5)
    link = build_case_link(services.frontend_url, item["caseId"], item.get("token") or "")

    # Past the deadline: send one final "deadline passed — file anyway" email, then stop.
    if remaining <= 0:
        notices = item.get("deadlineNotices") or {}
        if notices.get(step_id):
            return {"shouldContinue": False}
        subject, html, text = reminder_email(item, step_id, attempts + 1, link, now)
        res = services.send_email(email, subject, html, text)
        notices[step_id] = True
        item["deadlineNotices"] = notices
        item["updatedAt"] = now.isoformat()
        services.put_case(item)
        return {"shouldContinue": False, "deadlineNoticeSent": bool(res.get("ok")), "to": mask_email(email)}

    if attempts >= max_reminders:
        return {"shouldContinue": False, "reason": "max_attempts"}

    # Try not to nudge more often than ~5 minutes even if a misconfigured wait is tiny.
    last_at = reminders.get(f"{step_id}:lastAt")
    if last_at:
        try:
            last_dt = datetime.fromisoformat(str(last_at).replace("Z", "+00:00"))
            if (to_utc(now) - to_utc(last_dt)).total_seconds() < 240:
                reminders[step_id] = attempts + 1
                item["reminders"] = reminders
                services.put_case(item)
                return {"shouldContinue": attempts + 1 < max_reminders, "throttled": True}
        except ValueError:
            pass

    subject, html, text = reminder_email(item, step_id, attempts + 1, link, now)
    res = services.send_email(email, subject, html, text)
    reminders[step_id] = attempts + 1
    reminders[f"{step_id}:lastAt"] = now.isoformat()
    item["reminders"] = reminders
    item["updatedAt"] = now.isoformat()
    services.put_case(item)

    sent = bool(res.get("ok"))
    should_continue = True
    if not sent and attempts + 1 >= 2:
        # Two failed sends in a row: stop looping (e.g. email not verified in SES sandbox).
        should_continue = False
    if attempts + 1 >= max_reminders:
        should_continue = False
    return {
        "shouldContinue": should_continue,
        "attempt": attempts + 1,
        "sent": sent,
        "to": mask_email(email),
    }


def dispatch(services: BaseServices, event: dict[str, Any]) -> dict[str, Any]:
    action = event.get("action")
    if action == "register_wait":
        return register_wait(services, event)
    if action == "send_reminder":
        return send_reminder(services, event)
    return {"ok": False, "error": "unknown_action"}


def make_handler(get_services):
    """Lambda entry point for events sent by the Step Functions state machine."""

    def handler(event, context):  # noqa: ANN001, ARG001
        started = time.monotonic()
        ev = event if isinstance(event, dict) else {}
        services = get_services()
        try:
            result = dispatch(services, ev)
        except Exception as e:  # noqa: BLE001
            result = {"ok": False, "error": type(e).__name__}
            # A reminder state selects $.Payload.shouldContinue; on an unexpected
            # error stop the loop cleanly instead of failing the whole execution.
            if ev.get("action") == "send_reminder":
                result["shouldContinue"] = False
        log = {
            "component": "workflow",
            "action": ev.get("action"),
            "caseId": ev.get("caseId"),
            "stepId": ev.get("stepId"),
            "result": {k: v for k, v in result.items() if k in ("ok", "shouldContinue", "sent", "waiting", "completedImmediately", "error")},
            "ms": int((time.monotonic() - started) * 1000),
        }
        print(json.dumps(log))
        return result

    return handler
