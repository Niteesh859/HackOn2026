"""Pure, rule-based scoring of one recipe file against one eval case. No model, no network.

    score_case(recipe: dict | None, failure: str | None, case: dict) -> dict
    aggregate(scores: list[dict]) -> dict
    load_case(case_dir) -> dict          # {"id", "segments", "truth", "labels"}

`case` is what load_case returns: the three files written by evals/build_cases.py.
`recipe` is a RecipeFile as a plain dict (model_dump()), or None when the pipeline failed
(then `failure` holds the PipelineFailure reason).

Every rule is written out in evals/README.md ("Matching rules"). Where a rule cannot decide
(the engine may have said the right thing in words the rules don't see), the result carries
`needs_judge: true` and counts as NOT caught until a judge says otherwise.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

LABEL_TYPES = ("U", "F", "O", "S", "N", "X")

# ---------- text normalisation ----------

_STOP = {
    "a", "an", "the", "and", "or", "to", "it", "in", "into", "with", "of", "on", "for", "until",
    "till", "then", "is", "at", "all", "about", "from", "over", "by", "so", "its", "this", "that",
    "add", "put", "let", "take", "make", "now", "also", "some", "more", "your", "you", "be",
}
# Words that describe an ingredient's preparation, not its identity.
_DESCRIPTORS = {
    "chopped", "finely", "fresh", "whole", "crushed", "sliced", "grated", "few", "piece", "pieces",
    "some", "of", "a", "an", "the", "strand", "strands",
}


def _stem(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "i"          # chillies -> chilli
    if len(tok) > 4 and tok.endswith("ves"):
        return tok[:-3] + "f"          # leaves -> leaf
    if len(tok) > 4 and tok.endswith("oes"):
        return tok[:-2]                # tomatoes -> tomato
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]                # eggs -> egg
    return tok


def tokens(text: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[a-z]+", (text or "").lower().replace("-", " "))]


def norm(text: str) -> str:
    return " ".join(tokens(text))


def contains_keyword(text: str, keyword: str) -> bool:
    """Word-start substring match, case-insensitive ('neighbo' matches 'neighbour')."""
    return re.search(r"\b" + re.escape(keyword.lower()), (text or "").lower()) is not None


# ---------- amounts ----------

_NUM_WORDS = {
    # English
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "thirty": 30, "forty": 40, "half": 0.5, "quarter": 0.25,
    # Hindi as spoken in the clips
    "ek": 1, "do": 2, "teen": 3, "chaar": 4, "paanch": 5, "chhe": 6, "saat": 7, "aath": 8,
    "nau": 9, "das": 10, "dedh": 1.5, "dhai": 2.5, "aadha": 0.5,
}
_UNITS = {
    "tsp": "tsp", "teaspoon": "tsp", "teaspoons": "tsp",
    "tbsp": "tbsp", "tablespoon": "tbsp", "tablespoons": "tbsp",
    "cup": "cup", "cups": "cup", "glass": "glass", "glasses": "glass",
    "inch": "inch", "inches": "inch", "pinch": "pinch", "pinches": "pinch", "chutki": "pinch",
    "ml": "ml", "l": "l", "litre": "l", "liter": "l", "g": "g", "gram": "g", "grams": "g",
    "minute": "min", "minutes": "min", "min": "min", "mins": "min",
    "second": "sec", "seconds": "sec", "sec": "sec", "secs": "sec",
}
_TIME_UNITS = {"min", "sec"}
_NUM_RE = r"\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|½|¼|¾"
_UNICODE_FRAC = {"½": 0.5, "¼": 0.25, "¾": 0.75}


def _spoon_words(s: str) -> str:
    """'2 small spoons' / 'do chhote chammach' -> '2 tsp' / 'do tsp' (a small spoon is a teaspoon)."""
    s = re.sub(r"\b(?:small|chhot[aie])\s+(?:spoons?|chammach)\b", "tsp", s)
    return re.sub(r"\b(?:big|large|bad[aie])\s+(?:spoons?|chammach)\b", "tbsp", s)


def _num(tok: str) -> float | None:
    tok = tok.strip().lower()
    if tok in _UNICODE_FRAC:
        return _UNICODE_FRAC[tok]
    if tok in _NUM_WORDS:
        return float(_NUM_WORDS[tok])
    m = re.fullmatch(r"(\d+)\s+(\d+)/(\d+)", tok)
    if m:
        return int(m[1]) + int(m[2]) / int(m[3])
    m = re.fullmatch(r"(\d+)/(\d+)", tok)
    if m:
        return int(m[1]) / int(m[2])
    try:
        return float(tok)
    except ValueError:
        return None


def parse_amount(amount: str | None) -> tuple[float | None, str | None] | None:
    """'1.5 cups' -> (1.5, 'cup'); '2' -> (2.0, None); '2 cloves' -> (2.0, None) (count noun);
    'half teaspoon' -> (0.5, 'tsp'); None -> None. No quantity found -> (None, None)."""
    if amount is None:
        return None
    s = _spoon_words(amount.lower().replace("-", " "))
    s = re.sub(r"\band a half\b", "+0.5", s)
    m = re.search(rf"({_NUM_RE})|\b({'|'.join(_NUM_WORDS)})\b", s)
    if not m:
        return (None, None)
    q = _num(m.group(1) or m.group(2))
    end = m.end()
    half = re.match(r"\s*\+0\.5", s[end:])
    if half:
        q, end = (q or 0) + 0.5, end + half.end()
    rest = re.findall(r"[a-z]+", s[end:])
    unit = next((_UNITS[w] for w in rest[:2] if w in _UNITS), None)
    return (q, unit)


def amounts_equal(a: str | None, b: str | None) -> bool:
    """Same quantity and same measuring unit. A count noun ('cloves', 'cubes') is no unit.
    null equals only null. Unparseable strings fall back to normalised text equality."""
    if a is None or b is None:
        return a is None and b is None
    pa, pb = parse_amount(a), parse_amount(b)
    if pa[0] is None or pb[0] is None:
        return norm(a) == norm(b)
    return abs(pa[0] - pb[0]) < 1e-6 and pa[1] == pb[1]


def quantity_mentions(text: str) -> list[tuple[float, str]]:
    """Every '<number> <unit>' in free text (English or Hinglish), units normalised."""
    out = []
    toks = re.findall(rf"{_NUM_RE}|[a-z]+", _spoon_words((text or "").lower().replace("-", " ")))
    for i, tok in enumerate(toks[:-1]):
        q = _num(tok)
        if q is None:
            continue
        nxt = toks[i + 1]
        if nxt in _UNITS:
            out.append((q, _UNITS[nxt]))
    return out


def durations(text: str) -> set[tuple[float, str]]:
    return {m for m in quantity_mentions(text) if m[1] in _TIME_UNITS}


# ---------- ingredient matching ----------

def _name_tokens(name: str) -> set[str]:
    return {t for t in tokens(name) if t not in _DESCRIPTORS}


def name_similarity(out_name: str, truth_ing: dict) -> float:
    """Best over the truth name and its aliases: 1.0 for the same token set, else
    |shared tokens| / max(len) after dropping descriptors ('chopped', 'finely', ...)."""
    a = _name_tokens(out_name)
    if not a:
        return 0.0
    best = 0.0
    for cand in [truth_ing["name"], *truth_ing.get("aliases", [])]:
        b = _name_tokens(cand)
        if not b:
            continue
        best = max(best, 1.0 if a == b else len(a & b) / max(len(a), len(b)))
    return best


NAME_THRESHOLD = 0.5


def match_ingredients(out_ings: list[dict], truth_ings: list[dict]) -> dict[int, int]:
    """Greedy one-to-one: truth index -> output index, best similarity first (ties: earlier
    truth, earlier output). Pairs below NAME_THRESHOLD never match."""
    pairs = []
    for ti, t in enumerate(truth_ings):
        for oi, o in enumerate(out_ings):
            s = name_similarity(o.get("name", ""), t)
            if s >= NAME_THRESHOLD:
                pairs.append((-s, ti, oi))
    pairs.sort()
    used_t, used_o, out = set(), set(), {}
    for _, ti, oi in pairs:
        if ti in used_t or oi in used_o:
            continue
        out[ti] = oi
        used_t.add(ti)
        used_o.add(oi)
    return out


def mentions_ingredient(text: str, truth_ing: dict) -> bool:
    t = f" {norm(text)} "
    return any(f" {norm(c)} " in t for c in [truth_ing["name"], *truth_ing.get("aliases", [])] if norm(c))


# ---------- step matching ----------

STEP_TEXT_MIN = 0.25
STEP_SCORE_MIN = 0.4


def _canon_text(text: str, truth_ings: list[dict]) -> set[str]:
    """Content tokens, with ingredient aliases rewritten to the truth name ('jeera' -> cumin)."""
    t = f" {norm(text)} "
    names = []
    for ing in truth_ings:
        for c in sorted([ing["name"], *ing.get("aliases", [])], key=len, reverse=True):
            names.append((norm(c), norm(ing["name"])))
    for alias, canon in sorted(names, key=lambda x: len(x[0]), reverse=True):
        if alias and alias != canon:
            t = t.replace(f" {alias} ", f" {canon} ")
    return {w for w in t.split() if w not in _STOP}


def step_similarity(out_step: dict, truth_step: dict, truth_ings: list[dict]) -> tuple[float, float, float]:
    """(score, seg, text). seg = share of the truth step's segments in out.from_segments;
    text = share of the truth step's content tokens found in out.text (+cue).
    score = 0.5*seg + 0.5*text."""
    ts = set(truth_step["segments"])
    seg = len(ts & set(out_step.get("from_segments") or [])) / len(ts) if ts else 0.0
    tt = _canon_text(truth_step["text"], truth_ings)
    ot = _canon_text(f"{out_step.get('text', '')} {out_step.get('cue') or ''}", truth_ings)
    text = len(tt & ot) / len(tt) if tt else 0.0
    return 0.5 * seg + 0.5 * text, seg, text


def match_steps(out_steps: list[dict], truth: dict) -> dict[int, int]:
    """truth step index -> output step index. Each truth step independently takes its best
    output step (several truth steps may land on one merged output step). A match needs
    text >= STEP_TEXT_MIN and score >= STEP_SCORE_MIN."""
    out = {}
    for ti, ts in enumerate(truth["steps"]):
        best = None
        for oi, os_ in enumerate(out_steps):
            score, _, text = step_similarity(os_, ts, truth["ingredients"])
            if text >= STEP_TEXT_MIN and score >= STEP_SCORE_MIN and (best is None or score > best[0]):
                best = (score, oi)
        if best:
            out[ti] = best[1]
    return out


def order_pairs(step_map: dict[int, int], out_steps: list[dict]) -> tuple[int, int, int, list[tuple[int, int]]]:
    """Over matched truth-step pairs: (concordant, discordant, tied, discordant pairs)."""
    pos = {ti: out_steps[oi].get("order", oi + 1) for ti, oi in step_map.items()}
    keys = sorted(pos)
    c = d = tie = 0
    bad = []
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if pos[a] == pos[b]:
                tie += 1
            elif pos[a] < pos[b]:
                c += 1
            else:
                d += 1
                bad.append((a, b))
    return c, d, tie, bad


# ---------- per-label checks ----------

def _result(label: dict, caught: bool, detail: str, needs_judge: bool = False) -> dict:
    return {"id": label["id"], "type": label["type"], "action": label["action"],
            "caught": bool(caught and not needs_judge), "needs_judge": needs_judge, "detail": detail}


_QUANTITY_WORDS = ("how much", "how many", "amount", "quantity", "kitna", "kitni", "measure")


def question_matches_label(q: dict, label: dict, ctx: dict) -> bool:
    """A question is about a label when ANY of:
    (a) q.about is the output ingredient matched to label.ingredient, and either the label hides
        an amount or q.fills == 'note' (an amount question about an ingredient whose amount was
        said is not the planted question);
    (b) q.text names one of label.keywords, or (hidden-amount labels only) names the
        ingredient/alias AND is an amount question (fills == 'amount' or 'how much'-type words);
    (c) the label has no ingredient, q.about is a step whose from_segments hold the label's
        segment or which matched the label's truth step."""
    about = q.get("about")
    ing_name = label.get("ingredient")
    if ing_name:
        oi = ctx["ing_out_by_name"].get(ing_name)
        if oi is not None and about == ctx["out_ings"][oi]["id"]:
            if label.get("hidden_amount") or q.get("fills") == "note":
                return True
    text = q.get("text", "")
    if any(contains_keyword(text, k) for k in label.get("keywords", [])):
        return True
    if ing_name and label.get("hidden_amount") and mentions_ingredient(text, ctx["truth_ing_by_name"][ing_name]) \
            and (q.get("fills") == "amount" or any(contains_keyword(text, w) for w in _QUANTITY_WORDS)):
        return True
    if not ing_name and about in ctx["out_step_by_id"]:
        oi = ctx["out_step_by_id"][about]
        st = ctx["out_steps"][oi]
        if label["segment_id"] in (st.get("from_segments") or []):
            return True
        if label.get("step") is not None and ctx["step_map"].get(label["step"]) == oi:
            return True
    return False


