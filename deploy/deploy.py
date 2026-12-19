#!/usr/bin/env python3
"""Pehle 24 — one idempotent AWS deploy (boto3 only, no SAM/CDK/AWS CLI).

Usage:
    .venv/bin/python deploy/deploy.py --from-email you@example.com

Creates or updates, in order:
    DynamoDB table, private S3 evidence bucket (30-day lifecycle),
    IAM roles, SES sender identity, Amplify Hosting app + branch,
    workflow Lambda + Step Functions state machine,
    API Lambda + Function URL (CORS locked to the frontend origin),
    React build (VITE_API_BASE = Function URL) uploaded to Amplify Hosting.

Safe to re-run: every resource is looked up first and updated only when needed.
No secrets are stored by this script. Credentials come from the standard AWS
chain (~/.aws/credentials or environment variables).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

try:
    import boto3
    from botocore.exceptions import ClientError
except ImportError:  # pragma: no cover
    print("boto3 is missing. Run: scripts/setup-aws.sh (or pip install boto3)", file=sys.stderr)
    raise SystemExit(2)

ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = ROOT / "server"
WEB_DIR = ROOT / "web"
BUILD_DIR = ROOT / "build"

# ---------------------------------------------------------------- names
APP = "pehle24"
TABLE_NAME = "pehle24-cases"
API_FN = "pehle24-api"
WORKFLOW_FN = "pehle24-workflow"
API_ROLE = "pehle24-api-role"
WORKFLOW_ROLE = "pehle24-workflow-role"
SFN_ROLE = "pehle24-sfn-role"
STATE_MACHINE = "pehle24-first24h"
AMPLIFY_APP_NAME = "pehle24"
AMPLIFY_BRANCH = "main"
LOG_RETENTION_DAYS = 14
LAMBDA_RUNTIME = "python3.12"
BUCKET_PREFIX = "pehle24-evidence"

LAMBDA_FILES = (
    "app.py",
    "engine.py",
    "extract.py",
    "emails.py",
    "aws_services.py",
    "workflow.py",
    "lambda_handlers.py",
)

# SPA rewrite: only extension-less paths go to index.html (static assets are
# served as-is). Regex from the Amplify "single page web app" example, plus the
# extra extensions this app uses (webmanifest, mp3, jpeg).
SPA_RULES = [
    {
        "source": "</^[^.]+$|\\.(?!(css|gif|ico|jpg|jpeg|js|png|txt|svg|woff|woff2|ttf|map|json|webp|webmanifest|mp3)$)([^.]+$)/>",
        "target": "/index.html",
        "status": "200",
    }
]

DEFAULT_MODELS_APAC = "apac.amazon-nova-lite-v1:0,us.amazon-nova-lite-v1:0"
DEFAULT_MODELS_US = "us.amazon-nova-lite-v1:0,apac.amazon-nova-lite-v1:0"


# ---------------------------------------------------------------- helpers
def log(msg: str) -> None:
    print(msg, flush=True)


def step(msg: str) -> None:
    print(f"\n== {msg}", flush=True)


def err_code(e: ClientError) -> str:
    return str(e.response.get("Error", {}).get("Code") or "")


def http_put(url: str, data: bytes, content_type: str) -> int:
    req = urllib.request.Request(url, data=data, method="PUT", headers={"Content-Type": content_type})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return int(resp.status)


def http_get(url: str, timeout: int = 15) -> tuple[int, str]:
    req = urllib.request.Request(url, method="GET", headers={"Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return int(e.code), ""


def _zip_entry(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    return info


def zip_dir(dir_path: Path) -> bytes:
    """Deterministic zip of a directory's contents (files at the archive root)."""
    buf = io.BytesIO()
    files = sorted(p for p in dir_path.rglob("*") if p.is_file())
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in files:
            zf.writestr(_zip_entry(p.relative_to(dir_path).as_posix()), p.read_bytes())
    return buf.getvalue()


def lambda_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in LAMBDA_FILES:
            src = SERVER_DIR / name
            if not src.exists():
                raise SystemExit(f"Missing server file: {src}")
            zf.writestr(_zip_entry(name), src.read_bytes())
    return buf.getvalue()


