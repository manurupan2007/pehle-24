#!/usr/bin/env python3
"""Pehle 24 — remove every AWS resource created by deploy/deploy.py.

Usage:
    .venv/bin/python deploy/teardown.py            # asks for confirmation
    .venv/bin/python deploy/teardown.py --yes      # no prompt
    .venv/bin/python deploy/teardown.py --yes --delete-ses

Deletes: Amplify app (all branches/deployments), Step Functions executions +
state machine, both Lambdas, their CloudWatch log groups, IAM roles + inline
policies, the DynamoDB table, and the evidence S3 bucket with its objects.
The SES sender identity is kept unless --delete-ses is passed.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Any, Callable

try:
    import boto3
    from botocore.exceptions import ClientError
except ImportError:  # pragma: no cover
    print("boto3 is missing. Run scripts/setup-aws.sh first.", file=sys.stderr)
    raise SystemExit(2)

APP = "pehle24"
TABLE_NAME = "pehle24-cases"
API_FN = "pehle24-api"
WORKFLOW_FN = "pehle24-workflow"
ROLES = ("pehle24-api-role", "pehle24-workflow-role", "pehle24-sfn-role")
STATE_MACHINE = "pehle24-first24h"
AMPLIFY_APP_NAME = "pehle24"
LOG_GROUPS = (f"/aws/lambda/{API_FN}", f"/aws/lambda/{WORKFLOW_FN}")
BUCKET_PREFIX = "pehle24-evidence"


def log(msg: str) -> None:
    print(msg, flush=True)


def code_of(e: ClientError) -> str:
    return str(e.response.get("Error", {}).get("Code") or "")


def ignore_missing(fn: Callable[[], Any], missing: tuple[str, ...]) -> bool:
    """Run fn(); return True if removed, False if it was already absent."""
    try:
        fn()
        return True
    except ClientError as e:
        if code_of(e) in missing:
            return False
        raise


def retry(fn: Callable[[], Any], ok_codes: tuple[str, ...], attempts: int = 15, delay: float = 2.0) -> bool:
    for i in range(attempts):
        try:
            fn()
            return True
        except ClientError as e:
            if code_of(e) not in ok_codes:
                raise
            if i == attempts - 1:
                return False
            time.sleep(delay)
    return False


def wait_gone(fn: Callable[[], Any], missing_codes: tuple[str, ...], attempts: int = 15, delay: float = 2.0) -> bool:
    """Poll fn() until it raises one of missing_codes (i.e. the resource is gone)."""
    for i in range(attempts):
        try:
            fn()
        except ClientError as e:
            if code_of(e) in missing_codes:
                return True
            raise
        if i < attempts - 1:
            time.sleep(delay)
    return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Delete Pehle 24 AWS resources.")
    ap.add_argument("--region", default=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "ap-south-1")
    ap.add_argument("--yes", action="store_true", help="Do not ask for confirmation")
    ap.add_argument("--delete-ses", action="store_true", help="Also delete the SES sender identity")
    args = ap.parse_args(argv)
    region = args.region

    sts = boto3.client("sts", region_name=region)
    ident = sts.get_caller_identity()
    account = str(ident["Account"])
    log(f"Pehle 24 teardown — account {account}, region {region}")

    if not args.yes:
        try:
            answer = input("Type 'teardown' to delete the Pehle 24 stack: ").strip().lower()
        except EOFError:
            answer = ""
        if answer != "teardown":
            log("Aborted.")
            return 1

    session = boto3.Session(region_name=region)
    amp = session.client("amplify")
    sfn = session.client("stepfunctions")
    lam = session.client("lambda")
    logs = session.client("logs")
    iam = session.client("iam")
    ddb = session.client("dynamodb")
    s3 = session.client("s3")
    ses = session.client("sesv2")

    # Remember sender before the Lambda config disappears (only needed for --delete-ses).
    from_email = ""
    try:
        cfg = lam.get_function_configuration(FunctionName=API_FN)
        from_email = str((cfg.get("Environment") or {}).get("Variables", {}).get("FROM_EMAIL") or "")
    except ClientError:
        from_email = ""

    removed: list[str] = []
    skipped: list[str] = []

    # 1. Amplify app
    app_id = None
    token = None
    while app_id is None:
        kwargs: dict[str, Any] = {"maxResults": 100}
        if token:
            kwargs["nextToken"] = token
        page = amp.list_apps(**kwargs)
        for app in page.get("apps", []):
            if app.get("name") == AMPLIFY_APP_NAME:
                app_id = str(app["appId"])
                break
        token = page.get("nextToken")
        if not token:
            break
    if app_id:
        if ignore_missing(lambda: amp.delete_app(appId=app_id), ("NotFoundException",)):
            removed.append(f"Amplify app {app_id}")
        else:
            skipped.append("Amplify app (already gone)")
    else:
        skipped.append("Amplify app (not found)")

    # 2. Step Functions: stop running executions, then delete the state machine
    sm_arn = None
    token = None
    while sm_arn is None:
        kwargs = {"maxResults": 100}
        if token:
            kwargs["nextToken"] = token
        page = sfn.list_state_machines(**kwargs)
        for sm in page.get("stateMachines", []):
            if sm.get("name") == STATE_MACHINE:
                sm_arn = str(sm["stateMachineArn"])
                break
        token = page.get("nextToken")
        if not token:
            break
    if sm_arn:
        running: list[dict[str, Any]] = []
        ntoken = None
        while True:
            kwargs = {"stateMachineArn": sm_arn, "statusFilter": "RUNNING", "maxResults": 100}
            if ntoken:
                kwargs["nextToken"] = ntoken
            page = sfn.list_executions(**kwargs)
            running.extend(page.get("executions", []))
            ntoken = page.get("nextToken")
            if not ntoken:
                break
        for ex in running:
            try:
                sfn.stop_execution(executionArn=ex["executionArn"], error="Teardown", cause="deploy/teardown.py")
            except ClientError as e:
                if code_of(e) not in ("ExecutionDoesNotExist",):
                    raise
        if running:
            log(f"  stopped {len(running)} running workflow execution(s)")
            time.sleep(3)
        if retry(lambda: sfn.delete_state_machine(stateMachineArn=sm_arn), ("StateMachineDeleting", "ConflictException")):
            removed.append(f"state machine {STATE_MACHINE}")
        else:
            skipped.append("state machine (still deleting — re-run teardown)")
    else:
        skipped.append("state machine (not found)")

    # 3. Lambdas (wait until gone so their roles can be deleted)
    for fn in (API_FN, WORKFLOW_FN):
        if ignore_missing(lambda fn=fn: lam.delete_function(FunctionName=fn), ("ResourceNotFoundException",)):
            removed.append(f"Lambda {fn}")
        else:
            skipped.append(f"Lambda {fn} (not found)")
    for fn in (API_FN, WORKFLOW_FN):
        if not wait_gone(lambda fn=fn: lam.get_function_configuration(FunctionName=fn), ("ResourceNotFoundException",), attempts=25, delay=2.0):
            skipped.append(f"Lambda {fn} still deleting — re-run teardown if the role delete fails")

    # 4. Log groups
    for lg in LOG_GROUPS:
        if ignore_missing(lambda lg=lg: logs.delete_log_group(logGroupName=lg), ("ResourceNotFoundException",)):
            removed.append(f"log group {lg}")
        else:
            skipped.append(f"log group {lg} (not found)")

    # 5. IAM roles: inline policies, attached policies, then the role
    for role in ROLES:
        try:
            iam.get_role(RoleName=role)
        except ClientError as e:
            if code_of(e) == "NoSuchEntity":
                skipped.append(f"role {role} (not found)")
                continue
            raise
        token = None
        while True:
            kwargs = {"RoleName": role}
            if token:
                kwargs["Marker"] = token
            page = iam.list_role_policies(**kwargs)
            for pname in page.get("PolicyNames", []):
                iam.delete_role_policy(RoleName=role, PolicyName=pname)
            if not page.get("IsTruncated"):
                break
            token = page.get("Marker")
        token = None
        while True:
            kwargs = {"RoleName": role}
            if token:
                kwargs["Marker"] = token
            page = iam.list_attached_role_policies(**kwargs)
            for pol in page.get("AttachedPolicies", []):
                iam.detach_role_policy(RoleName=role, PolicyArn=pol["PolicyArn"])
            if not page.get("IsTruncated"):
                break
            token = page.get("Marker")
        if retry(lambda role=role: iam.delete_role(RoleName=role), ("DeleteConflict", "NoSuchEntity"), attempts=20, delay=3.0):
            removed.append(f"IAM role {role}")
        else:
            skipped.append(f"IAM role {role} (still in use — re-run teardown)")

    # 6. DynamoDB table
    if ignore_missing(lambda: ddb.delete_table(TableName=TABLE_NAME), ("ResourceNotFoundException",)):
        removed.append(f"DynamoDB table {TABLE_NAME}")
        try:
            ddb.get_waiter("table_not_exists").wait(TableName=TABLE_NAME, WaiterConfig={"Delay": 3, "MaxAttempts": 30})
        except Exception:  # noqa: BLE001
            skipped.append("DynamoDB table delete is still settling")
    else:
        skipped.append(f"DynamoDB table {TABLE_NAME} (not found)")

    # 7. S3 evidence bucket (delete every object, then the bucket)
    suffix = (os.environ.get("PEHLE24_BUCKET_SUFFIX") or "").strip().lower()
    bucket = f"{BUCKET_PREFIX}-{account}-{region}" + (f"-{suffix}" if suffix else "")
    try:
        s3.head_bucket(Bucket=bucket)
        objects: list[dict[str, str]] = []
        ptoken = None
        while True:
            kwargs = {"Bucket": bucket, "MaxKeys": 1000}
            if ptoken:
                kwargs["ContinuationToken"] = ptoken
            page = s3.list_objects_v2(**kwargs)
            objects.extend({"Key": o["Key"]} for o in page.get("Contents", []))
            if not page.get("IsTruncated"):
                break
            ptoken = page.get("NextContinuationToken")
        for i in range(0, len(objects), 1000):
            s3.delete_objects(Bucket=bucket, Delete={"Objects": objects[i : i + 1000], "Quiet": True})
        s3.delete_bucket(Bucket=bucket)
        removed.append(f"S3 bucket {bucket} ({len(objects)} object(s) deleted)")
    except ClientError as e:
        if code_of(e) in ("404", "NoSuchBucket", "NotFound"):
            skipped.append(f"S3 bucket {bucket} (not found)")
        else:
            raise

    # 8. Optional SES identity
    if args.delete_ses:
        if from_email:
            if ignore_missing(lambda: ses.delete_email_identity(EmailIdentity=from_email), ("NotFoundException",)):
                removed.append(f"SES identity {from_email}")
            else:
                skipped.append(f"SES identity {from_email} (not found)")
        else:
            skipped.append("SES identity (sender address unknown)")
    elif from_email:
        skipped.append(f"SES identity {from_email} kept (use --delete-ses to remove)")

    log("\nRemoved:")
    for item in removed:
        log(f"  - {item}")
    if skipped:
        log("Skipped / notes:")
        for item in skipped:
            log(f"  - {item}")
    log("\nTeardown complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
