"""Backend + agent in one worker Lambda, on the local moto stack (see conftest.py).

Each test goes through the real HTTP API (Flask create_app, Cognito tokens), a real presigned S3
PUT, the S3 -> Lambda notification and the packaged worker running in a Python 3.12 Lambda
container: backend.functions.audio_received -> jobs.process -> agent.pipeline.generate.
Only hearing and the model are replayed (tests/integration/lambda_fakes/it_agent.py).
"""

import json
import os

import boto3
import pytest

from itstack import BUCKET, FUNCTION, deliver, invoke, s3_event, scenario


def lambda_client():
    return boto3.client("lambda")


def s3_versions(key):
    r = boto3.client("s3").list_object_versions(Bucket=BUCKET, Prefix=key)
    return [v for v in r.get("Versions", []) + r.get("DeleteMarkers", []) if v["Key"] == key]


# 1. happy path
def test_upload_runs_the_agent_and_stores_a_recipe_with_questions(run, worker_logs):
    row = run("C01")
    assert row["status"] == "NEEDS_INPUT", row
    assert row["openQuestionCount"] == len(row["questions"]) == 2
    assert row["steps"] and row["ingredients"] and row["title"]
    asked = {q["stepId"] for q in row["questions"]}
    assert all(s["uncertain"] == (s["id"] in asked) for s in row["steps"])
    stored = json.loads(boto3.client("s3").get_object(Bucket=BUCKET, Key=f"recipes/{row['recipeId']}.json")["Body"].read())
    assert stored["title"] == row["title"]
    # the agent got a filename with the extension from the upload's content type
    assert f"recipe={row['recipeId']} filename={row['recipeId']}.m4a" in worker_logs()


@pytest.mark.parametrize("content_type,ext", [("audio/mpeg", "mp3"), ("audio/wav", "wav"), ("audio/webm", "webm")])
def test_every_upload_type_reaches_the_agent_with_its_extension(run, worker_logs, content_type, ext):
    row = run("C04", content_type=content_type)
    assert row["status"] == "READY"
    assert f"filename={row['recipeId']}.{ext}" in worker_logs()


# 2. no gaps
def test_recipe_without_gaps_is_ready(run):
    row = run("C04")
    assert row["status"] == "READY" and row["questions"] == [] and row["openQuestionCount"] == 0


# 3. answering does not run the agent again
def test_answer_updates_the_step_without_running_the_worker(run, cook_a, worker_runs):
    row = run("C01")
    before = worker_runs()
    q = row["questions"][0]
    r = cook_a.post(f"/recipes/{row['recipeId']}/answers",
                    dict(version=row["version"], questionId=q["questionId"], action="answer", answer="2 tsp"))
    assert r.status_code == 200, r.json
    after = r.json["data"]
    step = next(s for s in after["steps"] if s["id"] == q["stepId"])
    assert "2 tsp" in step["text"] and step["uncertain"] is False
    assert after["openQuestionCount"] == 1
    q2 = after["questions"][1]
    r = cook_a.post(f"/recipes/{row['recipeId']}/answers",
                    dict(version=after["version"], questionId=q2["questionId"], action="skip"))
    assert r.json["data"]["status"] == "READY"
    assert worker_runs() == before


# 4. agent failures get their own codes
@pytest.mark.parametrize("name,code", [("not_a_recipe", "NOT_A_RECIPE"), ("no_speech", "NO_SPEECH"),
                                       ("fish_down", "PROCESSING_FAILED"), ("model_bug", "PROCESSING_FAILED")])
def test_agent_failure_is_recorded_with_its_code(run, name, code):
    row = run(name)
    assert row["status"] == "FAILED" and row["errorCode"] == code
    assert not s3_versions(f"recipes/{row['recipeId']}.json")


# 5. bad model output
def test_invalid_model_output_twice_is_invalid_agent_output(run):
    row = run("invalid")
    assert row["status"] == "FAILED" and row["errorCode"] == "INVALID_AGENT_OUTPUT"


# 6. duplicate S3 event
def test_duplicate_s3_event_is_ignored(run, worker_runs):
    row = run("C04")
    before = worker_runs()
    err, _ = invoke(s3_event(f"audio/{row['recipeId']}"))
    assert err is None
    assert worker_runs() == before + 1


def test_duplicate_s3_event_leaves_the_row_unchanged(run, cook_a):
    row = run("C04")
    invoke(s3_event(f"audio/{row['recipeId']}"))
    assert cook_a.recipe(row["recipeId"])["version"] == row["version"]


# 7. retry
def test_failed_job_retried_after_fixing_the_audio_succeeds(run, cook_a):
    row = run("fish_down")
    rid = row["recipeId"]
    size = len(scenario("fish_down"))
    # a new S3 object on a FAILED row does not restart the job by itself
    boto3.client("s3").put_object(Bucket=BUCKET, Key=f"audio/{rid}", Body=scenario("C04", size),
                                  ContentType="audio/mp4")
    deliver(f"audio/{rid}")
    still = cook_a.recipe(rid)
    assert still["status"] == "FAILED"
    err, _ = invoke({"retryRecipeId": rid, "version": still["version"]})
    assert err is None
    assert cook_a.recipe(rid)["status"] == "READY"


