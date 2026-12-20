# agent/ notes

**What it is for:** The intelligent side (B in `context/overview.md`). Turns a recording of someone cooking, with amounts given "andaaz se" (by estimate), into a recipe file with questions for the gaps.
**Owner:** _unassigned_ · **Last updated:** 2026-12-18

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- **Read `context/extraction-pipeline.md` fully first.** It is the v0 design (steps hear → prepare → extract → check) and replaces the B1–B5 file plan below.
- Read "Backend: how the work is organised" in `context/overview.md`. This folder is the **intelligent side (B1–B5)**: audio in, recipe file out.
- **Design for every case.** Before you write an API or a logic function, list every case it can meet (decision table, state transitions, boundaries, bad paths). Put the list in its docstring under `Cases:` and make the code handle each one. How: `context/testing.md` → "Design for every case".
- Read `context/testing.md`. The **Testing** section below is your part of it.
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Every error becomes a test.** If you hit an error (crash, wrong result, bad reply) and it can be tested, add a test that reproduces it to `tests/agent/` with the fix, so it can never come back. Never fix a testable error without one.
- **Before you open a PR to `dev`:** run `tests/agent/`, and every test must pass. If there are no tests yet, skip this. Then update this file and the `agent/` block in `context/NOTES.md`.

## Format

Interface line (use it inside Handoff when you list several things):

```
- <name> — <endpoint | function | event | table | env var | output> — <shape or signature> — <planned | working | stable>
```

Log entry:

```
### YYYY-MM-DD · <short title>
- Did: <what changed>
- Exposes: <new or changed interface, or "none">
- Needs: <what it depends on from other folders, or "none">
- Affects: <folders that must react, or "none">
- Open: <todo or known issue, or "none">
```

## Tech stack

Status: `decided | likely | TBD`. Add a row for every library or tool you introduce.

| Part | Choice | Version | Status | Notes |
|---|---|---|---|---|
| Language | Python | 3.14 (tested) | decided | same version as backend; venv `agent/.venv` (gitignored) |
| Agent framework | Strands Agents (`strands-agents`) | 1.70.0 | decided | `agent(..., structured_output_model=DraftRecipe, limits={"structured_output_attempts": 1})` in `model.py` |
| Model host | OpenRouter (default) / Amazon Bedrock | | decided | `MODEL_PROVIDER`; OpenRouter through Strands `OpenAIModel` (needs `openai>=1.68,<4`, tested 3.74.1) |
| Model | free OpenRouter model, _id TBD_ | | likely | `OPENROUTER_MODEL` (e.g. `nvidia/nemotron-3.5-super-vl:free`, fallback `z-ai/glm-5.3:free`; must support tools + `tool_choice`); Bedrock: `BEDROCK_MODEL_ID` |
| Transcription (B1) | Fish Audio ASR (default) / Amazon Transcribe | `transcribe-2-pro` | decided | `HEAR_PROVIDER`; Fish: `POST https://api.fish.audio/v1/asr`, multipart, word timestamps + diarization, no confidence; paid per audio hour |
| Validation | pydantic | 2.14 | decided | `schema.py` |
| AWS SDK | boto3 + `botocore[crt]` | 1.45 | decided | crt needed for `aws login` credentials; in `requirements.txt` |
| Tests | pytest | 9.2 | decided | see `tests/NOTES.md` |
| Dependencies | `agent/requirements.txt` | | | |

## Branches

From `context/overview.md`. Each branch changes the content from one form to the next. Files are the planned homes.

- **B1 Hearing:** audio becomes timestamped text with word confidence → _TBD_ (see Open decisions in `context/NOTES.md`)
- **B2 Understanding:** text becomes segments tagged with the nine labels → `labeller.py`
- **B3 Composing:** labelled segments become an ordered recipe → `stitcher.py`
- **B4 Gap finding:** one question per gap, each tied to one recipe line → `questions.py`
- **B5 Packaging:** everything becomes one recipe file, checked against `context/recipe-schema.md` → _TBD_