def sha256_b64(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


# ---------------------------------------------------------------- preflight
def preflight(region: str) -> dict[str, str]:
    sts = boto3.client("sts", region_name=region)
    try:
        ident = sts.get_caller_identity()
    except Exception as e:  # noqa: BLE001
        raise SystemExit(
            "AWS credentials not found or not working. Run scripts/setup-aws.sh first.\n"
            f"({type(e).__name__}: {e})"
        )
    acct = str(ident["Account"])
    log(f"AWS account {acct}  ({ident.get('Arn', '?')})  region {region}")
    return {"account": acct, "arn": str(ident.get("Arn", ""))}


# ---------------------------------------------------------------- SES
def ensure_ses(ses: Any, from_email: str, region: str) -> bool:
    step(f"SES sender identity ({from_email})")
    created = False
    try:
        resp = ses.get_email_identity(EmailIdentity=from_email)
    except ClientError as e:
        if err_code(e) != "NotFoundException":
            raise
        ses.create_email_identity(EmailIdentity=from_email)
        created = True
        resp = ses.get_email_identity(EmailIdentity=from_email)
    verified = bool(resp.get("VerifiedForSendingStatus"))
    if not verified and created:
        for _ in range(4):
            time.sleep(1)
            resp = ses.get_email_identity(EmailIdentity=from_email)
            verified = bool(resp.get("VerifiedForSendingStatus"))
            if verified:
                break
    if verified:
        log("  verified — SES can send from this identity.")
    else:
        log("  NOT verified yet.")
        log(f"  Check the inbox for {from_email} and click the Amazon SES verification link.")
        log("  In the SES sandbox every recipient address must also be verified.")
        log("  Reminder + pack emails stay off until the sender is verified; re-run deploy after verifying.")
    return verified


# ---------------------------------------------------------------- DynamoDB
def ensure_table(ddb: Any, table_name: str, tags: list[dict[str, str]]) -> str:
    step(f"DynamoDB table ({table_name})")
    try:
        desc = ddb.describe_table(TableName=table_name)["Table"]
        arn = str(desc["TableArn"])
        log(f"  exists ({desc.get('TableStatus')})")
    except ClientError as e:
        if err_code(e) != "ResourceNotFoundException":
            raise
        resp = ddb.create_table(
            TableName=table_name,
            KeySchema=[{"AttributeName": "caseId", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "caseId", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
            Tags=tags,
        )
        arn = str(resp["TableDescription"]["TableArn"])
        ddb.get_waiter("table_exists").wait(TableName=table_name)
        log("  created (on-demand, PK caseId)")
    try:
        ddb.update_time_to_live(TableName=table_name, TimeToLiveSpecification={"Enabled": True, "AttributeName": "ttl"})
        log("  TTL on attribute 'ttl' enabled (cases expire after the retention window)")
    except ClientError as e:
        if "already enabled" in str(e).lower():
            log("  TTL on attribute 'ttl' already enabled")
        else:
            raise
    return arn


# ---------------------------------------------------------------- S3
def ensure_bucket(s3: Any, bucket: str, region: str, retention_days: int) -> str:
    step(f"S3 evidence bucket ({bucket})")
    exists = False
    try:
        s3.head_bucket(Bucket=bucket)
        exists = True
    except ClientError as e:
        code = err_code(e)
        status = e.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code in ("404", "NoSuchBucket", "NotFound") or status == 404:
            exists = False
        elif code in ("403", "AccessDenied") or status == 403:
            raise SystemExit(
                f"Bucket name {bucket!r} is already taken by another AWS account. "
                "Set PEHLE24_BUCKET_SUFFIX to pick another name."
            )
        else:
            raise
    if not exists:
        kwargs: dict[str, Any] = {"Bucket": bucket}
        if region != "us-east-1":
            kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
        try:
            s3.create_bucket(**kwargs)
            log("  created")
        except ClientError as e:
            if err_code(e) in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                log("  already exists")
            else:
                raise
    else:
        log("  exists")

    s3.put_public_access_block(
        Bucket=bucket,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        },
    )
    s3.put_bucket_encryption(
        Bucket=bucket,
        ServerSideEncryptionConfiguration={"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]},
    )
    s3.put_bucket_lifecycle_configuration(
        Bucket=bucket,
        LifecycleConfiguration={
            "Rules": [
                {
                    "ID": f"expire-evidence-after-{retention_days}-days",
                    "Filter": {"Prefix": "cases/"},
                    "Status": "Enabled",
                    "Expiration": {"Days": retention_days},
                }
            ]
        },
    )
    bucket_arn = f"arn:aws:s3:::{bucket}"
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "DenyInsecureTransport",
                "Effect": "Deny",
                "Principal": "*",
                "Action": "s3:*",
                "Resource": [bucket_arn, bucket_arn + "/*"],
                "Condition": {"Bool": {"aws:SecureTransport": "false"}},
            }
        ],
    }
    try:
        s3.put_bucket_policy(Bucket=bucket, Policy=json.dumps(policy))
    except ClientError as e:
        log(f"  warning: could not set TLS-only bucket policy ({err_code(e) or e})")
    log(f"  private (public access blocked), SSE-S3, TLS-only, objects under cases/ expire in {retention_days} days")
    return bucket_arn


# ---------------------------------------------------------------- IAM
def trust_policy(service: str) -> str:
    return json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": service},
                    "Action": "sts:AssumeRole",
                }
            ],
        }
    )


