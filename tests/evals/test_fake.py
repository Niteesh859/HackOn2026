"""evals/fake.py: the perfect recipe for every case is a valid RecipeFile that passes the
agent's check rules. Uses evals/cases/ (read-only). No model, no network."""

from pathlib import Path

import pytest

from agent.check import rule_errors
from agent.schema import DraftRecipe, RecipeFile, Segment
from evals.fake import fake_recipe
from evals.score import load_case

CASES = Path(__file__).resolve().parents[2] / "evals" / "cases"
CASE_IDS = [f"C{n:02d}" for n in range(1, 13)]


def draft_of(recipe):
    """The RecipeFile as the DraftRecipe the model would have returned."""
    return DraftRecipe(
        is_recipe=True, title=recipe["title"], ingredients=recipe["ingredients"],
        steps=[{k: v for k, v in s.items() if k != "start_seconds"} for s in recipe["steps"]],
        notes=recipe["notes"],
        questions=[{k: v for k, v in q.items() if k != "answer"} for q in recipe["questions"]],
    )


@pytest.mark.parametrize("cid", CASE_IDS)
def test_fake_recipe_is_valid_and_passes_check_rules(cid):
    case = load_case(CASES / cid)
    recipe = fake_recipe(case)
    RecipeFile.model_validate(recipe)
    assert recipe["recipe_id"] == cid
    segments = [Segment.model_validate(s) for s in case["segments"]]
    assert rule_errors(draft_of(recipe), segments) == []


@pytest.mark.parametrize("cid", CASE_IDS)
def test_fake_recipe_cites_only_main_segments(cid):
    case = load_case(CASES / cid)
    recipe = fake_recipe(case)
    main_ids = {s["id"] for s in case["segments"] if s["speaker"] == "main"}
    for part in ("ingredients", "steps"):
        for item in recipe[part]:
            assert set(item["from_segments"]) <= main_ids, (part, item["id"])


def test_hidden_amount_is_null_with_one_amount_question():
    recipe = fake_recipe(load_case(CASES / "C01"))
    ginger = next(i for i in recipe["ingredients"] if i["name"] == "ginger")
    assert ginger["amount"] is None and ginger["note"] is None
    asks = [q for q in recipe["questions"] if q["about"] == ginger["id"]]
    assert len(asks) == 1 and asks[0]["answer"] is None


def test_cue_steps_keep_phrase_and_drop_made_up_times():
    case = load_case(CASES / "C01")
    recipe = fake_recipe(case)
    for l in case["labels"]["labels"]:
        if l["action"] == "keep_cue":
            step = recipe["steps"][l["step"]]
            assert step["cue"] == l["phrase"]
            assert "about" not in step["text"].lower() or "minute" not in step["text"].lower()


def test_clean_control_has_no_questions_or_notes():
    recipe = fake_recipe(load_case(CASES / "C11"))
    assert recipe["questions"] == [] and recipe["notes"] is None


def test_move_to_notes_label_becomes_a_note():
    case = load_case(CASES / "C04")
    recipe = fake_recipe(case)
    phrases = [l["phrase"] for l in case["labels"]["labels"] if l["action"] == "move_to_notes"]
    assert phrases and recipe["notes"] == "\n".join(phrases)


def test_step_start_seconds_is_earliest_segment():
    case = load_case(CASES / "C03")
    recipe = fake_recipe(case)
    start = {s["id"]: s["start"] for s in case["segments"]}
    for st in recipe["steps"]:
        assert st["start_seconds"] == min(start[i] for i in st["from_segments"])


def test_case_without_main_segment_fails_clearly():
    # regression: used to raise a bare StopIteration from next()
    case = load_case(CASES / "C11")
    case["segments"] = [{**s, "speaker": "other"} for s in case["segments"]]
    with pytest.raises(ValueError, match="no main-speaker segment"):
        fake_recipe(case)


def test_v2_shape_no_v1_fields():
    recipe = fake_recipe(load_case(CASES / "C10"))
    assert recipe["schema_version"] == 2 and recipe["notes"] is None or isinstance(recipe["notes"], str)
    for i in recipe["ingredients"]:
        assert set(i) == {"id", "name", "amount", "note", "from_segments"}
    for st in recipe["steps"]:
        assert set(st) == {"id", "text", "cue", "note", "from_segments", "start_seconds"}
    for q in recipe["questions"]:
        assert set(q) == {"id", "text", "about", "answer"}


def test_optional_truth_item_gets_optional_note():
    recipe = fake_recipe(load_case(CASES / "C10"))
    saffron = next(i for i in recipe["ingredients"] if i["name"] == "saffron")
    assert saffron["note"] == "Optional."
    assert all(i["note"] is None for i in recipe["ingredients"] if i["name"] != "saffron")


def test_steps_are_in_truth_order_by_list_position():
    case = load_case(CASES / "C02")
    recipe = fake_recipe(case)
    assert [s["id"] for s in recipe["steps"]] == [f"s{st['index'] + 1}" for st in case["truth"]["steps"]]
