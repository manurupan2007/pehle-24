#!/usr/bin/env bash
# One-time local setup for deploying Pehle 24 to your AWS account.
# Run this yourself in a terminal. Secrets are typed hidden and written only to
# ~/.aws/credentials with chmod 600 — never into this repository or chat.
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$(pwd)"

if [ ! -x "$ROOT/.venv/bin/python" ]; then
  echo "Creating Python environment..."
  uv venv "$ROOT/.venv" --python 3.12 >/dev/null
  uv pip install --python "$ROOT/.venv/bin/python" -q boto3 requests pytest
fi

mkdir -p "$HOME/.aws"
chmod 700 "$HOME/.aws"

read -r -p "AWS Access Key ID: " AK
read -r -s -p "AWS Secret Access Key: " SK; echo
read -r -s -p "AWS Session Token (press Enter if none): " ST; echo
read -r -p "AWS Region [ap-south-1]: " RG; RG=${RG:-ap-south-1}

umask 077
cat > "$HOME/.aws/credentials" <<EOF
[default]
aws_access_key_id=$AK
aws_secret_access_key=$SK
EOF
if [ -n "$ST" ]; then
  echo "aws_session_token=$ST" >> "$HOME/.aws/credentials"
fi
cat > "$HOME/.aws/config" <<EOF
[default]
region=$RG
output=json
EOF
chmod 600 "$HOME/.aws/credentials" "$HOME/.aws/config"
unset AK SK ST

echo
echo "Saved ~/.aws/credentials and ~/.aws/config (region $RG)."
echo "Checking access (STS + Bedrock Nova Lite + SES)..."
"$ROOT/.venv/bin/python" "$ROOT/scripts/aws-check.py"
