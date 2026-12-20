"""infra/local/live_demo.py: type mapping, background jobs and the /local/* routes (no Docker)."""
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/local"))
import live_demo  # noqa: E402

sys.path.pop(0)


@pytest.mark.parametrize("ctype,name,want", [
    ("audio/webm;codecs=opus", None, "audio/webm"),
    ("AUDIO/WEBM", None, "audio/webm"),
    ("video/webm", None, "audio/webm"),
    ("audio/x-wav", None, "audio/wav"),
    ("audio/wave", None, "audio/wav"),
    ("audio/x-m4a", None, "audio/mp4"),
    ("audio/mp3", None, "audio/mpeg"),
    ("audio/mpeg", None, "audio/mpeg"),
    ("application/octet-stream", "Dadi.M4A", "audio/mp4"),
    ("", "x.mp3", "audio/mpeg"),
    (None, "rec.webm", "audio/webm"),
    ("audio/ogg;codecs=opus", "rec.ogg", None),
    ("", "noext", None),
    (None, None, None),
])
def test_normalise_type(ctype, name, want):
    assert live_demo.normalise_type(ctype, name) == want


def wait(jobs, rid, state):
    for _ in range(100):
        if jobs.get(rid)["state"] == state:
            return jobs.get(rid)
        time.sleep(0.01)
    pytest.fail(f"job never reached {state}")


def test_job_runs_in_the_background_and_finishes():
    seen = []
    jobs = live_demo.Jobs(deliver=lambda key: seen.append(key))
    jobs.start("r1", "audio/r1")
    done = wait(jobs, "r1", "done")
    assert seen == ["audio/r1"] and done["error"] is None and done["seconds"] >= 0


def test_job_error_is_kept_with_its_message():
    def boom(key):
        raise RuntimeError("worker failed: x")
    jobs = live_demo.Jobs(deliver=boom)
    jobs.start("r1", "audio/r1")
    assert wait(jobs, "r1", "error")["error"] == "worker failed: x"


def test_running_job_reports_elapsed_seconds():
    import threading
    gate = threading.Event()
    jobs = live_demo.Jobs(deliver=lambda key: gate.wait(2))
    jobs.start("r1", "k")
    assert jobs.get("r1")["state"] == "running" and jobs.get("r1")["seconds"] is not None
    gate.set()


def test_unknown_job_is_none():
    assert live_demo.Jobs(deliver=lambda k: None).get("nope") is None


# --- routes, with a fake API app and no network ---

@pytest.fixture
def page(monkeypatch):
    from flask import Flask, request
    api = Flask("fake_api")
    calls = {"create": [], "put": [], "deliver": []}

    @api.post("/recipes")
    def create():
        calls["create"].append((request.headers.get("Authorization"), request.get_json()))
        body = request.get_json()
        if body["fileSize"] > 10:
            return {"error": {"code": "FILE_TOO_LARGE"}}, 413
        return {"data": {"recipeId": "a" * 32, "uploadUrl": "http://moto/put",
                         "requiredHeaders": {"Content-Type": body["contentType"]}}}, 201

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout):
        calls["put"].append((req.full_url, req.data, dict(req.headers)))
        return Resp()
    monkeypatch.setattr(live_demo.urllib.request, "urlopen", urlopen)

    def make(mode="live"):
        jobs = live_demo.Jobs(deliver=lambda key: calls["deliver"].append(key))
        return live_demo.make_app(api, "tok", mode, jobs, "C04").test_client(), calls
    return make


def test_session_gives_token_and_mode(page):
    c, _ = page("replay")
    assert c.get("/local/session").json == {"token": "tok", "mode": "replay", "replayClip": "C04"}


def test_start_creates_uploads_and_delivers(page):
    c, calls = page()
    r = c.post("/local/start?filename=r.webm&title=Chai", data=b"abc", headers={"Content-Type": "audio/webm;codecs=opus"})
    assert r.status_code == 201 and r.json["recipeId"] == "a" * 32 and r.json["contentType"] == "audio/webm"
    auth, body = calls["create"][0]
    assert auth == "Bearer tok" and body == {"contentType": "audio/webm", "fileSize": 3, "title": "Chai"}
    url, data, headers = calls["put"][0]
    assert url == "http://moto/put" and data == b"abc"
    for _ in range(100):
        if calls["deliver"]:
            break
        time.sleep(0.01)
    assert calls["deliver"] == ["audio/" + "a" * 32]


def test_start_in_replay_uploads_the_scenario_not_your_audio(page):
    c, calls = page("replay")
    assert c.post("/local/start", data=b"real voice", headers={"Content-Type": "audio/wav"}).status_code == 201
    assert calls["put"][0][1] == b"it:C04"


def test_start_without_body_is_400(page):
    c, calls = page()
    assert c.post("/local/start", data=b"", headers={"Content-Type": "audio/wav"}).status_code == 400
    assert calls["create"] == []


def test_start_with_unsupported_type_is_415(page):
    c, calls = page()
    r = c.post("/local/start?filename=a.ogg", data=b"x", headers={"Content-Type": "audio/ogg"})
    assert r.status_code == 415 and "webm" in r.json["accepted"] and calls["create"] == []


def test_api_refusal_is_passed_through_without_upload(page):
    c, calls = page()
    r = c.post("/local/start", data=b"x" * 11, headers={"Content-Type": "audio/wav"})
    assert r.status_code == 413 and r.json["error"] == "FILE_TOO_LARGE" and calls["put"] == []


def test_default_title_when_blank(page):
    c, calls = page()
    c.post("/local/start?title=%20", data=b"x", headers={"Content-Type": "audio/wav"})
    assert calls["create"][0][1]["title"] == "Live demo recording"


def test_unknown_job_route_is_404(page):
    c, _ = page()
    assert c.get("/local/job/nope").status_code == 404


def test_api_is_mounted_under_api(page):
    c, calls = page()
    r = c.post("/api/recipes", json={"contentType": "audio/wav", "fileSize": 1})
    assert r.status_code == 201 and calls["create"]


def test_page_is_served(page):
    c, _ = page()
    r = c.get("/")
    assert r.status_code == 200 and b"Andaaz Se" in r.data
