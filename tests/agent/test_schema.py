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
    data = {"id": "i1", "name": "water", "amount": "1 cup", "note": None, "from_segments": [1]}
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
    data["schema_version"] = 1
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


def test_recipe_file_schema_version_defaults_to_2():
    data = fixture_recipe()
    data.pop("schema_version")
    assert RecipeFile.model_validate(data).schema_version == 2


@pytest.mark.parametrize("field", ["recipe_id", "title"])
def test_recipe_file_rejects_empty_id_or_title(field):
    data = fixture_recipe()
    data[field] = ""
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


@pytest.mark.parametrize("field", ["ingredients", "steps", "notes", "questions"])
def test_recipe_file_rejects_missing_list_or_notes(field):
    data = fixture_recipe()
    data.pop(field)
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


def test_recipe_file_accepts_empty_lists():
    data = fixture_recipe()
    for field in ("ingredients", "steps", "questions"):
        data[field] = []
    RecipeFile.model_validate(data)


def test_recipe_file_notes_is_free_text_or_null():
    data = fixture_recipe()
    data["notes"] = "Line one.\nLine two, any length."
    assert RecipeFile.model_validate(data).notes == "Line one.\nLine two, any length."
    data["notes"] = None
    assert RecipeFile.model_validate(data).notes is None


@pytest.mark.parametrize("bad", ["", "  ", [], [{"id": "n1", "text": "x", "from_segments": [1]}]])
def test_recipe_file_rejects_blank_or_v1_notes(bad):
    data = fixture_recipe()
    data["notes"] = bad
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


@pytest.mark.parametrize("where, key, value", [
    ("ingredients", "optional", False),
    ("ingredients", "certain", True),
    ("steps", "order", 1),
    ("questions", "fills", "amount"),
    ("questions", "reason", "underspecified"),
    ("questions", "state", "open"),
])
def test_recipe_file_rejects_v1_fields(where, key, value):
    data = fixture_recipe()
    data[where][0][key] = value
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


def test_recipe_file_keeps_list_order():
    data = fixture_recipe()
    data["steps"].reverse()
    assert [s.id for s in RecipeFile.model_validate(data).steps] == ["s2", "s1"]


def test_recipe_file_rejects_step_without_start_seconds():
    data = fixture_recipe()
    data["steps"][0].pop("start_seconds")
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


def test_recipe_file_rejects_blank_item_note():
    data = fixture_recipe()
    data["steps"][0]["note"] = " "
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
    assert Ingredient.model_validate(ingredient(amount=None)).amount is None


@pytest.mark.parametrize("blank", ["", "   "])
def test_ingredient_rejects_blank_amount(blank):
    # regression: "" slipped past the null-amount question rule in check.py
    with pytest.raises(ValidationError):
        Ingredient.model_validate(ingredient(amount=blank))


def test_ingredient_rejects_split_amount():
    with pytest.raises(ValidationError):
        Ingredient.model_validate(ingredient(amount={"value": 2, "unit": "tsp"}))


def test_ingredient_requires_note_key():
    data = ingredient()
    data.pop("note")
    with pytest.raises(ValidationError):
        Ingredient.model_validate(data)


@pytest.mark.parametrize("blank", ["", "   "])
def test_ingredient_rejects_blank_note(blank):
    with pytest.raises(ValidationError):
        Ingredient.model_validate(ingredient(note=blank))


def test_ingredient_optional_lives_in_note():
    ing = Ingredient.model_validate(ingredient(amount=None, note="Optional, for winter."))
    assert ing.note == "Optional, for winter."


@pytest.mark.parametrize("key, value", [("optional", True), ("certain", False)])
def test_ingredient_rejects_v1_fields(key, value):
    with pytest.raises(ValidationError):
        Ingredient.model_validate(ingredient(**{key: value}))


# ---------- DraftStep, DraftQuestion, Step, Question ----------

def step(**changes):
    data = {"id": "s1", "text": "Boil.", "cue": None, "note": None, "from_segments": [1]}
    data.update(changes)
    return data


def test_draft_step_rejects_v1_order():
    with pytest.raises(ValidationError):
        DraftStep.model_validate(step(order=1))


@pytest.mark.parametrize("key", ["cue", "note"])
def test_draft_step_requires_cue_and_note_keys(key):
    data = step()
    data.pop(key)
    with pytest.raises(ValidationError):
        DraftStep.model_validate(data)


@pytest.mark.parametrize("blank", ["", "   "])
def test_draft_step_rejects_blank_note(blank):
    with pytest.raises(ValidationError):
        DraftStep.model_validate(step(note=blank))


