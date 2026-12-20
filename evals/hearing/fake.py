"""A perfect Transcribe hypothesis built from a hearing reference case (no AWS, no agent internals).

    perfect_hypothesis(ref)                  -> {"raw": <Transcribe-shaped result>, "segments": [...]}
    perfect_hypothesis(ref, devanagari=True) -> same, with a few Hindi words in Devanagari

Used by `python -m evals.hearing.run --fake` (must score perfectly) and by tests.

raw: Transcribe batch output shape (as documented in agent/prepare.py): results.transcripts,
results.items (pronunciation items with string times, confidence "0.99", speaker_label spk_0 for
the main speaker / spk_1 for others; punctuation items with confidence "0.0" and no times),
results.speaker_labels, results.language_codes.

segments: what agent.prepare.prepare(raw) returns for that raw, built here directly with
prepare's rules (new segment on speaker change or a gap > 1.0 s; ids 1..N; low_confidence_words
empty because every word has confidence 0.99). Consecutive turns by the same speaker less than
1 s apart therefore merge into one segment, exactly as on a real run.
"""

from __future__ import annotations

import re

CONFIDENCE = "0.99"
PAUSE_SECONDS = 1.0  # prepare's default pause_seconds
SPEAKER_LABELS = {"main": "spk_0", "other": "spk_1"}

# Known Hindi words -> Devanagari, to exercise the scorer's transliteration (devanagari=True).
DEVANAGARI = {
    "adrak": "अदरक", "haldi": "हल्दी", "paani": "पानी", "pani": "पानी", "namak": "नमक",
    "cheeni": "चीनी", "doodh": "दूध", "jeera": "जीरा", "ghee": "घी", "besan": "बेसन",
}

_TOKEN = re.compile(r"\W*(.*?\w)?(\W*)", re.S)


def split_token(token: str) -> tuple[str, list[str]]:
    """One whitespace token -> (word, trailing punctuation marks, one per character).

    Cases:
    - "Chalo," -> ("Chalo", [","]); "thi..." -> ("thi", [".", ".", "."])
    - "non-stop" -> ("non-stop", []) (inner punctuation stays in the word)
    - leading punctuation ('"Haan') -> dropped
    - punctuation only ("...") -> ("", [...]) (caller glues it to the previous word)
    """
    m = _TOKEN.fullmatch(token)
    word = m[1] or ""
    tail = m[2] if word else token  # no word: the leading run is all there is
    return word, [c for c in tail if not c.isspace()]


def _words(ref: dict, devanagari: bool) -> list[dict]:
    """Every spoken word with its time, speaker role and trailing punctuation, in time order."""
    out = []
    for turn in ref["turns"]:
        parsed = []
        for tok in turn["text"].split():
            word, punct = split_token(tok)
            if word:
                if devanagari:
                    word = DEVANAGARI.get(word.lower(), word)
                parsed.append({"word": word, "punct": punct})
            elif parsed:
                parsed[-1]["punct"] += punct
        if not parsed:
            continue
        start, end = float(turn["start"]), float(turn["end"])
        step = (end - start) / len(parsed)
        for i, p in enumerate(parsed):
            p["start"] = round(start + i * step, 3)
            p["end"] = round(start + (i + 1) * step, 3) if i < len(parsed) - 1 else round(end, 3)
            p["role"] = turn["role"]
            out.append(p)
    return out


def _groups(words: list[dict]) -> list[list[dict]]:
    """prepare's grouping: new group on a role change or a gap > PAUSE_SECONDS."""
    groups: list[list[dict]] = []
    for w in words:
        if groups:
            last = groups[-1][-1]
            if w["role"] == last["role"] and round(w["start"] - last["end"], 6) <= PAUSE_SECONDS:
                groups[-1].append(w)
                continue
        groups.append([w])
    return groups


def perfect_hypothesis(ref: dict, *, devanagari: bool = False) -> dict:
    """Reference case -> {"raw": Transcribe-shaped dict, "segments": [Segment dicts]}.

    Cases:
    - every turn's words spread evenly over [start, end], times rounded to 3 decimals (strings in raw)
    - role main -> spk_0, other -> spk_1; solo clip -> only spk_0
    - punctuation -> its own item after the word; segments glue it on (text == spoken text)
    - turn with no words (blank text) -> contributes nothing
    - no words at all -> raw with items [] and segments []
    - devanagari=True -> words in DEVANAGARI written in Devanagari in raw and segments alike
    """
    words = _words(ref, devanagari)
    items, label_segments, segments = [], [], []
    for number, group in enumerate(_groups(words), start=1):
        spk = SPEAKER_LABELS[group[0]["role"]]
        tokens, seg_items = [], []
        for w in group:
            timed = {"start_time": f"{w['start']:.3f}", "end_time": f"{w['end']:.3f}", "speaker_label": spk}
            items.append({"id": len(items), "type": "pronunciation", **timed, "language_code": "hi-IN",
                          "alternatives": [{"confidence": CONFIDENCE, "content": w["word"]}]})
            seg_items.append(timed)
            for mark in w["punct"]:
                items.append({"id": len(items), "type": "punctuation", "speaker_label": spk, "language_code": "hi-IN",
                              "alternatives": [{"confidence": "0.0", "content": mark}]})
            tokens.append(w["word"] + "".join(w["punct"]))
        label_segments.append({"speaker_label": spk, "start_time": seg_items[0]["start_time"],
                               "end_time": seg_items[-1]["end_time"], "items": seg_items})
        segments.append({"id": number, "speaker": group[0]["role"], "start": group[0]["start"],
                         "end": group[-1]["end"], "text": " ".join(tokens), "low_confidence_words": []})

    transcript = " ".join(s["text"] for s in segments)
    raw = {
        "jobName": f"fake-{ref['id']}",
        "accountId": "000000000000",
        "status": "COMPLETED",
        "results": {
            "transcripts": [{"transcript": transcript}],
            "speaker_labels": {"speakers": len({s["speaker_label"] for s in label_segments}),
                               "segments": label_segments},
            "items": items,
            "language_codes": [{"language_code": "hi-IN", "duration_in_seconds": float(ref.get("duration_s", 0.0))}],
        },
    }
    return {"raw": raw, "segments": segments}
