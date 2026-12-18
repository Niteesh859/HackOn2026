# agent/ notes

**What it is for:** The core of the product. Turns spoken cooking, with amounts given "andaaz se" (by estimate), into a structured recipe and asks about what is missing.
**Owner:** _unassigned_ · **Last updated:** _never_

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Before you open a PR to `dev`:** run the tests in `tests/agent/`, and they must all pass. If that folder doesn't exist or has no tests, skip this. If you changed a prompt, also run the evals and log the score. Then update this file and the `agent/` block in `context/NOTES.md`.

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
| Language | Python | _TBD_ | decided | same version as backend |
| Agent framework | Strands Agents | _TBD_ | decided | |
| Model host | Amazon Bedrock | | decided | |
| Model | _TBD_ | | TBD | model ID and region; set in `model.py` |
| Dependencies | `agent/requirements.txt` | | | |

## Handoff
What other folders need to know about this one.

- **build_recipe():** _TBD_ (exact signature, input, output, errors raised)
- **apply_answer():** _TBD_ (exact signature, input, output, errors raised)
- **Input shape:** _TBD_ (raw Transcribe JSON, or segments with text and timestamps)
- **Output shape:** must match `context/recipe-schema.md`. Steps need timestamps, because the recipe page jumps the audio to each step. Note any gap here.
- **Runtime needs:** _TBD_ (typical run time, memory, dependency size; for the Lambda in `infra/`)

## Dev context
What an agent with no prior context needs to start work here.

- **Pipeline:** `labeller.py` tags each segment with the nine labels → `stitcher.py` builds the recipe → `questions.py` picks the gaps to ask about.
- **What the output must support** (from `context/overview.md`): ingredients with quantities, ordered steps with timestamps, a notes section for tips and warnings, highlights on anything uncertain, one short question per gap.
- **Install / run locally:** _TBD_ (`run_local.py` command and a sample transcript path)
- **Eval score:** _TBD_ (latest, with date; copy it from `evals/NOTES.md`)
- **Known failures:** _TBD_
- **Tried and dropped:** _TBD_ (prompt or design changes that didn't work, so nobody repeats them)

Rules:
- Code outside `agent/` imports only `contracts.py`.
- One file per prompt in `prompts/`, one file per Strands tool in `tools/`.
- `model.py` is the only place the Bedrock model is set up.

## Open

_None yet._

## Log

_No entries yet._
