# Extraction pipeline: context for coding agents

Place this file at `context/extraction-pipeline.md`. Read it fully before writing or changing anything under `agent/`, `evals/` or `backend/functions/run_pipeline/`.

## 1. What you are building

The extraction pipeline is the "intelligent" half of Andaaz Se. It takes one audio recording of a person cooking and talking, and returns one recipe file.

- Input: an audio file in S3.
- Output: a recipe file (JSON) in S3, plus a small result object.
- It runs once per recording. Nothing in it runs when a user later answers a question.
- The rest of the backend is "clerical": it stores records, checks permissions and tracks status. It never sees a transcript.

This is version 0. It is deliberately small. We will improve it in steps, judged by scores on 12 labelled test clips.

## 2. Fixed decisions (do not change without being asked)

- Audio only. No video.
- Speech to text is Fish Audio's ASR API (`agent/hear_fish.py`, default `HEAR_PROVIDER=fish_audio`). Amazon Transcribe stays as the second provider (`HEAR_PROVIDER=transcribe`). No custom vocabulary. Changed 2026-12-19 by the user: Transcribe is blocked on the project's AWS Free plan.
- The language is Hinglish (Hindi and English mixed). Fish auto-detects the language (optional hint `FISH_ASR_LANGUAGE`); Transcribe runs with language identification for `hi-IN` and `en-IN`.
- Both providers' output is turned into the same Transcribe-shaped result, so `prepare` does not change. Fish gives word timestamps and speaker turns, but no confidence, so no word is marked low-confidence.
- The model is called through the Strands Agents SDK, via OpenRouter with a free model (default `MODEL_PROVIDER=openrouter`, id in `OPENROUTER_MODEL`) or Amazon Bedrock (`MODEL_PROVIDER=bedrock`). Changed 2026-12-19 by the user: Bedrock is not authorised on the project's AWS account.
- Version 0 uses exactly one model call per recording.
- The pipeline never guesses a missing amount. It leaves it empty and asks a question.

## 3. The pipeline

```
audio -> 1. hear -> 2. prepare -> 3. extract -> 4. check -> recipe file
```

| Step | Module | Kind | Input | Output |
|---|---|---|---|---|
| 1. Hear | `agent/hear.py` | AWS call | `AudioRef` | Raw Transcribe result (dict) |
| 2. Prepare | `agent/prepare.py` | Pure code | Raw Transcribe result | `list[Segment]` |
| 3. Extract | `agent/extract.py` | One LLM call | `list[Segment]` | Draft recipe (dict) |
| 4. Check | `agent/check.py` | Pure code | Draft recipe | `RecipeFile` or a failure |

Step details:

1. **Hear.** Start a Transcribe batch job on the audio with speaker labels on. Poll until it finishes. Return the result JSON. Word timestamps and word confidence must be kept.
2. **Prepare.** Group words into numbered segments. Start a new segment when the speaker changes or there is a pause longer than 1 second. Mark the speaker with the most words as `main`, any other as `other`. List words with confidence below 0.6 in `low_confidence_words`.
3. **Extract.** Send the segments to the model with the prompt in `agent/prompts/extract.py`. Ask for the recipe file shape as structured output.
4. **Check.** Validate the draft against the schema. If it is invalid, run step 3 once more. If it is still invalid, return a failure. Also enforce the rules in section 7 that code can check.

## 4. Code layout

