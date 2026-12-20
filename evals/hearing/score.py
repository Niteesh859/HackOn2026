"""Hearing eval scorer: one Transcribe run of one clip vs its reference case.

Pure (only `load` reads a file). Five metrics, none of them WER:
1. term_recall          critical amounts / ingredients / cues heard, per category
2. evidence_survival    the words a label depends on survived, per label type U F O S N X
3. speaker_attribution  Riya's words labelled main (other_as_main) is the dangerous error
4. confidence_flags     does confidence < 0.6 point at the wrong words
5. timing               first-word offset per turn, segment-boundary recall

Inputs (fixed formats, see evals/hearing/cases/):
- ref: {"id", "split", "solo", "duration_s", "turns": [{"n", "speaker", "role", "start",
  "end", "text"}], "terms": [{"id", "category", "turn", "text", "variants"}],
  "evidence": [{"label_id", "type", "turn", "phrase"}]}
- hyp: {"raw": <Transcribe result>, "segments": [<prepare Segment dicts>]}

Counts are kept next to every rate so `aggregate` sums counts (no averages of averages).
A rate with a zero denominator is None and prints as "n/a".
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from .normalise import keys_match, norm_tokens, phonetic_key, to_roman

CATEGORIES = ("amount", "ingredient", "cue")
LABEL_TYPES = ("U", "F", "O", "S", "N", "X")
LOW_CONFIDENCE = 0.6
TURN_PAD = 0.3          # seconds a word midpoint may sit outside its turn
PAUSE_SECONDS = 1.0  # prepare's split rule (spec §3)
BOUNDARY_TOL = 0.5      # seconds between a turn start and a segment start
SURVIVAL = 0.7          # share of an evidence phrase's content tokens that must be heard

# Function words dropped from evidence phrases (kept if a phrase has nothing else).
_STOP = {
    "hai", "hain", "ka", "ki", "ke", "ko", "se", "me", "mein", "to", "toh", "bhi", "aur",
    "the", "a", "an", "and", "of", "is", "it",
}
_STOP_KEYS = {phonetic_key(w) for w in _STOP}


def load(path: str | Path) -> dict:
    """Read one JSON file (a reference case or a hypothesis).

    Cases:
    - missing file -> FileNotFoundError; bad JSON -> json.JSONDecodeError
    - top level not an object -> ValueError
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: top level must be a JSON object")
    return data


def rate(num: int, den: int) -> float | None:
    """num / den, or None when den is 0 (reported as n/a, never as 0%)."""
    return None if den == 0 else num / den


# ---------- hypothesis words ----------

def _num(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _segment_role(start: float, end: float, segments: list[dict]) -> str | None:
    """Role of the segment that contains [start, end]; else the one with most overlap;
    else the nearest; None when there are no segments."""
    eps = 1e-6
    for s in segments:
        if s["start"] - eps <= start and end <= s["end"] + eps:
            return s["speaker"]
    best, best_score = None, None
    for s in segments:
        overlap = min(end, s["end"]) - max(start, s["start"])
        gap = 0.0 if overlap >= 0 else -overlap
        score = (-max(overlap, 0.0), gap)
        if best_score is None or score < best_score:
            best, best_score = s["speaker"], score
    return best


def hyp_words(hyp: dict | None) -> list[dict]:
    """Pronunciation items of the raw result, one entry per normalised token, in time order.

    Each entry: {"item": item index, "raw_text": content as Transcribe wrote it,
    "roman": to_roman(content), "text": one normalised token, "key": its phonetic key,
    "start", "end", "mid", "confidence": float | None, "speaker_label": str | None,
    "role": "main" | "other" | None (from the prepare segment containing the word)}.

    Cases:
    - hyp None, {} or no raw / results / items -> []
    - punctuation items and unknown item types -> skipped
    - pronunciation without numeric start/end, or with no alternatives -> skipped
    - empty content, or content that is only punctuation -> skipped
    - content that normalises to several tokens ("1,5-2") -> several entries, same times
    - Devanagari content -> transliterated (to_roman)
    - confidence missing / null / not numeric -> None (unknown, never a flag)
    - no segments -> role None; word outside every segment -> most-overlapping/nearest
    """
    if not hyp:
        return []
    raw = hyp.get("raw") or {}
    results = raw.get("results") if isinstance(raw, dict) else None
    items = results.get("items") if isinstance(results, dict) else None
    if not isinstance(items, list):
        return []
    segments = [s for s in (hyp.get("segments") or []) if isinstance(s, dict)]
    words: list[dict] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict) or item.get("type") != "pronunciation":
            continue
        alts = item.get("alternatives")
        if not isinstance(alts, list) or not alts or not isinstance(alts[0], dict):
            continue
        content = alts[0].get("content")
        start, end = _num(item.get("start_time")), _num(item.get("end_time"))
        if not isinstance(content, str) or start is None or end is None:
            continue
        roman = to_roman(content)
        role = _segment_role(start, end, segments)
        for token in norm_tokens(roman):
            words.append({
                "item": index, "raw_text": content, "roman": roman, "text": token,
                "key": phonetic_key(token), "start": start, "end": end,
                "mid": (start + end) / 2, "confidence": _num(alts[0].get("confidence")),
                "speaker_label": item.get("speaker_label"), "role": role,
            })
    words.sort(key=lambda w: (w["start"], w["item"]))
    return words


