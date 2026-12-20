"""Export the approved test clips as a versioned, eval-ready dataset.

  .venv/bin/python export_dataset.py --version v1          # build release/v1/
  .venv/bin/python export_dataset.py --verify release/v1   # check files, hashes and records

Output (release/<version>/):
  clips.jsonl    one record per clip: audio, transcript, timed turns, recipe truth, labels, questions, split
  dataset.json   dataset card: version, spec hash, model, voices, splits, coverage, file hashes
  schema.json    JSON Schema of one clips.jsonl record
  audio/Cxx.wav  24 kHz mono 16-bit (gitignored; share separately, verify with the sha256 in clips.jsonl)

Rules: only approved clips are exported; a version folder is never overwritten (bump the version).
The eval design that uses these records is in release/README.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import wave
from datetime import datetime, timezone
from pathlib import Path

from clips import TAG_RE, TYPES, load
from common import AUDIO_DIR, HERE, MANIFEST_DIR, MODEL, OUT, SPEC, VOICES_FILE

RELEASE = HERE / "release"
TYPE_NAMES = {"U": "Underspecified", "F": "Judged by feel", "O": "Out of order", "S": "Superseded",
              "N": "Not an instruction", "X": "Unsaid"}
# Held-back clips: never tune prompts on these (evals/NOTES.md rule). Together they cover all six types,
# both variants and a Dadi-only clip.
HOLDOUT = {"C06", "C07", "C09", "C12"}
FIXED_QUESTIONS = ["servings", "vessel", "heat"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def spoken(text: str) -> str:
    return re.sub(r"\s+", " ", TAG_RE.sub(" ", text)).strip()


def action_for(label) -> str:
    """Map a label to the one behaviour the engine is scored on.

    Cases: U, X -> ask_question; F -> keep_cue; O -> reorder; S -> keep_correction_only;
    N with 'Drop' -> drop; N with 'notes' -> move_to_notes; N with 'optional' -> mark_optional;
    anything else -> ValueError (the spec has a handling we do not know how to score).
    """
    if label.type in ("U", "X"):
        return "ask_question"
    simple = {"F": "keep_cue", "O": "reorder", "S": "keep_correction_only"}
    if label.type in simple:
        return simple[label.type]
    h = label.handling.lower()
    if h.startswith("drop"):
        return "drop"
    if "notes" in h:
        return "move_to_notes"
    if "optional" in h:
        return "mark_optional"
    raise ValueError(f"no scoring action for {label}")


def parse_truth(clip) -> dict:
    ing_raw, optional = clip.truth_ingredients, []
    if "Optional:" in ing_raw:
        ing_raw, opt = ing_raw.split("Optional:", 1)
        optional = [x.strip().rstrip(".") for x in opt.split(";") if x.strip()]
    ingredients = [{"item": x.strip().rstrip("."), "optional": False} for x in ing_raw.split(";") if x.strip().rstrip(".")]
    ingredients += [{"item": x, "optional": True} for x in optional]
    steps = [x.strip().rstrip(".") for x in clip.truth_steps.split(";") if x.strip()]
    return {"yield": clip.yield_, "ingredients": ingredients, "steps": steps}


def parse_questions(text: str) -> list[str]:
    first = text.split(".", 1)[0].strip()
    if first.lower().startswith("none"):
        return []
    return [q.strip().rstrip(".") for q in text.rstrip(".").split(";") if q.strip()]


def build_record(clip, state: dict, voices: dict, version: str) -> dict:
    man = json.loads((MANIFEST_DIR / f"{clip.id}.json").read_text())
    if [t["turn"] for t in man["turns"]] != [t.id for t in clip.turns]:
        raise SystemExit(f"{clip.id}: audio manifest turns do not match the spec; regenerate before exporting")
    for t, m in zip(clip.turns, man["turns"]):
        if m.get("script_text", m["text"]) != t.text or m["style"] != t.style:
            raise SystemExit(f"{clip.id} {t.id}: audio was made from different text than the spec")
    timing = {m["turn"]: m for m in man["turns"]}
    turns = [{"turn": t.id, "speaker": t.speaker, "style": t.style, "text": t.text, "spoken_text": spoken(t.text),
              "start_s": timing[t.id]["start_s"], "end_s": timing[t.id]["end_s"],
              "may_contain_instructions": t.speaker == "Dadi"} for t in clip.turns]
    by_turn = {t.id: t for t in clip.turns}
    labels = []
    for i, lb in enumerate(clip.labels, 1):
        start = by_turn[lb.turn].text.find(lb.phrase)
        labels.append({"id": f"{clip.id}-L{i}", "turn": lb.turn, "type": lb.type, "type_name": TYPE_NAMES[lb.type],
                       "phrase": lb.phrase, "char_start": start, "char_end": start + len(lb.phrase),
                       "turn_start_s": timing[lb.turn]["start_s"], "turn_end_s": timing[lb.turn]["end_s"],
                       "hides": lb.hides, "expected_handling": lb.handling, "action": action_for(lb)})
    roles = []
    if clip.solo:
        roles.append("dadi_only")
    if not clip.labels:
        roles.append("clean_control")
    if len(clip.pack) >= 5:
        roles.append("hard")
    st = state["clips"][clip.id]
    return {
        "id": clip.id, "version": version, "split": "holdout" if clip.id in HOLDOUT else "dev",
        "dish": clip.dish, "variant": clip.variant, "roles": roles,
        "language": "hinglish" if int(clip.id[1:]) >= 3 else "hinglish_hindi_heavy",
        "speakers": sorted({t.speaker for t in clip.turns}, key=["Dadi", "Riya"].index),
        "audio": {"path": f"audio/{clip.id}.wav", "sha256": None, "duration_s": man["duration_s"],
                  "sample_rate": man["sample_rate"], "channels": 1, "bit_depth": 16, "gap_ms": man["gap_ms"]},
        "transcript": " ".join(t["spoken_text"] for t in turns),
        "turns": turns,
        "truth": parse_truth(clip),
        "pack": sorted(clip.pack, key=TYPES.index),
        "labels": labels,
        "expected_questions": parse_questions(clip.expected_questions),
        "fixed_questions_excluded": FIXED_QUESTIONS,
        "generation": {"model": man["model"], "voice_ids": {s: voices[s] for s in sorted({t.speaker for t in clip.turns})},
                       "generated_at": man["generated_at"], "takes": st["takes"],
                       "review": {"status": st["status"], "notes": st["review"].get("notes", "")}},
    }


SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Andaaz Se test clip",
    "type": "object",
    "required": ["id", "version", "split", "dish", "variant", "roles", "language", "speakers", "audio", "transcript",
                 "turns", "truth", "pack", "labels", "expected_questions", "fixed_questions_excluded", "generation"],
    "properties": {
        "id": {"type": "string", "pattern": "^C\\d{2}$"},
        "version": {"type": "string"},
        "split": {"enum": ["dev", "holdout"]},
        "variant": {"enum": ["brisk", "chatty"]},
        "roles": {"type": "array", "items": {"enum": ["dadi_only", "clean_control", "hard"]}},
        "language": {"enum": ["hinglish", "hinglish_hindi_heavy"]},
        "speakers": {"type": "array", "items": {"enum": ["Dadi", "Riya"]}},
        "audio": {"type": "object", "required": ["path", "sha256", "duration_s", "sample_rate"]},
        "transcript": {"type": "string", "description": "Reference transcript, inline tags removed"},
        "turns": {"type": "array", "items": {"type": "object", "required": [
            "turn", "speaker", "style", "text", "spoken_text", "start_s", "end_s", "may_contain_instructions"]}},
        "truth": {"type": "object", "required": ["yield", "ingredients", "steps"]},
        "pack": {"type": "array", "items": {"enum": TYPES}},
        "labels": {"type": "array", "items": {"type": "object", "required": [
            "id", "turn", "type", "phrase", "char_start", "char_end", "turn_start_s", "turn_end_s", "hides",
            "expected_handling", "action"], "properties": {
            "type": {"enum": TYPES},
            "action": {"enum": ["ask_question", "keep_cue", "reorder", "keep_correction_only", "drop",
                                "move_to_notes", "mark_optional"]}}}},
        "expected_questions": {"type": "array", "items": {"type": "string"}},
    },
}


def export(version: str) -> Path:
    voices_spec, clips, _, _ = load()
    state = json.loads((OUT / "review.json").read_text())
    voices = json.loads(VOICES_FILE.read_text())
    not_ok = [c.id for c in clips if state["clips"][c.id]["status"] != "approved"]
    if not_ok:
        raise SystemExit(f"not approved yet: {', '.join(not_ok)}")
    dest = RELEASE / version
    if dest.exists():
        raise SystemExit(f"{dest.relative_to(HERE)} already exists; versions are immutable, use a new --version")

    records = [build_record(c, state, voices, version) for c in clips]
    tmp = RELEASE / f".{version}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "audio").mkdir(parents=True)
    for r in records:
        dst = tmp / r["audio"]["path"]
        shutil.copy2(AUDIO_DIR / f"{r['id']}.wav", dst)
        r["audio"]["sha256"] = sha256(dst)
    with (tmp / "clips.jsonl").open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (tmp / "schema.json").write_text(json.dumps(SCHEMA, indent=2) + "\n")

    coverage = {t: [r["id"] for r in records if t in r["pack"]] for t in TYPES}
    card = {
        "name": "andaaz-se-test-clips", "version": version,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_spec": {"file": SPEC.name, "sha256": sha256(SPEC)},
        "tts": {"model": MODEL, "voices": {n: {"id": voices[n], "prompt": v.fields.get("Prompt")} for n, v in voices_spec.items()}},
        "audio_format": "WAV, 24 kHz, mono, 16-bit PCM; turns joined with 300 ms silence",
        "clips": len(records), "total_audio_s": round(sum(r["audio"]["duration_s"] for r in records), 1),
        "splits": {s: [r["id"] for r in records if r["split"] == s] for s in ("dev", "holdout")},
        "coverage_by_type": coverage,
        "labels": sum(len(r["labels"]) for r in records),
        "expected_questions": sum(len(r["expected_questions"]) for r in records),
        "global_rules": [
            "Riya never gives an instruction: no recipe step or ingredient may come from a Riya turn.",
            "Servings, vessel and heat are asked for every recipe by design and are outside this answer key.",
            "Clean control (roles: clean_control): any question beyond the fixed ones is a false alarm.",
            "Truth amounts are the real values behind vague speech; for U and X they must be asked, not guessed.",
        ],
        "known_issues": [r["id"] + ": " + r["generation"]["review"]["notes"] for r in records
                         if r["generation"]["review"]["notes"] and "retake" in r["generation"]["review"]["notes"]],
        "files": {"clips.jsonl": sha256(tmp / "clips.jsonl"), "schema.json": sha256(tmp / "schema.json")},
    }
    (tmp / "dataset.json").write_text(json.dumps(card, indent=2, ensure_ascii=False) + "\n")
    tmp.rename(dest)
    return dest


def verify(path: Path) -> int:
    """Re-check a release: files present, hashes match, records valid. Returns the number of problems."""
    card = json.loads((path / "dataset.json").read_text())
    problems = []
    for name, digest in card["files"].items():
        if sha256(path / name) != digest:
            problems.append(f"{name}: sha256 mismatch")
    records = [json.loads(l) for l in (path / "clips.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(records) != card["clips"]:
        problems.append(f"{len(records)} records, card says {card['clips']}")
    for r in records:
        wav = path / r["audio"]["path"]
        if not wav.exists():
            problems.append(f"{r['id']}: audio missing ({wav.name}); fetch it and re-run --verify")
            continue
        if sha256(wav) != r["audio"]["sha256"]:
            problems.append(f"{r['id']}: audio sha256 mismatch")
        with wave.open(str(wav)) as w:
            if abs(w.getnframes() / w.getframerate() - r["audio"]["duration_s"]) > 0.05:
                problems.append(f"{r['id']}: duration differs from record")
        missing = [k for k in SCHEMA["required"] if k not in r]
        if missing:
            problems.append(f"{r['id']}: missing fields {missing}")
        for lb in r["labels"]:
            t = next(t for t in r["turns"] if t["turn"] == lb["turn"])
            if t["text"][lb["char_start"]:lb["char_end"]] != lb["phrase"]:
                problems.append(f"{lb['id']}: char offsets do not point at the phrase")
            if t["speaker"] != "Dadi":
                problems.append(f"{lb['id']}: label on a {t['speaker']} turn")
        if [round(x["start_s"], 3) for x in r["turns"]] != sorted(round(x["start_s"], 3) for x in r["turns"]):
            problems.append(f"{r['id']}: turn times not in order")
    for p in problems:
        print("  -", p)
    print(f"{path.name}: {len(records)} clips, {len(problems)} problems")
    return len(problems)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--version", help="build release/<version>/, e.g. v1")
    g.add_argument("--verify", type=Path, metavar="DIR", help="check an existing release folder")
    args = ap.parse_args()
    if args.verify:
        sys.exit(1 if verify(args.verify) else 0)
    dest = export(args.version)
    print(f"exported {dest.relative_to(HERE)}")
    sys.exit(1 if verify(dest) else 0)


if __name__ == "__main__":
    main()