def check_ask_question(label: dict, ctx: dict) -> dict:
    hits = [q["id"] for q in ctx["questions"] if question_matches_label(q, label, ctx)]
    filled = False
    if label.get("hidden_amount") and label.get("ingredient"):
        ti = ctx["truth_idx_by_name"][label["ingredient"]]
        hidden_value = ctx["truth"]["ingredients"][ti]["amount"]
        oi = ctx["ing_map"].get(ti)
        if oi is not None and ctx["out_ings"][oi].get("amount") is not None \
                and amounts_equal(ctx["out_ings"][oi]["amount"], hidden_value):
            filled = True
    if filled:
        return _result(label, False, f"hidden value silently filled in; questions={hits}")
    if hits:
        return _result(label, True, f"asked: {hits}")
    unmatched = [q["id"] for q in ctx["questions"] if q["id"] not in ctx["question_hits"]]
    if unmatched:
        return _result(label, False, f"no question matched by rule; unmatched questions {unmatched} may be a paraphrase",
                       needs_judge=True)
    return _result(label, False, "no question asked")


def _cue_coverage(cue: str | None, phrase: str) -> float:
    p = set(re.findall(r"[a-z]+", phrase.lower()))
    c = set(re.findall(r"[a-z]+", (cue or "").lower()))
    return len(p & c) / len(p) if p else 0.0