# ---------- mapping words to reference turns ----------

def _turns(ref: dict) -> list[dict]:
    turns = sorted(ref.get("turns") or [], key=lambda t: t["start"])
    return turns


def map_to_turns(ref: dict, words: list[dict]) -> None:
    """Set w["turn"] (turn number n) and w["in_turn"] on each word, in place.

    The turn is the one whose [start, end] is nearest the word midpoint (distance 0 when
    inside). in_turn is True when that distance is <= TURN_PAD (0.3 s).

    Cases:
    - ref with no turns -> turn None, in_turn False for every word
    - midpoint inside two padded turns -> the nearer turn; exact tie -> the earlier turn
    - midpoint far from every turn (hallucination in silence) -> nearest, in_turn False
    """
    turns = _turns(ref)
    for w in words:
        best, best_d = None, None
        for t in turns:
            d = max(t["start"] - w["mid"], w["mid"] - t["end"], 0.0)
            if best_d is None or d < best_d:
                best, best_d = t, d
        w["turn"] = None if best is None else best["n"]
        w["in_turn"] = best is not None and best_d <= TURN_PAD


def _turn_numbers(ref: dict) -> set[int]:
    return {t["n"] for t in ref.get("turns") or []}


def _check_turn(ref: dict, n: int, what: str) -> None:
    if n not in _turn_numbers(ref):
        raise ValueError(f"{ref.get('id')}: {what} refers to turn {n}, which does not exist")


def _pool(words: list[dict], turn: int, spread: int = 1) -> list[dict]:
    """Words mapped to turn-spread..turn+spread, in time order."""
    return [w for w in words if w.get("turn") is not None and abs(w["turn"] - turn) <= spread]


# ---------- 1. term recall ----------

def _find_sequence(keys: list[str], pool: list[dict]) -> list[dict] | None:
    """First place where `keys` appear in order in pool, contiguous except for at most one
    extra pool token in total; returns the matched words or None."""
    if not keys:
        return None
    for i, w in enumerate(pool):
        if not keys_match(w["key"], keys[0]):
            continue
        matched, j, extra, ok = [w], i + 1, 0, True
        for k in keys[1:]:
            if j < len(pool) and keys_match(pool[j]["key"], k):
                matched.append(pool[j])
                j += 1
            elif extra == 0 and j + 1 < len(pool) and keys_match(pool[j + 1]["key"], k):
                matched.append(pool[j + 1])
                j += 2
                extra = 1
            else:
                ok = False
                break
        if ok:
            return matched
    return None