```
agent/
├─ contracts.py        # the ONLY module the backend may import
├─ schema.py           # Segment, RecipeFile and friends (pydantic models)
├─ hear.py             # Transcribe: start job, poll, fetch result
├─ prepare.py          # raw transcript -> segments (pure, no I/O)
├─ extract.py          # segments -> draft recipe (one model call)
├─ check.py            # validate, apply code-checkable rules (pure, no I/O)
├─ model.py            # builds the OpenRouter or Bedrock model / Strands agent, in one place
├─ prompts/
│  └─ extract.py       # the extraction prompt as a constant string
├─ config.py           # reads settings from environment, nowhere else
├─ run_local.py        # run steps 2-4 or 3-4 on a file from your laptop
└─ requirements.txt

backend/functions/run_pipeline/
└─ handler.py          # Lambda: thin glue between the backend and agent.contracts

evals/
├─ cases/C01 ... C12/  # segments.json, truth.json, labels.json per clip
├─ run.py              # runs the pipeline on the cases and prints the score table
└─ README.md

tests/
├─ fixtures/
│  ├─ recipe_file.json       # the one shared sample recipe file
│  └─ transcribe_result.json # a small real Transcribe result
└─ agent/
   ├─ test_prepare.py
   ├─ test_check.py
   └─ test_extract.py        # uses a fake model
```

Dependency rule: `prepare.py` and `check.py` import only `schema.py`. `extract.py` imports `model.py`, `schema.py` and the prompt. `contracts.py` wires the steps together. Nothing in `agent/` imports from `backend/`.

## 5. The contract with the backend

`agent/contracts.py` exposes exactly two functions.

```python
def build_recipe(audio: AudioRef, recipe_id: str) -> PipelineResult:
    """Full pipeline: hear -> prepare -> extract -> check.
    Writes the recipe file to S3 on success. Never raises for expected failures."""

def build_recipe_from_segments(segments: list[Segment], recipe_id: str) -> RecipeFile:
    """Steps 3 and 4 only. No AWS calls except the model. Used by evals and tests."""
```

Types:

```python
class AudioRef:
    bucket: str
    key: str            # e.g. audio/{user_id}/{recipe_id}.m4a

class PipelineResult:
    ok: bool
    recipe_key: str | None    # e.g. recipes/{user_id}/{recipe_id}.json
    question_count: int
    failure_reason: str | None  # one of the codes in section 8
    failure_detail: str | None  # short human-readable text
```

Rules for this boundary:

- The backend passes an S3 location in and gets an S3 location back. It never receives transcript text or segments.
- `build_recipe` catches expected failures and returns `ok=False` with a reason. It raises only for programming errors.
- The pipeline does not read or write DynamoDB. Status changes belong to the backend.
- The pipeline may write its working files under `transcripts/{user_id}/{recipe_id}/` for debugging. The backend ignores that prefix.

## 6. How the backend calls it

One Lambda, `run_pipeline`, is triggered when a file lands under `audio/` in the bucket. It is clerical glue and stays thin.

```python
# backend/functions/run_pipeline/handler.py  (shape, not final code)
def handler(event, context):
    audio = audio_ref_from_s3_event(event)
    user_id, recipe_id = ids_from_key(audio.key)

    recipes_table.set_status(user_id, recipe_id, "PROCESSING")
    result = contracts.build_recipe(audio, recipe_id)

    if result.ok:
        recipes_table.attach_recipe_file(user_id, recipe_id, result.recipe_key)
        status = "NEEDS_ANSWERS" if result.question_count > 0 else "FINAL"
        recipes_table.set_status(user_id, recipe_id, status)
    else:
        recipes_table.set_failed(user_id, recipe_id, result.failure_reason, result.failure_detail)
```

Things to know:

- The handler waits for Transcribe inside the same invocation. Set the Lambda timeout to 15 minutes. This is fine for version 0; `hear.py` is isolated so the wait can be moved out later without touching other modules.
- The handler must be safe to run twice for the same file (S3 can deliver an event more than once). If the recipe already has a recipe file, do nothing.
- The frontend only polls the recipe's status. It never calls the pipeline.
- When a user answers a question, the backend edits the recipe file itself, using the question's `about` field (section 7). The pipeline is not involved.

## 7. Data shapes

### Segment (output of prepare)

