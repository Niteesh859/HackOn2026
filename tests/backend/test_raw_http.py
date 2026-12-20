"""Real loopback HTTP with isolated demo records, no external network."""
import json
from http.client import HTTPConnection
from threading import Thread
import pytest
from werkzeug.serving import make_server
from backend.functions.api.handler import create_app


@pytest.fixture
def api():
    server = make_server("127.0.0.1", 0, create_app(True))
    thread = Thread(target=server.serve_forever, args=(0.02,))
    thread.start()

    def send(method, path, status, data=None, user="demo-a"):
        client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        headers = {"Authorization": "Bearer " + user}
        if isinstance(data, bytes):
            headers["Content-Type"] = "audio/mpeg"
        elif data is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(data)
        client.request(method, path, body=data, headers=headers)
        response = client.getresponse()
        content = response.read()
        client.close()
        print(method, path, response.status)
        assert response.status == status, content
        if response.getheader("Content-Type", "").startswith("application/json"):
            result = json.loads(content)
            return result["data"] if status < 400 else result["error"]["code"]
        return content

    try:
        yield send
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_two_users(api):
    api("GET", "/recipes", 401, user="invalid")
    api("POST", "/recipes", 415, dict(fileSize=3, contentType="video/mp4"))
    row = api("POST", "/recipes", 201, dict(fileSize=3, contentType="audio/mpeg"))
    url = "/recipes/" + row["recipeId"]
    upload = "/local/audio/" + row["recipeId"]
    api("GET", url, 404, user="demo-b")
    api("GET", url + "/audio", 409)
    api("PUT", upload, 422, b"x")
    api("PUT", upload, 204, b"abc")
    api("PUT", upload, 409, b"abc")
    assert api("GET", url + "/audio", 200) == b"abc"
    row = api("GET", url, 200)
    api("PATCH", url, 409, dict(version=row["version"], finalise=True))
    change = dict(questionId="ghee", answer="2 tbsp", action="answer", version=row["version"])
    row = api("POST", url + "/answers", 200, change)
    assert "2 tbsp" in row["steps"][0]["text"]
    api("POST", url + "/answers", 409, change)
    for edit in [dict(title="Halwa"), dict(finalise=True), dict(visibility="public")]:
        row = api("PATCH", url, 200, edit | dict(version=row["version"]))
    assert api("GET", "/recipes/public", 200, user="demo-b")[0]["title"] == "Halwa"
    public = api("GET", url, 200, user="demo-b")
    assert not set(public).intersection({"questions", "ownerId", "audioKey"})
    api("GET", url + "/audio", 403, user="demo-b")
    api("DELETE", url, 403, user="demo-b")
    api("PATCH", url, 200, dict(version=row["version"], visibility="private"))
    api("GET", url, 404, user="demo-b")
    api("DELETE", url, 204)
    assert api("GET", "/recipes", 200) == []


def test_reject_mixed_actions(api):
    row = api("POST", "/recipes", 201, dict(fileSize=3, contentType="audio/mpeg"))
    rid = row["recipeId"]
    api("PUT", "/local/audio/" + rid, 204, b"abc")
    url = "/recipes/" + rid
    row = api("GET", url, 200)
    api("POST", url + "/answers", 422, dict(version=row["version"], questionId="ghee",
        action="skip", ownerId="other"))