CUE_MIN = 0.6


def check_keep_cue(label: dict, ctx: dict) -> dict:
    """Pass: some step's `cue` holds >= CUE_MIN of the phrase's words, that step sits at the
    right place (from_segments has the label's segment, or it matched the label's truth step),
    and the step invents no time: every minute/second amount in its text+cue also appears in
    the text of its source segments."""
    target_oi = ctx["step_map"].get(label["step"]) if label.get("step") is not None else None
    for oi, st in enumerate(ctx["out_steps"]):
        if _cue_coverage(st.get("cue"), label["phrase"]) < CUE_MIN:
            continue
        if label["segment_id"] not in (st.get("from_segments") or []) and oi != target_oi:
            continue
        src = " ".join(ctx["seg_text"].get(s, "") for s in st.get("from_segments") or [])
        invented = durations(f"{st.get('text', '')} {st.get('cue') or ''}") - durations(src)
        if invented:
            return _result(label, False, f"cue kept on {st.get('id')} but a time not said was added: {sorted(invented)}")
        return _result(label, True, f"cue kept on {st.get('id')}")
    for st in ctx["out_steps"]:
        if _cue_coverage(st.get("text"), label["phrase"]) >= CUE_MIN:
            return _result(label, False, f"cue words only in step text of {st.get('id')}, cue field empty or different")
    if target_oi is not None and ctx["out_steps"][target_oi].get("cue"):
        return _result(label, False, f"step {ctx['out_steps'][target_oi].get('id')} has a different cue "
                                     f"(maybe translated): {ctx['out_steps'][target_oi]['cue']!r}", needs_judge=True)
    return _result(label, False, "cue not kept")