def ensure_role(iam: Any, role_name: str, service: str, description: str) -> str:
    assume = trust_policy(service)
    try:
        role = iam.get_role(RoleName=role_name)["Role"]
        iam.update_assume_role_policy(RoleName=role_name, PolicyDocument=assume)
        arn = str(role["Arn"])
        state = "updated"
    except ClientError as e:
        if err_code(e) != "NoSuchEntity":
            raise
        arn = str(
            iam.create_role(
                RoleName=role_name,
                AssumeRolePolicyDocument=assume,
                Description=description,
                Tags=[{"Key": "project", "Value": APP}],
            )["Role"]["Arn"]
        )
        state = "created"
    log(f"  {role_name}: {state}")
    return arn


def ensure_role_and_log_group(logs: Any, name: str) -> None:
    try:
        logs.create_log_group(logGroupName=name)
    except ClientError as e:
        if err_code(e) != "ResourceAlreadyExistsException":
            raise
    logs.put_retention_policy(logGroupName=name, retentionInDays=LOG_RETENTION_DAYS)


def lambda_logs_policy(region: str, account: str) -> dict[str, Any]:
    return {
        "Effect": "Allow",
        "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
        "Resource": [f"arn:aws:logs:{region}:{account}:log-group:/aws/lambda/{APP}-*:*"],
    }


def ensure_roles(iam: Any, logs: Any) -> dict[str, str]:
    step("IAM roles")
    for fn in (API_FN, WORKFLOW_FN):
        ensure_role_and_log_group(logs, f"/aws/lambda/{fn}")
    return {
        "api_role": ensure_role(iam, API_ROLE, "lambda.amazonaws.com", "Pehle 24 API Lambda"),
        "workflow_role": ensure_role(iam, WORKFLOW_ROLE, "lambda.amazonaws.com", "Pehle 24 workflow Lambda"),
        "sfn_role": ensure_role(iam, SFN_ROLE, "states.amazonaws.com", "Pehle 24 Step Functions workflow"),
    }


def ensure_policies(
    iam: Any,
    region: str,
    account: str,
    table_arn: str,
    bucket_arn: str,
    from_email: str,
    state_machine_arn: str,
) -> None:
    """Write the inline policies (needs the state machine ARN for StartExecution)."""
    ses_arn = f"arn:aws:ses:{region}:{account}:identity/{from_email}" if from_email else f"arn:aws:ses:{region}:{account}:identity/*"
    api_policy = {
        "Version": "2012-10-17",
        "Statement": [
            lambda_logs_policy(region, account),
            {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem"], "Resource": table_arn},
            {"Effect": "Allow", "Action": ["s3:PutObject", "s3:DeleteObject"], "Resource": bucket_arn + "/cases/*"},
            {"Effect": "Allow", "Action": ["ses:SendEmail"], "Resource": ses_arn},
            {
                "Effect": "Allow",
                "Action": [
                    "bedrock:InvokeModel",
                    "bedrock:Converse",
                    "bedrock:InvokeModelWithResponseStream",
                    "bedrock:ConverseStream",
                ],
                "Resource": [
                    "arn:aws:bedrock:*::foundation-model/amazon.nova-lite-v1:0",
                    f"arn:aws:bedrock:*:{account}:inference-profile/*",
                ],
            },
            {"Effect": "Allow", "Action": ["polly:SynthesizeSpeech"], "Resource": "*"},
            {"Effect": "Allow", "Action": ["states:StartExecution"], "Resource": state_machine_arn},
            {
                "Effect": "Allow",
                "Action": ["states:StopExecution"],
                "Resource": f"arn:aws:states:{region}:{account}:execution:{STATE_MACHINE}:*",
            },
            {"Effect": "Allow", "Action": ["states:SendTaskSuccess"], "Resource": "*"},
        ],
    }
    workflow_policy = {
        "Version": "2012-10-17",
        "Statement": [
            lambda_logs_policy(region, account),
            {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem"], "Resource": table_arn},
            {"Effect": "Allow", "Action": ["ses:SendEmail"], "Resource": ses_arn},
            # register_wait calls SendTaskSuccess directly when the user already
            # ticked the milestone step before the wait state registered.
            {"Effect": "Allow", "Action": ["states:SendTaskSuccess"], "Resource": "*"},
        ],
    }
    sfn_policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["lambda:InvokeFunction"],
                "Resource": [
                    f"arn:aws:lambda:{region}:{account}:function:{WORKFLOW_FN}",
                    f"arn:aws:lambda:{region}:{account}:function:{WORKFLOW_FN}:*",
                ],
            }
        ],
    }
    iam.put_role_policy(RoleName=API_ROLE, PolicyName="pehle24-api-policy", PolicyDocument=json.dumps(api_policy))
    iam.put_role_policy(RoleName=WORKFLOW_ROLE, PolicyName="pehle24-workflow-policy", PolicyDocument=json.dumps(workflow_policy))
    iam.put_role_policy(RoleName=SFN_ROLE, PolicyName="pehle24-sfn-policy", PolicyDocument=json.dumps(sfn_policy))
    log("  inline policies written (API, workflow, state machine)")


