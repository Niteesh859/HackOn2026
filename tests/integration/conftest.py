"""Local AWS stack for the backend + agent integration tests (infra/local/).

Opt in:  RUN_INTEGRATION=1 python -m pytest tests/integration
         (+ RUN_LIVE=1 for the one test that calls the real OpenRouter model)

The session fixture
- starts infra/local/docker-compose.yml if moto is not already on 127.0.0.1:4566 (and stops it after),
- resets moto, builds the worker ZIP with the test fakes, and creates the stack: versioned audio
  bucket, recipes table (same keys and indexes as AndaazSeRecipesDev), Cognito pool with two users,
  the worker Lambda (backend.functions.audio_received.lambda_handler, AGENT_HANDLER=it_agent:generate),
- delivers the S3 ObjectCreated event to the Lambda after each upload (deliver(); see stack()),
- runs the real Flask API in process (create_app()), pointed at moto.

Every boto3 call in this process and in the Lambda goes to moto (AWS_ENDPOINT_URL); real AWS
profiles and keys are removed from the environment first.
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

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "infra/local/docker-compose.yml"
sys.path.insert(0, str(Path(__file__).parent))
from itstack import (BUCKET, CODE_BUCKET, ENDPOINT, FUNCTION, ORIGIN, PASSWORD, REGION, TABLE,  # noqa: E402
                     deliver, scenario)
sys.path.pop(0)


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: needs Docker; runs against the local moto stack")
    config.addinivalue_line("markers", "live: calls the real OpenRouter model (RUN_LIVE=1)")


def pytest_collection_modifyitems(config, items):
    here = Path(__file__).parent
    for item in items:
        if here in Path(item.fspath).parents and "stack" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.integration)
            if os.environ.get("RUN_INTEGRATION") != "1":
                item.add_marker(pytest.mark.skip(reason="set RUN_INTEGRATION=1 (needs Docker)"))


def _up() -> bool:
    try:
        urllib.request.urlopen(ENDPOINT + "/moto-api/", timeout=2)
        return True
    except (urllib.error.URLError, OSError):
        return False


@pytest.fixture(scope="session")
def moto_server():
    started = False
    if not _up():
        subprocess.run(["docker", "compose", "-f", str(COMPOSE), "up", "-d"], check=True)
        started = True
        for _ in range(60):
            if _up():
                break
            time.sleep(1)
        else:
            pytest.fail("moto did not start on 127.0.0.1:4566")
    urllib.request.urlopen(urllib.request.Request(ENDPOINT + "/moto-api/reset", method="POST"))
    yield ENDPOINT
    if started and os.environ.get("IT_KEEP_STACK") != "1":
        subprocess.run(["docker", "compose", "-f", str(COMPOSE), "down"], check=False)


@pytest.fixture(scope="session")
def aws_env(moto_server):
    """Process env pointing every boto3 client at moto; real credentials removed."""
    saved = dict(os.environ)
    for name in list(os.environ):
        if name.startswith("AWS_") or name in ("FISH_AUDIO_API_KEY", "OPENROUTER_API_KEY"):
            del os.environ[name]
    os.environ.update(AWS_ENDPOINT_URL=moto_server, AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test",
                      AWS_DEFAULT_REGION=REGION, AWS_REGION=REGION, AUDIO_BUCKET=BUCKET, RECIPES_TABLE=TABLE,
                      FRONTEND_ORIGIN=ORIGIN)
    yield
    os.environ.clear()
    os.environ.update(saved)


def _zip() -> bytes:
    sys.path.insert(0, str(ROOT / "infra/local"))
    try:
        import build_zip
    finally:
        sys.path.pop(0)
    return build_zip.build(with_fakes=True, out=ROOT / "infra/local/build/worker-it.zip").read_bytes()


def _users(cognito):
    pool = cognito.create_user_pool(PoolName="andaaz-it")["UserPool"]["Id"]
    client = cognito.create_user_pool_client(
        UserPoolId=pool, ClientName="web", ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
    )["UserPoolClient"]["ClientId"]
    tokens = {}
    for name in ("cook-a", "cook-b"):
        cognito.admin_create_user(UserPoolId=pool, Username=name, MessageAction="SUPPRESS")
        cognito.admin_set_user_password(UserPoolId=pool, Username=name, Password=PASSWORD, Permanent=True)
        auth = cognito.initiate_auth(ClientId=client, AuthFlow="USER_PASSWORD_AUTH",
                                     AuthParameters={"USERNAME": name, "PASSWORD": PASSWORD})
        tokens[name] = auth["AuthenticationResult"]["AccessToken"]
    return client, tokens


@pytest.fixture(scope="session")
def stack(aws_env):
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

    client_id, tokens = _users(boto3.client("cognito-idp"))
    os.environ["COGNITO_CLIENT_ID"] = client_id

    role = boto3.client("iam").create_role(
        RoleName="AndaazSeWorkerRoleIT", AssumeRolePolicyDocument=json.dumps({
            "Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole",
                                                    "Principal": {"Service": "lambda.amazonaws.com"}}]}))["Role"]["Arn"]
    s3.put_object(Bucket=CODE_BUCKET, Key="worker.zip", Body=_zip())
    lam = boto3.client("lambda")
    arn = lam.create_function(
        FunctionName=FUNCTION, Runtime="python3.12", Role=role,
        Handler="backend.functions.audio_received.lambda_handler",
        Code={"S3Bucket": CODE_BUCKET, "S3Key": "worker.zip"}, Timeout=300, MemorySize=1024,
        Environment={"Variables": dict(AUDIO_BUCKET=BUCKET, RECIPES_TABLE=TABLE,
                                       AGENT_HANDLER="it_agent:generate")})["FunctionArn"]
    # No bucket notification: moto fires it inline BEFORE it stores the object's Content-Type, so
    # the backend's verify() would see a mismatch that real S3 never shows (S3 notifies after the
    # object is committed). deliver() sends the same ObjectCreated event right after the upload.
    return dict(tokens=tokens, arn=arn)


class Api:
    """The real Flask app (create_app()) as one signed-in user, plus helpers for the upload flow."""

    def __init__(self, app, token):
        self.c = app.test_client()
        self.h = {"Authorization": f"Bearer {token}", "Origin": ORIGIN}

    def get(self, path):
        return self.c.get(path, headers=self.h)

    def post(self, path, body):
        return self.c.post(path, headers=self.h, json=body)

    def patch(self, path, body):
        return self.c.patch(path, headers=self.h, json=body)

    def delete(self, path):
        return self.c.delete(path, headers=self.h)

    def create(self, size, content_type="audio/mp4"):
        r = self.post("/recipes", dict(contentType=content_type, fileSize=size, title="IT recipe"))
        assert r.status_code == 201, r.json
        return r.json["data"]

    def upload(self, created, body: bytes):
        """PUT to the presigned S3 URL, then deliver the S3 event to the worker (it runs before this returns)."""
        req = urllib.request.Request(created["uploadUrl"], data=body, method="PUT",
                                     headers=created["requiredHeaders"])
        with urllib.request.urlopen(req, timeout=30) as resp:
            status = resp.status
        deliver(f"audio/{created['recipeId']}")
        return status

    def recipe(self, rid):
        r = self.get(f"/recipes/{rid}")
        assert r.status_code == 200, r.json
        return r.json["data"]


@pytest.fixture(scope="session")
def app(stack):
    from backend.functions.api.handler import create_app
    return create_app()


@pytest.fixture
def cook_a(app, stack):
    return Api(app, stack["tokens"]["cook-a"])


@pytest.fixture
def cook_b(app, stack):
    return Api(app, stack["tokens"]["cook-b"])


@pytest.fixture
def run(cook_a):
    """Create a recipe as cook-a, upload a scenario, return the recipe after the worker ran."""
    def go(name, api=None, content_type="audio/mp4"):
        api = api or cook_a
        body = scenario(name)
        created = api.create(len(body), content_type)
        assert api.upload(created, body) == 200
        return api.recipe(created["recipeId"])
    return go


@pytest.fixture
def worker_runs(stack):
    """Number of worker Lambda invocations so far (moto writes one log stream per invocation)."""
    import boto3
    logs = boto3.client("logs")

    def count():
        try:
            return len(logs.describe_log_streams(logGroupName=f"/aws/lambda/{FUNCTION}")["logStreams"])
        except logs.exceptions.ResourceNotFoundException:
            return 0
    return count


@pytest.fixture
def worker_logs(stack):
    import boto3
    logs = boto3.client("logs")

    def text():
        group = f"/aws/lambda/{FUNCTION}"
        out = []
        for stream in logs.describe_log_streams(logGroupName=group)["logStreams"]:
            events = logs.get_log_events(logGroupName=group, logStreamName=stream["logStreamName"])["events"]
            out += [e["message"] for e in events]
        return "\n".join(out)
    return text
