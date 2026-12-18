"""Automatic audio checks from spec section 10.2, run after generate.py.

  python evals/dataset/validate_audio.py

Checked here: file opens as 24 kHz mono 16-bit, duration 50-70 s, turn count, no turn under 0.5 s,
right voice per turn, manifest text matches the current script.
Not checked here (need a transcript; do by ear for now and note in the review sheet, spec 11):
tags not spoken, planted phrases audible.
"""
from __future__ import annotations

import json
import sys
import wave

from clips import load
from common import AUDIO_DIR, CHANNELS, MANIFEST_DIR, SAMPLE_RATE, SAMPLE_WIDTH, VOICES_FILE

DURATION = (50.0, 70.0)
MIN_TURN_S = 0.5


def check(clip, voice_ids) -> tuple[float | None, list[str]]:
    wav_path, man_path = AUDIO_DIR / f"{clip.id}.wav", MANIFEST_DIR / f"{clip.id}.json"
    if not wav_path.exists():
        return None, ["not generated"]
    fails = []
    try:
        with wave.open(str(wav_path)) as w:
            fmt = (w.getframerate(), w.getnchannels(), w.getsampwidth())
            duration = w.getnframes() / w.getframerate()
    except (wave.Error, EOFError) as exc:
        return None, [f"wav does not open: {exc}"]
    if fmt != (SAMPLE_RATE, CHANNELS, SAMPLE_WIDTH):
        fails.append(f"format {fmt}, want {(SAMPLE_RATE, CHANNELS, SAMPLE_WIDTH)}")
    if not DURATION[0] <= duration <= DURATION[1]:
        fails.append(f"duration {duration:.1f}s outside {DURATION[0]:.0f}-{DURATION[1]:.0f}s")
    if not man_path.exists():
        return duration, fails + ["manifest missing"]
    turns = json.loads(man_path.read_text())["turns"]
    if len(turns) != len(clip.turns):
        fails.append(f"manifest has {len(turns)} turns, script has {len(clip.turns)}")
    for m, s in zip(turns, clip.turns):
        if m["end_s"] - m["start_s"] <= MIN_TURN_S:
            fails.append(f"{m['turn']} only {m['end_s'] - m['start_s']:.2f}s")
        if m["voice_id"] != voice_ids.get(s.speaker):
            fails.append(f"{m['turn']} used the wrong voice")
        if m["style"] != s.style or m.get("script_text", m["text"]) != s.text:
            fails.append(f"{m['turn']} differs from the current script (spec edited after generating?)")
    return duration, fails


def main() -> int:
    _, clips, _, _ = load()
    voice_ids = json.loads(VOICES_FILE.read_text()) if VOICES_FILE.exists() else {}
    failed = 0
    print(f"{'Clip':5} {'Dur s':>6}  Result")
    for c in clips:
        duration, fails = check(c, voice_ids)
        print(f"{c.id:5} {'' if duration is None else f'{duration:.1f}':>6}  {'Pass' if not fails else 'FAIL'}")
        for f in fails:
            print(f"        - {f}")
        failed += bool(fails)
    print(f"\n{len(clips) - failed}/{len(clips)} pass the automatic checks. "
          "By-ear checks and the review sheet (spec 10.2, 11) are still manual.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
