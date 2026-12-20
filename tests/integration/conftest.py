"""Local AWS stack for the backend + agent integration tests (infra/local/).

Opt in:  RUN_INTEGRATION=1 python -m pytest tests/integration
         (+ RUN_LIVE=1 for the one test that calls the real OpenRouter model)

The session fixture
- starts infra/local/docker-compose.yml if moto is not already on 127.0.0.1:4566 (and stops it after),
- resets moto and creates the stack with infra/local/stack.py (worker ZIP with the test fakes,
  AGENT_HANDLER=it_agent:generate; cook-a and cook-b in Cognito),
- delivers the S3 ObjectCreated event to the Lambda after each upload (stack.deliver),
- runs the real Flask API in process (create_app()), pointed at moto.

Every boto3 call in this process and in the Lambda goes to moto (AWS_ENDPOINT_URL); real AWS
profiles and keys are removed from the environment first.
"""

from __future__ import annotations

import os
import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
from itstack import FUNCTION, ORIGIN, deliver, scenario, stack as local  # noqa: E402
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


@pytest.fixture(scope="session")
def moto_server():
    started = local.start()
    local.reset()
    yield local.ENDPOINT
    if started and os.environ.get("IT_KEEP_STACK") != "1":
        local.stop()


@pytest.fixture(scope="session")
def aws_env(moto_server):
    """Process env pointing every boto3 client at moto; real credentials removed."""
    saved = dict(os.environ)
    local.local_env()
    yield
    os.environ.clear()
    os.environ.update(saved)


@pytest.fixture(scope="session")
def stack(aws_env):
    return local.create(agent_handler="it_agent:generate", with_fakes=True)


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
