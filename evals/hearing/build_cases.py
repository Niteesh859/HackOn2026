"""Build evals/hearing/cases/<ID>.json (hearing-eval references) from the frozen dataset.

    python -m evals.hearing.build_cases            # write evals/hearing/cases/
    python -m evals.hearing.build_cases --check    # exit 1 if cases/ differs from a rebuild

Inputs (read-only):
- evals/dataset/release/v1/clips.jsonl : turns (spoken_text, speaker, times) and labels.
- evals/hearing/terms.json             : hand-curated critical terms per clip (NOT part of the
                                         frozen dataset; rewrite it if the dataset version changes).

One case file per clip:
    {"id", "split", "solo", "dataset_version", "duration_s",
     "turns":    [{"n", "speaker", "role", "start", "end", "text"}],     # text = spoken_text
     "terms":    [{"id", "category", "turn", "text", "variants"}],      # id = <clip>-t<k>
     "evidence": [{"label_id", "type", "turn", "phrase"}]}              # one per dataset label

Every term's text and every label phrase is checked to occur in its turn's spoken text
(lowercase, punctuation stripped, whole words); the build fails loudly otherwise.
Deterministic: same inputs -> byte-identical files.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATASET = ROOT.parent / "dataset" / "release" / "v1" / "clips.jsonl"
TERMS = ROOT / "terms.json"
CASES = ROOT / "cases"
MAIN_SPEAKER = "Dadi"
CATEGORIES = ("amount", "ingredient", "cue")
DONENESS_LABEL = "F"  # cue terms must sit inside an F label's phrase


def norm(text: str) -> str:
    """Lowercase, every non-alphanumeric character -> space, whitespace collapsed.

    Only for checking terms against the reference here; the scorer has its own normaliser.

    Cases:
    - "Chalo chalo, jaldi!" -> "chalo chalo jaldi"
    - "non-stop" -> "non stop"; "1.5 cup" -> "1 5 cup"
    - Devanagari letters and combining marks -> kept
    - "" or punctuation only -> ""
    """
    return " ".join(re.sub(r"[^\w\u0900-\u097F]|_", " ", text.lower()).split())


def contains(haystack: str, needle: str) -> bool:
    """Whole-word containment after norm(). Cases: empty needle -> False; "sa" in "thoda sa" -> True;
    "sa" in "saath" -> False."""
    n = norm(needle)
    return bool(n) and f" {n} " in f" {norm(haystack)} "


def turn_number(turn: str) -> int:
    """'T3' -> 3. Cases: "T<digits>" -> int; anything else -> ValueError."""
    m = re.fullmatch(r"T(\d+)", turn)
    if not m:
        raise ValueError(f"bad turn id {turn!r}")
    return int(m[1])


def _variants(text: str, extra: list[str], where: str) -> list[str]:
    """[text] + extra, first spelling kept per normalised form.

    Cases: extra repeats text (any case/punctuation) -> dropped; a variant that normalises to "" ->
    ValueError; extra not a list of strings -> ValueError.
    """
    if not isinstance(extra, list) or not all(isinstance(v, str) for v in extra):
        raise ValueError(f"{where}: variants must be a list of strings")
    out, seen = [], set()
    for v in [text, *extra]:
        n = norm(v)
        if not n:
            raise ValueError(f"{where}: empty variant {v!r}")
        if n not in seen:
            seen.add(n)
            out.append(v)
    return out


def build_case(clip: dict, terms: list[dict]) -> dict:
    """One dataset clip + its terms -> the case dict.

    Cases:
    - turns not T1..Tn in order -> ValueError
    - Dadi -> role "main", anyone else -> "other"; solo = only Dadi speaks
    - term with unknown keys, bad category, turn not in the clip, blank text -> ValueError
    - term text not in its turn's spoken text (normalised, whole words) -> ValueError naming it
    - cue term not inside an F label phrase of the same turn -> ValueError
    - same text twice in one turn -> ValueError
    - zero terms -> ValueError (every clip must have critical terms)
    - label phrase not in its turn's spoken text, or label turn unknown -> ValueError
    - clip with no labels (C11) -> evidence []
    """
    cid = clip["id"]
    turns = []
    for i, t in enumerate(clip["turns"], start=1):
        if turn_number(t["turn"]) != i:
            raise ValueError(f"{cid}: turns are not T1..Tn in order")
        turns.append({"n": i, "speaker": t["speaker"], "role": "main" if t["speaker"] == MAIN_SPEAKER else "other",
                      "start": t["start_s"], "end": t["end_s"], "text": t["spoken_text"]})
    text_of = {t["n"]: t["text"] for t in turns}

    evidence = []
    for l in clip["labels"]:
        n = turn_number(l["turn"])
        if n not in text_of:
            raise ValueError(f"{l['id']}: turn {l['turn']} not in {cid}")
        if not contains(text_of[n], l["phrase"]):
            raise ValueError(f"{l['id']}: phrase {l['phrase']!r} not in turn {n} spoken text")
        evidence.append({"label_id": l["id"], "type": l["type"], "turn": n, "phrase": l["phrase"]})
    cue_phrases = {}
    for e in evidence:
        if e["type"] == DONENESS_LABEL:
            cue_phrases.setdefault(e["turn"], []).append(e["phrase"])

    if not terms:
        raise ValueError(f"{cid}: no critical terms in terms.json")
    out_terms, seen = [], set()
    for k, term in enumerate(terms, start=1):
        tid = f"{cid}-t{k}"
        extra = set(term) - {"turn", "category", "text", "variants"}
        if extra:
            raise ValueError(f"{tid}: unknown keys {sorted(extra)}")
        if term.get("category") not in CATEGORIES:
            raise ValueError(f"{tid}: category {term.get('category')!r} not one of {CATEGORIES}")
        n, text = term.get("turn"), term.get("text")
        if not isinstance(n, int) or isinstance(n, bool) or n not in text_of:
            raise ValueError(f"{tid}: turn {n!r} not in {cid}")
        if not isinstance(text, str) or not norm(text):
            raise ValueError(f"{tid}: blank text")
        if not contains(text_of[n], text):
            raise ValueError(f"{tid}: {text!r} does not occur in turn {n} spoken text: {text_of[n]!r}")
        if term["category"] == "cue" and not any(contains(p, text) for p in cue_phrases.get(n, [])):
            raise ValueError(f"{tid}: cue {text!r} is not inside an F label phrase of turn {n}")
        if (n, norm(text)) in seen:
            raise ValueError(f"{tid}: {text!r} listed twice for turn {n}")
        seen.add((n, norm(text)))
        out_terms.append({"id": tid, "category": term["category"], "turn": n, "text": text,
                          "variants": _variants(text, term.get("variants", []), tid)})

    return {"id": cid, "split": clip["split"], "solo": all(t["role"] == "main" for t in turns),
            "dataset_version": clip["version"], "duration_s": clip["audio"]["duration_s"],
            "turns": turns, "terms": out_terms, "evidence": evidence}


def dump(obj) -> str:
    """Stable JSON text: 2-space indent, UTF-8 kept, trailing newline."""
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def load_clips(path: Path = DATASET) -> list[dict]:
    """One dict per non-blank JSONL line. Cases: missing file -> FileNotFoundError; bad line -> JSONDecodeError."""
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_terms(path: Path = TERMS) -> dict:
    """terms.json -> the parsed document. Cases: no "clips" object -> ValueError."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc.get("clips"), dict):
        raise ValueError(f"{path}: no 'clips' object")
    return doc


