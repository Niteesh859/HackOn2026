# backend/ notes

**What it is for:** The clerical side (A in `context/overview.md`): records, files, permissions and the hand-off to the agent. It follows rules, not judgement: the same input always gives the same result.
**Owner:** _unassigned_ · **Last updated:** _never_

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- Read "Backend: how the work is organised" in `context/overview.md`. This folder is the **clerical side (A1–A5)**. Every route and function belongs to one branch, so name the branch in its docstring.
- **Design for every case.** Before you write an API or a logic function, list every case it can meet (decision table, state transitions, boundaries, bad paths). Put the list in its docstring under `Cases:` and make the code handle each one. How: `context/testing.md` → "Design for every case".
- Read `context/testing.md`. The **Testing** section below is your part of it.
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Every error becomes a test.** If you hit an error (crash, wrong result, bad reply) and it can be tested, add a test that reproduces it to `tests/backend/` with the fix, so it can never come back. Never fix a testable error without one.
- **Before you open a PR to `dev`:** run `tests/backend/`, and every test must pass. If there are no tests yet, skip this. Then update this file and the `backend/` block in `context/NOTES.md`.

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

Status: `decided | likely | TBD`. Add a row for every library or service you introduce.

| Part | Choice | Version | Status | Notes |
|---|---|---|---|---|
| Language | Python | _TBD_ | decided | |
| Web framework | Flask | _TBD_ | decided | HTTP routes in `functions/api/handler.py` |
| Flask hosting | AWS Lambda, API Gateway HTTP API, apig-wsgi | 2.20.0 | decided | Python 3.12, payload v2 |
| Background jobs | AWS Lambda | | likely | the A4 hand-off to `agent/` |
| Auth | Amazon Cognito | | decided | |
| Database | DynamoDB | | decided | |
| File storage | S3 | | decided | |
| Events | EventBridge | | likely | job status events |
| AWS SDK | boto3 | _TBD_ | likely | |
| Tests | pytest, moto | _TBD_ | likely | see `tests/NOTES.md` |
| Dependencies | `backend/requirements.txt` | | | |

## Branches

From `context/overview.md`. Files are the planned homes; update them as they're built.

- **A1 People and permissions:** confirm the login token, check ownership, apply the public or private rule → `shared/auth.py`
- **A2 Recipe records:** create, list mine, list public, get, edit, finalise, change visibility, delete → `shared/recipes_table.py`
- **A3 Files:** upload link, owner-only playback link, remove files on delete → `shared/storage.py`
- **A4 Jobs:** notice new audio, start the job, record each status, record failures, retry, store the recipe file → `functions/start_transcription/`, `functions/run_agent/`
- **A5 Questions and answers:** list open questions, save an answer into its recipe line, mark one as skipped → _TBD_

Boundary rules:
- Only A4 talks to `agent/`.
- The backend never handles a transcript. Transcription is part of the agent (B1).
- Answers are handled here in A5. Nothing in `agent/` runs when a user answers.

## Testing

Full plan: `context/testing.md`. Your part:

- **Unit tests** in `tests/backend/`:
  - **A1:** the 4 cases of owner or not × private or public.
  - **A4:** every allowed status change works; every other one is refused.
  - **A5:** an answer lands in the right recipe line; skip works; a question can't be answered twice.
- **Integration tests** in `tests/backend/`, with a fake database and a fake agent:
  1. Recipe lifecycle: create, list, get, edit, delete; a second user sees none of it.
  2. Public listing: a recipe shows under public only after it's made public.
  3. Job hand-off: an "audio arrived" event starts the job and moves the status; the fake agent returns `tests/fixtures/sample-recipe.json`.
  4. Questions flow: recipe stored, questions listed, answered, recipe line updated, finalised.
- **No tests for** Flask route handlers, config, response shaping, or code that only passes data through.
- **Fakes only:** no real AWS, no real agent, no LLM.

## Handoff

