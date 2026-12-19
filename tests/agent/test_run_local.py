"""Tests for agent/run_local.py with a fake pipeline (no model, no AWS)."""
import json
from pathlib import Path

import pytest

from agent import run_local
from agent.schema import PipelineFailure, RecipeFile

FIX = Path(__file__).resolve().parents[1] / "fixtures"
SEGMENTS = FIX / "segments.json"


@pytest.fixture(autouse=True)
def fake_setup(monkeypatch):
    # no real .env or model id in tests: the setup step is faked unless a test overrides it
    monkeypatch.setattr(run_local, "prepare_local_run", lambda: "fake-model")


def fixture_recipe():
    return RecipeFile.model_validate(json.loads((FIX / "recipe_file.json").read_text()))


def test_success_prints_recipe_to_stdout(monkeypatch, capsys):
    seen = []
    def fake(segments, recipe_id):
        seen.append((len(segments), recipe_id))
        return fixture_recipe()
    monkeypatch.setattr(run_local, "build_recipe_from_segments", fake)
    assert run_local.main([str(SEGMENTS)]) == 0
    out = capsys.readouterr().out
    assert json.loads(out) == json.loads((FIX / "recipe_file.json").read_text())
    assert seen == [(7, "local")]


def test_out_writes_file_and_keeps_stdout_empty(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(run_local, "build_recipe_from_segments", lambda s, r: fixture_recipe())
    out_file = tmp_path / "recipe.json"
    assert run_local.main([str(SEGMENTS), "--out", str(out_file)]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "2 questions" in captured.err  # the fixture has 2 open questions
    assert json.loads(out_file.read_text()) == json.loads((FIX / "recipe_file.json").read_text())


def test_recipe_id_is_passed_through(monkeypatch):
    seen = []
    monkeypatch.setattr(run_local, "build_recipe_from_segments", lambda s, r: seen.append(r) or fixture_recipe())
    run_local.main([str(SEGMENTS), "--recipe-id", "C01"])
    assert seen == ["C01"]


def test_pipeline_failure_exits_1_and_writes_nothing(monkeypatch, capsys, tmp_path):
    def fake(segments, recipe_id):
        raise PipelineFailure("not_a_recipe", "the model found no cooking instructions")
    monkeypatch.setattr(run_local, "build_recipe_from_segments", fake)
    out_file = tmp_path / "recipe.json"
    assert run_local.main([str(SEGMENTS), "--out", str(out_file)]) == 1
    captured = capsys.readouterr()
    assert "FAILED not_a_recipe: the model found no cooking instructions" in captured.err
    assert captured.out == ""
    assert not out_file.exists()


def test_bad_segments_file_exits_2_without_a_model_call(monkeypatch, capsys, tmp_path):
    # Regression: a missing or malformed segments file crashed with a traceback.
    calls = []
    monkeypatch.setattr(run_local, "build_recipe_from_segments", lambda s, r: calls.append(1))
    not_json = tmp_path / "not_json.json"
    not_json.write_text("{oops")
    not_a_list = tmp_path / "dict.json"
    not_a_list.write_text('{"id": 1}')
    bad_segment = tmp_path / "bad.json"
    bad_segment.write_text('[{"id": 0, "speaker": "main", "start": 0, "end": 1, "text": "x"}]')
    for path in (tmp_path / "missing.json", not_json, not_a_list, bad_segment):
        assert run_local.main([str(path)]) == 2
        assert "cannot read segments" in capsys.readouterr().err
    assert calls == []


def test_missing_argument_is_usage_error():
    with pytest.raises(SystemExit) as e:
        run_local.main([])
    assert e.value.code == 2


def test_missing_model_setup_exits_2_without_a_model_call(monkeypatch, capsys):
    from agent.contracts import ConfigError
    def no_model():
        raise ConfigError("BEDROCK_MODEL_ID is not set")
    calls = []
    monkeypatch.setattr(run_local, "prepare_local_run", no_model)
    monkeypatch.setattr(run_local, "build_recipe_from_segments", lambda s, r: calls.append(1))
    assert run_local.main([str(SEGMENTS)]) == 2
    assert "setup: BEDROCK_MODEL_ID is not set" in capsys.readouterr().err
    assert calls == []
