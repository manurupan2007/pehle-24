"""Real AWS adapters for the Pehle 24 services interface (boto3 only, no other deps)."""

from __future__ import annotations

import json
import os
import secrets
from datetime import datetime
from decimal import Decimal
from typing import Any

from app import BaseServices
from extract import extract_with_converse
from engine import now_utc


def _to_dynamo(obj: Any) -> Any:
    """JSON round-trip to convert floats -> Decimal (DynamoDB rejects float)."""
    return json.loads(json.dumps(obj, default=str), parse_float=Decimal)


def _from_dynamo(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj == int(obj) else float(obj)
    if isinstance(obj, dict):
        return {k: _from_dynamo(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_from_dynamo(v) for v in obj]
    return obj


def _err_code(e: Exception) -> str:
    resp = getattr(e, "response", None)
    if isinstance(resp, dict):
        return str(resp.get("Error", {}).get("Code") or type(e).__name__)
    return type(e).__name__


class AwsServices(BaseServices):
    def __init__(self, env: dict[str, str] | None = None) -> None:
        env = dict(os.environ if env is None else env)
        self.region = env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION") or "ap-south-1"
        self.table_name = env.get("CASE_TABLE") or "pehle24-cases"
        self.bucket = env.get("EVIDENCE_BUCKET") or ""
        self.from_email = env.get("FROM_EMAIL") or ""
        self.frontend_url = env.get("FRONTEND_URL") or ""
        self.workflow_arn = env.get("WORKFLOW_ARN") or ""
        self.wait_seconds_call = int(env.get("WAIT_SECONDS_CALL") or 600)
        self.wait_seconds_portal = int(env.get("WAIT_SECONDS_PORTAL") or 3600)
        self.max_reminders = int(env.get("MAX_REMINDERS") or 5)
        self.retention_days = int(env.get("RETENTION_DAYS") or 30)
        self.bedrock_region = env.get("BEDROCK_REGION") or self.region
        self.bedrock_models = [m.strip() for m in (env.get("BEDROCK_MODEL_IDS") or "").split(",") if m.strip()]
        self.polly_voice = env.get("POLLY_VOICE") or "Kajal"
        self.polly_engine = env.get("POLLY_ENGINE") or "neural"

        import boto3  # imported lazily so tests never need AWS

        self._boto3 = boto3
        self._ddb = boto3.resource("dynamodb", region_name=self.region)
        self._table = self._ddb.Table(self.table_name)
        self._s3 = boto3.client("s3", region_name=self.region)
        self._ses = boto3.client("sesv2", region_name=self.region)
        self._sfn = boto3.client("stepfunctions", region_name=self.region)
        self._polly = boto3.client("polly", region_name=self.region)
        self._bedrock = None
        self.capabilities = {
            "extract": bool(self.bedrock_models),
            "email": bool(self.from_email),
            "voice": True,
            "workflow": bool(self.workflow_arn),
        }

    def now(self) -> datetime:
        return now_utc()

    # ---- storage ---------------------------------------------------------
    def put_case(self, item: dict[str, Any]) -> None:
        self._table.put_item(Item=_to_dynamo(item))

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"caseId": case_id})
        it = resp.get("Item")
        return _from_dynamo(it) if it else None

    def delete_case(self, case_id: str) -> None:
        self._table.delete_item(Key={"caseId": case_id})

    # ---- evidence ----------------------------------------------------------
    def put_evidence(self, key: str, data: bytes, content_type: str) -> None:
        self._s3.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )

    def delete_evidence(self, keys: list[str]) -> None:
        if not self.bucket:
            return
        for i in range(0, len(keys), 1000):
            chunk = [{"Key": k} for k in keys[i : i + 1000]]
            self._s3.delete_objects(Bucket=self.bucket, Delete={"Objects": chunk, "Quiet": True})

    # ---- email -------------------------------------------------------------
    def send_email(self, to: str, subject: str, html: str, text: str) -> dict[str, Any]:
        if not self.from_email:
            return {"ok": False, "error": "no_sender"}
        try:
            resp = self._ses.send_email(
                FromEmailAddress=self.from_email,
                Destination={"ToAddresses": [to]},
                Content={
                    "Simple": {
                        "Subject": {"Data": subject, "Charset": "UTF-8"},
                        "Body": {
                            "Html": {"Data": html, "Charset": "UTF-8"},
                            "Text": {"Data": text, "Charset": "UTF-8"},
                        },
                    }
                },
            )
            return {"ok": True, "messageId": resp.get("MessageId")}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": _err_code(e)}

    # ---- step functions ------------------------------------------------------
    def start_workflow(self, case_id: str, wait1: int, wait2: int) -> dict[str, Any]:
        if not self.workflow_arn:
            return {"ok": False, "error": "no_workflow"}
        try:
            resp = self._sfn.start_execution(
                stateMachineArn=self.workflow_arn,
                name=f"{case_id}-{secrets.token_hex(4)}",
                input=json.dumps({"caseId": case_id, "waitSecondsCall": wait1, "waitSecondsPortal": wait2}),
            )
            return {"ok": True, "executionArn": resp.get("executionArn")}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": _err_code(e)}

    def send_task_success(self, task_token: str, output: dict[str, Any]) -> dict[str, Any]:
        try:
            self._sfn.send_task_success(taskToken=task_token, output=json.dumps(output))
            return {"ok": True}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": _err_code(e)}

    def stop_workflow(self, execution_arn: str) -> None:
        try:
            self._sfn.stop_execution(executionArn=execution_arn, error="UserDeleted", cause="Case deleted by user")
        except Exception:  # noqa: BLE001
            pass

    # ---- voice ---------------------------------------------------------------
    def synthesize_voice(self, text: str, lang: str) -> dict[str, Any]:
        try:
            resp = self._polly.synthesize_speech(
                Text=text,
                OutputFormat="mp3",
                VoiceId=self.polly_voice,
                Engine=self.polly_engine,
                LanguageCode="hi-IN" if lang == "hi" else "en-IN",
            )
            audio = resp["AudioStream"].read()
            return {"ok": bool(audio), "audio": audio}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": _err_code(e)}

    # ---- bedrock ---------------------------------------------------------------
    def extract_fields(self, images: list[tuple[str, bytes]], now: datetime) -> dict[str, Any]:
        if not self.bedrock_models:
            return {"ok": False, "error": "extract_unavailable", "fields": None, "recognized": []}
        if self._bedrock is None:
            self._bedrock = self._boto3.client("bedrock-runtime", region_name=self.bedrock_region)
        return extract_with_converse(self._bedrock.converse, self.bedrock_models, images, now=now)
