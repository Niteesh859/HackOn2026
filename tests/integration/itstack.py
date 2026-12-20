"""Names and helpers shared by conftest.py and the integration tests (all local, on moto)."""

import json

ENDPOINT = "http://127.0.0.1:4566"
REGION = "ap-south-1"
BUCKET = "andaaz-it-audio"
CODE_BUCKET = "andaaz-it-code"
TABLE = "AndaazSeRecipesIT"
FUNCTION = "AndaazSeAudioWorkerIT"
ORIGIN = "http://localhost:5173"
PASSWORD = "It-Passw0rd!"


def scenario(name: str, size: int | None = None) -> bytes:
    """Upload bytes that tell it_agent which scenario to play; padded with spaces to size.

    Cases: no size -> b"it:<name>"; size larger -> right-padded with spaces (it_agent strips them).
    """
    body = f"it:{name}".encode()
    return body.ljust(size, b" ") if size else body


def s3_event(key: str, version_id: str | None = None) -> dict:
    """The ObjectCreated:Put notification S3 sends to Lambda (fields the worker reads)."""
    obj = {"key": key, **({"versionId": version_id} if version_id else {})}
    return {"Records": [{"eventSource": "aws:s3", "eventName": "ObjectCreated:Put",
                         "s3": {"bucket": {"name": BUCKET}, "object": obj}}]}


def invoke(event: dict) -> tuple[str | None, str]:
    """Run the worker Lambda synchronously. Returns (FunctionError or None, payload text)."""
    import boto3
    from botocore.config import Config
    # A live model run takes over a minute; boto3's default 60 s read timeout plus retries would
    # re-send the event while the first run is still going (regression, 2026-12-20).
    client = boto3.client("lambda", config=Config(read_timeout=330, retries={"total_max_attempts": 1}))
    r = client.invoke(FunctionName=FUNCTION, Payload=json.dumps(event).encode())
    return r.get("FunctionError"), r["Payload"].read().decode()


def deliver(key: str) -> None:
    """S3 -> Lambda for the newest version of key, as the bucket notification would."""
    import boto3
    head = boto3.client("s3").head_object(Bucket=BUCKET, Key=key)
    err, payload = invoke(s3_event(key, head.get("VersionId")))
    assert err is None, payload
