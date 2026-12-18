"""build_recipe_from_segments wires extract + check (fake model, no network)."""
import json
from pathlib import Path

import pytest

from agent import contracts
from agent.schema import PipelineFailure, Segment

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def load_segments():
    return [Segment.model_validate(s) for s in json.loads((FIX / "segments.json").read_text())]


def fixture_draft():
    d = json.loads((FIX / "recipe_file.json").read_text())
    for k in ("schema_version", "recipe_id"):
        d.pop(k)
    for s in d["steps"]:
        s.pop("start_seconds")
    for q in d["questions"]:
        q.pop("answer"); q.pop("state")
    return {"is_recipe": True, **d}


def test_good_draft_gives_the_fixture_recipe_file():
    recipe = contracts.build_recipe_from_segments(load_segments(), "abc123", call_model=lambda s, u: fixture_draft())
    assert recipe.model_dump() == json.loads((FIX / "recipe_file.json").read_text())


def test_too_few_main_words_is_no_speech_without_a_model_call():
    calls = []
    segs = [Segment(id=1, speaker="main", start=0, end=1, text="bas itna"),
            Segment(id=2, speaker="other", start=1, end=2, text=" ".join(["word"] * 40))]
    with pytest.raises(PipelineFailure) as e:
        contracts.build_recipe_from_segments(segs, "r1", call_model=lambda s, u: calls.append(1))
    assert e.value.reason == "no_speech" and calls == []


def test_rule_breaking_draft_twice_is_model_output_invalid():
    bad = fixture_draft()
    bad["questions"] = []  # i2 has no amount and no question
    calls = []
    def fake(s, u):
        calls.append(1)
        return bad
    with pytest.raises(PipelineFailure) as e:
        contracts.build_recipe_from_segments(load_segments(), "r1", call_model=fake)
    assert e.value.reason == "model_output_invalid" and len(calls) == 2


def test_model_saying_no_recipe_is_not_a_recipe():
    with pytest.raises(PipelineFailure) as e:
        contracts.build_recipe_from_segments(load_segments(), "r1", call_model=lambda s, u: {"is_recipe": False})
    assert e.value.reason == "not_a_recipe"