def term_recall(ref: dict, words: list[dict]) -> dict:
    """Is each critical term heard? (words must already be mapped with map_to_turns)

    A term is found if the tokens of any of its variants (its text when variants is
    empty) appear in order, contiguous allowing one extra token, among the hyp words
    mapped to its turn or the turns next to it (turn±1).

    Returns {"by_category": {cat: {"found", "n"}}, "found", "n", "terms": [...]}.

    Cases:
    - empty hyp -> every term missed (found 0 of n)
    - no words in the term's turn but some in turn±1 -> those are searched
    - Devanagari hyp words -> already romanised by hyp_words
    - a category with zero terms in this clip -> n 0, rate None (n/a, not 0%)
    - category outside amount/ingredient/cue -> counted under its own name
    - term pointing at a turn that does not exist -> ValueError (bad reference)
    - variant that normalises to no tokens -> ignored; all variants empty -> never found
    """
    by_cat = {c: {"found": 0, "n": 0} for c in CATEGORIES}
    rows = []
    for term in ref.get("terms") or []:
        _check_turn(ref, term["turn"], f"term {term['id']}")
        pool = _pool(words, term["turn"])
        variants = term.get("variants") or [term["text"]]
        hit = None
        for v in variants:
            hit = _find_sequence([phonetic_key(t) for t in norm_tokens(v)], pool)
            if hit:
                break
        cat = by_cat.setdefault(term["category"], {"found": 0, "n": 0})
        cat["n"] += 1
        cat["found"] += bool(hit)
        rows.append({"id": term["id"], "category": term["category"], "text": term["text"],
                     "found": bool(hit), "heard": " ".join(w["text"] for w in hit) if hit else None})
    return {"by_category": by_cat, "found": sum(c["found"] for c in by_cat.values()),
            "n": sum(c["n"] for c in by_cat.values()), "terms": rows}


# ---------- 2. evidence survival ----------

def _content_keys(phrase: str) -> list[str]:
    keys = [phonetic_key(t) for t in norm_tokens(phrase)]
    content = [k for k in keys if k not in _STOP_KEYS]
    return content or keys


def evidence_survival(ref: dict, words: list[dict]) -> dict:
    """Did the words a label depends on survive hearing?

    For each evidence phrase: content tokens (function words dropped unless nothing else
    is left) are looked up among hyp words of its turn±1, each hyp word used at most once,
    order free. fraction = recovered / content tokens; survived if fraction >= 0.7.

    Returns {"by_type": {type: {"survived", "n"}}, "survived", "n", "labels": [...]}.

    Cases:
    - empty hyp -> fraction 0, nothing survives
    - phrase that normalises to no tokens -> ValueError (bad reference)
    - type with no evidence in this clip -> n 0 (n/a)
    - evidence pointing at a missing turn -> ValueError
    """
    by_type = {t: {"survived": 0, "n": 0} for t in LABEL_TYPES}
    rows = []
    for ev in ref.get("evidence") or []:
        _check_turn(ref, ev["turn"], f"evidence {ev['label_id']}")
        keys = _content_keys(ev["phrase"])
        if not keys:
            raise ValueError(f"{ref.get('id')}: evidence {ev['label_id']} has an empty phrase")
        free = _pool(words, ev["turn"])
        got = 0
        for k in keys:
            for i, w in enumerate(free):
                if keys_match(w["key"], k):
                    got += 1
                    del free[i]
                    break
        fraction = got / len(keys)
        survived = fraction >= SURVIVAL
        bucket = by_type.setdefault(ev["type"], {"survived": 0, "n": 0})
        bucket["n"] += 1
        bucket["survived"] += survived
        rows.append({"label_id": ev["label_id"], "type": ev["type"], "phrase": ev["phrase"],
                     "fraction": fraction, "survived": survived})
    return {"by_type": by_type, "survived": sum(b["survived"] for b in by_type.values()),
            "n": sum(b["n"] for b in by_type.values()), "labels": rows}


# ---------- 3. speaker attribution ----------

def speaker_attribution(ref: dict, words: list[dict], segments: list[dict]) -> dict:
    """Reference role (from the word's turn) vs hyp role (from its prepare segment).

    Only words with in_turn True and a hyp role are judged. Returns counts: judged,
    correct, ref_other, other_as_main (Riya's words labelled main: the dangerous one),
    ref_main, main_as_other, unjudged (outside turns or no segment), and for solo clips
    other_segments (segments labelled other; should be 0), else None.

    Cases:
    - empty hyp -> judged 0, every rate n/a
    - solo clip -> ref_other 0 so other_as_main is n/a; other_segments counted
    - no segments -> every word unjudged
    - hyp word in a silence far from every turn -> unjudged
    """
    roles = {t["n"]: t["role"] for t in ref.get("turns") or []}
    c = {"judged": 0, "correct": 0, "ref_other": 0, "other_as_main": 0, "ref_main": 0,
         "main_as_other": 0, "unjudged": 0}
    for w in words:
        if not w.get("in_turn") or w.get("role") is None:
            c["unjudged"] += 1
            continue
        want, got = roles[w["turn"]], w["role"]
        c["judged"] += 1
        c["correct"] += want == got
        if want == "other":
            c["ref_other"] += 1
            c["other_as_main"] += got == "main"
        else:
            c["ref_main"] += 1
            c["main_as_other"] += got == "other"
    c["other_segments"] = (sum(1 for s in segments if s.get("speaker") == "other")
                           if ref.get("solo") else None)
    return c