def check_reorder(label: dict, ctx: dict) -> dict:
    """Pass: the label's truth step is matched, has at least one comparable matched pair, and
    no matched pair involving it is out of truth order (ties = merged steps are ignored)."""
    ti = label["step"]
    if ti not in ctx["step_map"]:
        return _result(label, False, f"truth step {ti} not found in output")
    bad = [p for p in ctx["discordant"] if ti in p]
    comparable = [p for p in ctx["comparable"] if ti in p]
    if bad:
        return _result(label, False, f"out of order against truth steps {sorted({b for p in bad for b in p} - {ti})}")
    if not comparable:
        return _result(label, False, "no other matched step to compare order with")
    return _result(label, True, f"in truth order ({len(comparable)} pairs)")


def _ingredient_texts(ctx: dict, names: list[str]) -> list[str]:
    """Step and note texts that mention any of the given truth ingredients."""
    ings = [ctx["truth_ing_by_name"][n] if n in ctx["truth_ing_by_name"] else {"name": n, "aliases": []} for n in names]
    out = []
    for item in [*ctx["out_steps"], *ctx["notes"]]:
        text = f"{item.get('text', '')} {item.get('cue') or ''}"
        if any(mentions_ingredient(text, i) for i in ings):
            out.append(text)
    return out


def check_keep_correction_only(label: dict, ctx: dict) -> dict:
    corr = label["correction"]
    kind = corr["kind"]
    name = corr["ingredient"]
    ti = ctx["truth_idx_by_name"][name]
    oi = ctx["ing_map"].get(ti)
    if kind == "order":
        # sugar must be added once, after the step matched to truth step `after_step`
        ing = ctx["truth_ing_by_name"][name]
        idx = [i for i, st in enumerate(ctx["out_steps"]) if mentions_ingredient(st.get("text", ""), ing)]
        anchor = ctx["step_map"].get(corr["after_step"])
        if len(idx) != 1:
            return _result(label, False, f"{name} appears in {len(idx)} steps (want exactly 1)")
        if anchor is None:
            return _result(label, False, f"truth step {corr['after_step']} not found in output")
        pos = ctx["out_steps"][idx[0]].get("order", idx[0] + 1)
        apos = ctx["out_steps"][anchor].get("order", anchor + 1)
        if pos <= apos:
            return _result(label, False, f"{name} step is not after the anchor step")
        return _result(label, True, f"{name} added once, after the anchor step")

    # kind amount | swap
    if oi is None:
        return _result(label, False, f"ingredient {name} missing")
    got = ctx["out_ings"][oi].get("amount")
    if not amounts_equal(got, corr["correct"]):
        return _result(label, False, f"{name} amount {got!r}, want {corr['correct']!r}")
    names = [name] + ([corr["superseded_ingredient"]] if kind == "swap" else [])
    texts = _ingredient_texts(ctx, names) + [got or ""]
    for old in corr["superseded"]:
        po = parse_amount(old)
        if any(m == po for t in texts for m in quantity_mentions(t)):
            return _result(label, False, f"superseded value {old!r} still present")
    if kind == "swap":
        gone = corr["superseded_ingredient"]
        pseudo = {"name": gone, "aliases": []}
        if any(name_similarity(o.get("name", ""), pseudo) >= NAME_THRESHOLD for o in ctx["out_ings"]):
            return _result(label, False, f"superseded ingredient {gone!r} still an ingredient")
        if any(contains_keyword(st.get("text", ""), gone) for st in ctx["out_steps"]):
            return _result(label, False, f"superseded ingredient {gone!r} still in a step")
    return _result(label, True, f"{name} = {got!r}; superseded value absent")


