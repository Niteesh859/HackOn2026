import json

import pytest

from agent.hear import HearError
from agent.schema import PipelineFailure, Segment
from evals import samples

CLIP = {"id": "C01", "split": "dev", "dish": "masala chai", "audio": {"path": "audio/C01.wav"}}
SEG = Segment(id=1, speaker="main", start=0, end=1, text="paani")


class FakeRecipe:
    def model_dump(self):
        return {"title": "Chai", "ingredients": [{"name": "water", "amount": None, "note": "Optional."}],
                "steps": [{"text": "Boil.", "cue": "jab tak", "note": None}], "notes": None,
                "questions": [{"text": "How much water?", "about": "i1"}]}


def test_load_clips_splits_and_ids(tmp_path):
    p = tmp_path / "clips.jsonl"
    p.write_text("\n".join(json.dumps({"id": i, "split": s}) for i, s in [("C01", "dev"), ("C06", "holdout")]))
    assert [c["id"] for c in samples.load_clips("dev", None, p)] == ["C01"]
    assert [c["id"] for c in samples.load_clips("all", None, p)] == ["C01", "C06"]
    assert [c["id"] for c in samples.load_clips("all", ["C06"], p)] == ["C06"]
    with pytest.raises(ValueError, match="C06"):
        samples.load_clips("dev", ["C06"], p)  # holdout id needs --split holdout|all


def test_run_clip_success():
    rec = samples.run_clip(CLIP, hear=lambda path, rid: ({}, [SEG]), build=lambda segs, rid: FakeRecipe())
    assert rec["recipe"]["title"] == "Chai" and rec["segments"][0]["text"] == "paani" and "failure" not in rec


def test_run_clip_hear_error_is_transcription_failed():
    def hear(path, rid):
        raise HearError("HTTP 500")
    rec = samples.run_clip(CLIP, hear=hear, build=lambda *a: pytest.fail("no model call"))
    assert rec["failure"] == "transcription_failed" and rec["failure_detail"] == "HTTP 500"


def test_run_clip_pipeline_failure_recorded():
    def build(segs, rid):
        raise PipelineFailure("not_a_recipe", "no cooking")
    rec = samples.run_clip(CLIP, hear=lambda p, r: ({}, [SEG]), build=build)
    assert rec["failure"] == "not_a_recipe" and "recipe" not in rec


def test_render_recipe_and_failure():
    text = samples.render("C01", "chai", {"recipe": FakeRecipe().model_dump()})
    assert "- water: _unknown_ (Optional.)" in text and "1. Boil. _cue: jab tak_" in text
    assert "Notes: (none)" in text and "- How much water? _(about i1)_" in text
    assert "**Failed:** `no_speech`" in samples.render("C02", "x", {"failure": "no_speech", "failure_detail": "d"})


def test_main_bad_case_exits_2(capsys):
    assert samples.main(["--split", "dev", "--cases", "C06"]) == 2


def test_run_clip_records_step_timing():
    rec = samples.run_clip(CLIP, hear=lambda p, r: ({}, [SEG]), build=lambda s, r: FakeRecipe())
    assert set(rec["timing"]) == {"hear_prepare", "extract_check"}
    assert all(v >= 0 for v in rec["timing"].values())
