import base64
import json
from unittest.mock import Mock
import boto3
import pytest
from backend.shared import auth, jobs, recipes as r
from backend.shared.recipes_table import Memory


@pytest.mark.parametrize("owner", [True, False])
@pytest.mark.parametrize("public", [True, False])
@pytest.mark.parametrize("write", [True, False])
def test_access(owner, public, write):
    row = dict(ownerId="a", visibility="public" if public else "private", status="FINALISED")
    if owner or (public and not write):
        r.authorize(row, "a" if owner else "b", write)
    else:
        with pytest.raises(r.Problem) as error:
            r.authorize(row, "b", write)
        assert error.value.status == (403 if public else 404)


@pytest.mark.parametrize("client,sub,use,valid", [
    ("app","a","access",True), ("other","a","access",False),
    ("app","b","access",False), ("app","a","id",False)])
def test_cognito_claims(monkeypatch, client, sub, use, valid):
    service = boto3.client("cognito-idp", region_name="us-east-1",
                           aws_access_key_id="fake", aws_secret_access_key="fake")
    service.get_user = Mock(return_value={"UserAttributes":[{"Name":"sub","Value":"a"}]})
    monkeypatch.setattr(boto3, "client", lambda _: service)
    payload = json.dumps(dict(client_id=client, sub=sub, token_use=use)).encode()
    token = "a." + base64.urlsafe_b64encode(payload).decode() + ".b"
    if valid:
        assert auth.identity(token, "app") == "a"
    else:
        with pytest.raises(r.Problem) as error:
            auth.identity(token, "app")
        assert error.value.status == 401
    service.get_user.assert_called_once_with(AccessToken=token)


@pytest.mark.parametrize("size", [-1, 0, True, 1.5, 26214401, 26214400, 1])
def test_limits(size):
    data = dict(contentType="audio/wav", fileSize=size)
    if type(size) is int and 1 <= size <= 26214400:
        assert r.create("a", data)["fileSize"] == size
    else:
        with pytest.raises(r.Problem):
            r.create("a", data)


@pytest.mark.parametrize("state", ["AWAITING_UPLOAD", "PROCESSING", "FAILED",
    "NEEDS_INPUT", "READY", "FINALISED", "DELETING"])
@pytest.mark.parametrize("retry", [True, False])
def test_job_claim(state, retry):
    db = Memory()
    row = r.create("a", dict(contentType="audio/wav", fileSize=1))
    row["status"] = state
    db.save(row)
    def agent(**kwargs):
        assert db.get(row["recipeId"])["status"] == "PROCESSING"
        return dict(title="Tea", steps=[dict(id="one", text="Boil")],
                    questions=[], highlights=[], ingredients=[])
    spy = Mock(side_effect=agent)
    jobs.process(db, row["recipeId"], spy, retry=retry)
    allowed = state == ("FAILED" if retry else "AWAITING_UPLOAD")
    assert spy.call_count == int(allowed)
    assert db.get(row["recipeId"])["status"] == ("READY" if allowed else state)


def test_multiple_gaps():
    data = dict(title="Tea", ingredients=[], highlights=[],
        steps=[dict(id=i, text="Add a pinch") for i in "ab"],
        questions=[dict(questionId=i, stepId=i, template="Add {answer}", prompt="How much?")
                   for i in "ba"])
    row = jobs.package(data)
    r.answer(row, dict(questionId="b", action="answer", answer="1 tsp"))
    assert row["steps"][1]["text"] == "Add 1 tsp"
    assert row["steps"][0]["text"] == "Add a pinch"
    assert row["status"] == "NEEDS_INPUT"
    r.answer(row, dict(questionId="a", action="skip"))
    assert row["status"] == "READY"
    data["questions"][1]["stepId"] = "b"
    with pytest.raises(r.Problem):
        jobs.package(data)


@pytest.mark.parametrize("state", ["AWAITING_UPLOAD", "PROCESSING", "FAILED",
    "NEEDS_INPUT", "READY", "FINALISED", "DELETING"])
@pytest.mark.parametrize("change,allowed", [
    ({"finalise":True}, {"READY"}),
    ({"visibility":"public"}, {"FINALISED"}),
    ({"title":"Edited"}, {"READY", "FINALISED"})])
def test_edit_transitions(state, change, allowed):
    row = dict(status=state, visibility="private")
    if state in allowed:
        r.edit(row, change)
        assert row["status"] == ("READY" if "title" in change else "FINALISED")
        assert row["visibility"] == change.get("visibility", "private")
    else:
        with pytest.raises(r.Problem):
            r.edit(row, change)
        assert row == dict(status=state, visibility="private")


def test_invalid_unicode_rejected_before_storage():
    with pytest.raises(r.Problem):
        r.text(chr(0xd800))


def test_completion_wins_timeout_race():
    db = Memory()
    row = r.create("a", dict(contentType="audio/wav", fileSize=1))
    row.update(status="PROCESSING", startedAt="2000-01-01T00:00:00+00:00")
    db.save(row)
    stale = db.get(row["recipeId"])
    row["status"] = "READY"
    db.save(row)
    assert jobs.recover_timeout(db, stale)["status"] == "READY"
