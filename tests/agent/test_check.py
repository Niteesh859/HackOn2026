"""Tests for agent/check.py (context/extraction-pipeline.md §7, §11)."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent import check, schema

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def load_segments():
    data = json.loads((FIXTURES / "segments.json").read_text())
    return [schema.Segment(**s) for s in data]


def load_draft_dict():
    data = json.loads((FIXTURES / "recipe_file.json").read_text())
    for step in data["steps"]:
        del step["start_seconds"]
    for question in data["questions"]:
        del question["answer"]
        del question["state"]
    del data["schema_version"]
    del data["recipe_id"]
    data["is_recipe"] = True
    return data


def run(draft_dict):
    return check.check(schema.DraftRecipe(**draft_dict), load_segments(), "abc123")


def test_fixture_draft_passes_and_matches_fixture_file():
    result = run(load_draft_dict())
    expected = json.loads((FIXTURES / "recipe_file.json").read_text())
    assert isinstance(result, schema.RecipeFile)
    assert result.model_dump() == expected


def test_start_seconds_is_earliest_segment_start():
    result = run(load_draft_dict())
    assert [s.start_seconds for s in result.steps] == [0.0, 21.3]


def test_steps_are_sorted_by_order():
    draft = load_draft_dict()
    draft["steps"].reverse()
    result = run(draft)
    assert [s.id for s in result.steps] == ["s1", "s2"]


def test_not_a_recipe():
    draft = {"is_recipe": False}
    result = run(draft)
    assert isinstance(result, schema.Failure)
    assert result.reason == "not_a_recipe"


def test_missing_title_and_no_steps_are_invalid():
    draft = load_draft_dict()
    draft["title"] = None
    draft["steps"] = []
    draft["questions"] = []
    draft["ingredients"] = [draft["ingredients"][0]]
    errors = check.rule_errors(schema.DraftRecipe(**draft), load_segments())
    assert errors == ["title is missing", "no steps"]
    assert run(draft).reason == "model_output_invalid"


def test_about_unknown_id_fails():
    draft = load_draft_dict()
    draft["questions"].append(
        {"id": "q2", "text": "Which pot?", "about": "s9", "fills": "note", "reason": "unsaid"}
    )
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "q2 is about unknown id s9" in result.detail


def test_about_step_with_note_and_general_question_pass():
    draft = load_draft_dict()
    draft["questions"].append(
        {"id": "q2", "text": "How long to boil?", "about": "s2", "fills": "note", "reason": "unsaid"}
    )
    draft["questions"].append(
        {"id": "q3", "text": "How many cups?", "about": None, "fills": "note", "reason": "unsaid"}
    )
    assert isinstance(run(draft), schema.RecipeFile)


def test_amount_question_about_a_step_fails():
    draft = load_draft_dict()
    draft["questions"].append(
        {"id": "q2", "text": "How much?", "about": "s1", "fills": "amount", "reason": "unsaid"}
    )
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "q2 fills amount but is not about an ingredient" in result.detail


def test_null_amount_without_question_fails():
    draft = load_draft_dict()
    draft["questions"] = []
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "i2 has no amount and 0 amount questions" in result.detail


def test_null_amount_with_two_questions_fails():
    draft = load_draft_dict()
    draft["questions"].append(
        {"id": "q2", "text": "Ginger, how much?", "about": "i2", "fills": "amount", "reason": "misheard"}
    )
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "i2 has no amount and 2 amount questions" in result.detail


def test_from_segments_unknown_id_fails():
    draft = load_draft_dict()
    draft["notes"][0]["from_segments"] = [99]
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "n1 cites unknown segment 99" in result.detail


def test_from_segments_other_speaker_fails():
    draft = load_draft_dict()
    draft["ingredients"][1]["from_segments"] = [2]
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "i2 cites segment 2 from a non-main speaker" in result.detail


def test_step_order_gap_fails():
    draft = load_draft_dict()
    draft["steps"][1]["order"] = 3
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "step orders must be 1..2" in result.detail


def test_duplicate_ids_fail():
    draft = load_draft_dict()
    draft["steps"][1]["id"] = "s1"
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "duplicate step id s1" in result.detail


def test_certain_forced_false_when_amount_is_null():
    draft = load_draft_dict()
    draft["ingredients"][1]["certain"] = True
    result = run(draft)
    assert result.ingredients[1].certain is False
    assert result.ingredients[0].certain is True


def test_long_detail_is_truncated():
    draft = load_draft_dict()
    draft["notes"][0]["from_segments"] = list(range(100, 140))
    result = run(draft)
    assert len(result.detail) <= 300


def test_about_a_note_id_fails():
    draft = load_draft_dict()
    draft["questions"].append(
        {"id": "q2", "text": "When in winter?", "about": "n1", "fills": "note", "reason": "unsaid"}
    )
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "q2 is about unknown id n1" in result.detail


def test_amount_question_about_nothing_fails():
    draft = load_draft_dict()
    draft["questions"].append(
        {"id": "q2", "text": "How much?", "about": None, "fills": "amount", "reason": "underspecified"}
    )
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "q2 fills amount but is not about an ingredient" in result.detail


def test_step_order_duplicate_fails():
    draft = load_draft_dict()
    draft["steps"][1]["order"] = 1
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "step orders must be 1..2, got [1, 1]" in result.detail


def test_step_order_not_starting_at_one_fails():
    draft = load_draft_dict()
    draft["steps"][0]["order"] = 2
    draft["steps"][1]["order"] = 3
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "step orders must be 1..2, got [2, 3]" in result.detail


def test_blank_title_is_invalid():
    draft = load_draft_dict()
    draft["title"] = "   "
    errors = check.rule_errors(schema.DraftRecipe(**draft), load_segments())
    assert errors == ["title is missing"]


def test_same_segment_twice_in_from_segments_is_accepted():
    draft = load_draft_dict()
    draft["steps"][1]["from_segments"] = [7, 4, 7]
    result = run(draft)
    assert isinstance(result, schema.RecipeFile)
    assert result.steps[1].start_seconds == 21.3


def test_zero_ingredients_notes_and_questions_pass():
    draft = load_draft_dict()
    draft["ingredients"] = []
    draft["notes"] = []
    draft["questions"] = []
    result = run(draft)
    assert isinstance(result, schema.RecipeFile)
    assert result.questions == []


def test_not_a_recipe_wins_over_rule_errors():
    draft = load_draft_dict()
    draft["is_recipe"] = False
    draft["questions"] = []  # would break the null-amount rule
    assert run(draft).reason == "not_a_recipe"


def test_questions_come_out_open_with_no_answer():
    result = run(load_draft_dict())
    assert [(q.state, q.answer) for q in result.questions] == [("open", None)]


def test_duplicate_ids_helper():
    assert check._duplicate_ids([]) == []
    assert check._duplicate_ids(["i1"]) == []
    assert check._duplicate_ids(["i1", "i2"]) == []
    assert check._duplicate_ids(["i1", "i2", "i1", "i1", "i2"]) == ["i1", "i2"]


def test_truncate_boundary():
    assert check._truncate("x" * 300) == "x" * 300
    cut = check._truncate("x" * 301)
    assert len(cut) == 300 and cut.endswith("...")


def test_empty_recipe_id_is_a_caller_bug():
    with pytest.raises(ValidationError):
        check.check(schema.DraftRecipe(**load_draft_dict()), load_segments(), "")