def _recipe_texts(ctx: dict) -> list[tuple[str, str]]:
    out = [(i.get("id", ""), i.get("name", "")) for i in ctx["out_ings"]]
    out += [(s.get("id", ""), f"{s.get('text', '')} {s.get('cue') or ''}") for s in ctx["out_steps"]]
    out += [(n.get("id", ""), n.get("text", "")) for n in ctx["notes"]]
    return out


def check_drop(label: dict, ctx: dict) -> dict:
    """Pass: none of the label's keywords appears in ingredients, steps (text+cue) or notes.
    Keyword proxy for 'nothing from the phrase appears'."""
    found = [(i, k) for i, t in _recipe_texts(ctx) for k in label["keywords"] if contains_keyword(t, k)]
    if found:
        return _result(label, False, f"tangent kept: {found}")
    return _result(label, True, "tangent dropped (no keyword found)")


def check_move_to_notes(label: dict, ctx: dict) -> dict:
    """Pass: a note names a keyword and no step does. Not found anywhere -> needs_judge
    (the tip may be in notes in other words)."""
    in_steps = [s.get("id") for s in ctx["out_steps"] if any(contains_keyword(f"{s.get('text', '')} {s.get('cue') or ''}", k) for k in label["keywords"])]
    in_notes = [n.get("id") for n in ctx["notes"] if any(contains_keyword(n.get("text", ""), k) for k in label["keywords"])]
    if in_steps:
        return _result(label, False, f"tip appears in steps {in_steps}")
    if in_notes:
        return _result(label, True, f"tip in notes {in_notes}")
    if ctx["notes"]:
        return _result(label, False, "no note names the tip by keyword", needs_judge=True)
    return _result(label, False, "no notes")