```json
{
  "id": 3,
  "speaker": "main",
  "start": 12.4,
  "end": 19.8,
  "text": "Ab adrak kootke daal do, thoda sa.",
  "low_confidence_words": ["kootke"]
}
```

### Recipe file (output of the pipeline)

Schema v2 (2026-12-19). Copy of `tests/fixtures/recipe_file.json`:

```json
{
  "schema_version": 2,
  "recipe_id": "abc123",
  "title": "Masala chai",
  "ingredients": [
    {"id": "i1", "name": "water", "amount": "1.5 cups", "note": null, "from_segments": [1]},
    {"id": "i2", "name": "ginger", "amount": null, "note": "Crushed.", "from_segments": [3]},
    {"id": "i3", "name": "tulsi leaves", "amount": null, "note": "Optional, a nice addition in winter.", "from_segments": [5]}
  ],
  "steps": [
    {"id": "s1", "text": "Put the water on high heat with the crushed ginger and cardamom.",
     "cue": null, "note": null, "from_segments": [1, 3], "start_seconds": 0.0},
    {"id": "s2", "text": "Add the tea leaves and boil.",
     "cue": "jab tak rang achha gehra na ho jaye", "note": "Don't let it boil over.", "from_segments": [4, 7], "start_seconds": 21.3}
  ],
  "notes": "Dadi makes this every morning; stronger in winter.",
  "questions": [
    {"id": "q1", "text": "How much ginger?", "about": "i2", "answer": null},
    {"id": "q2", "text": "How many tulsi leaves, if you add them?", "about": "i3", "answer": null}
  ]
}
```

Field rules:

- `amount` is one string as a cook would write it ("2 tsp", "1.5 cups"), or `null` when unknown. Do not split it into number and unit.
- `title` is the dish name as spoken, in the transcript's original language and script. If the dish is never named, it is "Untitled recipe" (the family can rename it).
- `note` (on every ingredient and step) and `notes` (one for the whole recipe) are free text, or `null`. Never a blank string. Cooking tips, warnings, variations and serving ideas go here. Family stories and other tangents are dropped, never kept in notes (decision 2026-12-19).
- `cue` stays in the original language and script, exactly as transcribed.
- From the model, the text "None", "null", "nil" or "N/A" in any of these optional fields means `null` (`schema.py`).
- An optional ingredient is a normal ingredient whose `note` starts with "Optional".
- Steps are in cooking order: the list position is the order. There is no `order` field.
- `cue` holds a doneness cue in the speaker's own words, unchanged. It is `null` when the step has a plain time or no cue.
- `from_segments` (ingredients and steps) lists the segment ids the item came from. It must not be empty.
- `start_seconds` is the start time of the earliest segment in `from_segments`. Code fills this in `check.py`; the model does not.
- `about` is the id of an ingredient or step, or `null` for a general question.
- A question is open while `answer` is `null`. The answer to a question about an ingredient whose `amount` is `null` becomes that amount; any other answer is added to the recipe `notes`.
- Removed in v2: `optional`, `certain`, `order`, the `Note` objects (`n1`...), and the question's `fills`, `reason`, `state`. Any of them is now an unknown key and rejected.

Rules `check.py` must enforce in code:

- Ids are unique within ingredients, steps and questions.
- Every `about` id is an ingredient or step id.
- Every ingredient with `amount: null` has exactly one question about it.
- Every `from_segments` id exists and belongs to a `main` speaker segment.
- Compute `start_seconds` for every step. Keep every list in the draft's order.
- A missing or blank title becomes "Untitled recipe" (`check.UNTITLED`); it does not fail the recipe.

Not checked in code: that a low-confidence word affecting an amount or ingredient got a question (the model translates words, so code cannot tell). The prompt (rule 8) and evals cover it.

`tests/fixtures/recipe_file.json` is the single source of truth for this shape. The frontend and backend tests use the same file. If you change the shape, update the fixture, `schema.py` and this section in the same change.

## 8. Failure reasons

