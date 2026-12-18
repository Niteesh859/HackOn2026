"""agent/schema.py: shapes accept the fixture and reject bad input (B5 packaging)."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent.schema import (
    FAILURE_REASONS,
    AudioRef,
    DraftQuestion,
    DraftRecipe,
    DraftStep,
    Failure,
    Ingredient,
    Note,
    PipelineFailure,
    PipelineResult,
    Question,
    RecipeFile,
    Segment,
    Step,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def fixture_recipe():
    return json.loads((FIX / "recipe_file.json").read_text())


def ingredient(**changes):
    data = {"id": "i1", "name": "water", "amount": "1 cup", "optional": False, "certain": True, "from_segments": [1]}
    data.update(changes)
    return data


# ---------- RecipeFile ----------

def test_fixture_recipe_file_round_trips_exactly():
    data = fixture_recipe()
    assert RecipeFile.model_validate(data).model_dump() == data


def test_fixture_segments_are_valid():
    for seg in json.loads((FIX / "segments.json").read_text()):
        Segment.model_validate(seg)


def test_recipe_file_rejects_extra_key():
    data = fixture_recipe()
    data["difficulty"] = "easy"
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


def test_recipe_file_rejects_other_schema_version():
    data = fixture_recipe()
    data["schema_version"] = 2
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


def test_recipe_file_schema_version_defaults_to_1():
    data = fixture_recipe()
    data.pop("schema_version")
    assert RecipeFile.model_validate(data).schema_version == 1


@pytest.mark.parametrize("field", ["recipe_id", "title"])
def test_recipe_file_rejects_empty_id_or_title(field):
    data = fixture_recipe()
    data[field] = ""
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


@pytest.mark.parametrize("field", ["ingredients", "steps", "notes", "questions"])
def test_recipe_file_rejects_missing_list(field):
    data = fixture_recipe()
    data.pop(field)
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


def test_recipe_file_accepts_empty_lists():
    data = fixture_recipe()
    for field in ("ingredients", "steps", "notes", "questions"):
        data[field] = []
    RecipeFile.model_validate(data)


def test_recipe_file_rejects_step_without_start_seconds():
    data = fixture_recipe()
    data["steps"][0].pop("start_seconds")
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


def test_recipe_file_rejects_null_amount_marked_certain():
    # regression: §7 says certain is false whenever amount is null; the file accepted it
    data = fixture_recipe()
    data["ingredients"][1]["certain"] = True
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


def test_recipe_file_rejects_bad_question_state():
    data = fixture_recipe()
    data["questions"][0]["state"] = "closed"
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


# ---------- Segment ----------

def test_segment_low_confidence_words_default_empty():
    seg = Segment(id=1, speaker="main", start=0, end=1, text="hello")
    assert seg.low_confidence_words == []


@pytest.mark.parametrize("changes", [
    {"id": 0},
    {"speaker": "narrator"},
    {"start": -1},
    {"end": -0.1},
])
def test_segment_rejects_bad_fields(changes):
    data = {"id": 1, "speaker": "main", "start": 0, "end": 1, "text": "x", **changes}
    with pytest.raises(ValidationError):
        Segment.model_validate(data)


def test_segment_rejects_end_before_start():
    # regression: end < start was accepted
    with pytest.raises(ValidationError):
        Segment(id=1, speaker="main", start=5, end=4, text="x")


def test_segment_accepts_zero_length():
    Segment(id=1, speaker="main", start=3, end=3, text="")


# ---------- Ingredient ----------

@pytest.mark.parametrize("bad_id", ["i0", "x1", "i01", "i", "1", "s1"])
def test_ingredient_rejects_bad_id(bad_id):
    with pytest.raises(ValidationError):
        Ingredient.model_validate(ingredient(id=bad_id))


def test_ingredient_accepts_multi_digit_id():
    assert Ingredient.model_validate(ingredient(id="i12")).id == "i12"


def test_ingredient_rejects_empty_name():
    with pytest.raises(ValidationError):
        Ingredient.model_validate(ingredient(name=""))


def test_ingredient_rejects_empty_from_segments():
    with pytest.raises(ValidationError):
        Ingredient.model_validate(ingredient(from_segments=[]))


def test_ingredient_requires_amount_key():
    data = ingredient()
    data.pop("amount")
    with pytest.raises(ValidationError):
        Ingredient.model_validate(data)


def test_ingredient_accepts_null_amount():
    assert Ingredient.model_validate(ingredient(amount=None, certain=False)).amount is None


@pytest.mark.parametrize("blank", ["", "   "])
def test_ingredient_rejects_blank_amount(blank):
    # regression: "" slipped past the null-amount question rule in check.py
    with pytest.raises(ValidationError):
        Ingredient.model_validate(ingredient(amount=blank))


def test_ingredient_rejects_split_amount():
    with pytest.raises(ValidationError):
        Ingredient.model_validate(ingredient(amount={"value": 2, "unit": "tsp"}))


def test_ingredient_accepts_null_amount_marked_certain_for_check_to_fix():
    # check.py forces certain False on drafts; the draft layer must not reject it
    Ingredient.model_validate(ingredient(amount=None, certain=True))


# ---------- Note, DraftStep, DraftQuestion, Step, Question ----------

def test_note_rejects_bad_id_and_empty_text():
    with pytest.raises(ValidationError):
        Note(id="i1", text="x", from_segments=[1])
    with pytest.raises(ValidationError):
        Note(id="n1", text="", from_segments=[1])


def test_draft_step_rejects_order_zero():
    with pytest.raises(ValidationError):
        DraftStep(id="s1", order=0, text="Boil.", cue=None, from_segments=[1])


def test_draft_step_requires_cue_key():
    with pytest.raises(ValidationError):
        DraftStep.model_validate({"id": "s1", "order": 1, "text": "Boil.", "from_segments": [1]})


def test_step_rejects_negative_start_seconds():
    with pytest.raises(ValidationError):
        Step(id="s1", order=1, text="Boil.", cue=None, from_segments=[1], start_seconds=-1)


@pytest.mark.parametrize("changes", [
    {"fills": "name"},
    {"reason": "guessed"},
    {"id": "n1"},
    {"text": ""},
])
def test_draft_question_rejects_bad_fields(changes):
    data = {"id": "q1", "text": "How much?", "about": "i1", "fills": "amount", "reason": "unsaid", **changes}
    with pytest.raises(ValidationError):
        DraftQuestion.model_validate(data)


def test_draft_question_accepts_general_question():
    DraftQuestion(id="q1", text="Which pan?", about=None, fills="note", reason="unsaid")


def test_question_defaults_open_with_no_answer():
    q = Question(id="q1", text="How much?", about="i1", fills="amount", reason="unsaid")
    assert q.answer is None and q.state == "open"


# ---------- DraftRecipe ----------

def test_draft_recipe_not_a_recipe_needs_only_is_recipe():
    d = DraftRecipe(is_recipe=False)
    assert d.title is None and d.ingredients == [] and d.steps == [] and d.notes == [] and d.questions == []


def test_draft_recipe_requires_is_recipe():
    with pytest.raises(ValidationError):
        DraftRecipe.model_validate({"title": "Chai"})


def test_draft_recipe_rejects_computed_fields_from_model():
    step = {"id": "s1", "order": 1, "text": "Boil.", "cue": None, "from_segments": [1], "start_seconds": 0}
    with pytest.raises(ValidationError):
        DraftRecipe.model_validate({"is_recipe": True, "steps": [step]})


# ---------- contract types ----------

def test_audio_ref_rejects_empty_parts():
    with pytest.raises(ValidationError):
        AudioRef(bucket="", key="audio/u/r.m4a")
    with pytest.raises(ValidationError):
        AudioRef(bucket="b", key="")


def test_pipeline_result_ok_and_failed_shapes():
    ok = PipelineResult(ok=True, recipe_key="recipes/u/r.json", question_count=2)
    assert ok.failure_reason is None
    bad = PipelineResult(ok=False, failure_reason="no_speech", failure_detail="3 words")
    assert bad.recipe_key is None and bad.question_count == 0


@pytest.mark.parametrize("data", [
    {"ok": True},
    {"ok": True, "recipe_key": "recipes/u/r.json", "failure_reason": "no_speech"},
    {"ok": False},
    {"ok": False, "failure_reason": "no_speech", "recipe_key": "recipes/u/r.json"},
    {"ok": False, "failure_reason": "timeout"},
    {"ok": True, "recipe_key": "recipes/u/r.json", "question_count": -1},
])
def test_pipeline_result_rejects_inconsistent_fields(data):
    # regression: ok and failure fields could contradict each other
    with pytest.raises(ValidationError):
        PipelineResult.model_validate(data)


def test_failure_rejects_unknown_reason():
    with pytest.raises(ValidationError):
        Failure(reason="timeout", detail="x")


def test_failure_reasons_match_spec_codes():
    assert set(FAILURE_REASONS) == {"transcription_failed", "no_speech", "not_a_recipe", "model_output_invalid"}


def test_pipeline_failure_keeps_reason_and_detail():
    err = PipelineFailure("not_a_recipe", "no cooking")
    assert err.reason == "not_a_recipe" and err.detail == "no cooking"
    assert str(err) == "not_a_recipe: no cooking"


def test_pipeline_failure_rejects_unknown_reason():
    with pytest.raises(ValueError):
        PipelineFailure("timeout", "x")
