"""Step 3 (extract) with a fake model. No network, no Strands call."""
import json
from pathlib import Path

from agent.extract import extract
from agent.prompts.extract import EXTRACT_PROMPT
from agent.schema import DraftRecipe, Failure, Segment

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def load_segments():
    return [Segment.model_validate(s) for s in json.loads((FIXTURES / "segments.json").read_text())]


def fixture_draft() -> dict:
    data = json.loads((FIXTURES / "recipe_file.json").read_text())
    for key in ("schema_version", "recipe_id"):
        data.pop(key)
    for step in data["steps"]:
        step.pop("start_seconds")
    for q in data["questions"]:
        q.pop("answer")
        q.pop("state")
    data["is_recipe"] = True
    return data


class FakeModel:
    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.calls = []

    def __call__(self, system_prompt, user_text):
        self.calls.append((system_prompt, user_text))
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def test_valid_draft_is_returned_unchanged():
    fake = FakeModel(fixture_draft())
    result = extract(load_segments(), call_model=fake)
    assert isinstance(result, DraftRecipe)
    assert result.model_dump() == DraftRecipe.model_validate(fixture_draft()).model_dump()
    assert len(fake.calls) == 1
    system_prompt, user_text = fake.calls[0]
    assert system_prompt == EXTRACT_PROMPT
    assert "[3] main 12.4-19.8: Ab adrak kootke daal do, thoda sa. Elaichi bhi.  (low confidence: kootke)" in user_text


def test_bad_output_twice_is_model_output_invalid():
    fake = FakeModel({"steps": "nope"}, {"is_recipe": True, "invented": 1})
    result = extract(load_segments(), call_model=fake)
    assert isinstance(result, Failure)
    assert result.reason == "model_output_invalid"
    assert len(fake.calls) == 2


def test_bad_once_then_good_returns_good_draft():
    fake = FakeModel({"steps": "nope"}, fixture_draft())
    result = extract(load_segments(), call_model=fake)
    assert isinstance(result, DraftRecipe)
    assert len(fake.calls) == 2
    assert "rejected" in fake.calls[1][1]


def test_accept_rejects_first_then_accepts():
    fake = FakeModel(fixture_draft(), fixture_draft())
    verdicts = ["about id i9 does not exist", None]
    result = extract(load_segments(), call_model=fake, accept=lambda d: verdicts.pop(0))
    assert isinstance(result, DraftRecipe)
    assert len(fake.calls) == 2
    assert "about id i9 does not exist" in fake.calls[1][1]


def test_model_raising_value_error_twice_is_model_output_invalid():
    fake = FakeModel(ValueError("unparseable"), ValueError("unparseable"))
    result = extract(load_segments(), call_model=fake)
    assert isinstance(result, Failure)
    assert result.reason == "model_output_invalid"
    assert len(fake.calls) == 2


def test_not_a_recipe_draft_is_returned_as_is():
    fake = FakeModel({"is_recipe": False})
    result = extract(load_segments(), call_model=fake)
    assert isinstance(result, DraftRecipe) and result.is_recipe is False
    assert len(fake.calls) == 1


def test_prompt_states_all_ten_rules():
    p = EXTRACT_PROMPT.lower()
    key_phrases = [
        "only the main speaker gives instructions",  # 1
        "never invent a number",                     # 2
        "doneness cue",                              # 3
        "where it happened, not where it was mentioned",  # 4
        "corrects herself, keep only the correction",     # 5
        "drop tangents",                             # 6
        "reason unsaid",                             # 7
        "reason misheard",                           # 8
        "simple english",                            # 9
        "no cooking instructions",                   # 10
    ]
    missing = [k for k in key_phrases if k not in p]
    assert not missing, missing