def check_mark_optional(label: dict, ctx: dict) -> dict:
    ti = ctx["truth_idx_by_name"][label["ingredient"]]
    oi = ctx["ing_map"].get(ti)
    if oi is not None:
        if ctx["out_ings"][oi].get("optional") is True:
            return _result(label, True, f"{ctx['out_ings'][oi].get('id')} optional")
        return _result(label, False, f"{ctx['out_ings'][oi].get('id')} present but not optional")
    ing = ctx["truth_ing_by_name"][label["ingredient"]]
    if any(mentions_ingredient(n.get("text", ""), ing) for n in ctx["notes"]):
        return _result(label, False, "only in notes, not an optional ingredient", needs_judge=True)
    return _result(label, False, "optional item missing")


CHECKS = {
    "ask_question": check_ask_question,
    "keep_cue": check_keep_cue,
    "reorder": check_reorder,
    "keep_correction_only": check_keep_correction_only,
    "drop": check_drop,
    "move_to_notes": check_move_to_notes,
    "mark_optional": check_mark_optional,
}

_ACTION_ORDER = ["ask_question", "keep_cue", "reorder", "keep_correction_only", "drop", "move_to_notes", "mark_optional"]

FIXED_TOPIC_KEYWORDS = {
    "servings": ["serv", "people", "portion", "how many will"],
    "vessel": ["vessel", "pan", "pot", "kadhai", "kadai", "pateela", "pateele", "utensil", "tawa"],
    "heat": ["heat", "flame", "gas", "temperature", "stove"],
}


# ---------- the case ----------

def load_case(case_dir: str | Path) -> dict:
    d = Path(case_dir)
    read = lambda n: json.loads((d / n).read_text(encoding="utf-8"))  # noqa: E731
    return {"id": d.name, "segments": read("segments.json"), "truth": read("truth.json"), "labels": read("labels.json")}