def build_all(dataset: Path = DATASET, terms_path: Path = TERMS) -> dict[str, str]:
    """clip id -> case file text, in dataset order.

    Cases:
    - a clip id repeated in the dataset -> ValueError
    - dataset clips != terms.json clips (missing or extra) -> ValueError
    - terms.json dataset_version != a clip's version -> ValueError
    - any build_case error -> propagates (nothing is written)
    """
    clips = load_clips(dataset)
    doc = load_terms(terms_path)
    ids = [c["id"] for c in clips]
    if len(set(ids)) != len(ids):
        raise ValueError(f"dataset has repeated clip ids {sorted(ids)}")
    if set(ids) != set(doc["clips"]):
        raise ValueError(f"dataset clips {sorted(ids)} != terms.json clips {sorted(doc['clips'])}")
    for c in clips:
        if c["version"] != doc.get("dataset_version"):
            raise ValueError(f"{c['id']}: dataset version {c['version']!r} != terms.json {doc.get('dataset_version')!r}")
    return {c["id"]: dump(build_case(c, doc["clips"][c["id"]])) for c in clips}


def check_cases(built: dict[str, str], cases_dir: Path) -> list[str]:
    """Differences between `built` and cases_dir; [] = up to date.

    Cases: file missing -> "missing"; text differs -> "differs"; a Cxx.json not built -> "extra";
    other files (README, .gitkeep) -> ignored.
    """
    problems = []
    for cid, text in built.items():
        p = cases_dir / f"{cid}.json"
        if not p.exists():
            problems.append(f"missing {p}")
        elif p.read_text(encoding="utf-8") != text:
            problems.append(f"differs {p}")
    if cases_dir.exists():
        for p in sorted(cases_dir.glob("C*.json")):
            if p.stem not in built:
                problems.append(f"extra {p}")
    return problems


def write_cases(built: dict[str, str], cases_dir: Path) -> None:
    """Write cases_dir/<ID>.json for every built case (folder created, files overwritten)."""
    cases_dir.mkdir(parents=True, exist_ok=True)
    for cid, text in built.items():
        (cases_dir / f"{cid}.json").write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None, cases_dir: Path = CASES) -> int:
    """CLI. Cases: no flag -> write, print counts, 0; --check up to date -> 0; --check stale -> prints
    each problem, 1; dataset/terms error -> ValueError, nothing written."""
    ap = argparse.ArgumentParser(description="Build evals/hearing/cases/ from the dataset and terms.json.")
    ap.add_argument("--check", action="store_true", help="fail if cases/ differs from a rebuild")
    args = ap.parse_args(argv)

    built = build_all()
    if args.check:
        problems = check_cases(built, cases_dir)
        for p in problems:
            print(p)
        print(f"{len(problems)} problem(s)")
        return 1 if problems else 0

    write_cases(built, cases_dir)
    for cid, text in built.items():
        case = json.loads(text)
        cats = {c: sum(t["category"] == c for t in case["terms"]) for c in CATEGORIES}
        print(f"{cid}: {len(case['terms'])} terms {cats}, {len(case['evidence'])} evidence")
    print(f"wrote {len(built)} cases to {cases_dir}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
