"""The local AWS stack on moto (infra/local/docker-compose.yml), shared by tests/integration and live_demo.py.

Creates, on moto only: a versioned audio bucket, the recipes table (same keys and indexes as
AndaazSeRecipesDev), a Cognito pool with users, and the worker Lambda (backend + agent ZIP,
backend.functions.audio_received.lambda_handler). Every boto3 call goes to moto: local_env()
removes real AWS profiles and keys from os.environ and sets AWS_ENDPOINT_URL.

No bucket notification: moto fires it inline BEFORE it stores the object's Content-Type, so the
backend's verify() would see a mismatch that real S3 never shows (S3 notifies after the object is
committed). deliver() sends the same ObjectCreated event right after an upload.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "infra/local/docker-compose.yml"
ENDPOINT = "http://127.0.0.1:4566"
REGION = "ap-south-1"
BUCKET = "andaaz-it-audio"
CODE_BUCKET = "andaaz-it-code"
TABLE = "AndaazSeRecipesIT"
FUNCTION = "AndaazSeAudioWorkerIT"
ORIGIN = "http://localhost:5173"
PASSWORD = "It-Passw0rd!"
HANDLER = "backend.functions.audio_received.lambda_handler"
SECRET_NAMES = ("FISH_AUDIO_API_KEY", "OPENROUTER_API_KEY")


def is_up() -> bool:
    """Cases: moto answers on ENDPOINT -> True; refused or timeout -> False."""
    try:
        urllib.request.urlopen(ENDPOINT + "/moto-api/", timeout=2)
        return True
    except (urllib.error.URLError, OSError):
        return False


def start() -> bool:
    """Start the compose stack unless moto already runs. Returns True if this call started it.

    Cases: already up -> False, nothing run; down -> compose up, wait up to 60 s, True;
    not up after 60 s -> RuntimeError.
    """
    if is_up():
        return False
    subprocess.run(["docker", "compose", "-f", str(COMPOSE), "up", "-d"], check=True)
    for _ in range(60):
        if is_up():
            return True
        time.sleep(1)
    raise RuntimeError(f"moto did not start on {ENDPOINT}")


def stop() -> None:
    subprocess.run(["docker", "compose", "-f", str(COMPOSE), "down"], check=False)


def reset() -> None:
    """Forget every resource in moto (a clean stack)."""
    urllib.request.urlopen(urllib.request.Request(ENDPOINT + "/moto-api/reset", method="POST"))


def local_env(environ=os.environ) -> None:
    """Point this process at moto. Cases: AWS_* and the agent's API keys removed; endpoint, dummy keys,
    region and the backend's settings (AUDIO_BUCKET, RECIPES_TABLE, FRONTEND_ORIGIN) set."""
    for name in list(environ):
        if name.startswith("AWS_") or name in SECRET_NAMES:
            del environ[name]
    environ.update(AWS_ENDPOINT_URL=ENDPOINT, AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test",
                   AWS_DEFAULT_REGION=REGION, AWS_REGION=REGION, AUDIO_BUCKET=BUCKET, RECIPES_TABLE=TABLE,
                   FRONTEND_ORIGIN=ORIGIN)


def _users(cognito, names):
    pool = cognito.create_user_pool(PoolName="andaaz-local")["UserPool"]["Id"]
    client = cognito.create_user_pool_client(
        UserPoolId=pool, ClientName="web", ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
    )["UserPoolClient"]["ClientId"]
    tokens = {}
    for name in names:
        cognito.admin_create_user(UserPoolId=pool, Username=name, MessageAction="SUPPRESS")
        cognito.admin_set_user_password(UserPoolId=pool, Username=name, Password=PASSWORD, Permanent=True)
        auth = cognito.initiate_auth(ClientId=client, AuthFlow="USER_PASSWORD_AUTH",
                                     AuthParameters={"USERNAME": name, "PASSWORD": PASSWORD})
        tokens[name] = auth["AuthenticationResult"]["AccessToken"]
    return client, tokens


def worker_zip(with_fakes: bool) -> bytes:
    sys.path.insert(0, str(ROOT / "infra/local"))
    try:
        import build_zip
    finally:
        sys.path.pop(0)
    name = "worker-it.zip" if with_fakes else "worker.zip"
    return build_zip.build(with_fakes=with_fakes, out=ROOT / "infra/local/build" / name).read_bytes()


def create(*, agent_handler: str, lambda_env: dict | None = None, with_fakes: bool = False,
           users=("cook-a", "cook-b")) -> dict:
    """Create the stack on moto (after local_env and reset). Sets os.environ["COGNITO_CLIENT_ID"].

    Returns {"tokens": {user: access token}, "arn": worker ARN}.
    lambda_env is added to the worker's env (e.g. API keys for a live run).
    """
    import boto3

    s3 = boto3.client("s3")
    for name in (BUCKET, CODE_BUCKET):
        s3.create_bucket(Bucket=name, CreateBucketConfiguration={"LocationConstraint": REGION})
    s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})

    indexes = [("ownerId", "createdAt"), ("publicFeed", "publishedAt")]
    boto3.client("dynamodb").create_table(
        TableName=TABLE, BillingMode="PAY_PER_REQUEST",
        KeySchema=[dict(AttributeName="recipeId", KeyType="HASH")],
        AttributeDefinitions=[dict(AttributeName=n, AttributeType="S") for n in ["recipeId", *sum(indexes, ())]],
        GlobalSecondaryIndexes=[dict(IndexName=k, Projection=dict(ProjectionType="KEYS_ONLY"),
                                     KeySchema=[dict(AttributeName=k, KeyType="HASH"),
                                                dict(AttributeName=s, KeyType="RANGE")]) for k, s in indexes])

    client_id, tokens = _users(boto3.client("cognito-idp"), users)
    os.environ["COGNITO_CLIENT_ID"] = client_id

    role = boto3.client("iam").create_role(
        RoleName="AndaazSeWorkerRoleLocal", AssumeRolePolicyDocument=json.dumps({
            "Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole",
                                                    "Principal": {"Service": "lambda.amazonaws.com"}}]}))["Role"]["Arn"]
    s3.put_object(Bucket=CODE_BUCKET, Key="worker.zip", Body=worker_zip(with_fakes))
    env = dict(AUDIO_BUCKET=BUCKET, RECIPES_TABLE=TABLE, AGENT_HANDLER=agent_handler) | (lambda_env or {})
    arn = boto3.client("lambda").create_function(
        FunctionName=FUNCTION, Runtime="python3.12", Role=role, Handler=HANDLER,
        Code={"S3Bucket": CODE_BUCKET, "S3Key": "worker.zip"}, Timeout=300, MemorySize=1024,
        Environment={"Variables": env})["FunctionArn"]
    return dict(tokens=tokens, arn=arn)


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
    if err is not None:
        raise RuntimeError(f"worker failed: {payload[:500]}")


def read_keys(names, env_file: Path = ROOT / ".env") -> dict:
    """Only these names from os.environ or the repo .env (never other lines, so no AWS setting leaks in).

    Cases: set in os.environ -> that value; else a non-empty `NAME=value` line in .env (quotes stripped);
    missing everywhere -> left out.
    """
    found = {n: os.environ[n] for n in names if os.environ.get(n)}
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip("'\"")
            if key in names and key not in found and value:
                found[key] = value
    return found
