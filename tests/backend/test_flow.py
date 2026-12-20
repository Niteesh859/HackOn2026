import json
from pathlib import Path
import pytest
from backend.functions.api.handler import create_app
from backend.shared import recipes, jobs
from backend.shared.recipes_table import Memory

A = {"Authorization": "Bearer demo-a"}
B = {"Authorization": "Bearer demo-b"}
META = {"fileSize": 3, "contentType": "audio/mpeg"}
SAMPLE = json.loads((Path(__file__).parents[1] / "fixtures/sample-recipe.json").read_text())


@pytest.mark.parametrize("action", ["answer", "skip"])
def test_lifecycle(action):
    c = create_app(True).test_client()
    assert c.get("/recipes").status_code == 401
    data = c.post("/recipes", headers=A, json=META).json["data"]
    url = "/recipes/" + data["recipeId"]
    assert c.get(url, headers=B).status_code == 404
    assert c.get("/recipes", headers=B).json["data"] == []
    assert c.put(data["uploadUrl"], headers=A | data["requiredHeaders"], data=b"abc").status_code == 204
    row = c.get(url, headers=A).json["data"]
    assert row["status"] == "NEEDS_INPUT"
    payload = dict(questionId="ghee", action=action, answer="2 tbsp", version=row["version"])
    row = c.post(url + "/answers", json=payload, headers=A).json["data"]
    assert row["status"] == "READY"
    assert ("2 tbsp" in row["steps"][0]["text"]) == (action == "answer")
    assert row["steps"][0]["uncertain"] == (action == "skip")
    assert c.post(url + "/answers", json=payload, headers=A).status_code == 409
    payload["version"] = row["version"]
    assert c.post(url + "/answers", json=payload, headers=A).status_code == 409
    for change in [dict(title="Halwa"), dict(finalise=True), dict(visibility="public")]:
        assert not c.get("/recipes/public", headers=B).json["data"]
        row = c.patch(url, headers=A, json=change | dict(version=row["version"])).json["data"]
    assert c.get("/recipes/public", headers=B).json["data"][0]["title"] == "Halwa"
    assert "questions" not in c.get(url, headers=B).json["data"]
    assert c.get(url + "/audio", headers=B).status_code == 403
    assert c.get(url + "/audio", headers=A).data == b"abc"
    assert c.delete(url, headers=B).status_code == 403
    assert c.delete(url, headers=A).status_code == 204
    assert c.get(url, headers=A).status_code == 404


def test_duplicate_and_retry():
    db = Memory()
    row = recipes.create("a", META)
    db.save(row)
    key = row["recipeId"]
    jobs.process(db, key, lambda **_: {})
    assert db.get(key)["status"] == "FAILED"
    jobs.process(db, key, lambda **_: SAMPLE, retry=True)
    jobs.process(db, key, lambda **_: pytest.fail("duplicate invocation"))
    assert db.get(key)["status"] == "NEEDS_INPUT"


def test_deleted_during_processing():
    db = Memory()
    row = recipes.create("a", META)
    db.save(row)
    key = row["recipeId"]

    def late(**kwargs):
        db.remove(key)
        return SAMPLE

    with pytest.raises(recipes.Problem):
        jobs.process(db, key, late)
    assert db.get(key) is None


def test_renewal_and_browser_preflight():
    c = create_app(True).test_client()
    result = c.options("/recipes", headers={"Origin":"http://localhost:5173",
        "Access-Control-Request-Method":"POST"})
    assert result.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    row = c.post("/recipes", headers=A, json=META).json["data"]
    url = "/recipes/" + row["recipeId"] + "/upload-url"
    assert c.post(url, headers=B).status_code == 404
    renewed = c.post(url, headers=A).json["data"]
    assert renewed["version"] == row["version"]
    assert len(c.get("/recipes", headers=A).json["data"]) == 1
    assert c.put(renewed["uploadUrl"], headers=A | renewed["requiredHeaders"],
                 data=b"abc").status_code == 204
    assert c.post(url, headers=A).status_code == 409
