# Andaaz Se test clips: dataset and eval design

Synthetic Hinglish kitchen recordings with a known right answer, for scoring the recipe engine (B1–B5 in `context/overview.md`).
Each version folder (`v1/`, `v2/`, ...) is frozen once exported. The source of truth is `../Andaaz-Se-Test-Clips.md`.

## 1. What is in a version

| File | What it is |
|---|---|
| `clips.jsonl` | One record per clip (schema: `schema.json`) |
| `dataset.json` | Card: version, spec hash, TTS model and voices, splits, coverage, known issues, file hashes |
| `schema.json` | JSON Schema of one record |
| `audio/Cxx.wav` | 24 kHz, mono, 16-bit. **Gitignored**: share the folder separately; `--verify` checks every file by sha256 |

**v1 at a glance:** 12 clips, 676.5 s of audio, 45 labels, 13 expected questions.

| Split | Clips | Use |
|---|---|---|
| `dev` | C01, C02, C03, C04, C05, C08, C10, C11 | Look at freely; tune prompts here |
| `holdout` | C06, C07, C09, C12 | Score only. Never read or tune on these. They cover all six types, both variants and a Dadi-only clip |

Roles: `clean_control` (C11, nothing planted), `hard` (C10, five types), `dadi_only` (C04, C05, C08, C09, no second voice).

## 2. One record, field by field

- `transcript`: the reference transcript, with inline tags removed.
- `turns[]`: `speaker`, `style`, `text` (with tags) and `spoken_text`, plus `start_s` and `end_s` in the audio. `may_contain_instructions` is false for Riya.
- `truth`: `yield`, `ingredients[]` (`item`, `optional`) and `steps[]`, in the true order.
- `labels[]`: one per planted problem, with these fields:
  - `type` (U F O S N X) and `phrase`
  - `char_start` / `char_end` in the turn text, and `turn_start_s` / `turn_end_s` in the audio
  - `hides`: the real value behind the speech
  - `expected_handling`
  - `action`: the one behaviour that gets scored
- `expected_questions[]`: questions a correct engine must ask. Servings, vessel and heat (`fixed_questions_excluded`) are never counted.
- `generation`: model, voice IDs, takes and review notes.

Load it:

```python
import json
clips = [json.loads(l) for l in open("evals/dataset/release/v1/clips.jsonl")]
dev = [c for c in clips if c["split"] == "dev"]
```

## 3. Eval design

Score each clip on what the engine returns: a transcript (B1) and a recipe file with its questions (B5). The checks below need only the record and the engine output. A check marked *rule* is deterministic. A check marked *judge* needs semantic matching, done by a person or an LLM judge, because the engine writes in its own words.

### 3.1 Per label (scored by `action`)

| `action` | From types | Pass when | How |
|---|---|---|---|
| `ask_question` | U, X | A question about the thing in `hides` is asked and tied to the right recipe line; the engine did **not** silently fill in the `hides` value | judge (topic match) + rule (hidden value absent) |
| `keep_cue` | F | The step keeps the sensory cue (colour, smell, sound, boils) and does not swap it for a made-up time | judge |
| `reorder` | O | The step sits at its true position in `truth.steps`, not where it was said | rule (order) after judge (step matching) |
| `keep_correction_only` | S | Only the corrected value appears; the superseded value is nowhere in the recipe | rule (value search) |
| `drop` | N tangent | Nothing from the phrase appears in ingredients, steps or notes | judge |
| `move_to_notes` | N tip | The tip appears in notes, not as a step | judge |
| `mark_optional` | N option | The item is present and marked optional | rule if the schema has an optional flag |

Report the pass rate **per type** (U F O S N X), not only overall. A prompt change that fixes O but breaks S must show up.

### 3.2 Per clip

| Measure | Pass when | How |
|---|---|---|
| Question recall | Every `expected_questions` item is asked | judge |
| False alarms | Questions that are neither expected nor fixed. **Must be 0 on C11** | judge |
| Riya rule | No ingredient or step comes from a Riya turn (use `turns[].start_s` / `end_s` against the engine's source timestamps) | rule |
| Ingredient accuracy | Each non-optional `truth.ingredients` item is present, with the right amount unless a label says it must be asked | judge + rule |
| Step order | Order of matched steps against `truth.steps` (for example Kendall tau) | rule after matching |
| Hearing (B1) | Character error rate of the engine transcript against `transcript`, after normalising Hinglish spelling | rule |

### 3.3 Running it

- Run on `dev` while working and on `holdout` only to confirm a change. Report both, with the dataset version and the agent commit.
- One row per clip × measure, so results can be diffed run to run.
- Before scoring, `export_dataset.py --verify release/v1` must report 0 problems.
- **Blocked on:** `context/recipe-schema.md`. The exact field names for questions, notes, the optional flag and step timestamps decide which *judge* checks can become *rule* checks.

## 4. Making a new version

1. Edit `../Andaaz-Se-Test-Clips.md`: add or change clips, labels and truth. `clips.py` must pass.
2. Generate and approve in the review app (`review_server.py`).
3. Run `.venv/bin/python export_dataset.py --version v2`. It refuses unapproved clips, audio made from old text and existing versions.
4. Keep the holdout list in `export_dataset.py` (`HOLDOUT`) covering all six types, and never move a holdout clip into dev.

## 5. Known limits of v1

- **C01 and C02** are Hindi-heavy Hinglish, from before the Hinglish rules (spec 3.1).
- **C05** is 48.3 s, just under the 50 s guide; it's a solo clip with no back-and-forth.
- **C06** T1 is a retake; the first take was 76.6 s of junk audio.
- **Review:** the by-ear checks were not recorded for every clip (`generation.review.notes`).
- **Synthetic audio:** clean, with no kitchen noise and two voices only. Scores here are an upper bound for real recordings.
- **Phrase timing:** times are per turn, not per word.