# ---------- 4. confidence flags ----------

def _align(ref_keys: list[str], hyp: list[dict]) -> tuple[list[bool], int]:
    """Levenshtein alignment of hyp words to reference keys. Returns (wrong flag per hyp
    word: substituted or inserted, number of reference tokens deleted)."""
    n, m = len(ref_keys), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        d[i][0] = i
    for j in range(1, m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            same = keys_match(ref_keys[i - 1], hyp[j - 1]["key"])
            d[i][j] = min(d[i - 1][j - 1] + (not same), d[i - 1][j] + 1, d[i][j - 1] + 1)
    wrong = [False] * m
    deleted = 0
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0:
            same = keys_match(ref_keys[i - 1], hyp[j - 1]["key"])
            if d[i][j] == d[i - 1][j - 1] + (not same):
                wrong[j - 1] = not same
                i, j = i - 1, j - 1
                continue
        if j > 0 and d[i][j] == d[i][j - 1] + 1:
            wrong[j - 1] = True
            j -= 1
        else:
            deleted += 1
            i -= 1
    return wrong, deleted


def confidence_flags(ref: dict, words: list[dict]) -> dict:
    """Does `confidence < 0.6` (prepare's low_confidence_words rule) flag the wrong words?

    Per turn, hyp words mapped to it are aligned to the turn's reference tokens; a hyp
    word is wrong if substituted or inserted. Over words with a known confidence:
    tp = flagged & wrong, fp = flagged & right, fn = unflagged & wrong, tn = the rest.
    precision = tp/(tp+fp), recall = tp/(tp+fn). deleted = reference tokens with no hyp
    word at all (a flag can never catch these).

    Cases:
    - empty hyp -> every reference token deleted; precision and recall n/a
    - turn with no hyp words -> all its tokens deleted
    - confidence None -> word aligned but left out of tp/fp/fn/tn (counted in no_confidence)
    - no flags raised -> precision n/a; no wrong words -> recall n/a
    - word mapped to no turn (ref without turns) -> counted wrong (inserted)
    """
    c = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "no_confidence": 0, "wrong": 0, "words": 0,
         "deleted": 0, "ref_tokens": 0}
    for t in ref.get("turns") or []:
        ref_keys = [phonetic_key(x) for x in norm_tokens(t["text"])]
        hyp = [w for w in words if w.get("turn") == t["n"]]
        wrong, deleted = _align(ref_keys, hyp)
        c["deleted"] += deleted
        c["ref_tokens"] += len(ref_keys)
        _count_flags(c, hyp, wrong)
    stray = [w for w in words if w.get("turn") is None]
    _count_flags(c, stray, [True] * len(stray))
    return c


def _count_flags(c: dict, hyp: list[dict], wrong: list[bool]) -> None:
    for w, bad in zip(hyp, wrong):
        c["words"] += 1
        c["wrong"] += bad
        conf = w.get("confidence")
        if conf is None:
            c["no_confidence"] += 1
            continue
        flagged = conf < LOW_CONFIDENCE
        key = ("tp" if bad else "fp") if flagged else ("fn" if bad else "tn")
        c[key] += 1


# ---------- 5. timing ----------

def timing(ref: dict, words: list[dict], segments: list[dict]) -> dict:
    """Onset accuracy per reference turn, and segment-boundary recall.

    offsets: |start of the earliest hyp word mapped to the turn - turn start|, one per
    turn that has words (missed_turns counts the others). Boundary recall counts only the
    turn starts prepare is meant to split on (spec §3): the first turn, a speaker change
    from the previous turn, or a gap over PAUSE_SECONDS after it. boundary_hits: those
    starts with a prepare segment start within 0.5 s; boundary_n: how many there are.

    Cases:
    - empty hyp -> offsets [], every turn missed, boundary_hits 0; mean/median/max n/a
    - turn with no words -> missed, not an offset
    - same speaker, gap <= PAUSE_SECONDS -> not a boundary (prepare merges it by design)
    - ref with no turns -> boundary_n 0 (n/a)
    """
    offsets, missed, hits, n = [], 0, 0, 0
    seg_starts = [s["start"] for s in segments]
    prev = None
    for t in ref.get("turns") or []:
        mine = [w["start"] for w in words if w.get("turn") == t["n"]]
        if mine:
            offsets.append(abs(min(mine) - t["start"]))
        else:
            missed += 1
        if prev is None or prev["speaker"] != t["speaker"] or t["start"] - prev["end"] > PAUSE_SECONDS:
            n += 1
            hits += any(abs(s - t["start"]) <= BOUNDARY_TOL for s in seg_starts)
        prev = t
    return {"offsets": offsets, "missed_turns": missed, "boundary_hits": hits,
            "boundary_n": n, **_offset_stats(offsets)}


