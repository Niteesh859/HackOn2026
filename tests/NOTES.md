# tests/ notes

**What it is for:** Checks each part before it is pushed, so agents can change code safely.
**Owner:** _unassigned_ · **Last updated:** _never_

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Before you open a PR to `dev`:** run the whole test suite, and it must pass. If there are no tests yet, skip this. Then update this file and the `tests/` block in `context/NOTES.md`.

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
| Python tests | pytest | _TBD_ | likely | |
| AWS mocking | moto | _TBD_ | likely | |
| Bedrock stub | _TBD_ | | TBD | |
| Frontend tests | _TBD_ | | TBD | only if `tests/frontend/` is added |

## Handoff
What other folders need to know about this one.

- **Run commands:** _TBD_ (whole suite, and one folder, e.g. `pytest tests/backend`)
- **Coverage:** _TBD_ (what is tested and what isn't)
- **Fixtures:** _TBD_ (sample transcripts, S3 events and API events others can reuse, with paths)

## Dev context
What an agent with no prior context needs to start work here.

- **Layout:** one folder per part (`tests/agent/`, `tests/backend/`, and later `tests/frontend/`, `tests/evals/`, `tests/infra/` if needed). Every folder's "before you push" step runs its own `tests/<folder>/`.
- **Live tests:** _TBD_ (which tests hit real AWS or Bedrock, and how to run them)
- **Failing or skipped:** _TBD_ (test name and reason)

Rules:
- Each test folder mirrors the layout of its source folder.
- The default test run never calls real AWS or Bedrock.

## Open

_None yet._

## Log

_No entries yet._
