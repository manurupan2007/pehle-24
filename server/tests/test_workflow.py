"""Workflow task handler tests — waits, reminders, deadlines, failure loops."""

from datetime import timedelta

from fakes import FakeServices, stored_case
from workflow import dispatch, register_wait, send_reminder

CASE = "p24-testcase01"
TOKEN = "tok-test-123"


def setup(**payload_over):
    svc = FakeServices()
    item = stored_case(svc, case_id=CASE, token=TOKEN)
    return svc, item


# ------------------------------------------------------------- register_wait

def test_register_wait_stores_task_token():
    svc, _ = setup()
    res = register_wait(svc, {"caseId": CASE, "stepId": "call_1930", "taskToken": "tok-1"})
    assert res == {"ok": True, "waiting": "call_1930"}
    assert svc.cases[CASE]["taskTokens"]["call_1930"] == "tok-1"

    # The next wait state overwrites with its own token
    res = register_wait(svc, {"caseId": CASE, "stepId": "portal_complaint", "taskToken": "tok-2"})
    assert res["waiting"] == "portal_complaint"
    tokens = svc.cases[CASE]["taskTokens"]
    assert tokens == {"call_1930": "tok-1", "portal_complaint": "tok-2"}


def test_register_wait_completes_immediately_if_step_already_done():
    svc, _ = setup()
    # User ticked call_1930 before the workflow reached WaitAt1930
    item = svc.cases[CASE]
    item["steps"]["call_1930"] = {"done": True, "doneAt": "2026-12-19T10:02:00Z", "note": "ACK-1"}
    svc.put_case(item)

    res = register_wait(svc, {"caseId": CASE, "stepId": "call_1930", "taskToken": "tok-9"})
    assert res == {"ok": True, "completedImmediately": True}
    assert svc.task_successes == [{"taskToken": "tok-9", "output": {"caseId": CASE, "stepId": "call_1930"}}]
    assert "call_1930" not in svc.cases[CASE].get("taskTokens", {})


def test_register_wait_tolerates_missing_case_and_bad_events():
    svc, _ = setup()
    assert register_wait(svc, {"caseId": "p24-ghost", "stepId": "call_1930", "taskToken": "t"})["ok"] is True
    assert register_wait(svc, {"caseId": CASE, "stepId": "bank_report", "taskToken": "t"})["ok"] is False
    assert register_wait(svc, {"caseId": CASE, "stepId": "call_1930"})["ok"] is False
    assert register_wait(svc, {})["ok"] is False
    assert svc.task_successes == []


def test_register_wait_ignores_send_task_failure():
    svc, _ = setup()
    item = svc.cases[CASE]
    item["steps"]["call_1930"] = {"done": True, "doneAt": "2026-12-19T10:02:00Z", "note": None}
    svc.put_case(item)

    def boom(*a, **k):
        raise RuntimeError("TaskTimedOut")

    svc.send_task_success = boom  # type: ignore[method-assign]
    res = register_wait(svc, {"caseId": CASE, "stepId": "call_1930", "taskToken": "tok-9"})
    assert res == {"ok": True, "completedImmediately": True}


# --------------------------------------------------------------- send_reminder

def test_first_reminder_sends_email_and_continues():
    svc, _ = setup()
    res = send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"})
    assert res["shouldContinue"] is True
    assert res["attempt"] == 1 and res["sent"] is True
    assert res["to"] == "me•••@example.com"
    assert len(svc.emails) == 1
    em = svc.emails[0]
    assert "call 1930" in em["subject"].lower()
    assert "₹49,000" in em["subject"] or "₹49,000" in em["html"]
    assert f"https://pehle24.example/case/{CASE}#t={TOKEN}" in em["html"]
    assert svc.cases[CASE]["reminders"]["call_1930"] == 1
    # task token is untouched by reminders
    assert svc.cases[CASE].get("taskTokens", {}) == {}


def test_portal_reminder_copy_mentions_portal_and_time_left():
    svc, _ = setup()
    svc.advance(hours=20)  # 3 h 40 min left before 09:40Z deadline
    res = send_reminder(svc, {"caseId": CASE, "stepId": "portal_complaint"})
    assert res["shouldContinue"] is True
    em = svc.emails[0]
    assert "cybercrime.gov.in" in em["subject"].lower()
    assert "3 h 40 min left" in em["html"]
    assert "cybercrime.gov.in" in em["text"]


def test_reminders_stop_when_step_is_done():
    svc, _ = setup()
    item = svc.cases[CASE]
    item["steps"]["call_1930"] = {"done": True, "doneAt": "2026-12-19T10:02:00Z", "note": None}
    svc.put_case(item)
    assert send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"}) == {"shouldContinue": False}
    assert svc.emails == []


