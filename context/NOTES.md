# context/ — team overview

**What it is for:** Two things.
1. **Spec files:** the contract every folder builds against. They win over code.
2. **This file:** the workflow, the whole tech stack, and one page summarising every folder, built from each folder's `NOTES.md`. Most people work in only 1 or 2 folders, and this page lets them see the rest without reading it.

## Workflow

Diagram: `context/git-workflow.svg`

**Branches**
- `main`: production and read-only. Only the owner merges into it, through a PR from `dev`. Never push to it or open PRs to it.
- `dev`: the ongoing branch. All work reaches it only through PRs from feature branches. Never commit straight to it.
- `feature/<folder>-<task>`: one branch per feature, created from `dev`, e.g. `feature/frontend-upload`. Never put two features on one branch.

**Steps**
1. **Start from dev:** `git switch dev && git pull`. Read this file, then the `NOTES.md` of the folder you work in.
2. **Make a feature branch:** `git switch -c feature/<folder>-<task>`
3. **Make micro updates:** small commits that each do one thing. Push the feature branch often (`git push -u origin feature/<folder>-<task>`). Commit messages start with the folder, e.g. `frontend: add upload progress bar`.
4. **Stay in your folders:** work in 1 or 2 folders only. If you need something from another folder, add a row to **Requests**. Don't edit that folder.
5. **Design for every case:** before you write an API or a logic function, list its cases and handle each one. See `context/testing.md`.
6. **Spec missing?** Don't invent shapes in code. Draft the spec in `context/`, put `Status: draft` on its first line, add it to **Open decisions** and tell the user.
7. **Choice not decided?** (a library, version or name that others will see) Ask the user. Record the answer in `context/decisions.md` and in the **Tech stack** of your folder's `NOTES.md` and this file.
8. **Keep notes as you go:** update your folder's `NOTES.md` during the work (tech stack, handoff, dev context, log), not only at the end.
9. **Every error becomes a test:** if you hit an error that can be tested, add a test that reproduces it to `tests/<folder>/` with the fix.
10. **When the feature is done, and only then:**
   1. `git pull origin dev` into your feature branch and fix any conflicts.
   2. Run the tests in `tests/<your folder>/`. They must all pass. If that folder doesn't exist or has no tests, skip this.
   3. Run the whole suite once (under 30 seconds). If another folder's test fails, say so in the PR. Don't change their test.
   4. Do any extra checks your folder's `NOTES.md` lists (for example a build that must succeed).
   5. Update your folder's `NOTES.md` and your folder's block below.
   6. Open a PR from `feature/<folder>-<task>` to `dev`. After it merges, delete the feature branch.
11. **Release (owner only):** a PR from `dev` to `main`, merged by the owner.
12. **Never** push to `main`, commit straight to `dev`, open a PR before the feature is done, or push failing tests, secrets or real users' audio.

## Rules for this file

- Edit only the blocks of the folders you work in. Copy from that folder's `NOTES.md` and never invent. If a block disagrees with its folder's `NOTES.md`, the folder's file is right, so fix the block.
- Anyone can add rows to **Requests**, **Open decisions** and **Contract changes**. Whoever resolves an item deletes it and logs the change in their folder's `NOTES.md`.
- Keep each folder block to 5 bullets, one line each. Write fragments, not sentences. Never write secrets.

## Flow

The user signs in (A1) → `POST /recipes` returns an upload link (A2, A3) → the audio goes straight to S3 → A4 starts the job → `agent/` runs B1 hearing → B2 understanding → B3 composing → B4 gap finding → B5 packaging → A4 stores the recipe file → the frontend shows it → the user answers its questions (A5) → finalise.

- **A = clerical work, in `backend/`.** **B = intelligent work, in `agent/`.** The tree is in `context/overview.md`.

## Spec files

| File | Holds | Used by | State |
|---|---|---|---|
| `overview.md` | Problem, frontend screens, expected endpoints, backend tree (A1–A5, B1–B5) | all; **must-read for frontend, backend, agent** | written |
| `testing.md` | Test plan: rules, design for every case, what to test where | all | written |
| `api-contract.md` | Endpoints, with request and response shapes | frontend, backend, tests | draft |
| `recipe-schema.md` | Recipe JSON and status values | frontend, backend, agent, evals, tests | draft |
| `labels.md` | The nine segment labels and their values | agent, evals | not written |
| `decisions.md` | Settled choices (audio only, no custom vocabulary, providers, …) | all | written |

## Tech stack

Summary only. The details and versions live in each folder's `NOTES.md`. Status: `decided | likely | TBD`.

