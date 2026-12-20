"""Step 3 (extract) with a fake model. No network, no Strands call."""
import json
import logging
from pathlib import Path

import pytest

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
        "needed but never said gets a question",     # 7
        "low confidence that affects an amount or ingredient gets a question",  # 8
        "simple english",                            # 9
        "no cooking instructions",                   # 10
    ]
    missing = [k for k in key_phrases if k not in p]
    assert not missing, missing


def test_prompt_describes_schema_v2():
    p = EXTRACT_PROMPT.lower()
    for phrase in [
        'with a note that starts "optional"',          # optional extras are ingredients with a note
        "one free text for the whole recipe",          # notes is free text
        "listed in cooking order (the list order is the order)",
        "i had put the water on at the start",         # reorder a late mention
        '("butter", not "butter, not oil")',           # correction keeps only the new value
        "exactly one question about it",               # every null amount is asked about
        "never invent a number",
    ]:
        assert phrase in p, phrase


def test_prompt_never_mentions_v1_fields():
    # regression guard: v1 field names in the prompt make the model emit keys the schema rejects
    p = EXTRACT_PROMPT
    for word in ["optional: true", "certain", "fills is", "fills \"", "reason is", "order is 1", "state", "n1"]:
        assert word not in p, word


def test_first_message_has_no_retry_text():
    fake = FakeModel(fixture_draft())
    extract(load_segments(), call_model=fake)
    assert "rejected" not in fake.calls[0][1]


def test_unexpected_exception_propagates_without_retry():
    fake = FakeModel(RuntimeError("bug"), fixture_draft())
    with pytest.raises(RuntimeError):
        extract(load_segments(), call_model=fake)
    assert len(fake.calls) == 1


def test_accept_raising_propagates():
    def accept(draft):
        raise KeyError("bug in rules")

    with pytest.raises(KeyError):
        extract(load_segments(), call_model=FakeModel(fixture_draft()), accept=accept)


def test_accept_rejects_twice_is_failure_with_last_error():
    fake = FakeModel(fixture_draft(), fixture_draft())
    verdicts = ["first problem", "second problem"]
    result = extract(load_segments(), call_model=fake, accept=lambda d: verdicts.pop(0))
    assert isinstance(result, Failure)
    assert result.reason == "model_output_invalid"
    assert result.detail == "second problem"
    assert len(fake.calls) == 2


def test_accept_empty_string_accepts():
    fake = FakeModel(fixture_draft())
    result = extract(load_segments(), call_model=fake, accept=lambda d: "")
    assert isinstance(result, DraftRecipe)
    assert len(fake.calls) == 1


def test_draft_instance_is_used_as_is():
    draft = DraftRecipe.model_validate(fixture_draft())
    result = extract(load_segments(), call_model=FakeModel(draft))
    assert result is draft


def test_none_output_twice_is_model_output_invalid():
    fake = FakeModel(None, None)
    result = extract(load_segments(), call_model=fake)
    assert isinstance(result, Failure)
    assert result.reason == "model_output_invalid"
    assert len(fake.calls) == 2


def test_structured_output_exception_counts_as_invalid():
    exceptions = pytest.importorskip("strands.types.exceptions")
    fake = FakeModel(exceptions.StructuredOutputException("no parse"), fixture_draft())
    result = extract(load_segments(), call_model=fake)
    assert isinstance(result, DraftRecipe)
    assert len(fake.calls) == 2


def test_empty_segments_are_still_sent():
    fake = FakeModel({"is_recipe": False})
    result = extract([], call_model=fake)
    assert result.is_recipe is False
    assert fake.calls[0][1] == "Segments:\n"


def test_failure_detail_is_cut_to_500_chars():
    fake = FakeModel(fixture_draft(), fixture_draft())
    result = extract(load_segments(), call_model=fake, accept=lambda d: "x" * 900)
    assert len(result.detail) == 500


def test_extract_logs_nothing_at_info(caplog):
    # Regression: extract logged one INFO line per attempt without the recipe id (§12).
    caplog.set_level(logging.INFO, logger="agent")
    fake = FakeModel({"steps": "nope"}, fixture_draft())
    extract(load_segments(), call_model=fake)
    assert [r for r in caplog.records if r.levelno >= logging.INFO] == []