def test_reminders_stop_without_email_or_case():
    svc, _ = setup()
    item = svc.cases[CASE]
    item["email"] = None
    svc.put_case(item)
    assert send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"}) == {"shouldContinue": False}
    assert send_reminder(svc, {"caseId": "p24-ghost", "stepId": "call_1930"}) == {"shouldContinue": False}
    assert send_reminder(svc, {"caseId": CASE, "stepId": "bank_report"}) == {"shouldContinue": False}
    assert svc.emails == []


def test_throttle_prevents_spam_for_tiny_waits():
    svc, _ = setup()
    send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"})
    svc.advance(seconds=30)
    res = send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"})
    assert res.get("throttled") is True and res["shouldContinue"] is True
    assert len(svc.emails) == 1

    svc.advance(minutes=5)
    res = send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"})
    assert res.get("throttled") is None and res["sent"] is True
    assert len(svc.emails) == 2


def test_reminders_stop_after_max_attempts():
    svc, _ = setup()
    item = svc.cases[CASE]
    item["reminders"] = {"call_1930": 5}
    svc.put_case(item)
    res = send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"})
    assert res["shouldContinue"] is False and res.get("reason") == "max_attempts"
    assert svc.emails == []


def test_failed_send_once_continues_twice_stops():
    svc, _ = setup()
    svc.fail_email = True
    res = send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"})
    assert res["sent"] is False and res["shouldContinue"] is True
    svc.advance(minutes=10)
    res = send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"})
    assert res["sent"] is False and res["shouldContinue"] is False
    assert len(svc.emails) == 0


def test_after_deadline_sends_one_final_notice_then_stops():
    svc, _ = setup()
    svc.advance(hours=25)
    res = send_reminder(svc, {"caseId": CASE, "stepId": "portal_complaint"})
    assert res["shouldContinue"] is False
    assert res["deadlineNoticeSent"] is True
    assert len(svc.emails) == 1
    em = svc.emails[0]
    assert "deadline passed" in em["subject"].lower()
    assert "file" in em["html"].lower() or "file" in em["text"].lower()
    assert "window closed" in em["text"].lower() or "window has closed" in em["html"].lower()

    svc.advance(minutes=10)
    res2 = send_reminder(svc, {"caseId": CASE, "stepId": "portal_complaint"})
    assert res2["shouldContinue"] is False
    assert len(svc.emails) == 1  # no second notice


def test_dispatch_routes_and_unknown_action():
    svc, _ = setup()
    assert dispatch(svc, {"action": "register_wait", "caseId": CASE, "stepId": "call_1930", "taskToken": "t"})["ok"] is True
    assert dispatch(svc, {"action": "send_reminder", "caseId": CASE, "stepId": "call_1930"})["shouldContinue"] is True
    assert dispatch(svc, {"action": "whatever"})["ok"] is False
    assert dispatch(svc, {})["ok"] is False


def test_end_to_end_workflow_narrative_with_ticks():
    """Simulate: wait 1930 -> reminder -> user ticks with token -> wait portal -> user ticks -> done."""
    svc, _ = setup()
    # 1. Workflow reaches first wait
    register_wait(svc, {"caseId": CASE, "stepId": "call_1930", "taskToken": "tok-call"})
    # 2. Wait times out -> reminder sent, loops back to wait (new token)
    assert send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"})["shouldContinue"] is True
    register_wait(svc, {"caseId": CASE, "stepId": "call_1930", "taskToken": "tok-call-2"})
    # 3. User ticks 1930 in the app -> API would call send_task_success(tok-call-2) then workflow reaches portal wait
    item = svc.cases[CASE]
    item["steps"]["call_1930"] = {"done": True, "doneAt": "2026-12-19T10:20:00Z", "note": "ACK-55"}
    svc.put_case(item)
    register_wait(svc, {"caseId": CASE, "stepId": "portal_complaint", "taskToken": "tok-portal"})
    assert svc.cases[CASE]["taskTokens"]["portal_complaint"] == "tok-portal"
    # 4. No reminders for a done step
    assert send_reminder(svc, {"caseId": CASE, "stepId": "call_1930"})["shouldContinue"] is False
    # 5. Portal reminder still fires before deadline
    svc.advance(hours=2)
    assert send_reminder(svc, {"caseId": CASE, "stepId": "portal_complaint"})["shouldContinue"] is True
    assert len(svc.emails) == 2


def test_handler_stops_cleanly_when_reminder_handler_raises():
    import workflow

    class BrokenServices:
        def __init__(self):
            self.max_reminders = 5

        def get_case(self, case_id):
            raise RuntimeError("dynamodb unavailable")

    handler = workflow.make_handler(lambda: BrokenServices())
    res = handler({"action": "send_reminder", "caseId": CASE, "stepId": "call_1930"}, None)
    assert res["ok"] is False
    assert res["shouldContinue"] is False  # Choice state stops instead of failing
    # register_wait errors do not need a shouldContinue key
    res2 = handler({"action": "register_wait", "caseId": CASE, "stepId": "call_1930", "taskToken": "t"}, None)
    assert res2["ok"] is False and "shouldContinue" not in res2