def test_retry_with_a_stale_version_does_nothing(run, cook_a):
    row = run("fish_down")
    invoke({"retryRecipeId": row["recipeId"], "version": row["version"] - 1})
    assert cook_a.recipe(row["recipeId"])["version"] == row["version"]


# 8. upload while deleting
def test_upload_after_delete_is_discarded(cook_a):
    body = scenario("C04")
    created = cook_a.create(len(body))
    rid = created["recipeId"]
    assert cook_a.delete(f"/recipes/{rid}").status_code == 204
    assert cook_a.upload(created, body) == 200
    assert cook_a.get(f"/recipes/{rid}").status_code == 404
    assert [v for v in s3_versions(f"audio/{rid}") if "VersionId" in v and v.get("Size")] == []
    assert not s3_versions(f"recipes/{rid}.json")


# 9. stuck job (moto does not enforce Lambda timeouts, so the stall is set in the table)
def test_job_stuck_in_processing_is_recovered_to_timeout(run, cook_a):
    row = run("C04")
    table = boto3.resource("dynamodb").Table(os.environ["RECIPES_TABLE"])
    table.update_item(Key={"recipeId": row["recipeId"]},
                      UpdateExpression="SET #s = :p, startedAt = :t",
                      ExpressionAttributeNames={"#s": "status"},
                      ExpressionAttributeValues={":p": "PROCESSING", ":t": "2000-01-01T00:00:00+00:00"})
    listed = next(r for r in cook_a.get("/recipes").json["data"] if r["recipeId"] == row["recipeId"])
    assert listed["status"] == "FAILED" and listed["errorCode"] == "PROCESSING_TIMEOUT"


# 10. another user
def test_another_user_cannot_see_or_answer_a_private_recipe(run, cook_b):
    row = run("C01")
    url = f"/recipes/{row['recipeId']}"
    assert cook_b.get(url).status_code == 404
    assert all(r["recipeId"] != row["recipeId"] for r in cook_b.get("/recipes").json["data"])
    q = row["questions"][0]
    r = cook_b.post(url + "/answers", dict(version=row["version"], questionId=q["questionId"],
                                           action="answer", answer="x"))
    assert r.status_code == 404


def test_bad_token_is_rejected(app):
    c = app.test_client()
    assert c.get("/recipes", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


# 11. production handler without keys
@pytest.fixture
def production_handler():
    lam = lambda_client()
    env = lam.get_function_configuration(FunctionName=FUNCTION)["Environment"]["Variables"]
    lam.update_function_configuration(FunctionName=FUNCTION, Environment={
        "Variables": env | {"AGENT_HANDLER": "agent.pipeline:generate"}})
    yield
    lam.update_function_configuration(FunctionName=FUNCTION, Environment={"Variables": env})


def test_real_handler_without_fish_key_fails_cleanly(run, production_handler):
    row = run("C04")
    assert row["status"] == "FAILED" and row["errorCode"] == "PROCESSING_FAILED"


# 12. packaging
def test_package_imports_the_model_stack_in_the_lambda_runtime(run):
    assert run("imports")["status"] == "READY"


def test_s3_test_event_is_accepted(stack):
    assert invoke({"Event": "s3:TestEvent"})[0] is None


# opt-in: the real free model
def openrouter_keys():
    """OPENROUTER_API_KEY and OPENROUTER_MODEL from the real env (saved before the stack) or the repo .env.

    Only these two names are read, so no AWS setting from .env can reach this process.
    """
    from pathlib import Path
    names = ("OPENROUTER_API_KEY", "OPENROUTER_MODEL")
    found = {}
    env_file = Path(__file__).resolve().parents[2] / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, _, value = line.partition("=")
            if key.strip() in names and value.strip():
                found[key.strip()] = value.strip().strip("'\"")
    return found



@pytest.mark.live
@pytest.mark.skipif(os.environ.get("RUN_LIVE") != "1", reason="set RUN_LIVE=1 to call OpenRouter")
def test_live_model_on_saved_segments(run):
    keys = openrouter_keys()
    if len(keys) < 2:
        pytest.skip("OPENROUTER_API_KEY and OPENROUTER_MODEL needed")
    lam = lambda_client()
    env = lam.get_function_configuration(FunctionName=FUNCTION)["Environment"]["Variables"]
    lam.update_function_configuration(FunctionName=FUNCTION, Environment={"Variables": env | keys})
    try:
        row = run("live:C01")
    finally:
        lam.update_function_configuration(FunctionName=FUNCTION, Environment={"Variables": env})
    assert row["status"] in ("NEEDS_INPUT", "READY"), row