**Current integration** — [frontend quick start](../context/api-contract.md) · [worker settings](../context/recipe-schema.md)
- Local demo: from repo root, python -m pip install -r backend/requirements-dev.txt then python demo.py
- Tests: python -m pytest -q tests/backend
- AWS API factory: backend.functions.api.handler:create_app
- Worker: backend.functions.audio_received.lambda_handler, S3 ObjectCreated audio/ prefix; real agent = `AGENT_HANDLER=agent.pipeline:generate` (worker ZIP: `python infra/local/build_zip.py`)
- A5: backend/shared/recipes.py answer, no model call

What other folders need to know about this one.

- **Routes:** _TBD_ (method, path, auth, request, response, errors; must match `context/api-contract.md`)
- **Status flow:** _TBD_ (status names and the allowed changes; A4 tests follow this table; record it in `context/recipe-schema.md`)
- **DynamoDB table:** _TBD_ (keys, indexes, query patterns)
- **S3 layout:** _TBD_ (key patterns, e.g. `audio/{userId}/{recipeId}`, `recipes/{recipeId}.json`)
- **Agent hand-off:** _TBD_ (how A4 calls `agent/` and receives the recipe file)
- **For infra:** _TBD_ (how Flask is hosted, handler paths, env vars each function reads, IAM permissions each one needs)

## Dev context
What an agent with no prior context needs to start work here.

- **Install / run locally:** _TBD_ (e.g. `flask --app functions/api/handler run`)
- **User ID source:** _TBD_ (likely the Cognito `sub` claim, read in `shared/auth.py`)
- **Reply shape:** _TBD_ (success and error JSON from `shared/responses.py`)
- **Retry for failed recipes:** _TBD_ (its own call, or part of `PATCH /recipes/{id}`)

Rules:
- `shared/config.py` is the only file that reads environment settings.
- All DynamoDB access goes through `shared/recipes_table.py`. All S3 access goes through `shared/storage.py`.
- Flask routes stay thin: parse the request, call shared code, reply.
- S3 and EventBridge can deliver an event twice, so every handler must be safe to run again.

## Open

- **For Avula (2026-12-20, from the agent branch):** see `context/NOTES.md` → Requests: review the new `NO_SPEECH` / `NOT_A_RECIPE` codes in `shared/jobs.py`; switch `AndaazSeAudioWorkerDev` to `agent.pipeline:generate` (ZIP from `infra/local/build_zip.py`, Timeout ~300 s, 512 MB+, three API keys); ingredient answers don't reach the ingredient list.
- **Local check before any worker deploy:** `RUN_INTEGRATION=1 python -m pytest tests/integration` (Docker; moto stack in `infra/local/`), 24 tests, ~2 min.

## Log

### 2026-12-20 · Flask HTTP API and ingredient answers
- Did: HTTP API v2 gateway, ingredient answers, review of NO_SPEECH and NOT_A_RECIPE
- Exposes: backend.functions.api.gateway.lambda_handler, unchanged nine frontend routes
- Needs: API Lambda environment per config.settings and config.resources
- Affects: A4 validates ingredientIndex, A5 applies one unambiguous answer, hides internal index
- Open: combined prompts and questions with existing amounts remain step-only

### 2026-12-20 · Agent error codes
- Did: `jobs.process` copies an agent exception's `error_code` into `errorCode` when it is NO_SPEECH, NOT_A_RECIPE or INVALID_AGENT_OUTPUT; anything else stays PROCESSING_FAILED (`AGENT_ERROR_CODES`); tests `tests/backend/test_agent_errors.py`
- Exposes: two new FAILED codes (frontend shows errorCode as-is, no change needed)
- Needs: owner review (change made from the agent branch, `context/decisions.md` 2026-12-20)
- Affects: frontend (new codes only), agent
- Open: none

### 2026-12-20 · Backend A handoff
- Did: Flask API, storage, processing worker, questions and 73 offline tests
- Exposes: [nine routes](../context/api-contract.md) and [agent interface](../context/recipe-schema.md)
- Needs: Agent B adapter and shared API host
- Affects: frontend, agent, infra
- Open: real recording acceptance test