| Folder | Main stack | Status |
|---|---|---|
| frontend/ | React, TypeScript; Vite likely; other libraries TBD | decided / likely |
| backend/ | Python, **Flask**; Cognito, DynamoDB, S3; Lambda and EventBridge likely; Flask hosting TBD | decided / likely |
| agent/ | Python 3.14, Strands Agents 1.70, OpenRouter (free model) or Amazon Bedrock, Fish Audio ASR or Amazon Transcribe, pydantic; design `context/extraction-pipeline.md`; model TBD | decided |
| evals/ | Python; Gemini 3.8 Flash TTS for synthetic test clips (`evals/dataset/`); rule-based scoring (`evals/run.py`); hearing eval with `indic-transliteration` (`evals/hearing/`) | decided |
| infra/ | AWS CDK; language TBD | decided / TBD |
| tests/ | pytest and moto likely; Vitest likely for frontend | likely |
| CI | GitHub Actions, `.github/workflows/ci.yml`; placeholder, checks nothing yet | decided |

## Testing

The full plan is in `context/testing.md`. In short:
- About 25–35 small tests in total, and the whole suite runs in under 30 seconds.
- No network, no real AWS, no real LLM in tests. LLM quality is measured in `evals/`, by hand, never in the suite.
- Unit tests only where a mistake hurts: A1, A4, A5 (backend), and B3, B5 (agent).
- Four backend integration tests, with fakes.
- Frontend: type check, build, `client.ts` tests and one render test.
- One shared fixture, `tests/fixtures/recipe_file.json`, used by backend, frontend and agent tests.
- Every testable error gets a test that reproduces it. Never weaken a failing test.

## CI

- **File:** `.github/workflows/ci.yml` (GitHub Actions).
- **Runs on:** every PR to `dev` or `main`, and every push to them.
- **Now:** `agent` (tests/agent, tests/evals, Python 3.14), `backend` (tests/backend, tests/infra, Python 3.12), `integration` (tests/integration on the moto stack, Docker).
- **Later:** frontend: type check, build, vitest (85 tests pass locally, 2026-12-20).
- **Rules:**
  - CI runs the same commands as the folder's "before you open a PR" step, and nothing extra.
  - No secrets, real AWS or LLM calls in CI (`context/testing.md`, rule 1).
  - A red CI blocks the merge. Fix the code, never the test.
  - Log every change to `ci.yml` in your folder's `NOTES.md`.

## Who works where

Status: `not started | in progress | blocked | working | stable | off`

| Folder | Owner | Status | Updated |
|---|---|---|---|
| frontend/ | _unassigned_ | not started | — |
| backend/ | _unassigned_ | not started | — |
| agent/ | _unassigned_ | in progress | 2026-12-18 |
| evals/ | _unassigned_ | in progress | 2026-12-18 |
| infra/ | _unassigned_ | not started | — |
| tests/ | _unassigned_ | not started | — |

## Folder blocks

### frontend/
- **Does:** React app: app shell, my recipes, other recipes, upload, recipe page with the questions panel and actions.
- **Exposes:** nothing to other folders; build output for `infra/` _TBD_.
- **Needs:** the 7 endpoints listed in `overview.md`; infra outputs (API URL, Cognito IDs).
- **Open:** none

### backend/
- Flask A1–A5, Cognito, DynamoDB, S3 and Lambda fixture worker
- Nine routes and frontend quick start in [api-contract.md](api-contract.md)
- Worker contract and validation in [recipe-schema.md](recipe-schema.md)
- Agent errors: `jobs.process` records `NO_SPEECH`, `NOT_A_RECIPE`, `INVALID_AGENT_OUTPUT` from the agent's `error_code` (2026-12-20, needs owner review)
- Open work: shared API hosting