def test_draft_step_accepts_note():
    assert DraftStep.model_validate(step(note="Stir so it does not stick.")).note == "Stir so it does not stick."


@pytest.mark.parametrize("changes", [{"id": "x1"}, {"text": ""}, {"from_segments": []}])
def test_draft_step_rejects_bad_fields(changes):
    with pytest.raises(ValidationError):
        DraftStep.model_validate(step(**changes))


def test_step_rejects_negative_start_seconds():
    with pytest.raises(ValidationError):
        Step(**step(), start_seconds=-1)


def test_step_requires_start_seconds():
    with pytest.raises(ValidationError):
        Step(**step())


@pytest.mark.parametrize("changes", [
    {"fills": "amount"},
    {"reason": "unsaid"},
    {"state": "open"},
    {"id": "n1"},
    {"text": ""},
])
def test_draft_question_rejects_bad_or_v1_fields(changes):
    data = {"id": "q1", "text": "How much?", "about": "i1", **changes}
    with pytest.raises(ValidationError):
        DraftQuestion.model_validate(data)


def test_draft_question_requires_about_key():
    with pytest.raises(ValidationError):
        DraftQuestion.model_validate({"id": "q1", "text": "Which pan?"})


def test_draft_question_accepts_general_question():
    DraftQuestion(id="q1", text="Which pan?", about=None)


def test_question_defaults_open_with_no_answer():
    q = Question(id="q1", text="How much?", about="i1")
    assert q.answer is None
    assert q.model_dump() == {"id": "q1", "text": "How much?", "about": "i1", "answer": None}


# ---------- DraftRecipe ----------

def test_draft_recipe_not_a_recipe_needs_only_is_recipe():
    d = DraftRecipe(is_recipe=False)
    assert d.title is None and d.ingredients == [] and d.steps == [] and d.notes is None and d.questions == []


def test_draft_recipe_requires_is_recipe():
    with pytest.raises(ValidationError):
        DraftRecipe.model_validate({"title": "Chai"})


def test_draft_recipe_rejects_computed_fields_from_model():
    with pytest.raises(ValidationError):
        DraftRecipe.model_validate({"is_recipe": True, "steps": [step(start_seconds=0)]})
    with pytest.raises(ValidationError):
        DraftRecipe.model_validate({"is_recipe": True, "questions": [{"id": "q1", "text": "x", "about": None, "answer": None}]})


@pytest.mark.parametrize("bad", ["", "  ", [{"id": "n1", "text": "x", "from_segments": [1]}]])
def test_draft_recipe_rejects_blank_or_v1_notes(bad):
    with pytest.raises(ValidationError):
        DraftRecipe.model_validate({"is_recipe": True, "notes": bad})


def test_draft_recipe_accepts_free_text_notes():
    assert DraftRecipe.model_validate({"is_recipe": True, "notes": "Serve hot."}).notes == "Serve hot."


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


@pytest.mark.parametrize("field", ["ingredients", "steps", "questions"])
def test_draft_null_list_means_empty(field):
    # regression: the model sent "questions": null on 5 of 12 eval clips and every draft was rejected
    draft = DraftRecipe.model_validate({"is_recipe": True, field: None})
    assert getattr(draft, field) == []


def test_recipe_file_still_rejects_null_lists():
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).parents[1] / "fixtures" / "recipe_file.json").read_text())
    data["questions"] = None
    with pytest.raises(ValidationError):
        RecipeFile.model_validate(data)


@pytest.mark.parametrize("word", ["None", "null", " N/A ", "nil", "NONE"])
def test_null_words_from_the_model_become_null(word):
    # regression: the model wrote the text "None" for title and notes on 6 of 12 sample clips
    draft = DraftRecipe.model_validate({
        "is_recipe": True, "title": word, "notes": word,
        "ingredients": [{"id": "i1", "name": "salt", "amount": word, "note": word, "from_segments": [1]}],
        "steps": [{"id": "s1", "text": "Mix.", "cue": word, "note": word, "from_segments": [1]}],
        "questions": [{"id": "q1", "text": "How much salt?", "about": word}],
    })
    assert draft.title is None and draft.notes is None
    assert draft.ingredients[0].amount is None and draft.ingredients[0].note is None
    assert draft.steps[0].cue is None and draft.steps[0].note is None
    assert draft.questions[0].about is None


def test_real_words_containing_none_are_kept():
    draft = DraftRecipe.model_validate({"is_recipe": True, "title": "None-such pickle", "notes": "No salt, none at all."})
    assert draft.title == "None-such pickle" and draft.notes == "No salt, none at all."
