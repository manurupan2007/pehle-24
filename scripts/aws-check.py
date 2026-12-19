#!/usr/bin/env python3
"""Quick AWS access check for Pehle 24. Prints account, region, Bedrock and SES status.

No secrets are printed. Safe to rerun.
"""
import os
import sys
import json

import boto3
from botocore.exceptions import ClientError


def main() -> int:
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "ap-south-1"
    try:
        sts = boto3.client("sts", region_name=region)
        ident = sts.get_caller_identity()
        print(f"Account: {ident['Account']}  Arn: {ident['Arn']}")
    except Exception as e:  # noqa: BLE001
        print(f"STS failed: {type(e).__name__}: {e}")
        print("Check the keys in ~/.aws/credentials and that they are active.")
        return 1

    # Bedrock: try the APAC inference profile for Nova Lite from this region, then us-east-1.
    candidates = []
    if region == "ap-south-1" or region.startswith("ap-"):
        candidates.append((region, "apac.amazon.nova-lite-v1:0"))
    candidates.append((region, "us.amazon.nova-lite-v1:0"))
    candidates.append(("us-east-1", "us.amazon.nova-lite-v1:0"))

    ok = False
    for reg, model_id in candidates:
        try:
            client = boto3.client("bedrock-runtime", region_name=reg)
            resp = client.converse(
                modelId=model_id,
                messages=[{"role": "user", "content": [{"text": "Reply with the single word: ready"}]}],
                inferenceConfig={"maxTokens": 8, "temperature": 0},
            )
            text = resp["output"]["message"]["content"][0]["text"].strip()
            print(f"Bedrock OK: {model_id} in {reg} -> {text!r}")
            print(f"BEDROCK_REGION={reg}")
            print(f"BEDROCK_MODEL_ID={model_id}")
            ok = True
            break
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "?")
            msg = e.response.get("Error", {}).get("Message", "")[:140]
            print(f"Bedrock try {model_id} @ {reg}: {code} — {msg}")
        except Exception as e:  # noqa: BLE001
            print(f"Bedrock try {model_id} @ {reg}: {type(e).__name__}: {e}")

    if not ok:
        print(
            "Bedrock Nova Lite is not callable yet. In the AWS console open "
            "Bedrock -> Model catalog -> Amazon Nova Lite -> enable access (usually instant), then rerun."
        )

    # SES identities
    try:
        ses = boto3.client("sesv2", region_name=region)
        ids = ses.list_email_identities().get("EmailIdentities", [])
        print("SES identities:", [i["IdentityName"] for i in ids] or "none yet")
    except Exception as e:  # noqa: BLE001
        print(f"SES check: {type(e).__name__}: {e}")

    print("CHECK_RESULT=" + json.dumps({"sts": True, "bedrock": ok}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
