"""Lambda entry for one StreamYard recording per invocation.

EventBridge sends a scheduled event with no media id. That run uploads the
oldest recording that is not in S3 yet, then updates the WordPress link.

A direct invoke can retry one link without downloading again:

    {"mediaId": "b89ybwuw3had"}

STREAMYARD_JWT, WORDPRESS_USER, and WORDPRESS_APP_PASSWORD come from the
Secrets Manager secret named by STREAMYARD_SECRET_ARN. The execution role
supplies AWS credentials. Do not put the JWT in the function environment.
"""

from __future__ import annotations

import json
import os

import boto3

import list_videos

SECRET_KEYS = ("STREAMYARD_JWT", "WORDPRESS_USER", "WORDPRESS_APP_PASSWORD", "WORDPRESS_URL")


def load_secret() -> None:
    arn = os.environ.get("STREAMYARD_SECRET_ARN", "").strip()
    if not arn:
        raise RuntimeError("STREAMYARD_SECRET_ARN is not set")
    raw = boto3.client("secretsmanager").get_secret_value(SecretId=arn)["SecretString"]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("StreamYard secret is not JSON") from exc
    if not isinstance(data, dict):
        raise RuntimeError("StreamYard secret JSON must be an object")
    for key in SECRET_KEYS:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            os.environ[key] = value.strip()


def lambda_handler(event, context):
    load_secret()
    payload = event if isinstance(event, dict) else {}
    media_id = payload.get("mediaId") or payload.get("media_id")
    if not isinstance(media_id, str) or not media_id.strip():
        media_id = None
    url = payload.get("url") or os.environ.get("STREAMYARD_FOLDER_URL") or list_videos.DEFAULT_URL
    timeout = float(os.environ.get("STREAMYARD_TIMEOUT", "60"))
    try:
        result = list_videos.run_next(url, timeout, media_id=media_id)
    except SystemExit as exc:
        raise RuntimeError(str(exc)) from exc
    print(json.dumps(result))
    if not result.get("ok"):
        raise RuntimeError(json.dumps(result))
    return result