Boundary rules:
- One contract: audio in, recipe file out. Only the backend's A4 calls it.
- B runs once per recording. Nothing here runs when the user answers a question.
- The questions travel inside the recipe file.

## Testing

Full plan: `context/testing.md`. Your part:

- **Unit tests** in `tests/agent/`:
  - **B3 composing:** given fixed labelled segments, steps come out in the right order and corrections are dropped. No LLM.
  - **B5 packaging:** a recipe file is accepted or rejected against the schema. Use `tests/fixtures/recipe_file.json`.
  - Now: one file per module in `tests/agent/` (check 28, extract 18, contracts 13, schema 62, config 19, model 9, prompts 7, run_local 6 = 162); fake model and fake `strands` modules; 0.5 s.
  - Every function lists its cases in a `Cases:` docstring; every fixed bug has a regression test.
- **Never test LLM output in the suite.** Check prompt changes by hand with `run_local.py`, then score them on `evals/dataset/release/v1` (see `evals/NOTES.md`).
- **Fakes only:** no real Bedrock, no real Transcribe.

## Handoff
What other folders need to know about this one.

- `agent.contracts.build_recipe_from_segments(segments, recipe_id, *, call_model=None) -> RecipeFile` — function — raises `PipelineFailure(.reason, .detail)` — working
- `agent.contracts.build_recipe(audio: AudioRef, recipe_id) -> PipelineResult` — function — hear → prepare → extract → check, writes `recipes/{user_id}/{recipe_id}.json`; never raises for expected failures; `ValueError` for a bad key — working (not yet run on AWS)
- `agent.hear.transcribe(audio, recipe_id) -> dict` / `agent.prepare.prepare(raw) -> list[Segment]` — functions — internal to agent/ — working
- Shapes: `agent/schema.py`; sample `tests/fixtures/recipe_file.json` (+ `segments.json`)
- **Recipe file:** must match `context/recipe-schema.md`. Includes ingredients with quantities, steps with timestamps, notes, highlights on anything uncertain, and the open questions (each tied to one line).
- **Runtime needs:** _TBD_ (typical run time, memory, dependency size; for `infra/`)

## Dev context
What an agent with no prior context needs to start work here.

