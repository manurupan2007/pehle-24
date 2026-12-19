#!/usr/bin/env python3
"""Pehle 24 — live smoke test against the deployed stack.

Usage:
    .venv/bin/python deploy/smoke.py                 # discovers API + web URLs from AWS
    .venv/bin/python deploy/smoke.py --email you@verified.example

What it checks:
  * /health and reported capabilities
  * the Amplify site (landing HTML, SPA rewrite, manifest, icon)
  * Bedrock screenshot extraction (when enabled) on a synthetic sample
  * case lifecycle: create -> token checks -> step toggles -> pack email (optional)
    -> Polly voice MP3 -> workflow running (optional) -> delete -> S3 evidence gone
Every test case it creates is deleted at the end. Nothing here prints case tokens.
Exit code 0 only if every check passes.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
API_FN = "pehle24-api"
AMPLIFY_APP_NAME = "pehle24"
AMPLIFY_BRANCH = "main"
IST = timezone(timedelta(hours=5, minutes=30))

RESULTS: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, detail: str = "") -> bool:
    RESULTS.append((bool(ok), name, detail))
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    return bool(ok)


def info(msg: str) -> None:
    print(f"         {msg}", flush=True)


def section(title: str) -> None:
    print(f"\n== {title}", flush=True)


def http(
    method: str,
    url: str,
    body: Any = None,
    headers: dict[str, str] | None = None,
    timeout: int = 60,
) -> tuple[int, Any, dict[str, str]]:
    """HTTP call returning (status, parsed json | text | None, headers). Never raises on HTTP errors."""
    hdrs = dict(headers or {})
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status = int(resp.status)
            rh = {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as e:
        raw = e.read()
        status = int(e.code)
        rh = {k.lower(): v for k, v in e.headers.items()}
    except Exception as e:  # noqa: BLE001
        return 0, f"{type(e).__name__}: {e}", {}
    ctype = rh.get("content-type", "")
    if "json" in ctype:
        try:
            return status, json.loads(raw.decode("utf-8")), rh
        except ValueError:
            return status, raw.decode("utf-8", "replace"), rh
    try:
        return status, raw.decode("utf-8"), rh
    except UnicodeDecodeError:
        return status, raw, rh


def discover(region: str) -> dict[str, Any]:
    """Look up deployed resource details with boto3. Returns {} if boto3/AWS is unavailable."""
    try:
        import boto3
    except ImportError:
        return {}
    out: dict[str, Any] = {}
    try:
        lam = boto3.client("lambda", region_name=region)
        cfg = lam.get_function_configuration(FunctionName=API_FN)
        env = (cfg.get("Environment") or {}).get("Variables") or {}
        out["env"] = env
        try:
            out["api"] = str(lam.get_function_url_config(FunctionName=API_FN)["FunctionUrl"]).rstrip("/")
        except Exception:  # noqa: BLE001
            pass
        amp = boto3.client("amplify", region_name=region)
        token = None
        while "web" not in out:
            kwargs: dict[str, Any] = {"maxResults": 100}
            if token:
                kwargs["nextToken"] = token
            page = amp.list_apps(**kwargs)
            for app in page.get("apps", []):
                if app.get("name") == AMPLIFY_APP_NAME and app.get("defaultDomain"):
                    out["web"] = f"https://{AMPLIFY_BRANCH}.{app['defaultDomain']}"
                    break
            token = page.get("nextToken")
            if not token:
                break
        out["s3"] = boto3.client("s3", region_name=region)
        out["sfn"] = boto3.client("stepfunctions", region_name=region)
    except Exception as e:  # noqa: BLE001
        out["discover_error"] = f"{type(e).__name__}: {e}"
    return out


def sample_image(name: str) -> dict[str, str]:
    raw = (SAMPLES / name).read_bytes()
    return {"mediaType": "image/png", "dataBase64": base64.b64encode(raw).decode("ascii")}


def s3_exists(s3: Any, bucket: str, key: str) -> bool:
    try:
        s3.head_object(Bucket=bucket, Key=key)
        return True
    except Exception:  # noqa: BLE001
        return False


def list_running_executions(sfn: Any, sm_arn: str) -> list[dict[str, Any]]:
    try:
        resp = sfn.list_executions(stateMachineArn=sm_arn, statusFilter="RUNNING", maxResults=100)
        return list(resp.get("executions", []))
    except Exception:  # noqa: BLE001
        return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Live smoke test for Pehle 24.")
    ap.add_argument("--api", default="", help="API base URL (default: discover from Lambda)")
    ap.add_argument("--web", default="", help="Web base URL (default: discover from Amplify)")
    ap.add_argument("--email", default=os.environ.get("SMOKE_EMAIL") or "", help="Verified recipient email for pack + workflow checks")
    ap.add_argument("--region", default=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "ap-south-1")
    ap.add_argument("--skip-extract", action="store_true", help="Do not call Bedrock")
    ap.add_argument("--keep", action="store_true", help="Keep the test case (do not delete)")
    args = ap.parse_args(argv)

    print("Pehle 24 — live smoke test", flush=True)
    found = discover(args.region)
    env: dict[str, str] = found.get("env") or {}
    api = (args.api or found.get("api") or "").rstrip("/")
    web = (args.web or found.get("web") or "").rstrip("/")
    if found.get("discover_error"):
        info(f"AWS discovery note: {found['discover_error']}")
    if not api or not web:
        raise SystemExit(
            "Could not determine the deployed URLs. Pass --api <Function URL> and --web <Amplify URL>.\n"
            "(AWS discovery needs credentials + a prior deploy/deploy.py run.)"
        )
    print(f"API: {api}\nWeb: {web}", flush=True)

    bucket = env.get("EVIDENCE_BUCKET", "")
    sm_arn = env.get("WORKFLOW_ARN", "")
    s3 = found.get("s3")
    sfn = found.get("sfn")

    # ------------------------------------------------------------ health
    section("Health + capabilities")
    status, data, _ = http("GET", f"{api}/health")
    ok = status == 200 and isinstance(data, dict) and data.get("ok") is True and data.get("service") == "pehle24"
    caps = data.get("capabilities") if isinstance(data, dict) and isinstance(data.get("capabilities"), dict) else {}
    check(ok, "GET /health", f"HTTP {status} {json.dumps(caps, sort_keys=True) if caps else ''}")
    check(caps.get("extract") is True, "Bedrock extraction capability enabled", f"extract={caps.get('extract')}")
    check(caps.get("email") is True, "Email capability enabled (FROM_EMAIL set)", f"email={caps.get('email')}")
    check(caps.get("workflow") is True, "Reminder workflow configured (WORKFLOW_ARN set)", f"workflow={caps.get('workflow')}")
    info(f"voice={caps.get('voice')}")
    if env and not env.get("FROM_EMAIL"):
        info("FROM_EMAIL is empty in the Lambda environment — emails are disabled.")

    # ------------------------------------------------------------ web
    section("Amplify Hosting site")
    status, html, _ = http("GET", f"{web}/")
    web_ok = status == 200 and isinstance(html, str) and "Pehle 24" in html
    check(web_ok, "Landing page serves the built app", f"HTTP {status}")
    status, spa, _ = http("GET", f"{web}/case/p24-doesnotexist")
    spa_ok = status == 200 and isinstance(spa, str) and ('id="root"' in spa or "<script" in spa)
    check(spa_ok, "SPA rewrite: /case/p24-doesnotexist returns the app shell", f"HTTP {status}")
    status, manifest, _ = http("GET", f"{web}/manifest.webmanifest")
    man_ok = status == 200 and isinstance(manifest, dict) and manifest.get("short_name") == "Pehle 24"
    check(man_ok, "PWA manifest is served", f"HTTP {status}")
    status, _, rh = http("GET", f"{web}/icons/icon-192.png")
    check(status == 200, "PWA icon is served", f"HTTP {status} {rh.get('content-type', '')}")
    status, _, rh = http("GET", f"{web}/samples/expected.json")
    check(status == 200, "Sample images catalogue is served", f"HTTP {status}")
    # Check the API base baked into the JS bundle (VITE_API_BASE).
    try:
        req = urllib.request.urlopen(f"{web}/", timeout=30)
        page = req.read().decode("utf-8", "replace")
        import re

        m = re.search(r'src="(/assets/index-[^"]+\.js)"', page)
        if m:
            _, js, _ = http("GET", f"{web}{m.group(1)}")
            api_host = api.replace("https://", "")
            baked = isinstance(js, str) and api_host in js
            check(baked, "Web bundle is wired to this API Function URL", f"looking for {api_host}")
        else:
            check(False, "Web bundle script tag found", "no /assets/index-*.js in index.html")
    except Exception as e:  # noqa: BLE001
        check(False, "Web bundle inspectable", f"{type(e).__name__}: {e}")

    # ------------------------------------------------------------ extract
    section("Bedrock screenshot extraction (Nova Lite)")
    if args.skip_extract:
        info("skipped (--skip-extract)")
    elif not caps.get("extract"):
        info("skipped (capability disabled)")
    else:
        payload = {"images": [sample_image("digital-arrest-1-bank-sms.png"), sample_image("digital-arrest-2-video-call-chat.png")]}
        status, data, _ = http("POST", f"{api}/extract", payload, timeout=90)
        if isinstance(data, dict) and data.get("ok") is True and isinstance(data.get("fields"), dict):
            f = data["fields"]
            detail = f"model={data.get('model')} amount={f.get('amount')} type={f.get('incident_type')} channel={f.get('channel')} in {data.get('ms')}ms"
            check(True, "POST /extract returns a parsed draft", detail)
            info("Draft fields are only a starting point — the user confirms every field in the UI.")
            info(f"utr={f.get('utr')!r} payee={f.get('payee')!r} occurred_at={f.get('occurred_at')!r}")
        else:
            msg = data.get("message") if isinstance(data, dict) else str(data)[:200]
            check(False, "POST /extract returns a parsed draft", f"HTTP {status} {msg}")

    # ------------------------------------------------------------ case lifecycle
    section("Case lifecycle")
    now_ist = datetime.now(IST).replace(microsecond=0)
    occurred = (now_ist - timedelta(hours=1)).isoformat()
    details = {
        "incident_type": "upi",
        "amount": 4500,
        "occurred_at": occurred,
        "utr": "SMOKE0000001",
        "payee": "smoke.test@okmock",
        "bank": "MockBank",
        "suspects": ["+91 90000 00000"],
        "channel": "call",
        "credential_compromised": False,
        "evidence_notes": "Synthetic smoke-test incident.",
    }
    body: dict[str, Any] = {"details": details, "images": [sample_image("refund-scam-1-payment.png")], "isSample": True, "modelUsed": "smoke"}
    if args.email:
        body["email"] = args.email
    status, created, _ = http("POST", f"{api}/cases", body)

    case_id = ""
    token = ""
    case: dict[str, Any] = {}
    if isinstance(created, dict) and status == 201 and isinstance(created.get("case"), dict):
        case_id = str(created.get("caseId") or "")
        token = str(created.get("token") or "")
        case = created["case"]
        check(case_id.startswith("p24-") and len(token) >= 32, "POST /cases creates a case + private token", f"case {case_id}, HTTP {status}")
    else:
        check(False, "POST /cases creates a case + private token", f"HTTP {status} {str(created)[:300]}")

    if case_id and token:
        hdr = {"X-Case-Token": token}
        ids = [s.get("id") for s in case.get("steps", [])]
        check(ids == ["call_1930", "bank_report", "portal_complaint", "preserve_evidence", "beware_recovery"], "UPI playbook order", " -> ".join(str(i) for i in ids))
        check(case.get("nextStepId") == "call_1930" and case.get("doneCount") == 0, "Next step is Call 1930", f"next={case.get('nextStepId')} done={case.get('doneCount')}/{case.get('totalCount')}")
        check(case.get("urgency") == "open" and 22 * 3600 < int(case.get("remainingSeconds") or 0) <= 24 * 3600, "24-hour countdown is live", f"urgency={case.get('urgency')} remaining={case.get('remainingSeconds')}s")
        check(case.get("evidenceCount") == 1, "Screenshot saved as private evidence", f"evidenceCount={case.get('evidenceCount')}")
        check(case.get("isSample") is True, "Sample flag recorded on the case")
        if args.email:
            wf_active = case.get("workflowActive") is True
            check(wf_active, "Reminder workflow started for emailable case", f"workflowActive={wf_active}")

        status, _, _ = http("GET", f"{api}/cases/{case_id}")
        check(status == 404, "GET without token is hidden (404)", f"HTTP {status}")
        status, _, _ = http("GET", f"{api}/cases/{case_id}", headers={"X-Case-Token": "x" * 43})
        check(status == 404, "GET with wrong token is hidden (404)", f"HTTP {status}")
        status, got, _ = http("GET", f"{api}/cases/{case_id}", headers=hdr)
        check(status == 200 and isinstance(got, dict) and got.get("case", {}).get("caseId") == case_id, "GET with token returns the case", f"HTTP {status}")
        check("token" not in json.dumps(got.get("case", {}) if isinstance(got, dict) else {}), "Public case payload contains no token")

        status, _, _ = http("POST", f"{api}/cases/{case_id}/steps/nope", {"done": True}, headers=hdr)
        check(status == 404, "Unknown step is rejected (404)", f"HTTP {status}")
        status, _, _ = http("POST", f"{api}/cases/{case_id}/steps/call_1930", {"done": "yes"}, headers=hdr)
        check(status == 400, "Bad toggle body is rejected (400)", f"HTTP {status}")

        status, tog, _ = http("POST", f"{api}/cases/{case_id}/steps/call_1930", {"done": True, "note": "smoke test"}, headers=hdr)
        c2 = tog.get("case", {}) if isinstance(tog, dict) else {}
        s_call = next((s for s in c2.get("steps", []) if s.get("id") == "call_1930"), {})
        check(status == 200 and s_call.get("done") is True and s_call.get("note") == "smoke test", "Tick call_1930 with a note", f"HTTP {status} note={s_call.get('note')!r}")
        check(c2.get("nextStepId") == "bank_report" and c2.get("doneCount") == 1, "Next step advances to bank_report", f"next={c2.get('nextStepId')} done={c2.get('doneCount')}")

        status, tog, _ = http("POST", f"{api}/cases/{case_id}/steps/bank_report", {"done": True}, headers=hdr)
        c3 = tog.get("case", {}) if isinstance(tog, dict) else {}
        check(status == 200 and c3.get("nextStepId") == "portal_complaint", "Tick bank_report -> next is portal complaint", f"next={c3.get('nextStepId')}")

        # ---- email pack
        if args.email:
            status, mail, _ = http("POST", f"{api}/cases/{case_id}/email-pack", {}, headers=hdr)
            sent_to = mail.get("sentTo") if isinstance(mail, dict) else None
            mail_ok = check(
                status == 200 and isinstance(mail, dict) and mail.get("ok") is True,
                "POST email-pack sends the pack",
                f"HTTP {status}" + (f" {mail.get('error')}" if isinstance(mail, dict) and mail.get("error") else ""),
            )
            if mail_ok:
                info(f"sentTo={sent_to}")
            else:
                info(f"detail: {str(mail)[:240]}")
            status, mail2, _ = http("POST", f"{api}/cases/{case_id}/email-pack", {}, headers=hdr)
            check(status == 429, "email-pack is rate-limited (429 within 10s)", f"HTTP {status}")
        else:
            info("email pack + workflow execution checks skipped (pass --email <verified address>)")

        # ---- voice
        if caps.get("voice"):
            status, voice, _ = http("POST", f"{api}/cases/{case_id}/voice", {"lang": "hi"}, headers=hdr, timeout=60)
            audio_bytes = 0
            if isinstance(voice, dict) and voice.get("ok") and voice.get("audioBase64"):
                try:
                    audio_bytes = len(base64.b64decode(voice["audioBase64"]))
                except Exception:  # noqa: BLE001
                    audio_bytes = 0
            ok = status == 200 and isinstance(voice, dict) and voice.get("contentType") == "audio/mpeg" and audio_bytes > 1000 and bool(voice.get("text"))
            check(ok, "POST voice returns a Hindi MP3 readout (Polly Kajal)", f"HTTP {status} {audio_bytes} bytes {'' if ok else str(voice)[:160]}")

        # ---- workflow + evidence
        if args.email and sm_arn and sfn is not None:
            execs = list_running_executions(sfn, sm_arn)
            mine = [e for e in execs if str(e.get("name", "")).startswith(case_id)]
            check(bool(mine), "Step Functions execution is RUNNING (waiting on the next milestone)", f"{len(mine)} matching execution(s)")
            if mine:
                try:
                    desc = sfn.describe_execution(executionArn=mine[0]["executionArn"])
                    info(f"execution status={desc.get('status')} started={desc.get('startDate')}")
                except Exception as e:  # noqa: BLE001
                    info(f"describe_execution: {type(e).__name__}")
        if s3 is not None and bucket:
            key = f"cases/{case_id}/evidence/1.png"
            check(s3_exists(s3, bucket, key), "Evidence object exists in the private S3 bucket", f"s3://{bucket}/{key}")
        else:
            info("S3 evidence object check skipped (no bucket/boto3)")

        # ---- delete
        if args.keep:
            info(f"--keep: leaving case {case_id} in place")
        else:
            status, dele, _ = http("DELETE", f"{api}/cases/{case_id}", headers=hdr)
            check(status == 200 and isinstance(dele, dict) and dele.get("ok") is True, "DELETE /cases removes the case", f"HTTP {status}")
            status, _, _ = http("GET", f"{api}/cases/{case_id}", headers=hdr)
            check(status == 404, "Deleted case is gone (404)", f"HTTP {status}")
            if s3 is not None and bucket:
                gone = not s3_exists(s3, bucket, f"cases/{case_id}/evidence/1.png")
                check(gone, "Evidence object deleted from S3", "head_object now 404")
            if args.email and sm_arn and sfn is not None:
                stopped = False
                for _ in range(10):
                    time.sleep(1)
                    execs = list_running_executions(sfn, sm_arn)
                    if not any(str(e.get("name", "")).startswith(case_id) for e in execs):
                        stopped = True
                        break
                check(stopped, "Workflow execution stopped on delete", "no longer RUNNING")

    # ------------------------------------------------------------ summary
    failed = [r for r in RESULTS if not r[0]]
    passed = len(RESULTS) - len(failed)
    print("\n" + "=" * 60)
    print(f"SMOKE RESULT: {passed}/{len(RESULTS)} passed" + (f" — {len(failed)} FAILED" if failed else " — ALL PASS"))
    for _, name, detail in failed:
        print(f"  FAILED: {name}" + (f" — {detail}" if detail else ""))
    if not args.email:
        print("Note: email pack + SES reminder + workflow execution checks were skipped (no verified --email).")
    print("=" * 60)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
