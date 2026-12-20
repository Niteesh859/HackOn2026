"""agent.try_page: run() keeps every intermediate output; the stdlib server routes (fakes, no network)."""
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from agent import try_page
from agent.config import ConfigError
from agent.hear import HearError
from agent.schema import Segment

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def segments():
    return [Segment.model_validate(s) for s in json.loads((FIX / "segments.json").read_text())]


def draft():
    d = json.loads((FIX / "recipe_file.json").read_text())
    for k in ("schema_version", "recipe_id"):
        d.pop(k)
    for s in d["steps"]:
        s.pop("start_seconds")
    for q in d["questions"]:
        q.pop("answer")
    return {"is_recipe": True, **d}


def go(**kw):
    kw.setdefault("hear_bytes_fn", lambda data, name: {"raw": name})
    kw.setdefault("prepare_fn", lambda raw: segments())
    kw.setdefault("call_model", lambda s, u: draft())
    return try_page.run(b"audio", "rec.webm", **kw)


def test_success_keeps_every_output():
    out = go()
    assert out["ok"] and out["stage"] == "done" and out["error"] is None
    assert out["raw"] == {"raw": "rec.webm"}
    assert len(out["segments"]) == 7 and out["recipe"]["title"] == "Masala chai"
    assert out["backend"]["questions"][0]["template"].count("{answer}") == 1
    assert set(out["seconds"]) == {"hear", "prepare", "extract_check"}
    json.dumps(out)  # the page gets it as JSON


def test_transcript_only_makes_no_model_call():
    out = go(transcript_only=True, call_model=lambda s, u: pytest.fail("model called"))
    assert out["ok"] and out["stage"] == "transcript" and out["recipe"] is None and len(out["segments"]) == 7


def test_fish_failure_stops_at_hear():
    def hear(data, name):
        raise HearError("fish 402: no credit")
    out = go(hear_bytes_fn=hear)
    assert not out["ok"] and out["stage"] == "hear" and out["error"] == "fish 402: no credit"
    assert "hear" in out["seconds"]


def test_bad_transcript_stops_at_prepare():
    def bad(raw):
        raise ValueError("no results")
    out = go(prepare_fn=bad)
    assert out["stage"] == "prepare" and "no results" in out["error"] and out["raw"] is not None


def test_pipeline_failure_keeps_the_transcript():
    out = go(call_model=lambda s, u: {"is_recipe": False})
    assert not out["ok"] and out["stage"] == "extract" and out["error"].startswith("not_a_recipe")
    assert out["segments"] and out["recipe"] is None


def test_missing_fish_key_is_config_error(monkeypatch):
    monkeypatch.delenv("FISH_AUDIO_API_KEY", raising=False)
    with pytest.raises(ConfigError):
        try_page.run(b"x", "a.wav")


def test_missing_model_setting_is_config_error_before_the_model(monkeypatch):
    monkeypatch.delenv("MODEL_PROVIDER", raising=False)
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    with pytest.raises(ConfigError):
        go(call_model=None)


# --- server ---

@pytest.fixture
def server():
    calls = []

    def runner(data, filename, transcript_only=False):
        calls.append((data, filename, transcript_only))
        if filename == "setup.wav":
            raise ConfigError("FISH_AUDIO_API_KEY is not set")
        return {"ok": True, "text": "चाय"}
    srv = try_page.make_server(port=0, runner=runner)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", calls
    srv.shutdown()


def post(url, data, timeout=5):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method="POST"), timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_page_is_served(server):
    base, _ = server
    with urllib.request.urlopen(base + "/") as r:
        assert r.status == 200 and b"Try a recording" in r.read()


def test_run_passes_bytes_filename_and_flag(server):
    base, calls = server
    status, body = post(base + "/run?filename=dadi.m4a&transcript_only=1", b"abc")
    assert status == 200 and body == {"ok": True, "text": "चाय"}
    assert calls == [(b"abc", "dadi.m4a", True)]


def test_run_default_filename_and_full_run(server):
    base, calls = server
    post(base + "/run", b"abc")
    assert calls == [(b"abc", "recording", False)]


def test_empty_upload_is_400(server):
    base, calls = server
    assert post(base + "/run?filename=a.wav", b"")[0] == 400 and calls == []


def test_setup_error_is_400_with_message(server):
    base, _ = server
    status, body = post(base + "/run?filename=setup.wav", b"x")
    assert status == 400 and "FISH_AUDIO_API_KEY" in body["error"]


def test_too_large_is_413_without_running(server, monkeypatch):
    monkeypatch.setattr(try_page, "MAX_BYTES", 10)
    base, calls = server
    assert post(base + "/run", b"x" * 11)[0] == 413 and calls == []


def test_unknown_paths_are_404(server):
    base, _ = server
    assert post(base + "/nope", b"x")[0] == 404
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(base + "/x")
    assert e.value.code == 404