| Code | When |
|---|---|
| `transcription_failed` | The Transcribe job fails or times out |
| `no_speech` | Fewer than 20 words from the main speaker |
| `not_a_recipe` | The model reports no cooking instructions in the segments |
| `model_output_invalid` | The draft fails validation twice |

Never write a recipe file on failure.

## 9. What the extraction prompt must say

Keep the prompt in `agent/prompts/extract.py` as one constant. It must state these rules, each in a plain sentence:

1. Only the `main` speaker gives instructions. Lines from `other` are never steps or ingredients.
2. A vague or missing amount stays `null` and gets a question. Never invent a number.
3. A doneness cue (colour, smell, texture, sound, number of boils) is copied into `cue` in the speaker's words.
4. A step is placed where it happened, not where it was mentioned (list order is cooking order).
5. When the speaker corrects herself, keep only the correction, without the superseded value ("butter", not "butter, not oil").
6. Drop tangents. Put tips, warnings, stories and variations in `notes` or in a step's or ingredient's `note`. An optional item is an ingredient whose `note` starts "Optional".
7. A step or ingredient that is needed but never said gets a question.
8. A word listed in `low_confidence_words` that affects an amount or ingredient gets a question.
9. Write step text and questions in simple English. Keep cues and dish names as spoken.
10. If the segments contain no cooking instructions, say so instead of producing a recipe.

A prompt change is a behaviour change. After any edit to the prompt, run `evals/run.py` and report the score table.

## 10. Evals

- The 12 labelled clips are described in `evals/dataset/Andaaz-Se-Test-Clips.md` (frozen as `evals/dataset/release/v1`). Each becomes a folder in `evals/cases/`.
- `segments.json` is built from the script text (perfect transcript). This tests steps 3 and 4 without Transcribe.
- `truth.json` is the true recipe. `labels.json` is the list of planted problems.
- `evals/run.py` calls `build_recipe_from_segments` for each case and prints, per problem type: caught, missed, false alarms. It also reports amounts right and order right.
- C11 has nothing planted. Any question it produces is a false alarm.
- Evals call the real model. They are run by hand, never as part of the test suite.

## 11. Tests

- Tests never touch the network, AWS or a real model.
- `test_prepare.py`: segment boundaries, main-speaker choice, low-confidence marking, using the Transcribe fixture.
- `test_check.py`: each rule in section 7 has one passing and one failing case; `start_seconds` is computed correctly.
- `test_extract.py`: with a fake model that returns the fixture, the function returns it; with a fake that returns bad output twice, the result is `model_output_invalid`.
- The whole `tests/agent` folder must run in under 10 seconds.

## 12. Working rules for coding agents

- Look up the current Strands Agents, OpenRouter, Fish Audio, Bedrock and Transcribe documentation before writing calls to them. Do not write API calls from memory.
- Do not hardcode a model id. Read it from `config.py`.
- Keep `prepare.py` and `check.py` free of I/O so they stay easy to test.
- One step per module. Do not merge steps or add new ones unless asked.
- Do not add retries, caching, queues or extra model calls. Version 0 is one call.
- Log one line per step with the recipe id, step name and duration. Never log full transcript text at info level.
- If a test fails, fix the code or report the problem. Never weaken or delete the test.
- When unsure whether something belongs to the pipeline or the backend, ask: does it need judgement? If not, it belongs to the backend.

## 13. Build order

1. `schema.py` and `tests/fixtures/recipe_file.json`.
2. `check.py` with its tests.
3. `prompts/extract.py`, `model.py`, `extract.py` with the fake-model test.
4. `contracts.build_recipe_from_segments` and `run_local.py`.
5. `evals/` on the 12 cases. Record the first score table as the baseline.
6. `prepare.py` with its tests.
7. `hear.py`, then `contracts.build_recipe`.
8. `backend/functions/run_pipeline/handler.py`.

Stop after step 5 and report the baseline before continuing.
