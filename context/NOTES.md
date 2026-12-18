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
5. **Spec missing?** Don't invent shapes in code. Draft the spec in `context/`, put `Status: draft` on its first line, add it to **Open decisions** and tell the user.
6. **Choice not decided?** (a library, version or name that others will see) Ask the user. Record the answer in `context/decisions.md` and in the **Tech stack** of your folder's `NOTES.md` and this file.
7. **Keep notes as you go:** update your folder's `NOTES.md` during the work (tech stack, handoff, dev context, log), not only at the end.
8. **When the feature is done, and only then:**
   1. `git pull origin dev` into your feature branch and fix any conflicts.
   2. Run the tests in `tests/<your folder>/`. They must all pass. If that folder doesn't exist or has no tests, skip this.
   3. Do any extra checks your folder's `NOTES.md` lists (for example a build that must succeed).
   4. Update your folder's `NOTES.md` and your folder's block below.
   5. Open a PR from `feature/<folder>-<task>` to `dev`. After it merges, delete the feature branch.
9. **Release (owner only):** a PR from `dev` to `main`, merged by the owner.
10. **Never** push to `main`, commit straight to `dev`, open a PR before the feature is done, or push failing tests, secrets or real users' audio.

## Rules for this file

- Edit only the blocks of the folders you work in. Copy from that folder's `NOTES.md` and never invent. If a block disagrees with its folder's `NOTES.md`, the folder's file is right, so fix the block.
- Anyone can add rows to **Requests**, **Open decisions** and **Contract changes**. Whoever resolves an item deletes it and logs the change in their folder's `NOTES.md`.
- Keep each folder block to 5 bullets, one line each. Write fragments, not sentences. Never write secrets.

## Flow

The user signs in (Cognito) → `POST /recipes` returns an upload link → the audio goes straight to S3 → `start_transcription` → Transcribe finishes → `run_agent` → `build_recipe()` → the recipe and its questions are saved in DynamoDB → the frontend shows them → the user answers (`POST /recipes/{id}/answers`) → `apply_answer()`.

## Spec files

| File | Holds | Used by | State |
|---|---|---|---|
| `overview.md` | Problem, frontend screens and elements, expected endpoints | all; **must-read for frontend** | written |
| `api-contract.md` | Endpoints, with request and response shapes | frontend, backend, tests | not written |
| `recipe-schema.md` | Recipe JSON and status values | frontend, backend, agent, evals, tests | not written |
| `labels.md` | The nine segment labels and their values | agent, evals | not written |
| `decisions.md` | Settled choices (audio only, no custom vocabulary, …) | all | not written |

## Tech stack

Summary only. The details and versions live in each folder's `NOTES.md`. Status: `decided | likely | TBD`.

| Folder | Main stack | Status |
|---|---|---|
| frontend/ | React, TypeScript; Vite likely; other libraries TBD | decided / likely |
| backend/ | Python on AWS Lambda; Cognito, DynamoDB, S3, Transcribe; API Gateway and EventBridge likely | decided / likely |
| agent/ | Python, Strands Agents, Amazon Bedrock; model TBD | decided |
| evals/ | Python; scoring method TBD | decided / TBD |
| infra/ | AWS CDK; language TBD | decided / TBD |
| tests/ | pytest and moto likely | likely |

## Who works where

Status: `not started | in progress | blocked | working | stable`

| Folder | Owner | Status | Updated |
|---|---|---|---|
| frontend/ | _unassigned_ | not started | — |
| backend/ | _unassigned_ | not started | — |
| agent/ | _unassigned_ | not started | — |
| evals/ | _unassigned_ | not started | — |
| infra/ | _unassigned_ | not started | — |
| tests/ | _unassigned_ | not started | — |

## Folder blocks

### frontend/
- **Does:** React app: app shell, my recipes, other recipes, upload, recipe page with the questions panel and actions.
- **Exposes:** nothing to other folders; build output for `infra/` _TBD_.
- **Needs:** the 7 endpoints listed in `overview.md`; infra outputs (API URL, Cognito IDs).
- **Open:** none

### backend/
- **Does:** Lambda functions `api`, `start_transcription`, `run_agent`; shared DynamoDB, S3, auth and reply code.
- **Exposes:** HTTP routes _TBD_; status names _TBD_; handler paths and env vars for `infra/` _TBD_.
- **Needs:** `agent/contracts.py`; infra resources and triggers.
- **Open:** none

### agent/
- **Does:** Labels transcript segments, stitches them into a recipe, writes questions for the gaps.
- **Exposes:** `build_recipe()`, `apply_answer()` _TBD signatures_; runtime needs _TBD_.
- **Needs:** Bedrock access (infra); input shape from `run_agent` (backend).
- **Open:** none

### evals/
- **Does:** Scores the agent against hand-written cases.
- **Exposes:** latest score _TBD_; run command _TBD_.
- **Needs:** `agent/contracts.py`; `recipe-schema.md`; `labels.md`.
- **Open:** none

### infra/
- **Does:** CDK app that creates and wires every AWS resource.
- **Exposes:** stack outputs (API URL, Cognito IDs, bucket, table) _TBD_; deploy command _TBD_.
- **Needs:** handler paths, env vars and IAM needs (backend); runtime needs (agent); build output (frontend).
- **Open:** none

### tests/
- **Does:** Tests for each part, one folder per part.
- **Exposes:** run commands _TBD_; shared fixtures _TBD_.
- **Needs:** stable interfaces from agent and backend.
- **Open:** none

## Open decisions

- Recipe status names (`recipe-schema.md`): set by backend
- Frontend libraries: build tool, routing, auth client, data fetching, styling
- Python version (shared by backend, agent, evals, tests)
- CDK language: TypeScript or Python
- Transcribe language settings (language codes or detection)
- Retry for failed recipes: its own call, or part of `PATCH /recipes/{id}`
- API Gateway type: REST or HTTP API

## Requests

| Date | From | To | Need |
|---|---|---|---|

## Contract changes

Newest first: `YYYY-MM-DD · <spec file> · <change> · Affects: <folders>`

_None yet._
