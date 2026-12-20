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


def test_steps_keep_list_order():
    # v2: list position is the cooking order; check never re-sorts (not even by id)
    draft = load_draft_dict()
    draft["steps"].reverse()
    result = run(draft)
    assert [s.id for s in result.steps] == ["s2", "s1"]
    assert [s.start_seconds for s in result.steps] == [21.3, 0.0]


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
    assert errors == ["no steps"]  # a missing title is not an error since 2026-12-19
    assert run(draft).reason == "model_output_invalid"


@pytest.mark.parametrize("title", [None, "   ", "None"])
def test_missing_title_becomes_untitled(title):
    # decision 2026-12-19: C06/C07 never named the dish; a missing title must not lose the recipe
    draft = load_draft_dict()
    draft["title"] = title
    assert check.rule_errors(schema.DraftRecipe(**draft), load_segments()) == []
    assert run(draft).title == check.UNTITLED


def test_about_unknown_id_fails():
    draft = load_draft_dict()
    draft["questions"].append(
        {"id": "q2", "text": "Which pot?", "about": "s9"}
    )
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "q2 is about unknown id s9" in result.detail


def test_about_step_and_general_question_pass():
    draft = load_draft_dict()
    draft["questions"].append({"id": "q3", "text": "How long to boil?", "about": "s2"})
    draft["questions"].append({"id": "q4", "text": "How many cups?", "about": None})
    assert isinstance(run(draft), schema.RecipeFile)


def test_question_about_an_ingredient_with_an_amount_passes():
    draft = load_draft_dict()
    draft["questions"].append({"id": "q3", "text": "Hot or cold water?", "about": "i1"})
    assert isinstance(run(draft), schema.RecipeFile)


def test_null_amount_without_question_fails():
    draft = load_draft_dict()
    draft["questions"] = []
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "i2 has no amount and 0 questions about it" in result.detail
    assert "i3 has no amount and 0 questions about it" in result.detail


def test_optional_ingredient_with_null_amount_still_needs_a_question():
    # v2: "optional" lives in the note; it does not excuse a null amount
    draft = load_draft_dict()
    draft["questions"] = [q for q in draft["questions"] if q["about"] != "i3"]
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert result.detail == "i3 has no amount and 0 questions about it (need 1)"


def test_null_amount_with_two_questions_fails():
    draft = load_draft_dict()
    draft["questions"].append(
        {"id": "q3", "text": "Ginger, how much?", "about": "i2"}
    )
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "i2 has no amount and 2 questions about it" in result.detail


@pytest.mark.parametrize("kind, item_id", [("ingredients", "i3"), ("steps", "s2")])
def test_from_segments_unknown_id_fails(kind, item_id):
    draft = load_draft_dict()
    next(x for x in draft[kind] if x["id"] == item_id)["from_segments"] = [99]
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert f"{item_id} cites unknown segment 99" in result.detail


def test_step_citing_other_speaker_fails():
    draft = load_draft_dict()
    draft["steps"][1]["from_segments"] = [4, 6]
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "s2 cites segment 6 from a non-main speaker" in result.detail


def test_from_segments_other_speaker_fails():
    draft = load_draft_dict()
    draft["ingredients"][1]["from_segments"] = [2]
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "i2 cites segment 2 from a non-main speaker" in result.detail


def test_duplicate_ids_fail():
    draft = load_draft_dict()
    draft["steps"][1]["id"] = "s1"
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "duplicate step id s1" in result.detail


@pytest.mark.parametrize("kind", ["ingredients", "steps", "questions"])
def test_duplicate_ids_fail_in_every_list(kind):
    draft = load_draft_dict()
    draft[kind][1]["id"] = draft[kind][0]["id"]
    errors = check.rule_errors(schema.DraftRecipe(**draft), load_segments())
    assert f"duplicate {kind[:-1]} id {draft[kind][0]['id']}" in errors


def test_notes_and_item_notes_are_copied_unchanged():
    result = run(load_draft_dict())
    assert result.notes == "Dadi makes this every morning; stronger in winter."
    assert [i.note for i in result.ingredients] == [None, "Crushed.", "Optional, a nice addition in winter."]
    assert [s.note for s in result.steps] == [None, "Don't let it boil over."]


def test_null_notes_pass():
    draft = load_draft_dict()
    draft["notes"] = None
    result = run(draft)
    assert isinstance(result, schema.RecipeFile) and result.notes is None


def test_low_confidence_words_alone_do_not_fail():
    # segment 3 has a low-confidence word (kootke); not code-checkable, left to the prompt
    draft = load_draft_dict()
    draft["ingredients"][1]["amount"] = "1 inch"
    draft["questions"] = [q for q in draft["questions"] if q["about"] != "i2"]
    assert isinstance(run(draft), schema.RecipeFile)


def test_long_detail_is_truncated():
    draft = load_draft_dict()
    draft["steps"][0]["from_segments"] = list(range(100, 140))
    result = run(draft)
    assert len(result.detail) <= 300


def test_about_a_note_id_fails():
    draft = load_draft_dict()
    draft["questions"].append(
        {"id": "q3", "text": "When in winter?", "about": "n1"}
    )
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert "q3 is about unknown id n1" in result.detail


def test_question_about_null_does_not_count_for_a_null_amount():
    draft = load_draft_dict()
    draft["questions"] = [{"id": "q1", "text": "How much ginger?", "about": None},
                          {"id": "q2", "text": "How many tulsi leaves?", "about": "i3"}]
    result = run(draft)
    assert result.reason == "model_output_invalid"
    assert result.detail == "i2 has no amount and 0 questions about it (need 1)"




def test_same_segment_twice_in_from_segments_is_accepted():
    draft = load_draft_dict()
    draft["steps"][1]["from_segments"] = [7, 4, 7]
    result = run(draft)
    assert isinstance(result, schema.RecipeFile)
    assert result.steps[1].start_seconds == 21.3


def test_zero_ingredients_notes_and_questions_pass():
    draft = load_draft_dict()
    draft["ingredients"] = []
    draft["notes"] = None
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
    assert [q.answer for q in result.questions] == [None, None]
    assert "state" not in result.model_dump()["questions"][0]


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
