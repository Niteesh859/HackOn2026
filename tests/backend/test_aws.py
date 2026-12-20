"""AWS integration without a live account."""
import json
from pathlib import Path
from unittest.mock import Mock
import boto3
import pytest
from moto import mock_aws
from backend.shared import config, recipes, storage, jobs
from backend.functions import audio_received


@pytest.fixture
def aws(monkeypatch):
    for key, value in dict(AWS_DEFAULT_REGION="us-east-1", RECIPES_TABLE="recipes",
                           AUDIO_BUCKET="demo-andaaz").items():
        monkeypatch.setenv(key, value)
    with mock_aws():
        indexes = [("ownerId", "createdAt"), ("publicFeed", "publishedAt")]
        boto3.client("dynamodb").create_table(
            TableName="recipes", BillingMode="PAY_PER_REQUEST",
            KeySchema=[dict(AttributeName="recipeId", KeyType="HASH")],
            AttributeDefinitions=[dict(AttributeName=name, AttributeType="S")
                                  for name in ["recipeId", *sum(indexes, ())]],
            GlobalSecondaryIndexes=[dict(IndexName=key, Projection=dict(ProjectionType="KEYS_ONLY"),
                KeySchema=[dict(AttributeName=key, KeyType="HASH"),
                           dict(AttributeName=sort, KeyType="RANGE")]) for key, sort in indexes])
        db, bucket = config.resources()
        bucket.create()
        row = recipes.create("owner", dict(contentType="audio/mpeg", fileSize=3))
        db.save(row)
        bucket.put_object(Key=storage.key(row), Body=b"abc", ContentType="audio/mpeg")
        yield db, bucket, row


def test_s3_to_dynamo(aws):
    db, bucket, row = aws
    rid = row["recipeId"]
    event = {"Records":[{"eventName":"ObjectCreated:Put","s3":{"bucket":{"name":bucket.name},"object":{"key":storage.key(row)}}}]}
    data = json.loads((Path(__file__).parents[1] / "fixtures/sample-recipe.json").read_text())
    agent = Mock(return_value=data)
    audio_received.handle(event, agent)
    audio_received.handle(event, agent)
    agent.assert_called_once_with(recipeId=rid, audioKey=storage.key(row))
    saved = db.get(rid)
    assert saved["status"] == "NEEDS_INPUT"
    assert db.listing("owner", False) == [saved]
    assert db.listing("other", False) == db.listing("other", True) == []
    with pytest.raises(recipes.Problem):
        db.save(row)
    recipes.answer(saved, dict(action="skip", questionId="ghee"))
    recipes.edit(saved, dict(finalise=True))
    recipes.edit(saved, dict(visibility="public"))
    db.save(saved)
    assert db.listing("other", True)[0]["recipeId"] == rid
    archive = bucket.Object("recipes/" + rid + ".json").get()["Body"].read()
    assert json.loads(archive)["questions"][0]["status"] == "OPEN"
    recipes.edit(saved, dict(visibility="private"))
    db.save(saved)
    assert db.listing("other", True) == []
    storage.remove(bucket, saved)
    db.remove(rid)
    assert not list(bucket.objects.all()) and db.get(rid) is None


def test_wrong_size(aws):
    db, bucket, row = aws
    bucket.put_object(Key=storage.key(row), Body=b"wrong", ContentType="audio/mpeg")
    agent = Mock()
    jobs.process(db, row["recipeId"], agent, bucket)
    agent.assert_not_called()
    assert db.get(row["recipeId"])["errorCode"] == "INVALID_UPLOAD"


def test_late_archive(aws):
    db, bucket, row = aws
    def late(**kwargs):
        storage.remove(bucket, row)
        db.remove(row["recipeId"])
        return json.loads((Path(__file__).parents[1] / "fixtures/sample-recipe.json").read_text())
    with pytest.raises(recipes.Problem):
        jobs.process(db, row["recipeId"], late, bucket)
    assert not list(bucket.objects.all())


def test_lambda_retry_and_event_filter(aws, monkeypatch):
    db, bucket, row = aws
    agent = Mock(side_effect=RuntimeError("unavailable"))
    monkeypatch.setattr(config, "agent_handler", lambda: agent)
    record = dict(eventName="ObjectRemoved:Delete", s3=dict(
        bucket=dict(name=bucket.name), object=dict(key="audio%2F" + row["recipeId"])))
    event = dict(Records=[record])
    audio_received.lambda_handler(event, None)
    agent.assert_not_called()
    record["eventName"] = "ObjectCreated:Put"
    audio_received.lambda_handler(event, None)
    assert db.get(row["recipeId"])["status"] == "FAILED"
    agent.side_effect = None
    agent.return_value = dict(title="Tea", steps=[dict(id="a", text="Boil water")],
                              questions=[], highlights=[], ingredients=[])
    audio_received.lambda_handler(dict(retryRecipeId=row["recipeId"]), None)
    assert db.get(row["recipeId"])["status"] == "READY"
    storage.remove(bucket, row)
    db.remove(row["recipeId"])
    bucket.put_object(Key=storage.key(row), Body=b"abc")
    audio_received.lambda_handler(event, None)
    assert not list(bucket.objects.all())