# ---------------------------------------------------------------- Amplify
def find_amplify_app(amp: Any) -> tuple[str, str] | None:
    """Return (appId, defaultDomain) for the Pehle 24 Amplify app, if it exists."""
    token: str | None = None
    while True:
        kwargs: dict[str, Any] = {"maxResults": 100}
        if token:
            kwargs["nextToken"] = token
        page = amp.list_apps(**kwargs)
        for app in page.get("apps", []):
            if app.get("name") == AMPLIFY_APP_NAME:
                return str(app["appId"]), str(app.get("defaultDomain") or "")
        token = page.get("nextToken")
        if not token:
            return None


def ensure_amplify(amp: Any) -> tuple[str, str]:
    """Create/update the Amplify app + branch + SPA rewrite. Returns (app_id, frontend_url)."""
    step("Amplify Hosting app + branch")
    found = find_amplify_app(amp)
    if found:
        app_id, domain = found
        log(f"  app exists ({app_id})")
        amp.update_app(
            appId=app_id,
            customRules=SPA_RULES,
            description="Pehle 24 — the first 24 hours after money leaves your account",
        )
        if not domain:
            domain = str(amp.get_app(appId=app_id).get("app", {}).get("defaultDomain") or "")
    else:
        app = amp.create_app(
            name=AMPLIFY_APP_NAME,
            description="Pehle 24 — the first 24 hours after money leaves your account",
            platform="WEB",
            customRules=SPA_RULES,
            tags={"project": APP},
        )["app"]
        app_id = str(app["appId"])
        domain = str(app.get("defaultDomain") or f"{app_id}.amplifyapp.com")
        log(f"  app created ({app_id})")

    try:
        amp.get_branch(appId=app_id, branchName=AMPLIFY_BRANCH)
        log(f"  branch '{AMPLIFY_BRANCH}' exists")
    except ClientError as e:
        if err_code(e) != "NotFoundException":
            raise
        amp.create_branch(appId=app_id, branchName=AMPLIFY_BRANCH, stage="PRODUCTION", enableAutoBuild=False)
        log(f"  branch '{AMPLIFY_BRANCH}' created")

    url = f"https://{AMPLIFY_BRANCH}.{domain}"
    log("  SPA rewrite active (extension-less paths -> /index.html, 200)")
    log(f"  frontend URL: {url}")
    return app_id, url


