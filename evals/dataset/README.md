# evals/dataset: synthetic test clips

Builds the 12 one-minute Hinglish test clips described in `Andaaz-Se-Test-Clips.md` (the single source of truth) with `gemini-3.8-flash-tts`.

## Setup (once)

```bash
cd evals/dataset
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
echo 'GEMINI_API_KEY=<your key>' >> ../../.env     # repo-root .env is gitignored
```

## Recommended: the review app (one clip at a time, you approve each)

```bash
.venv/bin/python review_server.py     # open http://127.0.0.1:8765
```

- Paste the key (saved to the root `.env`), create both voices, listen, then approve them or reject them. A rejected voice is deleted from Google.
- Clips go in order. The next clip is generated only after you approve or fail the current one.
- Per clip: play the full clip, or ▶ any single turn; planted phrases are highlighted by type; the answer key and expected questions are shown.
- Decisions: **Approve** · **Redo ticked turns** · **Redo whole clip** · **Mark failed, keep, move on** (spec 11).
- No junk: a redo deletes the old take first; a decided clip's turn cache is deleted; `out/review-sheet.md` is rewritten after every decision.
- Stop and restart anytime; progress is in `out/review.json`. Edits to the spec are picked up on the next generate.

## Export an eval-ready dataset

```bash
.venv/bin/python export_dataset.py --version v1     # all clips approved -> release/v1/
.venv/bin/python export_dataset.py --verify release/v1
```

What's in it and how to score with it: `release/README.md`.

## Run by hand, in order

| Step | Command | Calls API | What it does |
|---|---|---|---|
| 1 | `.venv/bin/python clips.py` | no | Parses the spec, re-runs the script checks (spec 10.1) |
| 2 | `.venv/bin/python estimate_cost.py` | no | Cost estimate at today's and 2027 rates |
| 3 | `.venv/bin/python create_voices.py` | yes | Creates Dadi and Riya **once** → `out/voices.json`, samples in `out/samples/` |
| 4 | Listen to `out/samples/*.wav` | | Fix the prompt in the spec now if a voice is wrong |
| 5 | `.venv/bin/python generate.py --clips C01` | yes | First clip only, then listen (Hinglish pronunciation, spec 10.2) |
| 6 | `.venv/bin/python generate.py` | yes | All remaining clips (finished ones are skipped) |
| 7 | `.venv/bin/python validate_audio.py` | no | Automatic audio checks (spec 10.2) |
| 8 | `.venv/bin/python estimate_cost.py --actual` | no | Real cost from manifests and `out/usage.jsonl` |
| 9 | Fill the review sheet (spec 11) | | By-ear checks |

Useful flags for `generate.py`: `--dry-run` (print requests, no key needed), `--redo T3 T7` (with one `--clips`), `--replace-tag chuckle=laugh`, `--force`.

## Outputs (`out/`)

- `audio/Cxx.wav`: 24 kHz, mono, 16-bit, turns joined with 300 ms silence (gitignored, `*.wav`)
- `manifests/Cxx.json`: per-turn start/end seconds, voice ID, style, text (used for scoring)
- `voices.json`: the two voice IDs. Never recreate a voice casually; a new one sounds different.
- `usage.jsonl`: one line per API call with the billed tokens
- `turns/`: per-turn audio cache, so a crash never re-bills a finished turn (gitignored)

## Gotchas

- TTS and voices need `api_version="v1beta"` (set in `common.make_client`).
- `<chuckle>` is not in Google's documented tag list (`<laugh>` is). If it is spoken as a word in C02, rerun with `--replace-tag chuckle=laugh --force`.
- If `hi-IN` is rejected when creating a voice, `create_voices.py` retries without `language_code`.
- Prices double on 2027-01-01 (`common.PRICES`).
