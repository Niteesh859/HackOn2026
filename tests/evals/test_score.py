"""Scorer rules (evals/score.py). No model, no network. Uses evals/cases/ built from the
frozen dataset; each test mutates a perfect recipe (evals/fake.py) and checks one rule."""

import copy
from pathlib import Path

import pytest

from evals import build_cases
from evals.fake import fake_recipe
from evals.score import aggregate, amounts_equal, load_case, parse_amount, score_case

CASES = Path(__file__).resolve().parents[2] / "evals" / "cases"


@pytest.fixture(scope="module")
def cases():
    if not CASES.exists():
        pytest.skip("run python -m evals.build_cases first")
    return {d.name: load_case(d) for d in sorted(CASES.iterdir()) if d.is_dir()}


def label(score, lid):
    return next(r for r in score["labels"] if r["id"] == lid)


def ing(recipe, name):
    return next(i for i in recipe["ingredients"] if i["name"] == name)


def test_cases_on_disk_match_a_rebuild():
    assert build_cases.main(["--check"]) == 0


@pytest.mark.parametrize("a,b,eq", [
    ("1.5 cups", "1 1/2 cups", True),
    ("1.5 cups", "one and a half cups", True),
    ("1/2 tsp", "half teaspoon", True),
    ("2 tsp", "2 small spoons", True),
    ("4 cloves", "4", True),            # count noun is no unit
    ("2 tsp", "2", False),              # missing measuring unit is wrong
    ("2 tsp", "2 tbsp", False),
    (None, None, True),
    ("1 cup", None, False),
])
def test_amounts_equal(a, b, eq):
    assert amounts_equal(a, b) is eq


def test_parse_amount_null_and_unparseable():
    assert parse_amount(None) is None
    assert parse_amount("to taste") == (None, None)


def test_perfect_run_scores_max_on_every_case(cases):
    scores = [score_case(fake_recipe(c), None, c) for c in cases.values()]
    agg = aggregate(scores)
    assert agg["labels_caught"] == agg["labels_total"] == 45
    assert agg["false_alarms"] == 0 and agg["needs_judge"] == 0 and agg["failures"] == 0
    assert agg["amounts_right"] == agg["ingredients_truth"]
    assert agg["order_discordant"] == 0


def test_black_salt_and_plain_salt_do_not_swap(cases):
    c = cases["C07"]
    r = fake_recipe(c)
    s = score_case(r, None, c)
    rows = {row["truth"]: row["output"] for row in s["ingredients"]["rows"]}
    assert rows["black salt"] == "black salt" and rows["plain salt"] == "plain salt"


