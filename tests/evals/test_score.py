"""Scorer rules (evals/score.py). No model, no network. Uses evals/cases/ built from the
frozen dataset; each test mutates a perfect recipe (evals/fake.py) and checks one rule."""

import copy
from pathlib import Path

import pytest

from evals import build_cases
from evals.fake import fake_recipe
from evals.score import (
    CUE_MIN,
    _canon_text,
    _cue_coverage,
    _key,
    _names_fixed_topic,
    _num,
    _spoon_words,
    _stem,
    aggregate,
    amounts_equal,
    contains_keyword,
    durations,
    load_case,
    match_ingredients,
    match_steps,
    mentions_ingredient,
    name_similarity,
    norm,
    order_pairs,
    parse_amount,
    quantity_mentions,
    score_case,
    step_similarity,
    tokens,
    is_amount_question,
    keys,
    translit,
    says_optional,
    used_not_negated,
)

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
    r["questions"].append({"id": "q9", "text": "Should I use green tea?", "about": None, "answer": None})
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
    r["ingredients"].append({"id": "i99", "name": "oil", "amount": "1 tbsp", "note": None,
                             "from_segments": [3]})
    assert not label(score_case(r, None, c), "C05-L2")["caught"]


def test_withdrawn_sugar_step_misses_c10_order_correction(cases):
    c = cases["C10"]
    r = fake_recipe(c)
    r["steps"].insert(2, {"id": "s99", "text": "add sugar", "cue": None, "note": None, "from_segments": [5],
                          "start_seconds": 30.59})
    assert not label(score_case(r, None, c), "C10-L4")["caught"]


def test_step_left_where_it_was_said_misses_o(cases):
    c = cases["C02"]
    r = fake_recipe(c)
    r["steps"][0], r["steps"][1] = r["steps"][1], r["steps"][0]     # list position is the order
    s = score_case(r, None, c)
    assert not label(s, "C02-L2")["caught"]
    assert s["order"]["discordant"] == 1


def test_any_question_on_clean_control_is_a_false_alarm(cases):
    c = cases["C11"]
    r = fake_recipe(c)
    r["questions"].append({"id": "q1", "text": "What heat should the pan be on?", "about": None, "answer": None})
    s = score_case(r, None, c)
    assert len(s["questions"]["false_alarms"]) == 1
    assert aggregate([s])["false_alarms_clean_control"] == 1