def test_cloud_api_and_recovery(aws, monkeypatch):
    """Exercise the real app factory with Moto data and a fake identity boundary."""
    from backend.functions.api.handler import create_app
    from backend.shared import auth
    from botocore.exceptions import ClientError

    db, bucket, row = aws
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://localhost:5173")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test")
    identity = Mock(return_value="owner")
    monkeypatch.setattr(auth, "identity", identity)
    client = create_app().test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer test"
    new = client.post("/recipes", json=dict(contentType="audio/wav", fileSize=44))
    assert new.status_code == 201
    assert new.json["data"]["requiredHeaders"]["If-None-Match"] == "*"
    assert "X-Amz-Signature" in new.json["data"]["uploadUrl"]
    rid = row["recipeId"]
    url = "/recipes/" + rid
    row.update(status="PROCESSING", startedAt=recipes.now())
    db.save(row)
    assert client.get(url).json["data"]["status"] == "PROCESSING"
    row["startedAt"] = "2000-01-01T00:00:00+00:00"
    db.save(row)
    failed = next(r for r in client.get("/recipes").json["data"] if r["recipeId"] == rid)
    assert failed["errorCode"] == "PROCESSING_TIMEOUT"
    agent = Mock(return_value=json.loads((Path(__file__).parents[1] /
                 "fixtures/sample-recipe.json").read_text()))
    audio_received.handle(dict(retryRecipeId=rid, version=failed["version"]-1), agent)
    agent.assert_not_called()
    audio_received.handle(dict(retryRecipeId=rid, version=failed["version"]), agent)
    ready = client.get(url).json["data"]
    assert ready["status"] == "NEEDS_INPUT"
    assert "X-Amz-Signature" in client.get(url + "/audio").json["data"]["audioUrl"]
    reply = client.post(url + "/answers", json=dict(version=ready["version"],
                        questionId="ghee", action="answer", answer="1 tbsp"))
    assert reply.json["data"]["status"] == "READY"
    assert client.delete(url).status_code == 204
    assert not list(bucket.objects.all())
    for code, status in [("TooManyRequestsException", 429), ("InternalError", 503)]:
        identity.side_effect = ClientError({"Error":{"Code":code,"Message":"private"}}, "GetUser")
        response = client.get("/recipes")
        assert response.status_code == status and response.is_json
        assert b"private" not in response.data


def test_upload_during_delete(aws):
    db, bucket, row = aws
    row["status"] = "DELETING"
    db.save(row)
    agent = Mock()
    event = dict(Records=[dict(eventName="ObjectCreated:Put", s3=dict(
        bucket=dict(name=bucket.name), object=dict(key=storage.key(row))))])
    audio_received.handle(event, agent)
    agent.assert_not_called()
    assert not list(bucket.objects.all())


def test_versioned_owner_delete(aws, monkeypatch):
    from backend.functions.api.handler import create_app
    from backend.shared import auth
    db, bucket, row = aws
    client = bucket.meta.client
    client.put_bucket_versioning(Bucket=bucket.name, VersioningConfiguration={"Status":"Enabled"})
    for target in (storage.key(row), storage.result_key(row)):
        for data in (b"first", b"second"):
            bucket.put_object(Key=target, Body=data)
        bucket.Object(target).delete()
    other = storage.key(row) + "-different"
    bucket.put_object(Key=other, Body=b"keep")
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://localhost:5173")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test")
    monkeypatch.setattr(auth, "identity", lambda token, _: token)
    c = create_app().test_client()
    url = "/recipes/" + row["recipeId"]
    assert c.delete(url, headers={"Authorization":"Bearer stranger"}).status_code == 404
    assert c.delete(url, headers={"Authorization":"Bearer owner"}).status_code == 204
    result = client.list_object_versions(Bucket=bucket.name)
    assert not result.get("DeleteMarkers")
    assert [v["Key"] for v in result["Versions"]] == [other]
    assert db.get(row["recipeId"]) is None


def test_late_version_isolated(aws):
    db, bucket, row = aws
    bucket.meta.client.put_bucket_versioning(Bucket=bucket.name, VersioningConfiguration={"Status":"Enabled"})
    key = storage.key(row)
    db.remove(row["recipeId"])
    old = bucket.Object(key).put(Body=b"first")["VersionId"]
    bucket.Object(key).put(Body=b"second")
    event = dict(Records=[dict(eventName="ObjectCreated:Put", s3=dict(
        bucket=dict(name=bucket.name), object=dict(key=key, versionId=old)))])
    audio_received.handle(event, None)
    assert bucket.Object(key).get()["Body"].read() == b"second"
    versions = bucket.meta.client.list_object_versions(Bucket=bucket.name)
    assert old not in {v["VersionId"] for v in versions["Versions"]}