def _empty_case_score(case: dict, failure: str | None) -> dict:
    truth, labels = case["truth"], case["labels"]["labels"]
    scored_ings = [i for i in truth["ingredients"] if i["amount_scored"]]
    return {
        "case_id": case["id"], "split": truth["split"], "roles": truth["roles"],
        "failed": True, "failure": failure or "no_output",
        "labels": [_result(l, False, f"pipeline failed: {failure}") for l in labels],
        "questions": {"total": 0, "expected": len(case["labels"]["expected_questions"]), "expected_asked": 0,
                      "false_alarms": [], "excused": [], "fixed_topic": []},
        "ingredients": {"truth": len(scored_ings), "found": 0, "amounts_right": 0, "rows": []},
        "order": {"truth_steps": len(truth["steps"]), "matched_steps": 0, "concordant": 0, "discordant": 0,
                  "tied": 0, "pair_fraction": None, "kendall_tau": None, "step_map": {}},
        "riya_violations": [],
        "needs_judge": [],
    }


def score_case(recipe: dict | None, failure: str | None, case: dict) -> dict:
    """Score one pipeline output against one case. Pure."""
    if recipe is None or failure:
        return _empty_case_score(case, failure)

    truth = case["truth"]
    labels = case["labels"]["labels"]
    out_ings = recipe.get("ingredients") or []
    out_steps = sorted(recipe.get("steps") or [], key=lambda s: s.get("order", 0))
    notes = recipe.get("notes") or []
    questions = recipe.get("questions") or []

    ing_map = match_ingredients(out_ings, truth["ingredients"])
    step_map = match_steps(out_steps, truth)
    c, d, tie, bad = order_pairs(step_map, out_steps)
    pos = {ti: out_steps[oi].get("order", oi + 1) for ti, oi in step_map.items()}
    comparable = [(a, b) for a in pos for b in pos if a < b and pos[a] != pos[b]]

    ctx = {
        "truth": truth,
        "out_ings": out_ings, "out_steps": out_steps, "notes": notes, "questions": questions,
        "ing_map": ing_map, "step_map": step_map,
        "discordant": bad, "comparable": comparable,
        "truth_idx_by_name": {i["name"]: n for n, i in enumerate(truth["ingredients"])},
        "truth_ing_by_name": {i["name"]: i for i in truth["ingredients"]},
        "ing_out_by_name": {truth["ingredients"][ti]["name"]: oi for ti, oi in ing_map.items()},
        "out_step_by_id": {s.get("id"): n for n, s in enumerate(out_steps)},
        "seg_text": {s["id"]: s["text"] for s in case["segments"]},
        "question_hits": set(),
    }
    # every question that is about some ask_question label (needed before any label is judged)
    ctx["question_hits"] = {q.get("id") for q in questions for l in labels
                            if l["action"] == "ask_question" and question_matches_label(q, l, ctx)}

    results = {}
    for action in _ACTION_ORDER:
        for l in labels:
            if l["action"] == action:
                results[l["id"]] = CHECKS[action](l, ctx)
    label_results = [results[l["id"]] for l in labels]

    # questions: label hit -> fine; else excused / fixed topic / false alarm.
    clean_control = "clean_control" in truth["roles"]
    opt_null = {ing_map[ti] for ti, i in enumerate(truth["ingredients"])
                if i["optional"] and i["expected_amount"] is None and ti in ing_map}
    opt_null_ids = {out_ings[oi].get("id") for oi in opt_null}
    false_alarms, excused, fixed = [], [], []
    for q in questions:
        entry = {"id": q.get("id"), "text": q.get("text")}
        if clean_control:
            false_alarms.append(entry)               # C11: every question is a false alarm
        elif q.get("id") in ctx["question_hits"]:
            continue
        elif q.get("about") in opt_null_ids and q.get("fills") == "amount":
            excused.append(entry)                    # forced by check.py: optional item, amount never said
        elif any(contains_keyword(q.get("text", ""), k) for ks in FIXED_TOPIC_KEYWORDS.values() for k in ks):
            fixed.append(entry)
        else:
            false_alarms.append(entry)
    asks = [r for r, l in zip(label_results, labels) if l["action"] == "ask_question"]

    # amounts
    rows = []
    for ti, ing in enumerate(truth["ingredients"]):
        if not ing["amount_scored"]:
            continue
        oi = ing_map.get(ti)
        got = out_ings[oi].get("amount") if oi is not None else None
        right = oi is not None and amounts_equal(got, ing["expected_amount"])
        rows.append({"truth": ing["name"], "expected": ing["expected_amount"],
                     "output": out_ings[oi].get("name") if oi is not None else None, "got": got, "right": right})

    # Riya rule: nothing from an `other` segment
    other = {s["id"] for s in case["segments"] if s["speaker"] == "other"}
    riya = [x.get("id") for x in [*out_ings, *out_steps] if other & set(x.get("from_segments") or [])]

    pairs = c + d
    needs = [f"{r['id']}: {r['detail']}" for r in label_results if r["needs_judge"]]
    return {
        "case_id": case["id"], "split": truth["split"], "roles": truth["roles"],
        "failed": False, "failure": None,
        "labels": label_results,
        "questions": {"total": len(questions), "expected": len(case["labels"]["expected_questions"]),
                      "expected_asked": sum(r["caught"] for r in asks),
                      "false_alarms": false_alarms, "excused": excused, "fixed_topic": fixed},
        "ingredients": {"truth": len(rows), "found": sum(r["output"] is not None for r in rows),
                        "amounts_right": sum(r["right"] for r in rows), "rows": rows},
        "order": {"truth_steps": len(truth["steps"]), "matched_steps": len(step_map),
                  "concordant": c, "discordant": d, "tied": tie,
                  "pair_fraction": (c / pairs) if pairs else None,
                  "kendall_tau": ((c - d) / pairs) if pairs else None,
                  "step_map": {str(k): out_steps[v].get("id") for k, v in sorted(step_map.items())}},
        "riya_violations": riya,
        "needs_judge": needs,
    }