def _offset_stats(offsets: list[float]) -> dict:
    if not offsets:
        return {"mean": None, "median": None, "max": None}
    return {"mean": statistics.fmean(offsets), "median": statistics.median(offsets),
            "max": max(offsets)}


# ---------- clip and aggregate ----------

def score_clip(ref: dict, hyp: dict | None) -> dict:
    """All five metrics for one run of one clip.

    Cases:
    - empty hyp (None, {}, no items) -> every metric at its floor, rates n/a where the
      denominator is 0
    - solo clip -> speaker other_segments counted, other_as_main n/a
    - Devanagari words -> romanised before matching
    - bad reference (term/evidence on a missing turn, empty phrase) -> ValueError
    """
    words = hyp_words(hyp)
    map_to_turns(ref, words)
    segments = [s for s in ((hyp or {}).get("segments") or []) if isinstance(s, dict)]
    return {
        "id": ref.get("id"), "split": ref.get("split"), "solo": bool(ref.get("solo")),
        "hyp_words": len(words),
        "terms": term_recall(ref, words),
        "evidence": evidence_survival(ref, words),
        "speaker": speaker_attribution(ref, words, segments),
        "flags": confidence_flags(ref, words),
        "timing": timing(ref, words, segments),
    }


def aggregate(clips: list[dict]) -> dict:
    """Sum counts over clip results (several runs of one clip may be included); rates are
    computed from the sums, never averaged.

    Cases:
    - [] -> all counts 0, every rate None
    - category / label type absent everywhere -> n 0, rate None (n/a)
    - other_segments summed over solo clips only (solo_clips counts them)
    - timing mean/median/max over all offsets pooled
    """
    terms = {c: {"found": 0, "n": 0} for c in CATEGORIES}
    ev = {t: {"survived": 0, "n": 0} for t in LABEL_TYPES}
    spk = {"judged": 0, "correct": 0, "ref_other": 0, "other_as_main": 0, "ref_main": 0,
           "main_as_other": 0, "unjudged": 0, "other_segments": 0, "solo_clips": 0}
    flags = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "no_confidence": 0, "wrong": 0, "words": 0,
             "deleted": 0, "ref_tokens": 0}
    offsets, missed, b_hits, b_n = [], 0, 0, 0
    for clip in clips:
        for cat, v in clip["terms"]["by_category"].items():
            bucket = terms.setdefault(cat, {"found": 0, "n": 0})
            bucket["found"] += v["found"]
            bucket["n"] += v["n"]
        for typ, v in clip["evidence"]["by_type"].items():
            bucket = ev.setdefault(typ, {"survived": 0, "n": 0})
            bucket["survived"] += v["survived"]
            bucket["n"] += v["n"]
        for k in ("judged", "correct", "ref_other", "other_as_main", "ref_main",
                  "main_as_other", "unjudged"):
            spk[k] += clip["speaker"][k]
        if clip["speaker"]["other_segments"] is not None:
            spk["other_segments"] += clip["speaker"]["other_segments"]
            spk["solo_clips"] += 1
        for k in flags:
            flags[k] += clip["flags"][k]
        offsets += clip["timing"]["offsets"]
        missed += clip["timing"]["missed_turns"]
        b_hits += clip["timing"]["boundary_hits"]
        b_n += clip["timing"]["boundary_n"]
    return {
        "clips": len(clips),
        "terms": {"by_category": terms, "found": sum(v["found"] for v in terms.values()),
                  "n": sum(v["n"] for v in terms.values())},
        "evidence": {"by_type": ev, "survived": sum(v["survived"] for v in ev.values()),
                     "n": sum(v["n"] for v in ev.values())},
        "speaker": spk,
        "flags": flags,
        "timing": {"offsets": offsets, "missed_turns": missed, "boundary_hits": b_hits,
                   "boundary_n": b_n, **_offset_stats(offsets)},
    }


