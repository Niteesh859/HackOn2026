# tests/ notes

**What it is for:** Checks each part before it is merged, so agents can change code safely. The plan is in `context/testing.md`.
**Owner:** _unassigned_ · **Last updated:** _never_

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- **`context/testing.md` is the plan.** This file holds what's needed to run and extend it.
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Every error becomes a test.** If you hit an error (crash, wrong result, bad reply) and it can be tested, add a test that reproduces it to `tests/<folder it happened in>/` with the fix, so it can never come back. Never fix a testable error without one.
- **Before you open a PR to `dev`:** run the whole suite (under 30 seconds), and every test must pass. Then update this file and the `tests/` block in `context/NOTES.md`.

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
| Python tests | pytest | _TBD_ | likely | backend and agent |
| AWS fakes | moto | _TBD_ | likely | |
| LLM and Bedrock fakes | _TBD_ | | TBD | plain stubs that return fixed output |
| Frontend tests | _TBD_ | | TBD | Vitest likely |

## Rules

From `context/testing.md`:

1. No network, no real AWS, no real LLM. Use fakes.
2. Never test LLM output quality here. It belongs in `evals/`, which is off for now.
3. The whole suite finishes in under 30 seconds.
4. While working, run your folder's tests. Before a merge, run everything.
5. One test file per module. Plain names, no clever helpers.
6. Don't test pass-through code (handlers, config, response shaping).
7. Every error that can be tested gets a test that reproduces it, added with the fix.
8. Never delete or weaken a failing test. Report it.

## Layout

| Path | Holds | Target |
|---|---|---|
| `tests/backend/` | A1, A4, A5 unit tests and 4 integration tests | about 15–20 tests |
| `tests/agent/` | B3 and B5 unit tests | about 5–8 tests |
| `tests/frontend/` | `client.ts` tests and the recipe page render test | about 4–5 tests |
| `tests/fixtures/` | `sample-recipe.json`, shared by all three | — |
| `tests/smoke/` | After-deploy check: sign in, list recipes, get one. Not in the suite | 1 |
| `tests/demo-checklist.md` | Manual demo walkthrough, clicked through once a day | — |

Total: about 25–35 tests.

## Handoff
What other folders need to know about this one.

- **Run commands:** _TBD_ (whole suite; one folder, e.g. `pytest tests/backend`; frontend tests)
- **Fixtures:** `tests/fixtures/sample-recipe.json` _TBD_ (must match `context/recipe-schema.md`; change both together)
- **Coverage:** _TBD_ (which items from `context/testing.md` exist so far)

## Dev context
What an agent with no prior context needs to start work here.

- **Suite time:** _TBD_ (last measured; must stay under 30 seconds)
- **Failing or skipped:** _TBD_ (test name and reason; never delete them)
- **Fakes:** _TBD_ (where the fake database, fake agent and fake LLM live)

## Open

_None yet._

## Log

_No entries yet._
