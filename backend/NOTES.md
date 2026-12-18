# backend/ notes

**What it is for:** Joins the user, storage, transcription and the agent. Owns the data, the auth checks and the pipeline steps.
**Owner:** _unassigned_ · **Last updated:** _never_

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- The calls the frontend expects are listed under "Endpoints to keep in mind" in `context/overview.md`. Turn them into `context/api-contract.md` before you build the routes.
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Before you open a PR to `dev`:** run the tests in `tests/backend/`, and they must all pass. If that folder doesn't exist or has no tests, skip this. Then update this file and the `backend/` block in `context/NOTES.md`.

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
| Compute | AWS Lambda | | decided | `api`, `start_transcription`, `run_agent` |
| HTTP API | API Gateway | | likely | REST or HTTP API: TBD |
| Auth | Amazon Cognito | | decided | |
| Database | DynamoDB | | decided | |
| File storage | S3 | | decided | |
| Transcription | Amazon Transcribe | | decided | no custom vocabulary |
| Events | EventBridge | | likely | tells `run_agent` that Transcribe has finished |
| AWS SDK | boto3 | _TBD_ | likely | |
| Dependencies | `backend/requirements.txt` | | | |

## Handoff
What other folders need to know about this one.

- **Routes:** _TBD_ (method, path, auth, request, response, errors; must match `context/api-contract.md`)
- **DynamoDB table:** _TBD_ (keys, indexes, query patterns; code in `shared/recipes_table.py`)
- **S3 layout:** _TBD_ (key patterns, e.g. `audio/{userId}/{recipeId}`, `transcripts/...`)
- **Status flow:** _TBD_ (status names and which function writes each; record them in `context/recipe-schema.md`)
- **Agent call:** _TBD_ (how `run_agent` imports and packages `agent/`)
- **For infra:** _TBD_ (handler paths, env vars each function reads, IAM permissions each function needs)

## Dev context
What an agent with no prior context needs to start work here.

- **Install / run a handler locally:** _TBD_ (commands, and where sample events live)
- **User ID source:** _TBD_ (likely the Cognito `sub` claim, read in `shared/auth.py`)
- **Transcribe settings:** _TBD_ (language codes or language detection)
- **Reply shape:** _TBD_ (success and error JSON from `shared/responses.py`)
- **Retry for failed recipes:** _TBD_ (its own call, or part of `PATCH /recipes/{id}`)

Rules:
- `shared/config.py` is the only file that reads environment settings.
- All DynamoDB access goes through `shared/recipes_table.py`. All S3 access goes through `shared/storage.py`.
- `functions/api/handler.py` stays thin: parse the request, call shared code, reply.
- S3 and EventBridge can deliver an event twice, so every handler must be safe to run again.

## Open

_None yet._

## Log

_No entries yet._