- **Install:** `uv venv agent/.venv --python 3.14 && uv pip install --python agent/.venv/bin/python -r agent/requirements.txt pytest`
- **Run locally (real model):** `aws login`; put `BEDROCK_MODEL_ID` + `AWS_REGION` in repo-root `.env` (see `.env.example`; real env vars win); smoke test `agent/.venv/bin/python -m agent.run_local tests/fixtures/segments.json` (1 model call); evals `python -m evals.run`
- **Local setup check:** `contracts.prepare_local_run()` loads `.env` and fails fast with `ConfigError`; Lambda never calls it
- **IAM for local runs:** `bedrock:InvokeModel` + `bedrock:InvokeModelWithResponseStream` on the inference profile and its foundation models (Strands streams by default)
- **Tests:** `agent/.venv/bin/python -m pytest tests/agent -q` (from repo root)
- **Logging:** `contracts` writes one INFO line per step: `recipe=<id> step=extract|check outcome=<ok|reason> duration=`; per-attempt lines in `extract` are DEBUG
- **Retry budget:** `extract.extract` makes at most 2 model calls; an attempt is invalid on schema errors or any `check.rule_errors` (passed in as `accept`)
- **Optional items:** check requires a question for every null amount, incl. optional ones (v2: note "Optional...", e.g. tulsi); evals excuse those questions
- **Transcribe settings:** `TRANSCRIBE_LANGUAGE_MODE` = `multi` (default; `IdentifyMultipleLanguages` over hi-IN, en-IN) | `identify` | `hi-IN` | `en-IN`; speaker labels on, `TRANSCRIBE_MAX_SPEAKERS`=2; poll `TRANSCRIBE_POLL_SECONDS`=5, timeout `TRANSCRIBE_TIMEOUT_SECONDS`=840
- **Transcribe output:** written by Transcribe to `transcripts/{user_id}/{recipe_id}/transcribe.json` in the audio bucket; contracts adds `segments.json` (best effort). Job name `andaaz-se-<recipe_id>`; a repeated S3 event rejoins the existing job
- **Script:** hi-IN output is Devanagari (AWS docs); prompt and eval segments are romanised. Not handled in the pipeline yet; check on the first real job
- **Sample Transcribe result:** `tests/fixtures/transcribe_result.json` is hand-made from the documented format; replace with a real job output
- **Known failures:** _TBD_
- **Tried and dropped:** _TBD_ (prompt or design changes that didn't work, so nobody repeats them)

Rules:
- Code outside `agent/` imports only `contracts.py`.
- One file per prompt in `prompts/`, one file per Strands tool in `tools/`.
- `model.py` is the only place the Bedrock model is set up.
- B3 and B5 stay pure logic with no LLM calls, so they can be unit-tested.

## Open

_None yet._

## Log

### 2026-12-20 · Ingredient answer handoff
- Did: pipeline.to_backend optional ingredientIndex for a single missing amount
- Exposes: internal zero-based ingredient list position, omitted on merged prompts
- Needs: A4 validation and A5 answer update
- Affects: backend, no HTTP field change
- Open: combined prompts remain step-only

### 2026-12-20 · Try-a-recording page
- Did: `agent/try_page.py` + `try_page.html`: local page (stdlib http.server, port 8078) to run one recording through hear → prepare → extract → check and inspect raw Fish result, segments, recipe v2, backend shape, step timings; tests `tests/agent/test_try_page.py`
- Exposes: `python -m agent.try_page`; `try_page.run(data, filename, transcript_only=False)`
- Needs: FISH_AUDIO_API_KEY (paid per audio minute), OPENROUTER_API_KEY, OPENROUTER_MODEL from env or .env
- Affects: none (not part of the app)
- Open: none

### 2026-12-20 · Backend entry point `agent/pipeline.py`
- Did: `generate(*, recipeId, audioKey)` for AGENT_HANDLER: reads `audio/<32 hex>` from AUDIO_BUCKET, Fish filename extension from the object's Content-Type, runs hear → prepare → extract → check, returns the backend shape; writes nothing
- Exposes: `agent.pipeline:generate`, `to_backend(RecipeFile)`, `AgentError(reason).error_code` (no_speech → NO_SPEECH, not_a_recipe → NOT_A_RECIPE, model_output_invalid → INVALID_AGENT_OUTPUT, transcription_failed → PROCESSING_FAILED)
- Needs: backend `jobs.process` reads `error_code` (done, same branch)
- Affects: backend, infra (worker ZIP), tests/integration
- Open: HEAR_PROVIDER=transcribe not supported by generate (key has no extension) → ConfigError

### 2026-12-20 · Merged dev, PR to dev
- Did: merged `dev` (frontend PR #2, backend PR #4) into `feature/agent-pipeline-v0`, no conflicts; whole suite 968 passed (agent 449, evals 446, backend 73 with `backend/requirements-dev.txt`)
- Did: `ci.yml` agent job also installs `evals/requirements.txt` (hearing tests import `indic_transliteration`)
- Exposes: unchanged (`build_recipe`, RecipeFile v2)
- Affects: backend (its draft `context/recipe-schema.md` wants `generate(recipeId, audioKey)` and the `sample-recipe.json` shape; adapter still to write)
- Open: the adapter; Lambda timeout/memory and secrets for the Fish and OpenRouter keys

### 2026-12-19 · Recipe file v2
- Did: `schema.py` v2 (`schema_version` 2): dropped `optional`, `certain`, step `order`, `Note` objects, question `fills`/`reason`/`state`; added `note` on ingredients and steps, recipe `notes` is one free text; fixture updated
- Did: `check.py` drops the order 1..N, certain-forcing, fills and note-from_segments rules; keeps ids unique, `about` exists, exactly one question about each null-amount ingredient, from_segments exist and are `main`; lists kept in draft order (no sort)
- Did: `EXTRACT_PROMPT` rewritten for v2 (optional = ingredient with note "Optional...", tips in `notes`/`note`, list order = cooking order, corrections keep only the new value); evals not re-run yet
- Exposes: `RecipeFile` v2 (`context/extraction-pipeline.md` §7); rule error text now `iN has no amount and K questions about it (need 1)`
- Affects: backend (answer to a question about a null-amount ingredient becomes its amount, else added to `notes`), frontend, evals (`evals/fake.py`, `score.py` still v1: 70 tests in `tests/evals` fail)

### 2026-12-19 · Free providers: Fish Audio ASR + OpenRouter
- Why: the AWS project account is on the Free plan; Transcribe is denied by its SCP and Bedrock models are NOT_AUTHORIZED. User's decision: Fish Audio for speech to text, an OpenRouter free model for extraction
- Did: `hear_fish.py` (Fish → Transcribe-shaped result: exact word times, speaker turns → `spk_N`, punctuation from turns, no confidence); `config.py` (`MODEL_PROVIDER`, `OPENROUTER_*`, `HEAR_PROVIDER`, `FISH_*`, keys masked in repr); `model.py` (OpenRouter via Strands `OpenAIModel`, Bedrock kept); `contracts` (hear provider dispatch, Fish reads audio bytes from S3; `transcribe_file_for_eval` for local files)
- Costs: OpenRouter free models are $0 but capped at 50 requests/day (1,000/day after buying 10 credits), 20/min; may need the privacy "model training" toggle. Fish ASR is NOT free: $0.06/audio hour until 2026-12-31, $0.16 after; never-topped-up accounts get 402
- Needs: `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `FISH_AUDIO_API_KEY` in `.env`; a real Fish call to confirm Hinglish quality and the response shape

### 2026-12-18 · Transcribe: hear, prepare, build_recipe (build steps 6–7)
- Did: `hear.py` (Transcribe job, poll, read result from S3), `prepare.py` (words → segments), `contracts.build_recipe` (S3 recipe write)
- Did: one audio-key parser (`hear.parse_audio_key`); one INFO line per step from contracts (hear logs DEBUG); 488 tests
- Exposes: `contracts.build_recipe` — function — working (fakes only)
- Needs: S3 bucket + Transcribe and S3 IAM (infra); a real job to confirm output shape and script
- Open: Devanagari vs romanised text; hear-before-baseline order changed on request

### 2026-12-18 · Run locally on Bedrock
- Did: `config.load_env_file()` (repo-root `.env`, real env wins); `contracts.prepare_local_run()`; `run_local` and `evals.run` fail fast on missing setup
- Did: `botocore[crt]` in `requirements.txt`; Bedrock keys in `.env.example`
- Exposes: `contracts.prepare_local_run`, `contracts.ConfigError` — function — working
- Affects: evals (`evals/run.py` calls `prepare_local_run` before real runs)
- Open: baseline needs a model id + `aws login`

### 2026-12-18 · Every function cased and tested
- Did: `Cases:` docstrings on every function; tests for every module (162); 9 bugs fixed, each with a regression test
- Did: schema rejects end<start segments, blank amount, null amount marked certain, inconsistent PipelineResult
- Exposes: none (RecipeFile shape unchanged)
- Affects: tests (suite now 356 tests, above the ~35 target in `context/testing.md`, by request)
- Open: Python version still an Open decision (3.14 tested)

### 2026-12-18 · Extraction pipeline v0, build steps 1–4
- Did: `schema.py`, `check.py`, `prompts/extract.py`, `model.py`, `config.py`, `extract.py`, `contracts.py`, `run_local.py` per `context/extraction-pipeline.md`
- Exposes: `contracts.build_recipe_from_segments` — function — working
- Needs: Bedrock model id (`BEDROCK_MODEL_ID`) + AWS creds for the baseline eval
- Affects: evals (`evals/run.py` calls it), tests (`tests/fixtures/recipe_file.json` is the shared sample)
- Open: build steps 6–8 (prepare, hear, Lambda) wait for the baseline score