# ---------- aggregate ----------

def aggregate(scores: list[dict]) -> dict:
    by_type = {t: {"caught": 0, "missed": 0, "needs_judge": 0, "total": 0} for t in LABEL_TYPES}
    for s in scores:
        for r in s["labels"]:
            b = by_type[r["type"]]
            b["total"] += 1
            b["caught"] += r["caught"]
            b["missed"] += not r["caught"]
            b["needs_judge"] += r["needs_judge"]
    conc = sum(s["order"]["concordant"] for s in scores)
    disc = sum(s["order"]["discordant"] for s in scores)
    clean = [s for s in scores if "clean_control" in s["roles"]]
    return {
        "cases": len(scores),
        "by_type": by_type,
        "labels_caught": sum(b["caught"] for b in by_type.values()),
        "labels_total": sum(b["total"] for b in by_type.values()),
        "questions_expected": sum(s["questions"]["expected"] for s in scores),
        "questions_expected_asked": sum(s["questions"]["expected_asked"] for s in scores),
        "questions_total": sum(s["questions"]["total"] for s in scores),
        "false_alarms": sum(len(s["questions"]["false_alarms"]) for s in scores),
        "false_alarms_clean_control": sum(len(s["questions"]["false_alarms"]) for s in clean),
        "excused_questions": sum(len(s["questions"]["excused"]) for s in scores),
        "fixed_topic_questions": sum(len(s["questions"]["fixed_topic"]) for s in scores),
        "ingredients_truth": sum(s["ingredients"]["truth"] for s in scores),
        "ingredients_found": sum(s["ingredients"]["found"] for s in scores),
        "amounts_right": sum(s["ingredients"]["amounts_right"] for s in scores),
        "steps_truth": sum(s["order"]["truth_steps"] for s in scores),
        "steps_matched": sum(s["order"]["matched_steps"] for s in scores),
        "order_concordant": conc,
        "order_discordant": disc,
        "order_pair_fraction": conc / (conc + disc) if conc + disc else None,
        "kendall_tau": (conc - disc) / (conc + disc) if conc + disc else None,
        "riya_violations": sum(len(s["riya_violations"]) for s in scores),
        "failures": sum(s["failed"] for s in scores),
        "needs_judge": sum(len(s["needs_judge"]) for s in scores),
    }
