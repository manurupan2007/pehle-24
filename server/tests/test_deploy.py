"""Static checks for the deploy scripts that run offline (no AWS calls).

These guard the Step Functions definition, IAM policies, SPA rewrite rule and
deterministic Lambda zip against regressions before deploying.
"""

from __future__ import annotations

import importlib.util
import io
import json
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_deploy():
    path = ROOT / "deploy" / "deploy.py"
    spec = importlib.util.spec_from_file_location("pehle24_deploy", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


deploy = load_deploy()
WORKFLOW_ARN = "arn:aws:lambda:ap-south-1:123456789012:function:pehle24-workflow"


# ------------------------------------------------------------------ zip

def test_lambda_zip_is_deterministic_and_has_all_modules():
    a = deploy.lambda_zip()
    b = deploy.lambda_zip()
    assert a == b
    assert deploy.sha256_b64(a) == deploy.sha256_b64(b)
    names = zipfile.ZipFile(io.BytesIO(a)).namelist()
    assert names == list(deploy.LAMBDA_FILES)
    assert set(deploy.LAMBDA_FILES) == {
        "app.py",
        "engine.py",
        "extract.py",
        "emails.py",
        "aws_services.py",
        "workflow.py",
        "lambda_handlers.py",
    }


# ------------------------------------------------------------------ ASL

def definition():
    return deploy.state_machine_definition(WORKFLOW_ARN)


def test_state_machine_structure_and_targets():
    d = definition()
    states = d["States"]
    assert d["StartAt"] == "WaitAt1930"
    assert set(states) == {
        "WaitAt1930",
        "Remind1930",
        "Check1930",
        "WaitAtPortal",
        "RemindPortal",
        "CheckPortal",
        "Done",
    }
    for name, st in states.items():
        for target_key in ("Next", "Default"):
            if target_key in st:
                assert st[target_key] in states, f"{name}.{target_key} -> {st[target_key]}"
        for choice in st.get("Choices", []):
            assert choice["Next"] in states
        for catch in st.get("Catch", []):
            assert catch["Next"] in states
    assert states["Done"] == {"Type": "Succeed"}


def test_wait_states_are_task_token_waits_with_timeout_and_preserve_input():
    states = definition()["States"]
    for wait, next_state, token_key, reminder, step in (
        ("WaitAt1930", "WaitAtPortal", "$.waitSecondsCall", "Remind1930", "call_1930"),
        ("WaitAtPortal", "Done", "$.waitSecondsPortal", "RemindPortal", "portal_complaint"),
    ):
        st = states[wait]
        assert st["Type"] == "Task"
        assert st["Resource"] == "arn:aws:states:::lambda:invoke.waitForTaskToken"
        assert st["Parameters"]["FunctionName"] == WORKFLOW_ARN
        payload = st["Parameters"]["Payload"]
        assert payload["action"] == "register_wait"
        assert payload["caseId.$"] == "$.caseId"
        assert payload["taskToken.$"] == "$$.Task.Token"
        assert payload["stepId"] == step
        assert st["TimeoutSeconds.$"] == token_key
        # Callback output is discarded; the original input (caseId, waits) flows on.
        assert st["ResultPath"] is None
        assert "ResultSelector" not in st
        assert st["Next"] == next_state
        assert st["Catch"] == [
            {"ErrorEquals": ["States.Timeout"], "ResultPath": "$.waitError", "Next": reminder}
        ]


def test_reminder_states_and_choice_rules():
    states = definition()["States"]
    for rem, step, next_state in (
        ("Remind1930", "call_1930", "Check1930"),
        ("RemindPortal", "portal_complaint", "CheckPortal"),
    ):
        st = states[rem]
        assert st["Type"] == "Task"
        assert st["Resource"] == "arn:aws:states:::lambda:invoke"
        payload = st["Parameters"]["Payload"]
        assert payload == {"action": "send_reminder", "caseId.$": "$.caseId", "stepId": step}
        assert st["ResultSelector"] == {"shouldContinue.$": "$.Payload.shouldContinue"}
        assert st["ResultPath"] == "$.reminder"
        assert st["Next"] == next_state


def test_choice_states_have_no_top_level_next():
    states = definition()["States"]
    for c, continue_to, default_to in (
        ("Check1930", "WaitAt1930", "WaitAtPortal"),
        ("CheckPortal", "WaitAtPortal", "Done"),
    ):
        st = states[c]
        assert st["Type"] == "Choice"
        assert "Next" not in st, "ASL Choice states have no top-level Next"
        assert st["Default"] == default_to
        rule = st["Choices"][0]
        assert rule == {"Variable": "$.reminder.shouldContinue", "BooleanEquals": True, "Next": continue_to}


def test_definition_is_json_serialisable():
    json.dumps(definition())


# ------------------------------------------------------------------ IAM

class FakeIam:
    def __init__(self):
        self.policies = {}

    def put_role_policy(self, RoleName, PolicyName, PolicyDocument):  # noqa: N803
        self.policies[RoleName] = json.loads(PolicyDocument)


def test_inline_policies_cover_runtime_calls():
    iam = FakeIam()
    deploy.ensure_policies(
        iam,
        "ap-south-1",
        "123456789012",
        "arn:aws:dynamodb:ap-south-1:123456789012:table/pehle24-cases",
        "arn:aws:s3:::pehle24-evidence-123456789012-ap-south-1",
        "sender@example.com",
        "arn:aws:states:ap-south-1:123456789012:stateMachine:pehle24-first24h",
    )
    api = iam.policies["pehle24-api-role"]
    workflow = iam.policies["pehle24-workflow-role"]
    sfn = iam.policies["pehle24-sfn-role"]

    def actions(policy):
        out = set()
        for st in policy["Statement"]:
            a = st["Action"]
            out.update(a if isinstance(a, list) else [a])
        return out

    api_actions = actions(api)
    for need in (
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:DeleteItem",
        "s3:PutObject",
        "s3:DeleteObject",
        "ses:SendEmail",
        "bedrock:InvokeModel",
        "bedrock:Converse",
        "polly:SynthesizeSpeech",
        "states:StartExecution",
        "states:StopExecution",
        "states:SendTaskSuccess",
        "logs:CreateLogStream",
        "logs:PutLogEvents",
    ):
        assert need in api_actions, f"api role missing {need}"

    start = next(st for st in api["Statement"] if "states:StartExecution" in str(st["Action"]))
    assert start["Resource"] == "arn:aws:states:ap-south-1:123456789012:stateMachine:pehle24-first24h"

    wf_actions = actions(workflow)
    for need in ("dynamodb:GetItem", "dynamodb:PutItem", "ses:SendEmail", "states:SendTaskSuccess"):
        assert need in wf_actions, f"workflow role missing {need}"
    assert actions(sfn) == {"lambda:InvokeFunction"}


# ------------------------------------------------------------------ Amplify

def test_spa_rewrite_rule_shape():
    assert len(deploy.SPA_RULES) == 1
    rule = deploy.SPA_RULES[0]
    assert rule["target"] == "/index.html"
    assert rule["status"] == "200"
    assert set(rule) == {"source", "target", "status"}
    assert rule["source"].startswith("</") and rule["source"].endswith("/>")
    # Static assets this app actually serves must be excluded from the rewrite.
    for ext in ("js", "css", "png", "svg", "json", "webmanifest", "woff2", "mp3"):
        assert ext in rule["source"], f"{ext} should be listed as a static extension"


def test_deploy_exports_expected_names():
    assert deploy.TABLE_NAME == "pehle24-cases"
    assert deploy.API_FN == "pehle24-api"
    assert deploy.WORKFLOW_FN == "pehle24-workflow"
    assert deploy.STATE_MACHINE == "pehle24-first24h"
    assert deploy.AMPLIFY_APP_NAME == "pehle24"
    assert deploy.AMPLIFY_BRANCH == "main"
    assert deploy.LAMBDA_RUNTIME == "python3.12"