def test_filling_a_hidden_amount_misses_the_u_label(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    ing(r, "ginger")["amount"] = "1 inch piece"
    s = score_case(r, None, c)
    assert not label(s, "C01-L1")["caught"]
    assert s["ingredients"]["amounts_right"] == s["ingredients"]["truth"] - 1


def test_unrelated_question_naming_the_ingredient_is_a_false_alarm(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    r["questions"] = [q for q in r["questions"] if q["about"] != ing(r, "tea leaves")["id"]]
    r["questions"].append({"id": "q9", "text": "Should I use green tea?", "about": None, "fills": "note",
                           "reason": "unsaid", "answer": None, "state": "open"})
    s = score_case(r, None, c)
    l2 = label(s, "C01-L2")
    assert not l2["caught"] and l2["needs_judge"]       # unmatched question left -> maybe a paraphrase
    assert [q["id"] for q in s["questions"]["false_alarms"]] == ["q9"]


def test_invented_time_next_to_cue_misses_f(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    step = next(s for s in r["steps"] if s["cue"] and "rang" in s["cue"])
    step["text"] += " for 2 minutes"
    assert not label(score_case(r, None, c), "C01-L3")["caught"]


def test_cue_translated_needs_judge(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    step = next(s for s in r["steps"] if s["cue"] and "rang" in s["cue"])
    step["cue"] = "until the colour is deep"
    res = label(score_case(r, None, c), "C01-L3")
    assert not res["caught"] and res["needs_judge"]


def test_superseded_amount_left_in_a_step_misses_s(cases):
    c = cases["C03"]
    r = fake_recipe(c)
    next(s for s in r["steps"] if "water" in s["text"])["text"] += " (3 cups water)"
    assert not label(score_case(r, None, c), "C03-L2")["caught"]


def test_swapped_ingredient_still_listed_misses_s(cases):
    c = cases["C05"]
    r = fake_recipe(c)
    r["ingredients"].append({"id": "i99", "name": "oil", "amount": "1 tbsp", "optional": False,
                             "certain": True, "from_segments": [3]})
    assert not label(score_case(r, None, c), "C05-L2")["caught"]


def test_withdrawn_sugar_step_misses_c10_order_correction(cases):
    c = cases["C10"]
    r = fake_recipe(c)
    for s in r["steps"]:
        if s["order"] >= 3:
            s["order"] += 1
    r["steps"].insert(2, {"id": "s99", "order": 3, "text": "add sugar", "cue": None, "from_segments": [5],
                          "start_seconds": 30.59})
    assert not label(score_case(r, None, c), "C10-L4")["caught"]


def test_step_left_where_it_was_said_misses_o(cases):
    c = cases["C02"]
    r = fake_recipe(c)
    first = next(s for s in r["steps"] if s["order"] == 1)
    second = next(s for s in r["steps"] if s["order"] == 2)
    first["order"], second["order"] = 2, 1
    s = score_case(r, None, c)
    assert not label(s, "C02-L2")["caught"]
    assert s["order"]["discordant"] == 1


def test_any_question_on_clean_control_is_a_false_alarm(cases):
    c = cases["C11"]
    r = fake_recipe(c)
    r["questions"].append({"id": "q1", "text": "What heat should the pan be on?", "about": None, "fills": "note",
                           "reason": "unsaid", "answer": None, "state": "open"})
    s = score_case(r, None, c)
    assert len(s["questions"]["false_alarms"]) == 1
    assert aggregate([s])["false_alarms_clean_control"] == 1


def test_fixed_topic_question_is_not_a_false_alarm_elsewhere(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    r["questions"].append({"id": "q9", "text": "What size pan?", "about": None, "fills": "note",
                           "reason": "unsaid", "answer": None, "state": "open"})
    s = score_case(r, None, c)
    assert s["questions"]["false_alarms"] == [] and len(s["questions"]["fixed_topic"]) == 1


def test_tangent_in_notes_misses_drop(cases):
    c = cases["C02"]
    r = fake_recipe(c)
    r["notes"].append({"id": "n9", "text": "Dada ji loved this chai.", "from_segments": [1]})
    assert not label(score_case(r, None, c), "C02-L1")["caught"]


def test_tip_as_step_misses_move_to_notes(cases):
    c = cases["C06"]
    r = fake_recipe(c)
    r["notes"] = []
    r["steps"][0]["text"] += " Use ghee, not oil."
    assert not label(score_case(r, None, c), "C06-L2")["caught"]


def test_optional_item_only_in_notes_needs_judge(cases):
    c = cases["C02"]
    r = fake_recipe(c)
    tulsi = ing(r, "tulsi leaves")
    r["ingredients"].remove(tulsi)
    r["questions"] = [q for q in r["questions"] if q["about"] != tulsi["id"]]
    r["notes"].append({"id": "n9", "text": "Tulsi leaves are nice in winter.", "from_segments": [5]})
    res = label(score_case(r, None, c), "C02-L3")
    assert not res["caught"] and res["needs_judge"]


def test_riya_segment_used_is_reported(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    r["steps"][0]["from_segments"] = [1, 2]
    assert score_case(r, None, c)["riya_violations"] == ["s1"]


def test_failure_misses_everything(cases):
    c = cases["C10"]
    s = score_case(None, "model_output_invalid", c)
    assert s["failed"] and not any(r["caught"] for r in s["labels"])
    assert aggregate([s])["failures"] == 1
