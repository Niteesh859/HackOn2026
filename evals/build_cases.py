"""Build evals/cases/<ID>/ from the frozen dataset (evals/dataset/release/v1/clips.jsonl).

    python -m evals.build_cases            # write evals/cases/
    python -m evals.build_cases --check    # exit 1 if evals/cases/ differs from a rebuild

Per case it writes three files:
- segments.json : the perfect transcript, one Segment per turn (ids 1.. in turn order;
                  Dadi -> "main", anyone else -> "other"; low_confidence_words = []).
- truth.json    : the clip's true recipe (dish, yield, ingredients, steps) plus split/roles,
                  enriched with harness annotations (see below).
- labels.json   : the planted problems, each with its segment id, plus expected_questions
                  and fixed_questions_excluded.

Harness annotations (ANNOTATIONS below) are written by hand for v1 and are NOT part of the
frozen dataset. The dataset gives truth ingredients as free strings ("water 1.5 cups") and
truth steps as English sentences with no turn ids, so the scorer needs:
- each truth ingredient split into name / amount (+ aliases for name matching),
- each truth step tied to the segment ids it was told (or implied) in,
- each label tied to what it is about (an ingredient, a truth step, keywords, or a
  correction spec).
If the dataset version changes, these must be rewritten; build fails loudly on a mismatch.

Deterministic: same input -> byte-identical files.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from agent.schema import Segment

ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "dataset" / "release" / "v1" / "clips.jsonl"
CASES = ROOT / "cases"
MAIN_SPEAKER = "Dadi"

# ---------- ingredient parsing ----------

# Truth items that do not follow "<name> <amount>[, <prep>]".
ITEM_OVERRIDES: dict[str, tuple[str, str | None, str | None]] = {
    "a few tulsi leaves": ("tulsi leaves", "a few", None),
    "2 strands of saffron": ("saffron", "2 strands", None),
    "soda in place of water": ("soda", None, "in place of water"),
}

# Aliases per canonical truth name: Hinglish words the speaker used and plain-English
# variants an engine may write. Matching is per case, so aliases only compete within a clip.
ALIASES: dict[str, list[str]] = {
    "water": ["paani", "pani"],
    "chilled water": ["water", "cold water", "thanda paani", "paani"],
    "ginger": ["adrak"],
    "green cardamom": ["cardamom", "elaichi", "cardamom pods"],
    "tea leaves": ["tea", "chai patti", "patti", "loose tea", "black tea"],
    "full-cream milk": ["milk", "doodh", "whole milk", "full cream milk"],
    "milk": ["doodh", "full cream milk", "whole milk"],
    "sugar": ["cheeni", "chini"],
    "tulsi leaves": ["tulsi", "holy basil", "basil"],
    "basmati rice": ["rice", "chawal", "basmati"],
    "ghee": ["clarified butter"],
    "cumin": ["jeera", "cumin seeds"],
    "bay leaf": ["tej patta"],
    "salt": ["namak"],
    "eggs": ["egg", "ande", "anda"],
    "finely chopped onion": ["onion", "pyaaz", "pyaz"],
    "chopped onion": ["onion", "pyaaz", "pyaz"],
    "chopped tomato": ["tomato", "tamatar"],
    "green chilli": ["hari mirch", "green chili", "chilli", "chili"],
    "black pepper": ["kali mirch", "pepper"],
    "chopped coriander": ["coriander", "hara dhaniya", "dhaniya", "cilantro", "coriander leaves"],
    "butter": ["makhan"],
    "asafoetida": ["hing"],
    "garlic": ["lehsun", "garlic cloves"],
    "dried red chillies": ["sookhi lal mirch", "dry red chilli", "red chillies", "whole red chillies", "lal mirch"],
    "red chilli powder": ["lal mirch powder", "chilli powder", "red chili powder", "chili powder"],
    "lemons": ["lemon", "nimbu", "lime"],
    "black salt": ["kala namak"],
    "roasted cumin powder": ["cumin powder", "jeera powder", "roasted jeera powder", "roasted cumin", "jeera"],
    "plain salt": ["salt", "namak", "normal salt", "table salt"],
    "mint leaves": ["mint", "pudina"],
    "ice": ["ice cubes"],
    "cumin powder": ["jeera powder", "roasted cumin powder"],
    "soda": ["soda water", "club soda"],
    "semolina": ["sooji", "suji", "rava"],
    "cardamom powder": ["elaichi powder", "cardamom"],
    "cashews": ["kaju", "cashew nuts"],
    "saffron": ["kesar"],
    "gram flour": ["besan", "chickpea flour"],
    "turmeric": ["haldi", "turmeric powder"],
    "carom seeds": ["ajwain", "carom"],
    "oil": ["cooking oil", "vegetable oil"],
}


def parse_item(item: str) -> tuple[str, str | None, str | None]:
    """'ginger 1 inch piece, crushed' -> ('ginger', '1 inch piece', 'crushed').

    Cases:
    - item in ITEM_OVERRIDES -> the override, as is
    - "<name> <amount>" -> (name, amount, None)
    - "<name> <amount>, <prep>" -> (name, amount, prep); only the first comma splits
    - amount starts at the first digit ("1/2 cup", "1.5 cups", "2 strands")
    - no digit and no override ("salt to taste") -> ValueError
    """
    if item in ITEM_OVERRIDES:
        return ITEM_OVERRIDES[item]
    m = re.match(r"^(?P<name>[^0-9]+?)\s+(?P<amount>[0-9][^,]*?)(?:,\s*(?P<prep>.+))?$", item)
    if not m:
        raise ValueError(f"cannot parse truth ingredient {item!r}; add it to ITEM_OVERRIDES")
    return m["name"].strip(), m["amount"].strip(), (m["prep"] or None)


# ---------- per-clip annotations (harness v1, hand-written) ----------
# steps: per truth step (in truth order), the turn numbers it was told or implied in.
# labels: per label id, what it is about. Keys used by evals/score.py:
#   ingredient     truth ingredient name the label is about (or None)
#   step           0-based index into truth.steps the label is about (or None)
#   keywords       substrings (word-start match) that identify the topic in free text
#   correction     keep_correction_only spec: kind amount | swap | order
#   hidden_amount  (ask_question) True when the hidden value is the ingredient's amount

ANNOTATIONS: dict[str, dict] = {
    "C01": {
        "steps": [[1, 3, 4], [4, 6], [7], [7], [9], [9], [9]],
        "labels": {
            "C01-L1": {"ingredient": "ginger", "hidden_amount": True},
            "C01-L2": {"ingredient": "tea leaves", "hidden_amount": True},
            "C01-L3": {"step": 2},
            "C01-L4": {"step": 5},
        },
    },
    "C02": {
        "steps": [[1, 3], [3], [5], [5], [7], [8], [8]],
        "labels": {
            "C02-L1": {"keywords": ["dada", "grandfather", "grandpa", "paanch baje", "5 am", "five in the morning"]},
            "C02-L2": {"step": 0},
            "C02-L3": {"ingredient": "tulsi leaves"},
            "C02-L4": {"ingredient": "sugar", "hidden_amount": True},
            "C02-L5": {"keywords": ["bua", "aunt", "diet", "bina cheeni"]},
        },
    },
    "C03": {
        "steps": [[3], [1], [3], [3], [5, 8], [6], [8], [8]],
        "labels": {
            "C03-L1": {"ingredient": "basmati rice", "hidden_amount": False, "step": 0, "keywords": ["soak"]},
            "C03-L2": {"correction": {"kind": "amount", "ingredient": "water", "correct": "2 cups", "superseded": ["3 cups"]}},
            "C03-L3": {"step": 4},
        },
    },
    "C04": {
        "steps": [[1], [2], [2], [2, 3], [3], [4], [4]],
        "labels": {
            "C04-L1": {"keywords": ["shaadi", "wedding", "halwai", "caterer", "mummy", "mother"]},
            "C04-L2": {"step": 2},
            "C04-L3": {"keywords": ["break", "broke", "toot", "overmix", "over-mix", "over mix", "mash"]},
            "C04-L4": {"step": 5},
        },
    },
    "C05": {
        "steps": [[1], [1, 2], [2], [3, 4], [4], [5], [5], [5]],
        "labels": {
            "C05-L1": {"ingredient": "salt", "hidden_amount": True},
            "C05-L2": {"correction": {"kind": "swap", "ingredient": "butter", "correct": "1 tsp",
                                      "superseded_ingredient": "oil", "superseded": ["1 tbsp"]}},
            "C05-L3": {"step": 5},
        },
    },
    "C06": {
        "steps": [[3], [5], [5], [7], [7], [1, 7], [7]],
        "labels": {
            "C06-L1": {"step": 5},
            "C06-L2": {"keywords": ["oil"]},
            "C06-L3": {"keywords": ["nani", "grandmother", "mohall", "neighbo", "homemade ghee", "ghar ka ghee"]},
            "C06-L4": {"step": 2},
        },
    },
    "C07": {
        "steps": [[6], [1], [1], [3], [4], [6], [8], [8]],
        "labels": {
            "C07-L1": {"correction": {"kind": "amount", "ingredient": "sugar", "correct": "3 tbsp", "superseded": ["4 tbsp"]}},
            "C07-L2": {"ingredient": "black salt", "hidden_amount": True},
            "C07-L3": {"ingredient": "roasted cumin powder", "hidden_amount": False, "step": 0,
                       "keywords": ["roast", "prepar", "grind", "ground"]},
        },
    },
    "C08": {
        "steps": [[2], [2], [4], [3], [4], [5]],
        "labels": {
            "C08-L1": {"keywords": ["station", "dilli", "delhi", "rupaye", "rupee", "vendor"]},
            "C08-L2": {"step": 3},
            "C08-L3": {"ingredient": "soda"},
            "C08-L4": {"ingredient": "chilled water", "hidden_amount": True, "step": 2, "keywords": ["water"]},
            "C08-L5": {"keywords": ["station", "sharma", "embarrass", "vendor"]},
        },
    },
    "C09": {
        "steps": [[1], [1], [1, 2], [3], [4], [5], [5], [5]],
        "labels": {
            "C09-L1": {"step": 2},
            "C09-L2": {"correction": {"kind": "amount", "ingredient": "sugar", "correct": "1/2 cup", "superseded": ["1 cup"]}},
            "C09-L3": {"step": 5},
        },
    },
    "C10": {
        "steps": [[5], [3], [3], [5], [7], [7], [8]],
        "labels": {
            "C10-L1": {"keywords": ["dada", "grandfather", "grandpa", "daant", "scold", "pooja", "puja"]},
            "C10-L2": {"ingredient": "ghee", "hidden_amount": True},
            "C10-L3": {"step": 2},
            "C10-L4": {"correction": {"kind": "order", "ingredient": "sugar", "after_step": 3}},
            "C10-L5": {"step": 0},
            "C10-L6": {"ingredient": "cardamom powder", "hidden_amount": True},
            "C10-L7": {"ingredient": "saffron"},
        },
    },
    "C11": {
        "steps": [[1], [3], [5], [5], [7], [7], [7], [7], [7]],
        "labels": {},
    },
    "C12": {
        "steps": [[5], [1], [3], [3], [3], [7], [7], [7], [7], [8], [8]],
        "labels": {
            "C12-L1": {"ingredient": "salt", "hidden_amount": True},
            "C12-L2": {"ingredient": "water", "hidden_amount": True, "step": 2, "keywords": ["water"]},
            "C12-L3": {"step": 0},
            "C12-L4": {"ingredient": "oil", "hidden_amount": True},
        },
    },
}

LABEL_KEYS = ("ingredient", "step", "keywords", "correction", "hidden_amount")
CORRECTION_KINDS = ("amount", "swap", "order")


def turn_number(turn: str) -> int:
    """'T3' -> 3.

    Cases:
    - "T<digits>" -> the number ("T01" -> 1)
    - anything else ("3", "t3", "T", "T3a", "") -> ValueError
    """
    m = re.fullmatch(r"T(\d+)", turn)
    if not m:
        raise ValueError(f"bad turn id {turn!r}")
    return int(m[1])


def build_case(clip: dict) -> dict[str, dict | list]:
    """One dataset clip -> {"segments.json": [...], "truth.json": {...}, "labels.json": {...}}.

    Cases:
    - clip id with no entry in ANNOTATIONS -> ValueError
    - turns not T1..Tn in order (gap, repeat, bad id) -> ValueError
    - turn n -> segment id n; Dadi -> "main", any other speaker -> "other"
    - solo clip (Dadi only: C04 C05 C08 C09) -> every segment "main", no "other"
    - zero turns -> [] segments (then any step annotation fails as non-main)
    - annotated label ids != dataset label ids (missing, extra or repeated) -> ValueError
    - clip with no labels (C11) -> labels [] and no expected questions
    - ingredient name without ALIASES entry -> ValueError; duplicate names -> ValueError
    - expected_amount null when: the amount is hidden by a label, no amount, or optional
      with a non-numeric amount ("a few"); else the truth amount
    - step annotation count != truth step count -> ValueError
    - step annotated with a non-main or unknown segment -> ValueError
    - ask_question labels count != expected_questions count -> ValueError; else paired in order
    - label annotation with an unknown key, unknown ingredient, step out of range,
      correction ingredient not in truth, unknown correction kind, or order correction
      with after_step out of range -> ValueError
    - label turn is an `other` turn or no turn at all -> ValueError
    """
    cid = clip["id"]
    ann = ANNOTATIONS.get(cid)
    if ann is None:
        raise ValueError(f"{cid}: no harness annotation; add it to ANNOTATIONS")

    # segments: turn n -> segment id n (turns are T1..Tn in order)
    segments = []
    for i, t in enumerate(clip["turns"], start=1):
        if turn_number(t["turn"]) != i:
            raise ValueError(f"{cid}: turns are not T1..Tn in order")
        seg = Segment(
            id=i,
            speaker="main" if t["speaker"] == MAIN_SPEAKER else "other",
            start=t["start_s"],
            end=t["end_s"],
            text=t["spoken_text"],
            low_confidence_words=[],
        )
        segments.append(seg.model_dump())
    main_ids = {s["id"] for s in segments if s["speaker"] == "main"}

    labels_in = clip["labels"]
    label_ann = ann["labels"]
    label_ids = [l["id"] for l in labels_in]
    if len(set(label_ids)) != len(label_ids):
        raise ValueError(f"{cid}: repeated label ids in dataset {label_ids}")
    if set(label_ann) != set(label_ids):
        raise ValueError(f"{cid}: annotated labels {sorted(label_ann)} != dataset labels")

    # hidden amounts -> those ingredients are expected to come back with amount null
    hidden = {a["ingredient"] for a in label_ann.values() if a.get("hidden_amount")}

    ingredients = []
    names = []
    for raw in clip["truth"]["ingredients"]:
        name, amount, prep = parse_item(raw["item"])
        if name not in ALIASES:
            raise ValueError(f"{cid}: no aliases for {name!r}; add it to ALIASES")
        names.append(name)
        optional = bool(raw["optional"])
        expected = None if (name in hidden or amount is None or optional and not re.match(r"\d", amount)) else amount
        ingredients.append({
            "item": raw["item"],
            "name": name,
            "aliases": ALIASES[name],
            "amount": amount,
            "prep": prep,
            "optional": optional,
            "expected_amount": expected,
            "amount_scored": not optional,
        })
    if len(set(names)) != len(names):
        raise ValueError(f"{cid}: duplicate truth ingredient names")

    if len(ann["steps"]) != len(clip["truth"]["steps"]):
        raise ValueError(f"{cid}: {len(ann['steps'])} step annotations for {len(clip['truth']['steps'])} truth steps")
    steps = []
    for i, (text, segs) in enumerate(zip(clip["truth"]["steps"], ann["steps"])):
        bad = [s for s in segs if s not in main_ids]
        if bad:
            raise ValueError(f"{cid}: truth step {i} annotated with non-main segments {bad}")
        steps.append({"index": i, "text": text, "segments": sorted(segs)})

    # ask_question labels pair with expected_questions in order
    asks = [l for l in labels_in if l["action"] == "ask_question"]
    eqs = clip["expected_questions"]
    if len(asks) != len(eqs):
        raise ValueError(f"{cid}: {len(asks)} ask_question labels but {len(eqs)} expected questions")
    eq_by_label = {l["id"]: q for l, q in zip(asks, eqs)}

    labels = []
    for l in labels_in:
        a = label_ann[l["id"]]
        extra = set(a) - set(LABEL_KEYS)
        if extra:
            raise ValueError(f"{l['id']}: unknown annotation keys {sorted(extra)}")
        if a.get("ingredient") is not None and a["ingredient"] not in names:
            raise ValueError(f"{l['id']}: ingredient {a['ingredient']!r} not in truth")
        if a.get("step") is not None and not 0 <= a["step"] < len(steps):
            raise ValueError(f"{l['id']}: step {a['step']} out of range")
        corr = a.get("correction")
        if corr and corr["ingredient"] not in names:
            raise ValueError(f"{l['id']}: correction ingredient {corr['ingredient']!r} not in truth")
        if corr and corr.get("kind") not in CORRECTION_KINDS:
            raise ValueError(f"{l['id']}: unknown correction kind {corr.get('kind')!r}")
        if corr and corr["kind"] == "order" and not 0 <= corr.get("after_step", -1) < len(steps):
            raise ValueError(f"{l['id']}: correction after_step {corr.get('after_step')} out of range")
        seg_id = turn_number(l["turn"])
        if seg_id not in main_ids:
            raise ValueError(f"{l['id']}: label turn is not a main-speaker turn")
        labels.append({
            "id": l["id"],
            "type": l["type"],
            "type_name": l.get("type_name"),
            "action": l["action"],
            "turn": l["turn"],
            "segment_id": seg_id,
            "phrase": l["phrase"],
            "hides": l["hides"],
            "expected_handling": l["expected_handling"],
            "expected_question": eq_by_label.get(l["id"]),
            "ingredient": a.get("ingredient"),
            "step": a.get("step"),
            "keywords": a.get("keywords", []),
            "correction": corr,
            "hidden_amount": bool(a.get("hidden_amount", False)),
        })

    truth = {
        "case_id": cid,
        "dataset_version": clip["version"],
        "split": clip["split"],
        "roles": clip["roles"],
        "title": clip["dish"],
        "dish": clip["dish"],
        "yield": clip["truth"]["yield"],
        "ingredients": ingredients,
        "steps": steps,
        "_annotations": "name/amount/aliases/expected_amount and step segments are harness annotations "
                        "from evals/build_cases.py, not part of the frozen dataset",
    }
    labels_doc = {
        "case_id": cid,
        "labels": labels,
        "expected_questions": eqs,
        "fixed_questions_excluded": clip["fixed_questions_excluded"],
    }
    return {"segments.json": segments, "truth.json": truth, "labels.json": labels_doc}


def dump(obj) -> str:
    """Stable JSON text: 2-space indent, UTF-8 kept (no \\u escapes), trailing newline."""
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def load_clips(path: Path = DATASET) -> list[dict]:
    """One dict per non-blank line of a JSONL file.

    Cases:
    - blank lines (incl. a trailing newline) -> skipped
    - a malformed line -> json.JSONDecodeError
    - missing file -> FileNotFoundError
    """
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_all(path: Path = DATASET) -> dict[str, dict[str, str]]:
    """case id -> file name -> file text.

    Cases:
    - dataset clip ids == ANNOTATIONS keys -> one entry per clip, in dataset order
    - a clip id twice in the dataset -> ValueError (would silently keep only one)
    - a clip missing from the dataset, or a clip with no annotation -> ValueError
    - any build_case error -> propagates
    """
    clips = load_clips(path)
    ids = [c["id"] for c in clips]
    if len(set(ids)) != len(ids):
        raise ValueError(f"dataset has repeated clip ids {sorted(ids)}")
    if set(ids) != set(ANNOTATIONS):
        raise ValueError(f"dataset clips {sorted(ids)} != annotated clips {sorted(ANNOTATIONS)}")
    return {c["id"]: {name: dump(obj) for name, obj in build_case(c).items()} for c in clips}


def _show(p: Path) -> str:
    """Repo-relative path when inside the repo, else the path as is."""
    try:
        return str(p.relative_to(ROOT.parent))
    except ValueError:
        return str(p)


def check_cases(built: dict[str, dict[str, str]], cases_dir: Path) -> list[str]:
    """Differences between `built` and the files under cases_dir; [] = up to date.

    Cases:
    - every file present and byte-identical -> []
    - cases_dir missing -> one "missing" per built file
    - a built file missing -> "missing <path>"
    - a file whose text differs (any byte) -> "differs <path>"
    - a folder in cases_dir that is not a built case -> "extra case folder <path>"
    - an extra file inside a case folder, or a stray non-folder file -> ignored by design
    """
    problems = []
    for cid, files in built.items():
        for name, text in files.items():
            p = cases_dir / cid / name
            if not p.exists():
                problems.append(f"missing {_show(p)}")
            elif p.read_text(encoding="utf-8") != text:
                problems.append(f"differs {_show(p)}")
    if cases_dir.exists():
        for d in sorted(cases_dir.iterdir()):
            if d.is_dir() and d.name not in built:
                problems.append(f"extra case folder {_show(d)}")
    return problems


def write_cases(built: dict[str, dict[str, str]], cases_dir: Path) -> None:
    """Write every built file under cases_dir/<ID>/, creating folders.

    Cases:
    - cases_dir or a case folder missing -> created
    - existing files -> overwritten; extra folders are left (`--check` reports them)
    """
    for cid, files in built.items():
        d = cases_dir / cid
        d.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (d / name).write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """CLI. Exit 0 on success; with --check, exit 1 when evals/cases/ is stale.

    Cases:
    - no flag -> write all cases, print a count, 0
    - --check, cases up to date -> prints "0 problem(s)", 0
    - --check, any missing / differing file or extra case folder -> prints each, 1
    - dataset or annotation error -> ValueError (nothing is written)
    - unknown flag -> argparse exits 2
    """
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="fail if evals/cases/ differs from a rebuild")
    args = ap.parse_args(argv)

    built = build_all()
    if args.check:
        problems = check_cases(built, CASES)
        for p in problems:
            print(p)
        print(f"{len(problems)} problem(s)")
        return 1 if problems else 0

    write_cases(built, CASES)
    print(f"wrote {len(built)} cases to {_show(CASES)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