### agent/
- **Does:** audio in, recipe file v2 (with questions) out, once per recording: hear (Fish Audio ASR) → prepare → extract (one OpenRouter free-model call) → check. Design `context/extraction-pipeline.md`.
- **Exposes:** `agent.pipeline:generate(*, recipeId, audioKey) -> dict` (the backend's AGENT_HANDLER; returns the `sample-recipe.json` shape, raises `AgentError` with `.error_code`); `agent.contracts.build_recipe_from_segments`; shapes `agent/schema.py`.
- **Needs:** `FISH_AUDIO_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` in the worker Lambda env; Lambda ~5 min timeout (a live run took ~70 s to 3 min), 512 MB+.
- **Open:** worker not switched on real AWS yet (still `test_agent:generate`, 30 s).

### evals/
- **Does:** measures recipe quality (extraction) and transcription quality (hearing) on the 12-clip dataset v1 (`evals/dataset/`); end-to-end samples page with pass/fail checks.
- **Exposes:** `python -m evals.run --workers N`; `python -m evals.hearing.run --provider fish_audio`; `python -m evals.samples` + `python -m evals.samples_html` (`evals/samples/<date>/index.html`).
- **Needs:** `agent.contracts`; `FISH_AUDIO_API_KEY`, `OPENROUTER_API_KEY` for real runs (unit tests need none).
- **Open:** latest: recipe eval 43/45 traps (reference transcript), end-to-end 42/45; report `evals/reports/2026-12-19-tech-report.md`.

### infra/
- **Does:** CDK app that creates and wires every AWS resource (not started). Now: `infra/local/`: moto stack (`docker-compose.yml`) and the worker ZIP build (`build_zip.py`, backend worker + agent, Python 3.12 x86_64, ~40 MB zipped / 150 MB unzipped).
- **Exposes:** `python infra/local/build_zip.py [--with-fakes]`; stack outputs _TBD_; deploy command _TBD_.
- **Needs:** handler paths, env vars and IAM needs (backend); runtime needs (agent); build output (frontend).
- **Open:** CDK app; real deploy of the worker ZIP

### tests/
- **Does:** runs the plan in `context/testing.md`: backend, agent and frontend tests, shared fixtures. `tests/integration/`: backend + agent in one Lambda on the local stack (`RUN_INTEGRATION=1`, needs Docker; `RUN_LIVE=1` adds the real model).
- **Exposes:** run commands _TBD_; `tests/fixtures/recipe_file.json` _TBD_.
- **Needs:** stable interfaces from agent and backend; `recipe-schema.md`.
- **Open:** none

## Open decisions

- Recipe status names (`recipe-schema.md`): set by backend
- Frontend libraries: build tool, routing, auth client, data fetching, styling
- Python version (shared by backend, agent, evals, tests)
- CDK language: TypeScript or Python
- Transcribe language settings (language codes or detection)
- Retry for failed recipes: its own call, or part of `PATCH /recipes/{id}`
- **Flask hosting:** Lambda through a WSGI adapter, or a container
- **Who owns transcription:** the overview puts it in B1 (agent), but the folder plan has `backend/functions/start_transcription/`
- **Who owns `apply_answer()`:** the overview says answers are A5 (backend) and nothing in B runs on answers, but the folder plan has it in `agent/contracts.py`
- **Agent input:** the raw audio location, or a transcript
- API Gateway type: REST or HTTP API (depends on Flask hosting)

## Requests

| Date | From | To | Need |
|---|---|---|---|
| 2026-12-20 | agent (Niteesh) | backend (Avula Ram Swaroop) | **Review** `backend/shared/jobs.py`: `AGENT_ERROR_CODES` adds `NO_SPEECH` and `NOT_A_RECIPE` (from the agent exception's `error_code`); tests `tests/backend/test_agent_errors.py`; why in `context/decisions.md` 2026-12-20. Revert or change if you disagree |
| 2026-12-20 | agent (Niteesh) | backend (Avula Ram Swaroop) | **Switch the real worker** `AndaazSeAudioWorkerDev` to the agent, when the team agrees (paid Fish calls start then): build `python infra/local/build_zip.py` (~40 MB, upload via S3), keep handler `backend.functions.audio_received.lambda_handler`, set `AGENT_HANDLER=agent.pipeline:generate`, Timeout ~300 s (a live run took 70 s to 3 min), Memory 512 MB+, env `FISH_AUDIO_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`. Keep the old ZIP to roll back. First run `RUN_INTEGRATION=1 python -m pytest tests/integration` (Docker) |
| 2026-12-20 | agent (Niteesh) | backend (Avula Ram Swaroop) | **Gap:** an answer to an ingredient question only edits the step (`recipes.answer` fills the step template), so the ingredient list keeps no amount, e.g. "ginger" stays "ginger" after "1 inch". Proposal: a question may also target an ingredient line. Contract change, so frontend (Kiran) too |
| 2026-12-20 | agent (Niteesh) | backend + frontend | **Gap (optional):** the agent knows each step's and ingredient's source segments and start second (`from_segments`, `start_seconds`) and which amounts are unknown; the API shape drops them. Would allow "play this step" and marking missing amounts in the list. Contract change |

## Contract changes

Newest first: `YYYY-MM-DD · <spec file> · <change> · Affects: <folders>`

- 2026-12-19 · `context/extraction-pipeline.md` §7 · recipe file v2: removed `optional`, `certain`, step `order`, `Note` objects (`n1`), question `fills`/`reason`/`state`; added `note` (free text) on ingredients and steps, `notes` is one free text; `schema_version` 2 · Affects: backend, frontend, agent, evals, tests
- 2026-12-18 · `context/extraction-pipeline.md` §7 · recipe file shape defined (`agent/schema.py`); shared fixture renamed `sample-recipe.json` → `tests/fixtures/recipe_file.json` · Affects: backend, frontend, agent, evals, tests