def deploy_web(amp: Any, app_id: str, frontend_url: str, api_url: str) -> None:
    step("Build + upload web app")
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("npm was not found on PATH. Install Node.js 20+ and re-run.")
    if not (WEB_DIR / "node_modules").exists():
        log("  installing npm dependencies (first run)...")
        subprocess.run([npm, "ci"], cwd=WEB_DIR, check=True)
    env = dict(os.environ)
    env["VITE_API_BASE"] = api_url
    log("  npm run build (VITE_API_BASE = API Function URL)")
    proc = subprocess.run(
        [npm, "run", "build"], cwd=WEB_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    if proc.returncode != 0:
        print(proc.stdout[-4000:], file=sys.stderr)
        raise SystemExit("Web build failed.")
    dist = WEB_DIR / "dist"
    if not (dist / "index.html").exists():
        raise SystemExit("Web build produced no dist/index.html")
    web_zip = zip_dir(dist)
    BUILD_DIR.mkdir(exist_ok=True)
    (BUILD_DIR / "pehle24-web.zip").write_bytes(web_zip)
    log(f"  dist zipped ({len(web_zip) // 1024} KB)")

    dep = amp.create_deployment(appId=app_id, branchName=AMPLIFY_BRANCH)
    job_id = str(dep["jobId"])
    zip_url = dep.get("zipUploadUrl")
    file_urls = dep.get("fileUploadUrls") or {}
    if zip_url:
        status = http_put(str(zip_url), web_zip, "application/zip")
        if status >= 300:
            raise SystemExit(f"Amplify zip upload failed with HTTP {status}")
    elif file_urls:
        # Fallback for API versions that only hand out per-file upload URLs.
        for path in sorted(p for p in dist.rglob("*") if p.is_file()):
            rel = path.relative_to(dist).as_posix()
            url = file_urls.get(rel)
            if not url:
                continue
            ctype = "application/octet-stream"
            if rel.endswith(".html"):
                ctype = "text/html"
            elif rel.endswith(".js"):
                ctype = "text/javascript"
            elif rel.endswith(".css"):
                ctype = "text/css"
            http_put(str(url), path.read_bytes(), ctype)
    else:
        raise SystemExit("Amplify create_deployment returned no upload URL.")
    amp.start_deployment(appId=app_id, branchName=AMPLIFY_BRANCH, jobId=job_id)
    log(f"  deployment job {job_id} started; waiting for Amplify...")

    deadline = time.time() + 420
    final = ""
    while time.time() < deadline:
        time.sleep(5)
        try:
            job = amp.get_job(appId=app_id, branchName=AMPLIFY_BRANCH, jobId=job_id).get("job", {})
        except ClientError as e:  # transient
            log(f"  (job poll: {err_code(e)})")
            continue
        final = str(job.get("summary", {}).get("status") or "")
        if final in ("SUCCEED", "FAILED", "CANCELLED"):
            if final != "SUCCEED":
                for st in job.get("steps", []):
                    log(f"    step {st.get('stepName')}: {st.get('status')} {st.get('logUrl', '')}")
            break
    if final != "SUCCEED":
        raise SystemExit(f"Amplify deployment did not succeed (last status: {final or 'timeout'}).")
    log(f"  Amplify deployment succeeded -> {frontend_url}")

    # Give the CDN a moment to serve the new build.
    for attempt in range(24):
        try:
            code, text = http_get(frontend_url + "/")
        except Exception:  # noqa: BLE001
            code, text = 0, ""
        if code == 200 and "Pehle 24" in text:
            log("  live at the Amplify URL")
            return
        if attempt == 0:
            log("  waiting for the Amplify CDN to serve the new build...")
        time.sleep(5)
    log("  note: the Amplify URL did not answer with the new build yet (CDN can take a minute). Check it shortly.")


# ---------------------------------------------------------------- Lambda
def wait_lambda_ready(lam: Any, name: str, timeout: float = 90.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    last: dict[str, Any] = {}
    while time.time() < deadline:
        last = lam.get_function_configuration(FunctionName=name)
        state = last.get("State")
        upd = last.get("LastUpdateStatus")
        if state in (None, "Active") and upd in (None, "Successful"):
            return last
        time.sleep(2)
    raise SystemExit(
        f"Lambda {name} did not become ready (State={last.get('State')}, LastUpdateStatus={last.get('LastUpdateStatus')})."
    )


def ensure_lambda(
    lam: Any,
    name: str,
    role_arn: str,
    zipped: bytes,
    handler: str,
    env: dict[str, str],
    timeout: int,
    memory: int,
    description: str,
) -> str:
    """Create or update a Lambda function. Returns its ARN."""
    code_sha = sha256_b64(zipped)
    env_cfg = {"Variables": env}
    try:
        cur = lam.get_function_configuration(FunctionName=name)
    except ClientError as e:
        if err_code(e) != "ResourceNotFoundException":
            raise
        cur = None

    if cur is None:
        # IAM role propagation can lag a few seconds after creation.
        for attempt in range(8):
            try:
                resp = lam.create_function(
                    FunctionName=name,
                    Runtime=LAMBDA_RUNTIME,
                    Role=role_arn,
                    Handler=handler,
                    Code={"ZipFile": zipped},
                    Description=description,
                    Timeout=timeout,
                    MemorySize=memory,
                    Environment=env_cfg,
                    Architectures=["x86_64"],
                    Tags={"project": APP},
                )
                log(f"  {name}: created")
                wait_lambda_ready(lam, name)
                return str(resp["FunctionArn"])
            except ClientError as ce:
                if "cannot be assumed" in str(ce).lower():
                    time.sleep(min(2 + attempt * 2, 10))
                    continue
                raise
        raise SystemExit(f"Could not create Lambda {name}: the execution role was not assumable in time. Re-run deploy.")

    name_arn = str(cur["FunctionArn"])
    if cur.get("CodeSha256") != code_sha:
        lam.update_function_code(FunctionName=name, ZipFile=zipped)
        log(f"  {name}: code updated")
        wait_lambda_ready(lam, name)
    else:
        log(f"  {name}: code unchanged")

    cur = wait_lambda_ready(lam, name)
    cur_env = (cur.get("Environment") or {}).get("Variables") or {}
    needs_cfg = (
        cur_env != env
        or cur.get("Handler") != handler
        or cur.get("Runtime") != LAMBDA_RUNTIME
        or int(cur.get("Timeout") or 0) != timeout
        or int(cur.get("MemorySize") or 0) != memory
        or cur.get("Role") != role_arn
    )
    if needs_cfg:
        for attempt in range(6):
            try:
                lam.update_function_configuration(
                    FunctionName=name,
                    Runtime=LAMBDA_RUNTIME,
                    Role=role_arn,
                    Handler=handler,
                    Timeout=timeout,
                    MemorySize=memory,
                    Environment=env_cfg,
                    Description=description,
                )
                break
            except ClientError as ce:
                if err_code(ce) == "ResourceConflictException" and attempt < 5:
                    time.sleep(2 + attempt * 2)
                    continue
                raise
        log(f"  {name}: configuration updated")
        wait_lambda_ready(lam, name)
    return name_arn


def state_machine_definition(workflow_arn: str) -> dict[str, Any]:
    def wait_state(step_id: str, token_key: str, reminder_state: str, next_state: str) -> dict[str, Any]:
        return {
            "Type": "Task",
            "Resource": "arn:aws:states:::lambda:invoke.waitForTaskToken",
            "Parameters": {
                "FunctionName": workflow_arn,
                "Payload": {
                    "action": "register_wait",
                    "caseId.$": "$.caseId",
                    "stepId": step_id,
                    "taskToken.$": "$$.Task.Token",
                },
            },
            # For a waitForTaskToken task the result is the output passed to
            # SendTaskSuccess (not a Lambda response), and the next wait state
            # still needs the original input (caseId, waitSeconds*). ResultPath
            # null discards the callback output and passes the input through.
            "ResultPath": None,
            "TimeoutSeconds.$": token_key,
            "Catch": [{"ErrorEquals": ["States.Timeout"], "ResultPath": "$.waitError", "Next": reminder_state}],
            "Next": next_state,
        }

    def remind_state(step_id: str, next_state: str) -> dict[str, Any]:
        return {
            "Type": "Task",
            "Resource": "arn:aws:states:::lambda:invoke",
            "Parameters": {
                "FunctionName": workflow_arn,
                "Payload": {
                    "action": "send_reminder",
                    "caseId.$": "$.caseId",
                    "stepId": step_id,
                },
            },
            # send_reminder always returns shouldContinue; select only that key
            # so a missing optional field can never fail the execution.
            "ResultSelector": {"shouldContinue.$": "$.Payload.shouldContinue"},
            "ResultPath": "$.reminder",
            "Next": next_state,
        }

    return {
        "Comment": (
            "Pehle 24 — first-24-hours reminder workflow. Waits for the two milestone steps; "
            "on timeout emails a reminder and loops until done, the deadline, or max attempts."
        ),
        "StartAt": "WaitAt1930",
        "States": {
            "WaitAt1930": wait_state("call_1930", "$.waitSecondsCall", "Remind1930", "WaitAtPortal"),
            "Remind1930": remind_state("call_1930", "Check1930"),
            "Check1930": {
                "Type": "Choice",
                "Choices": [{"Variable": "$.reminder.shouldContinue", "BooleanEquals": True, "Next": "WaitAt1930"}],
                "Default": "WaitAtPortal",
            },
            "WaitAtPortal": wait_state("portal_complaint", "$.waitSecondsPortal", "RemindPortal", "Done"),
            "RemindPortal": remind_state("portal_complaint", "CheckPortal"),
            "CheckPortal": {
                "Type": "Choice",
                "Choices": [{"Variable": "$.reminder.shouldContinue", "BooleanEquals": True, "Next": "WaitAtPortal"}],
                "Default": "Done",
            },
            "Done": {"Type": "Succeed"},
        },
    }


def ensure_state_machine(sfn: Any, workflow_arn: str, sfn_role_arn: str) -> str:
    step(f"Step Functions state machine ({STATE_MACHINE})")
    definition = json.dumps(state_machine_definition(workflow_arn))
    arn: str | None = None
    token: str | None = None
    while True:
        kwargs: dict[str, Any] = {"maxResults": 100}
        if token:
            kwargs["nextToken"] = token
        page = sfn.list_state_machines(**kwargs)
        for sm in page.get("stateMachines", []):
            if sm.get("name") == STATE_MACHINE:
                arn = str(sm["stateMachineArn"])
                break
        token = page.get("nextToken")
        if arn or not token:
            break
    if arn is None:
        try:
            resp = sfn.create_state_machine(
                name=STATE_MACHINE,
                definition=definition,
                roleArn=sfn_role_arn,
                type="STANDARD",
                tags=[{"key": "project", "value": APP}],
            )
            arn = str(resp["stateMachineArn"])
            log("  created (Standard workflow: task-token waits + reminder loop)")
        except ClientError as e:
            if err_code(e) == "StateMachineAlreadyExists":
                raise SystemExit("State machine exists but was not listed; re-run deploy.")
            raise
    else:
        try:
            sfn.update_state_machine(stateMachineArn=arn, definition=definition, roleArn=sfn_role_arn)
            log("  updated (definition + role)")
        except ClientError as e:
            if err_code(e) in ("ConflictException", "StateMachineDeleting"):
                log(f"  warning: update skipped ({err_code(e)})")
            else:
                raise
    log(f"  arn: {arn}")
    return arn


def ensure_function_url(lam: Any, name: str, frontend_url: str) -> str:
    step(f"Function URL + CORS ({name})")
    cors = {
        "AllowOrigins": [frontend_url],
        "AllowMethods": ["GET", "POST", "DELETE", "OPTIONS"],
        "AllowHeaders": ["content-type", "x-case-token"],
        "MaxAge": 600,
    }
    try:
        existing = lam.get_function_url_config(FunctionName=name)
    except ClientError as e:
        if err_code(e) != "ResourceNotFoundException":
            raise
        existing = None
    if existing is None:
        lam.create_function_url_config(FunctionName=name, AuthType="NONE", Cors=cors)
        log("  created")
    else:
        lam.update_function_url_config(FunctionName=name, AuthType="NONE", Cors=cors)
        log("  CORS refreshed")

    # Public invoke permissions for Function URLs with AuthType NONE.
    # Since Oct 2025 both lambda:InvokeFunctionUrl and lambda:InvokeFunction
    # (with InvokedViaFunctionUrl) are needed.
    want = [
        ("FunctionURLAllowPublicAccess", "lambda:InvokeFunctionUrl", {"FunctionUrlAuthType": "NONE", "InvokedViaFunctionUrl": True}),
        ("FunctionURLInvokeAllowPublicAccess", "lambda:InvokeFunction", {"InvokedViaFunctionUrl": True}),
    ]
    for sid, action, extra in want:
        try:
            lam.add_permission(FunctionName=name, StatementId=sid, Action=action, Principal="*", **extra)
        except ClientError as e:
            if err_code(e) == "ResourceConflictException":
                # Statement exists; replace it in case its shape changed.
                try:
                    lam.remove_permission(FunctionName=name, StatementId=sid)
                except ClientError:
                    pass
                lam.add_permission(FunctionName=name, StatementId=sid, Action=action, Principal="*", **extra)
            else:
                raise
    cfg = lam.get_function_url_config(FunctionName=name)
    url = str(cfg["FunctionUrl"]).rstrip("/")
    log(f"  public URL: {url}")
    log(f"  CORS origin: {frontend_url}")
    return url


# ---------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Deploy Pehle 24 to your AWS account (idempotent).")
    ap.add_argument("--from-email", default=os.environ.get("FROM_EMAIL") or "", help="Verified SES sender address (e.g. you@example.com)")
    ap.add_argument("--region", default=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "ap-south-1")
    ap.add_argument("--frontend-url", default=os.environ.get("FRONTEND_URL") or "", help="Override frontend origin (default: Amplify branch URL)")
    ap.add_argument("--skip-web", action="store_true", help="Deploy backend only; do not rebuild/upload the web app")
    ap.add_argument("--skip-email", action="store_true", help="Do not create or check the SES sender identity")
    ap.add_argument("--wait-seconds-call", type=int, default=int(os.environ.get("WAIT_SECONDS_CALL") or 600))
    ap.add_argument("--wait-seconds-portal", type=int, default=int(os.environ.get("WAIT_SECONDS_PORTAL") or 3600))
    ap.add_argument("--max-reminders", type=int, default=int(os.environ.get("MAX_REMINDERS") or 5))
    ap.add_argument("--retention-days", type=int, default=int(os.environ.get("RETENTION_DAYS") or 30))
    args = ap.parse_args(argv)

    region = args.region
    t_start = time.time()
    log("Pehle 24 — AWS deploy")
    ident = preflight(region)
    account = ident["account"]

    session = boto3.Session(region_name=region)
    ddb = session.client("dynamodb")
    s3 = session.client("s3")
    iam = session.client("iam")
    ses = session.client("sesv2")
    amp = session.client("amplify")
    lam = session.client("lambda")
    sfn = session.client("stepfunctions")
    logs = session.client("logs")

    existing_env: dict[str, str] = {}
    try:
        existing_env = (lam.get_function_configuration(FunctionName=API_FN).get("Environment") or {}).get("Variables") or {}
    except ClientError:
        existing_env = {}

    from_email = (args.from_email or existing_env.get("FROM_EMAIL") or "").strip().lower()
    if not from_email and not args.skip_email:
        raise SystemExit(
            "A verified SES sender address is required (it sends the complaint pack and reminders).\n"
            "Re-run with:  --from-email you@example.com\n"
            "(Use an address you can receive mail at — the SES sandbox only sends to verified addresses.)"
        )
    if from_email and "@" not in from_email:
        raise SystemExit(f"That does not look like an email address: {from_email!r}")

    tags = [{"Key": "project", "Value": APP}]

    # 1. data stores
    table_arn = ensure_table(ddb, TABLE_NAME, tags)
    suffix = (os.environ.get("PEHLE24_BUCKET_SUFFIX") or "").strip().lower()
    bucket = f"{BUCKET_PREFIX}-{account}-{region}" + (f"-{suffix}" if suffix else "")
    bucket_arn = ensure_bucket(s3, bucket, region, args.retention_days)

    # 2. SES
    email_ok = False
    if from_email and not args.skip_email:
        email_ok = ensure_ses(ses, from_email, region)
    if not from_email:
        log("warning: no FROM_EMAIL — email features will be disabled in the API.")

    # 3. Amplify (its URL is the frontend origin used in CORS, links and emails)
    app_id, frontend_url = ensure_amplify(amp)
    if args.frontend_url:
        frontend_url = args.frontend_url.rstrip("/")
        log(f"  using --frontend-url override: {frontend_url}")

    # 4. IAM roles
    roles = ensure_roles(iam, logs)

    # 5. workflow lambda
    step("Lambda functions")
    BUILD_DIR.mkdir(exist_ok=True)
    zipped = lambda_zip()
    (BUILD_DIR / "pehle24-lambda.zip").write_bytes(zipped)
    bedrock_region = os.environ.get("BEDROCK_REGION") or region
    default_models = DEFAULT_MODELS_APAC if region.startswith("ap-") else DEFAULT_MODELS_US
    model_ids = (os.environ.get("BEDROCK_MODEL_IDS") or existing_env.get("BEDROCK_MODEL_IDS") or default_models).strip()
    common_env = {
        "CASE_TABLE": TABLE_NAME,
        "EVIDENCE_BUCKET": bucket,
        "FROM_EMAIL": from_email,
        "FRONTEND_URL": frontend_url,
        "BEDROCK_REGION": bedrock_region,
        "BEDROCK_MODEL_IDS": model_ids,
        "MAX_REMINDERS": str(args.max_reminders),
        "RETENTION_DAYS": str(args.retention_days),
        "POLLY_VOICE": os.environ.get("POLLY_VOICE") or "Kajal",
        "POLLY_ENGINE": os.environ.get("POLLY_ENGINE") or "neural",
    }
    workflow_arn = ensure_lambda(
        lam,
        WORKFLOW_FN,
        roles["workflow_role"],
        zipped,
        "lambda_handlers.workflow_handler",
        dict(common_env),
        timeout=30,
        memory=256,
        description="Pehle 24 — Step Functions reminder handler",
    )

    # 6. state machine + inline policies (API policy needs the state machine ARN)
    sm_arn = ensure_state_machine(sfn, workflow_arn, roles["sfn_role"])
    ensure_policies(iam, region, account, table_arn, bucket_arn, from_email, sm_arn)

    # 7. API lambda
    api_env = dict(common_env)
    api_env.update(
        {
            "WORKFLOW_ARN": sm_arn,
            "WAIT_SECONDS_CALL": str(args.wait_seconds_call),
            "WAIT_SECONDS_PORTAL": str(args.wait_seconds_portal),
        }
    )
    api_arn = ensure_lambda(
        lam,
        API_FN,
        roles["api_role"],
        zipped,
        "lambda_handlers.api_handler",
        api_env,
        timeout=29,
        memory=512,
        description="Pehle 24 — API router (extract, cases, pack, voice)",
    )
    log(f"  api function: {api_arn}")

    # 8. Function URL
    api_url = ensure_function_url(lam, API_FN, frontend_url)

    # 9. web build + deploy
    web_deployed = False
    if not args.skip_web:
        deploy_web(amp, app_id, frontend_url, api_url)
        web_deployed = True

    # 10. summary
    elapsed = int(time.time() - t_start)
    log("\n" + "=" * 66)
    log(f"Pehle 24 deployed in {elapsed}s")
    log(f"  Web app        : {frontend_url}  ({'updated' if web_deployed else 'not rebuilt'})")
    log(f"  API            : {api_url}")
    log(f"  Health         : {api_url}/health")
    log(f"  Region/account : {region} / {account}")
    log(f"  Case table     : {TABLE_NAME} (TTL {args.retention_days}d)")
    log(f"  Evidence bucket: s3://{bucket} (private, expires {args.retention_days}d)")
    log(f"  Workflow       : {sm_arn}")
    log(
        f"  Reminder waits : call 1930 after {args.wait_seconds_call // 60} min, "
        f"portal after {args.wait_seconds_portal // 60} min (max {args.max_reminders} reminders per step)"
    )
    if from_email:
        log(f"  Sender email   : {from_email} ({'verified' if email_ok else 'NOT verified yet'})")
    log("")
    log("Verify with:  .venv/bin/python deploy/smoke.py" + (" --email you@verified.example" if from_email else ""))
    if from_email and not email_ok:
        log("Reminders/pack email will fail until the SES identity is verified (and, in the SES sandbox,")
        log("every recipient address is verified too). Re-run deploy/deploy.py after verifying.")
    log("=" * 66)
    return 0


if __name__ == "__main__":
    sys.exit(main())