def test_fixed_topic_question_is_not_a_false_alarm_elsewhere(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    r["questions"].append({"id": "q9", "text": "What size pan?", "about": None, "answer": None})
    s = score_case(r, None, c)
    assert s["questions"]["false_alarms"] == [] and len(s["questions"]["fixed_topic"]) == 1


def test_tangent_in_notes_misses_drop(cases):
    # drop = "nothing from the phrase appears in ingredients, steps or notes" (dataset README)
    c = cases["C02"]
    r = fake_recipe(c)
    r["notes"] = "Dada ji loved this chai."
    res = label(score_case(r, None, c), "C02-L1")
    assert not res["caught"] and "notes" in res["detail"]


@pytest.mark.parametrize("where", ["ingredient_note", "step_note"])
def test_tangent_in_an_ingredient_or_step_note_misses_drop(cases, where):
    c = cases["C02"]
    r = fake_recipe(c)
    item = r["ingredients"][0] if where == "ingredient_note" else r["steps"][0]
    item["note"] = "Dada ji loved this chai."
    assert not label(score_case(r, None, c), "C02-L1")["caught"]


def test_tip_as_step_misses_move_to_notes(cases):
    c = cases["C06"]
    r = fake_recipe(c)
    r["notes"] = None
    r["steps"][0]["text"] += " Use ghee, not oil."
    assert not label(score_case(r, None, c), "C06-L2")["caught"]


def test_optional_item_only_in_notes_passes_n(cases):
    # v2 (user, 2026-12-19): an optional extra placed in notes, and used in no step, is a pass
    c = cases["C02"]
    r = fake_recipe(c)
    tulsi = ing(r, "tulsi leaves")
    r["ingredients"].remove(tulsi)
    r["questions"] = [q for q in r["questions"] if q["about"] != tulsi["id"]]
    r["notes"] = "Tulsi leaves are nice in winter."
    res = label(score_case(r, None, c), "C02-L3")
    assert res["caught"] and not res["needs_judge"]


def test_optional_item_in_notes_but_also_used_in_a_step_misses_n(cases):
    c = cases["C02"]
    r = fake_recipe(c)
    tulsi = ing(r, "tulsi leaves")
    r["ingredients"].remove(tulsi)
    r["questions"] = [q for q in r["questions"] if q["about"] != tulsi["id"]]
    r["notes"] = "Tulsi leaves are nice in winter."
    r["steps"][0]["text"] += " Add the tulsi leaves."
    res = label(score_case(r, None, c), "C02-L3")
    assert not res["caught"] and not res["needs_judge"] and "steps" in res["detail"]


def test_optional_item_named_in_a_step_note_passes_n(cases):
    c = cases["C10"]
    r = fake_recipe(c)
    ing(r, "saffron")["note"] = None
    r["steps"][-1]["note"] = "A few saffron strands if you have them."
    assert label(score_case(r, None, c), "C10-L7")["caught"]


@pytest.mark.parametrize("note", ["Optional.", "optional, for colour", "Optionally add 2 strands.",
                                  "Use 2 strands (optional)."])
def test_ingredient_note_saying_optional_passes_n(cases, note):
    c = cases["C10"]
    r = fake_recipe(c)
    ing(r, "saffron")["note"] = note
    assert label(score_case(r, None, c), "C10-L7")["caught"]


def test_ingredient_note_in_other_words_needs_judge_n(cases):
    c = cases["C10"]
    r = fake_recipe(c)
    ing(r, "saffron")["note"] = "Only if you have it."
    res = label(score_case(r, None, c), "C10-L7")
    assert not res["caught"] and res["needs_judge"]


def test_own_ingredient_note_naming_the_item_is_not_notes_placement(cases):
    # the ingredient's own note naming it does not count as "placed in notes"
    c = cases["C10"]
    r = fake_recipe(c)
    ing(r, "saffron")["note"] = "Saffron strands, soaked."
    res = label(score_case(r, None, c), "C10-L7")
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


# ---------- text normalisation ----------

@pytest.mark.parametrize("tok,stem", [
    ("chillies", "chilli"), ("leaves", "leaf"), ("tomatoes", "tomato"), ("eggs", "egg"),
    ("glass", "glass"), ("gas", "gas"), ("", ""),
])
def test_stem(tok, stem):
    assert _stem(tok) == stem


def test_tokens_and_norm():
    assert tokens(None) == [] and norm("") == ""
    assert tokens("Full-Cream Milk, 2 cups!") == ["full", "cream", "milk", "cup"]
    # behaviour change: Devanagari used to be dropped ([]); it is now transliterated
    assert tokens("अदरक") == ["adrak"]
    assert tokens("जीरा crackle होने लगे") == ["jeeraa", "crackle", "hone", "lage"]


# ---------- Devanagari -> Roman and the phonetic key ----------

@pytest.mark.parametrize("dev,roman", [
    ("", ""), ("plain ASCII, 2 cups!", "plain ASCII, 2 cups!"),   # no Devanagari -> unchanged
    ("जी", "jee"), ("अच्छा", "achchhaa"), ("रंग", "rang"), ("जाएं", "jaaen"), ("दुःख", "duhkh"),
    ("\u091c\u093c\u0940\u0930\u093e", "zeeraa"),   # ज + combining nukta
    ("\u095b\u0940\u0930\u093e", "zeeraa"),           # precomposed ज़
    ("कढ़ाई", "kadhaaee"), ("छोड़ने", "chhodne"),
    ("फ़्राई", "fraaee"), ("ऊपर", "oopar"), ("तक", "tak"), ("न", "na"), ("गहरा", "gahraa"),
    ("अदरक", "adrak"), ("खुशबू", "khushboo"), ("दिखने", "dikhne"), ("चावल", "chaaval"),
    ("२ कप", "2 kap"), ("लगे।", "lage."), ("खिले-खिले", "khile-khile"),
    ("जीरा crackle होने लगे", "jeeraa crackle hone lage"), ("ि", "i"), ("्", ""),
])
def test_translit(dev, roman):
    assert translit(dev) == roman


def test_translit_none():
    assert translit(None) == ""


@pytest.mark.parametrize("a,b", [
    ("gehra", "gahraa"), ("achha", "achchhaa"), ("paani", "paanee"), ("jaye", "jaae"),
    ("jayein", "jaaen"), ("jayein", "jaye"), ("dikhen", "dikhe"), ("colour", "color"), ("doh", "do"),
    ("chawal", "chaaval"), ("halwa", "halvaa"), ("kadhai", "kadhaaee"), ("dhaniya", "dhania"),
    ("jeera", "zeera"), ("khushboo", "khushbu"), ("ghee", "ghee"), ("golden", "golden"),
])
def test_key_folds_spelling_variants(a, b):
    assert _key(a) == _key(b)


@pytest.mark.parametrize("a,b", [
    ("oil", "boil"), ("lemon", "lime"), ("gold", "golden"), ("na", "ne"), ("ka", "ke"),
    ("crackle", "crack"), ("edge", "egg"), ("tea", "to"),
])
def test_key_keeps_different_words_apart(a, b):
    assert _key(a) != _key(b)


def test_keys_same_words_in_both_scripts():
    assert keys("रंग अच्छा गहरा") == keys("rang achha gehra")
    assert keys(None) == []


def test_contains_keyword_is_word_start():
    assert contains_keyword("my neighbour said", "neighbo")
    assert contains_keyword("Aunty drinks it", "aunt")
    assert not contains_keyword("boil the water", "oil")
    assert not contains_keyword(None, "oil")
    assert contains_keyword("up at 5 am", "5 am")


# ---------- amounts ----------

def test_spoon_words():
    assert _spoon_words("2 small spoons") == "2 tsp"
    assert _spoon_words("do chhote chammach") == "do tsp"
    assert _spoon_words("ek bada chammach") == "ek tbsp"
    assert _spoon_words("2 spoons") == "2 spoons"          # size unknown: no unit


@pytest.mark.parametrize("tok,val", [
    ("½", 0.5), ("1½", 1.5), ("1 ½", 1.5), ("dedh", 1.5), ("do", 2.0), ("1 1/2", 1.5),
    ("1/4", 0.25), ("1.5", 1.5), (".5", 0.5), ("1/0", None), ("few", None),
])
def test_num(tok, val):
    assert _num(tok) == val


@pytest.mark.parametrize("text,parsed", [
    ("1.5 cups", (1.5, "cup")),
    ("2", (2.0, None)),
    ("4 cloves", (4.0, None)),
    ("1 inch piece", (1.0, "inch")),
    ("dedh cup", (1.5, "cup")),
    ("do chhote chammach", (2.0, "tsp")),
    ("2 and a half tsp", (2.5, "tsp")),
    ("1-1/2 cups", (1.5, "cup")),
    ("2-3 tsp", (2.0, "tsp")),               # range: first number
    ("1 tsp per chilla", (1.0, "tsp")),
    ("", (None, None)),
])
def test_parse_amount_cases(text, parsed):
    assert parse_amount(text) == parsed


def test_mixed_unicode_fraction_is_one_and_a_half():
    # regression: '1½' was read as 1 (the ½ was ignored)
    assert parse_amount("1½ cups") == (1.5, "cup")
    assert parse_amount("1 ½ cups") == (1.5, "cup")
    assert amounts_equal("1½ cups", "1.5 cups")


def test_a_half_is_half_not_one():
    # regression: the article 'a' was read as the number 1
    assert parse_amount("a half cup") == (0.5, "cup")
    assert parse_amount("a quarter teaspoon") == (0.25, "tsp")
    assert parse_amount("half a cup") == (0.5, "cup")


def test_a_few_is_no_quantity():
    # regression: 'a few' parsed as 1, so amounts_equal('a few', '1') was True
    assert parse_amount("a few") == (None, None)
    assert not amounts_equal("a few", "1")
    assert amounts_equal("a few", "a few")


def test_litres_and_kilos_are_units():
    # regression: '2 litres' and '1 kg' had no unit, so they equalled a bare '2' / '1'
    assert parse_amount("2 litres") == (2.0, "l")
    assert parse_amount("1 kg") == (1.0, "kg")
    assert not amounts_equal("1 kg", "1")


def test_leading_dot_decimal():
    # regression: '.5 cup' was read as 5 cups
    assert parse_amount(".5 cup") == (0.5, "cup")


def test_zero_denominator_does_not_crash():
    # regression: '1/0 cup' raised ZeroDivisionError inside the scorer
    assert parse_amount("1/0 cup") == (None, None)
    assert not amounts_equal("1/0 cup", "1 cup")
    assert quantity_mentions("1/0 cup") == []


def test_amounts_equal_unparseable_falls_back_to_text():
    assert amounts_equal("to taste", "To taste")
    assert not amounts_equal("to taste", "as needed")
    assert not amounts_equal("to taste", None)


def test_amount_without_quantity_never_equals_one_with_a_quantity():
    # regression: the text fallback dropped digits, so 'cups' == '2 cups' was True
    assert not amounts_equal("cups", "2 cups")
    assert not amounts_equal("2 cups", "cups")


def test_quantity_mentions():
    assert quantity_mentions(None) == []
    assert quantity_mentions("add 2 cups water and 1 tsp salt") == [(2.0, "cup"), (1.0, "tsp")]
    assert quantity_mentions("add 2 eggs") == []
    assert quantity_mentions("teen cup paani") == [(3.0, "cup")]
    assert quantity_mentions("do chammach") == []


def test_quantity_mentions_reads_and_a_half_and_mixed_fractions():
    # regression: 'one and a half cups' was read as 0.5 cup, '1½ cups' as 0.5 cup
    assert quantity_mentions("boil one and a half cups water") == [(1.5, "cup")]
    assert quantity_mentions("1½ cups water") == [(1.5, "cup")]


def test_durations():
    assert durations("boil about 2 minutes") == {(2.0, "min")}
    assert durations("do minute ubalne do") == {(2.0, "min")}
    assert durations("add 2 cups") == set()
    assert durations("") == set()


# ---------- ingredient matching ----------

BLACK_SALT = {"name": "black salt", "aliases": ["kala namak"]}
PLAIN_SALT = {"name": "plain salt", "aliases": ["salt", "namak"]}


def test_name_similarity():
    assert name_similarity("", BLACK_SALT) == 0.0
    assert name_similarity(None, BLACK_SALT) == 0.0
    assert name_similarity("kala namak", BLACK_SALT) == 1.0
    assert name_similarity("salt", BLACK_SALT) == 0.5
    assert name_similarity("finely chopped onions", {"name": "onion"}) == 1.0   # no aliases key
    assert name_similarity("chopped", {"name": "onion"}) == 0.0
    assert name_similarity("sugar", PLAIN_SALT) == 0.0


def test_match_ingredients_one_to_one_best_first():
    out = [{"name": "salt"}, {"name": "black salt"}]
    assert match_ingredients(out, [BLACK_SALT, PLAIN_SALT]) == {0: 1, 1: 0}


def test_match_ingredients_tie_goes_to_earlier_truth_and_duplicate_stays_unmatched():
    truth = [{"name": "sugar"}, {"name": "sugar syrup"}]
    assert match_ingredients([{"name": "sugar"}, {"name": "sugar"}], truth) == {0: 0, 1: 1}
    assert match_ingredients([{"name": "sugar"}], [{"name": "white sugar"}, {"name": "brown sugar"}]) == {0: 0}


def test_match_ingredients_empty_and_below_threshold():
    assert match_ingredients([], [BLACK_SALT]) == {}
    assert match_ingredients([{"name": "salt"}], []) == {}
    assert match_ingredients([{"name": "rock salt crystals"}], [BLACK_SALT]) == {}   # 1/3 < 0.5
    assert match_ingredients([{}], [BLACK_SALT]) == {}


def test_mentions_ingredient():
    sugar = {"name": "sugar", "aliases": ["cheeni", ""]}
    assert mentions_ingredient("add the cheeni now", sugar)
    assert mentions_ingredient("squeeze lemons", {"name": "lemon"})
    assert not mentions_ingredient("boil it", {"name": "oil"})
    assert not mentions_ingredient(None, sugar)


# ---------- step matching ----------

def test_canon_text_rewrites_aliases_and_drops_stop_words():
    ings = [{"name": "cumin", "aliases": ["jeera"]}, {"name": "tea leaves", "aliases": ["chai patti", "patti"]}]
    assert _canon_text("Add the jeera", ings) == {"cumin"}
    assert _canon_text("put chai patti", ings) == {"tea", "leaf"}
    assert _canon_text(None, []) == set()


def test_canon_text_drops_this_after_stemming():
    # regression: 'this' stems to 'thi' and slipped past the stop list
    assert _canon_text("stir this well", []) == {"stir", "well"}


def test_step_similarity():
    truth_step = {"text": "add tea leaves", "segments": [4, 6]}
    score, seg, text = step_similarity({"text": "add tea", "cue": None, "from_segments": [4]}, truth_step, [])
    assert (seg, text, score) == (0.5, 0.5, 0.5)
    assert step_similarity({"text": None}, truth_step, [])[:2] == (0.0, 0.0)
    assert step_similarity({"text": "", "cue": "tea leaves"}, truth_step, [])[2] == 1.0   # cue words count
    assert step_similarity({"text": "tea"}, {"text": "add", "segments": []}, []) == (0.0, 0.0, 0.0)


def test_match_steps_merged_step_takes_several_truth_steps():
    truth = {"ingredients": [], "steps": [
        {"text": "add milk", "segments": [7]}, {"text": "add sugar", "segments": [9]},
        {"text": "strain and serve", "segments": [9]}]}
    out = [{"text": "add milk and sugar", "from_segments": [7, 9]}, {"text": "strain, serve", "from_segments": [9]}]
    assert match_steps(out, truth) == {0: 0, 1: 0, 2: 1}


def test_match_steps_needs_words_not_only_segments():
    truth = {"ingredients": [], "steps": [{"text": "add milk", "segments": [7]}]}
    assert match_steps([{"text": "stir well", "from_segments": [7]}], truth) == {}
    assert match_steps([], truth) == {}
    assert match_steps([{"text": "add milk"}], {"ingredients": [], "steps": []}) == {}


def test_order_pairs_zero_and_one_step():
    assert order_pairs({}, []) == (0, 0, 0, [])
    assert order_pairs({0: 0}, [{}]) == (0, 0, 0, [])


def test_order_pairs_concordant_discordant_and_tie():
    steps = [{}, {}, {}]
    assert order_pairs({0: 0, 1: 1, 2: 2}, steps) == (3, 0, 0, [])
    assert order_pairs({0: 1, 1: 0}, steps) == (0, 1, 0, [(0, 1)])
    assert order_pairs({0: 0, 1: 0, 2: 1}, steps) == (2, 0, 1, [])     # 0 and 1 merged: tie


def test_order_pairs_uses_list_position():
    assert order_pairs({0: 1, 1: 0}, [{}, {}]) == (0, 1, 0, [(0, 1)])


def test_order_pairs_ignores_a_stray_v1_order_key():
    # v2 has no `order`; list position wins even if a stale key says otherwise
    assert order_pairs({0: 0, 1: 1}, [{"order": 2}, {"order": 1}]) == (1, 0, 0, [])


# ---------- per-label checks, through score_case on the real cases ----------

def test_cue_coverage():
    assert _cue_coverage(None, "do ubaal aane do") == 0.0
    assert _cue_coverage("do ubaal aane do", "Do ubaal aane do") == 1.0
    assert _cue_coverage("anything", "123") == 0.0


# Real pairs from the 2026-12-19 end-to-end samples: the pipeline keeps the cue in the
# transcript's script (Devanagari + English), the answer key is Roman. Regression: these were
# all 0 coverage (Devanagari dropped) and showed as "needs a look".
REAL_CUE_PAIRS = [
    ("रंग अच्छा गहरा ना हो जाए", "jab tak rang achha gehra na ho jaye"),
    ("दो उबाल आने दो", "do ubaal aane do"),
    ("जीरा crackle होने लगे", "jeera crackle hone lage"),
    ("जब तक पानी absorb ना हो जाए और चावल खिले-खिले ना दिखे",
     "jab tak paani absorb na ho jaye aur chawal khile khile na dikhen"),
    ("जब edges golden हो जाएं और ऊपर से गीला ना दिखे", "Jab edges golden ho jayein aur upar se geela na dikhe"),
    ("raw smell चली ना जाए और color golden ना हो जाए", "jab tak raw smell chali na jaye aur colour golden na ho jaye"),
    ("जब तक चीनी पूरी dissolve ना हो जाए", "jab tak cheeni poori dissolve na ho jaye"),
    ("color golden ना हो जाए और roasted खुशबू ना आने लगे",
     "Jab tak colour golden na ho jaye aur roasted khushboo na aane lage"),
    ("हलवा कढ़ाई के sides ना छोड़ने लगे और घी उभर ना दिखने लगे",
     "jab tak halwa kadhai ke sides na chhodne lage aur ghee upar na dikhne lage"),
    ("जब तक golden ना हो जाए और खुशबू ना आने लगे।", "jab tak golden na ho jaye aur khushboo na aane lage"),
]


@pytest.mark.parametrize("cue,phrase", REAL_CUE_PAIRS)
def test_cue_coverage_devanagari_cue_vs_roman_key(cue, phrase):
    assert _cue_coverage(cue, phrase) >= CUE_MIN


def test_cue_coverage_unrelated_devanagari_cue_stays_low():
    assert _cue_coverage("दो उबाल आने दो", "jab tak raw smell chali na jaye") < CUE_MIN
    assert _cue_coverage("रंग अच्छा गहरा ना हो जाए", "do ubaal aane do") < CUE_MIN


def test_keep_cue_catches_a_devanagari_cue(cases):
    # C01-L3 regression: the cue kept in Devanagari was "needs judge (maybe translated)"
    c = cases["C01"]
    r = fake_recipe(c)
    lab = next(l for l in c["labels"]["labels"] if l["id"] == "C01-L3")
    st = next(s for s in r["steps"] if lab["segment_id"] in (s.get("from_segments") or []))
    st["cue"] = "रंग अच्छा गहरा ना हो जाए"
    res = label(score_case(r, None, c), "C01-L3")
    assert res["caught"] and not res["needs_judge"]


def test_devanagari_text_matches_roman_names_and_aliases():
    sugar = {"name": "sugar", "aliases": ["cheeni"]}
    cumin = {"name": "cumin", "aliases": ["jeera"]}
    assert mentions_ingredient("चीनी डालो", sugar)
    assert not mentions_ingredient("boil", {"name": "oil"})
    assert name_similarity("जीरा", cumin) == 1.0
    assert _canon_text("जीरा डालो", [cumin]) == {"cumin", "daalo"}


def test_devanagari_in_keyword_negation_and_amounts():
    assert contains_keyword("पड़ोसन ने कहा", "padosan")
    assert not contains_keyword("boil the water", "oil")
    assert not used_not_negated("add butter, oil नहीं", "oil")
    assert parse_amount("२ कप") == (2.0, None) and parse_amount("दो") == (2.0, None)


def test_hidden_amount_filled_with_another_value_is_still_asked(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    ing(r, "ginger")["amount"] = "2 inch piece"        # wrong value, not the hidden one
    assert label(score_case(r, None, c), "C01-L1")["caught"]


def test_no_questions_at_all_misses_without_judge(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    r["questions"] = []
    res = label(score_case(r, None, c), "C01-L1")
    assert not res["caught"] and not res["needs_judge"]


def test_amount_question_on_a_said_amount_is_not_the_x_question(cases):
    c = cases["C03"]
    r = fake_recipe(c)
    rice = ing(r, "basmati rice")
    r["questions"] = [{"id": "q1", "text": "How much rice?", "about": rice["id"], "answer": None}]
    s = score_case(r, None, c)
    assert not label(s, "C03-L1")["caught"]
    assert [q["id"] for q in s["questions"]["false_alarms"]] == ["q1"]


def test_excused_question_does_not_make_a_missed_label_need_judge(cases):
    # regression: the forced tulsi amount question counted as a possible paraphrase of the sugar question
    c = cases["C02"]
    r = fake_recipe(c)
    sugar = ing(r, "sugar")
    r["questions"] = [q for q in r["questions"] if q["about"] != sugar["id"]]
    s = score_case(r, None, c)
    res = label(s, "C02-L4")
    assert not res["caught"] and not res["needs_judge"]
    assert len(s["questions"]["excused"]) == 1 and s["questions"]["false_alarms"] == []


def test_non_amount_question_about_a_said_amount_ingredient_is_the_x_question(cases):
    # v2 has no fills: "Do you soak the rice?" about rice (amount said) is the planted question
    c = cases["C03"]
    r = fake_recipe(c)
    rice = ing(r, "basmati rice")
    r["questions"] = [{"id": "q1", "text": "Should the rice be rinsed first?", "about": rice["id"], "answer": None}]
    s = score_case(r, None, c)
    assert label(s, "C03-L1")["caught"] and s["questions"]["false_alarms"] == []


def test_hidden_amount_question_by_text_with_null_amount_about(cases):
    # (b): names the ingredient; amount question because `about` is a null-amount ingredient
    c = cases["C01"]
    r = fake_recipe(c)
    ginger = ing(r, "ginger")
    r["questions"] = [q for q in r["questions"] if q["about"] != ginger["id"]]
    r["questions"].append({"id": "q9", "text": "Ginger?", "about": None, "answer": None})
    assert not label(score_case(r, None, c), "C01-L1")["caught"]      # no amount words, about None
    r["questions"][-1]["text"] = "Kitna ginger?"
    assert label(score_case(r, None, c), "C01-L1")["caught"]


def test_excused_question_needs_null_amount_and_optional(cases):
    c = cases["C02"]
    r = fake_recipe(c)
    tulsi = ing(r, "tulsi leaves")
    q = next(q for q in r["questions"] if q["about"] == tulsi["id"])
    q["text"] = "Fresh or dried tulsi?"                     # any question about it, not only "how much"
    assert len(score_case(r, None, c)["questions"]["excused"]) == 1
    tulsi["amount"] = "4 leaves"                            # amount given: not forced, so a false alarm
    s = score_case(r, None, c)
    assert s["questions"]["excused"] == [] and [x["id"] for x in s["questions"]["false_alarms"]] == [q["id"]]


def test_excused_by_optional_note_on_an_ingredient(cases):
    # an output ingredient the engine marked "Optional" with a null amount: its forced question is excused
    c = cases["C01"]
    r = fake_recipe(c)
    r["ingredients"].append({"id": "i99", "name": "tulsi", "amount": None, "note": "Optional.", "from_segments": [1]})
    r["questions"].append({"id": "q99", "text": "How much tulsi?", "about": "i99", "answer": None})
    s = score_case(r, None, c)
    assert [x["id"] for x in s["questions"]["excused"]] == ["q99"] and s["questions"]["false_alarms"] == []
    r["ingredients"][-1]["note"] = None                     # not optional, not in truth -> false alarm
    s = score_case(r, None, c)
    assert s["questions"]["excused"] == [] and [x["id"] for x in s["questions"]["false_alarms"]] == ["q99"]


def test_excused_truth_optional_item_without_optional_note(cases):
    # kept from v1: tulsi (truth optional, never-said amount) unmarked -> its question still excused
    c = cases["C02"]
    r = fake_recipe(c)
    ing(r, "tulsi leaves")["note"] = None
    s = score_case(r, None, c)
    assert len(s["questions"]["excused"]) == 1 and s["questions"]["false_alarms"] == []
    assert not label(s, "C02-L3")["caught"]                # but mark_optional is missed


def test_cue_with_time_said_in_its_segment_is_kept(cases):
    c = cases["C05"]   # segment 5 says "thirty second"; segment 1 says no such time
    r = fake_recipe(c)
    step = next(s for s in r["steps"] if s["cue"])
    step["text"] += ", then 30 seconds"
    assert label(score_case(r, None, c), "C05-L3")["caught"]
    step["text"] += ", then 3 minutes"
    assert not label(score_case(r, None, c), "C05-L3")["caught"]


def test_cue_on_a_step_at_the_wrong_place_misses_f(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    cue_step = next(s for s in r["steps"] if s["cue"] and "rang" in s["cue"])
    first = r["steps"][0]
    first["cue"], cue_step["cue"] = cue_step["cue"], None
    assert not label(score_case(r, None, c), "C01-L3")["caught"]


def test_cue_words_only_in_step_text_misses_f(cases):
    c = cases["C01"]
    r = fake_recipe(c)
    cue_step = next(s for s in r["steps"] if s["cue"] and "rang" in s["cue"])
    cue_step["text"], cue_step["cue"] = cue_step["cue"], None
    res = label(score_case(r, None, c), "C01-L3")
    assert not res["caught"] and not res["needs_judge"]


def test_reorder_with_truth_step_missing_or_alone_misses_o(cases):
    c = cases["C02"]
    r = fake_recipe(c)
    r["steps"] = r["steps"][1:]
    assert not label(score_case(r, None, c), "C02-L2")["caught"]
    r = fake_recipe(c)
    r["steps"] = r["steps"][:1]
    res = label(score_case(r, None, c), "C02-L2")
    assert not res["caught"] and "compare" in res["detail"]


def test_wrong_corrected_amount_misses_s(cases):
    c = cases["C03"]
    r = fake_recipe(c)
    ing(r, "water")["amount"] = "3 cups"
    assert not label(score_case(r, None, c), "C03-L2")["caught"]
    r["ingredients"] = [i for i in r["ingredients"] if i["name"] != "water"]
    assert "missing" in label(score_case(r, None, c), "C03-L2")["detail"]


def test_corrected_amount_written_in_words_passes_s(cases):
    c = cases["C03"]
    r = fake_recipe(c)
    ing(r, "water")["amount"] = "two cups"
    assert label(score_case(r, None, c), "C03-L2")["caught"]


def test_swapped_ingredient_left_in_a_step_misses_s(cases):
    c = cases["C05"]
    r = fake_recipe(c)
    next(s for s in r["steps"] if "butter" in s["text"])["text"] += " or oil"
    res = label(score_case(r, None, c), "C05-L2")
    assert not res["caught"] and "step" in res["detail"]


def test_order_correction_needs_exactly_one_sugar_step(cases):
    c = cases["C10"]
    r = fake_recipe(c)
    r["steps"] = [s for s in r["steps"] if "sugar" not in s["text"]]
    assert "0 steps" in label(score_case(r, None, c), "C10-L4")["detail"]


def test_order_correction_sugar_step_before_anchor_misses(cases):
    c = cases["C10"]
    r = fake_recipe(c)
    sugar = next(s for s in r["steps"] if "sugar" in s["text"])
    r["steps"].remove(sugar)
    r["steps"].insert(0, sugar)                       # moved to the front of the list
    res = label(score_case(r, None, c), "C10-L4")
    assert not res["caught"] and "not after" in res["detail"]


def test_order_correction_without_anchor_step_misses(cases):
    c = cases["C10"]
    r = fake_recipe(c)
    r["steps"] = [s for s in r["steps"] if "hot water" not in s["text"]]
    assert "not found" in label(score_case(r, None, c), "C10-L4")["detail"]


@pytest.mark.parametrize("text", [
    "Heat a pan and add 1 teaspoon butter, not oil.",          # exactly the C05 real-run step
    "Heat a pan and add 1 teaspoon butter instead of oil.",
    "Heat a pan with 1 teaspoon butter; no oil.",
    "Heat 1 teaspoon butter in a pan, without any oil.",
    "Heat 1 teaspoon butter rather than oil.",
    "Heat 1 teaspoon butter, oil nahi.",
])
def test_superseded_ingredient_only_under_a_negation_passes_s(cases, text):
    # regression (first real run, C05): "not oil" failed the swap because "oil" appeared
    c = cases["C05"]
    r = fake_recipe(c)
    next(s for s in r["steps"] if "butter" in s["text"])["text"] = text
    res = label(score_case(r, None, c), "C05-L2")
    assert res["caught"], res["detail"]


@pytest.mark.parametrize("text", [
    "Heat a pan and add 1 tbsp oil.",
    "Heat 1 teaspoon butter, not ghee, then add oil.",
    "Not butter: heat the oil.",
])
def test_superseded_ingredient_actually_used_misses_s(cases, text):
    c = cases["C05"]
    r = fake_recipe(c)
    next(s for s in r["steps"] if "butter" in s["text"])["text"] = text
    res = label(score_case(r, None, c), "C05-L2")
    assert not res["caught"]


def test_used_not_negated():
    assert not used_not_negated(None, "oil") and not used_not_negated("", "oil")
    assert used_not_negated("add 1 tbsp oil", "oil")
    assert not used_not_negated("add 1 teaspoon butter, not oil.", "oil")
    assert not used_not_negated("butter instead of oil", "oil")
    assert not used_not_negated("no oils at all", "oil")            # prefix match, negated
    assert not used_not_negated("oil nahi, butter", "oil")
    assert used_not_negated("not oil at first, then add oil", "oil")  # second use counts
    assert not used_not_negated("boil the milk", "oil")


def test_tangent_in_a_cue_misses_drop(cases):
    c = cases["C02"]
    r = fake_recipe(c)
    r["steps"][0]["cue"] = "like dada ji liked it"
    assert not label(score_case(r, None, c), "C02-L1")["caught"]


@pytest.mark.parametrize("where", ["step_note", "ingredient_note"])
def test_tip_in_a_step_or_ingredient_note_passes_move_to_notes(cases, where):
    c = cases["C04"]
    r = fake_recipe(c)
    r["notes"] = None
    item = r["steps"][-1] if where == "step_note" else r["ingredients"][0]
    item["note"] = "Mix gently so the boondi does not break."
    res = label(score_case(r, None, c), "C04-L3")
    assert res["caught"] and item["id"] in res["detail"]


def test_tip_in_a_note_in_other_words_needs_judge(cases):
    c = cases["C04"]
    r = fake_recipe(c)
    r["notes"] = "Be gentle when mixing."
    res = label(score_case(r, None, c), "C04-L3")
    assert not res["caught"] and res["needs_judge"]


def test_tip_in_step_and_note_misses_move_to_notes(cases):
    c = cases["C06"]
    r = fake_recipe(c)
    r["steps"][0]["cue"] = "ghee, not oil"
    assert not label(score_case(r, None, c), "C06-L2")["caught"]


def test_no_notes_at_all_misses_move_to_notes_without_judge(cases):
    c = cases["C04"]
    r = fake_recipe(c)
    r["notes"] = None
    res = label(score_case(r, None, c), "C04-L3")
    assert not res["caught"] and not res["needs_judge"]


def test_optional_item_not_marked_or_missing_misses_n(cases):
    c = cases["C10"]
    r = fake_recipe(c)
    ing(r, "saffron")["note"] = None
    res = label(score_case(r, None, c), "C10-L7")
    assert not res["caught"] and not res["needs_judge"] and "not marked optional" in res["detail"]
    r["ingredients"] = [i for i in r["ingredients"] if i["name"] != "saffron"]
    res = label(score_case(r, None, c), "C10-L7")
    assert not res["caught"] and not res["needs_judge"]


# ---------- questions ----------

def test_is_amount_question():
    ctx = {"null_amount_ids": {"i2"}}
    assert is_amount_question({"about": "i2", "text": "Fresh or dried?"}, ctx)
    assert is_amount_question({"about": "i1", "text": "How much rice?"}, ctx)
    assert not is_amount_question({"about": "i1", "text": "Do you soak the rice?"}, ctx)
    assert is_amount_question({"about": "s1", "text": "Kitna paani?"}, ctx)
    assert not is_amount_question({"about": None}, ctx)


def test_says_optional():
    assert not says_optional(None) and not says_optional("")
    assert says_optional("Optional, for winter.") and says_optional("optionally")
    assert not says_optional("nonoptional") and not says_optional("if you like")

def test_fixed_topic_keywords():
    assert _names_fixed_topic("What size pan?")
    assert _names_fixed_topic("How many servings?")
    assert _names_fixed_topic("Which pots?")
    assert not _names_fixed_topic("How much paneer?")
    assert not _names_fixed_topic("Peel the potato?")
    assert not _names_fixed_topic(None)


def test_question_naming_paneer_or_pani_is_a_false_alarm_not_fixed_topic(cases):
    # regression: 'pan' matched 'paneer'/'pani' by word start, hiding a false alarm as fixed topic
    c = cases["C03"]
    r = fake_recipe(c)
    r["questions"].append({"id": "q9", "text": "Should I add more pani?", "about": None, "answer": None})
    s = score_case(r, None, c)
    assert [q["id"] for q in s["questions"]["false_alarms"]] == ["q9"] and s["questions"]["fixed_topic"] == []


def test_clean_control_perfect_run_has_no_questions(cases):
    c = cases["C11"]
    s = score_case(fake_recipe(c), None, c)
    assert s["labels"] == [] and s["questions"]["total"] == 0 and s["questions"]["false_alarms"] == []


# ---------- score_case, load_case, aggregate ----------

def test_load_case_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_case(tmp_path)


def test_empty_recipe_scores_without_crashing(cases):
    c = cases["C10"]
    s = score_case({}, None, c)
    assert not s["failed"] and s["ingredients"]["found"] == 0 and s["order"]["matched_steps"] == 0
    assert s["order"]["pair_fraction"] is None and s["order"]["kendall_tau"] is None
    assert label(s, "C10-L1")["caught"]          # drop is a keyword proxy: nothing kept passes


def test_recipe_with_failure_counts_as_failed(cases):
    c = cases["C01"]
    s = score_case(fake_recipe(c), "pipeline_timeout", c)
    assert s["failed"] and s["failure"] == "pipeline_timeout"


def test_none_recipe_without_reason_is_no_output(cases):
    c = cases["C01"]
    s = score_case(None, None, c)
    assert s["failure"] == "no_output" and s["labels"][0]["detail"] == "pipeline failed: no_output"
    assert s["ingredients"]["truth"] == 6 and s["questions"]["expected"] == 2


def test_list_position_is_the_step_order(cases):
    # v2: no `order` field, so a reversed list is a fully reversed recipe
    c = cases["C01"]
    r = fake_recipe(c)
    r["steps"].reverse()
    s = score_case(r, None, c)
    assert s["order"]["concordant"] == 0 and s["order"]["kendall_tau"] == -1.0


def test_v1_shaped_notes_list_is_still_read(cases):
    # tolerance: a v1 file (notes = list of {id, text}) is read as one notes text, not a crash
    c = cases["C04"]
    r = fake_recipe(c)
    r["notes"] = [{"id": "n1", "text": r["notes"]}]
    assert label(score_case(r, None, c), "C04-L3")["caught"]


def test_optional_unscored_ingredient_is_left_out_of_amounts(cases):
    c = cases["C10"]
    s = score_case(fake_recipe(c), None, c)
    assert "saffron" not in [row["truth"] for row in s["ingredients"]["rows"]]


def test_aggregate_empty_list():
    agg = aggregate([])
    assert agg["cases"] == 0 and agg["labels_total"] == 0 and agg["failures"] == 0
    assert agg["order_pair_fraction"] is None and agg["kendall_tau"] is None


def test_aggregate_counts_failed_case_in_denominators(cases):
    c = cases["C01"]
    agg = aggregate([score_case(None, "model_output_invalid", c), score_case(fake_recipe(c), None, c)])
    assert agg["labels_total"] == 8 and agg["labels_caught"] == 4
    assert agg["questions_expected"] == 4 and agg["questions_expected_asked"] == 2
    assert agg["ingredients_truth"] == 12 and agg["amounts_right"] == 6