def rates(result: dict) -> dict:
    """Headline rates (None = n/a) from a score_clip or aggregate result."""
    t, e, s, f, tm = (result[k] for k in ("terms", "evidence", "speaker", "flags", "timing"))
    out = {f"term_{c}": rate(v["found"], v["n"]) for c, v in t["by_category"].items()}
    out["term_all"] = rate(t["found"], t["n"])
    out.update({f"evidence_{k}": rate(v["survived"], v["n"]) for k, v in e["by_type"].items()})
    out["evidence_all"] = rate(e["survived"], e["n"])
    out["speaker_accuracy"] = rate(s["correct"], s["judged"])
    out["other_as_main"] = rate(s["other_as_main"], s["ref_other"])
    out["main_as_other"] = rate(s["main_as_other"], s["ref_main"])
    out["flag_precision"] = rate(f["tp"], f["tp"] + f["fp"])
    out["flag_recall"] = rate(f["tp"], f["tp"] + f["fn"])
    out["deleted_share"] = rate(f["deleted"], f["ref_tokens"])
    out["boundary_recall"] = rate(tm["boundary_hits"], tm["boundary_n"])
    out["onset_mean_s"], out["onset_median_s"], out["onset_max_s"] = tm["mean"], tm["median"], tm["max"]
    return out


def _pct(num: int, den: int) -> str:
    return "n/a" if den == 0 else f"{100 * num / den:.0f}% ({num}/{den})"


def _sec(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def _row(label: str, r: dict) -> list[str]:
    t, e, s, f, tm = (r[k] for k in ("terms", "evidence", "speaker", "flags", "timing"))
    cat = t["by_category"]
    other_segs = s["other_segments"]
    if s.get("solo_clips") == 0:  # aggregate with no solo clip
        other_segs = None
    return [
        label,
        _pct(cat["amount"]["found"], cat["amount"]["n"]),
        _pct(cat["ingredient"]["found"], cat["ingredient"]["n"]),
        _pct(cat["cue"]["found"], cat["cue"]["n"]),
        _pct(t["found"], t["n"]),
        _pct(e["survived"], e["n"]),
        _pct(s["correct"], s["judged"]),
        _pct(s["other_as_main"], s["ref_other"]),
        _pct(s["main_as_other"], s["ref_main"]),
        "n/a" if other_segs is None else str(other_segs),
        _pct(f["tp"], f["tp"] + f["fp"]),
        _pct(f["tp"], f["tp"] + f["fn"]),
        _pct(f["deleted"], f["ref_tokens"]),
        f"{_sec(tm['mean'])}/{_sec(tm['median'])}/{_sec(tm['max'])}",
        _pct(tm["boundary_hits"], tm["boundary_n"]),
    ]


_HEADER = ["clip", "amount", "ingredient", "cue", "terms", "evidence", "spk acc",
           "other->main", "main->other", "solo other segs", "flag P", "flag R", "deleted",
           "onset mean/med/max s", "boundary"]


def format_table(agg: dict, per_clip: list[dict]) -> str:
    """Plain-text table: one row per clip run, a TOTAL row from `agg`, then evidence by
    label type.

    Cases:
    - per_clip [] -> header and TOTAL only
    - zero denominators -> "n/a", never "0%"
    - non-solo clip -> "solo other segs" n/a
    """
    rows = [_HEADER] + [_row(str(c.get("id")), c) for c in per_clip] + [_row("TOTAL", agg)]
    widths = [max(len(r[i]) for r in rows) for i in range(len(_HEADER))]
    lines = ["  ".join(cell.ljust(w) for cell, w in zip(r, widths)).rstrip() for r in rows]
    lines.insert(1, "  ".join("-" * w for w in widths))
    ev = agg["evidence"]["by_type"]
    lines.append("")
    lines.append("evidence by label type: " + ", ".join(
        f"{k} {_pct(v['survived'], v['n'])}" for k, v in ev.items()))
    spk = agg["speaker"]
    lines.append(f"solo clips: {spk['solo_clips']}, other segments in them: {spk['other_segments']}")
    return "\n".join(lines)
