# evals/ notes

**What it is for:** The only reliable way to tell whether a prompt change made recipes better or worse. Run by hand, not in the test suite.
**Status: OFF for now.** Don't build anything here until the owner turns it back on.
**Owner:** _unassigned_ · **Last updated:** _never_

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- This folder is where LLM output quality is checked. Runs are **by hand**, never part of the test suite in `tests/` (see `context/testing.md`, rule 2).
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Every error becomes a test.** If you hit an error (crash, wrong result, bad reply) and it can be tested, add a test that reproduces it to `tests/evals/` with the fix, so it can never come back. Never fix a testable error without one.
- **Before you open a PR to `dev`:** run `tests/evals/` if it exists, and every test must pass. If not, skip this. Then update this file and the `evals/` block in `context/NOTES.md`.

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
| Language | Python | _TBD_ | decided | same version as agent |
| Scoring method | _TBD_ | | TBD | exact match, rules, or an LLM judge |

## Handoff
What other folders need to know about this one.

- **Latest score:** _TBD_ (each measure, the date, and the agent version or commit)
- **Change since last run:** _TBD_ (gains and drops, with the cases that moved)
- **Run command:** _TBD_

## Dev context
What an agent with no prior context needs to start work here.

- **Case format:** _TBD_ (file layout in `cases/`: a transcript plus a hand-written correct recipe)
- **Scoring:** _TBD_ (how ingredients, quantities, step order and question quality are scored; full definition in `evals/README.md`)
- **Cases:** _TBD_ (how many, which are hard, which are held back)
- **Cost per run:** _TBD_

Rules:
- Keep a held-back set of cases. Never tune prompts on it.
- After every run, copy the latest score into the `evals/` block of `context/NOTES.md`.


## Open

_None yet._

## Log

_No entries yet._
