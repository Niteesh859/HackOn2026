# agent/ notes

**What it is for:** The intelligent side (B in `context/overview.md`). Turns a recording of someone cooking, with amounts given "andaaz se" (by estimate), into a recipe file with questions for the gaps.
**Owner:** _unassigned_ · **Last updated:** _never_

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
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
| Language | Python | _TBD_ | decided | same version as backend |
| Agent framework | Strands Agents | _TBD_ | decided | |
| Model host | Amazon Bedrock | | decided | |
| Model | _TBD_ | | TBD | model ID and region; set in `model.py` |
| Transcription (B1) | Amazon Transcribe | | likely | no custom vocabulary |
| Tests | pytest | _TBD_ | likely | see `tests/NOTES.md` |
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
  - **B5 packaging:** a recipe file is accepted or rejected against the schema. Use `tests/fixtures/sample-recipe.json`.
- **Never test LLM output in the suite.** Check prompt changes by hand with `run_local.py`, then score them on `evals/dataset/release/v1` (see `evals/NOTES.md`).
- **Fakes only:** no real Bedrock, no real Transcribe.

## Handoff
What other folders need to know about this one.

- **Entry point:** _TBD_ (exact signature in `contracts.py`; audio in, recipe file out; errors raised)
- **Recipe file:** must match `context/recipe-schema.md`. Includes ingredients with quantities, steps with timestamps, notes, highlights on anything uncertain, and the open questions (each tied to one line).
- **Runtime needs:** _TBD_ (typical run time, memory, dependency size; for `infra/`)

## Dev context
What an agent with no prior context needs to start work here.

- **Install / run locally:** _TBD_ (`run_local.py` command and a sample input path)
- **Transcribe settings:** _TBD_ (language codes or language detection)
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

### 2026-12-18 · Test-clip pipeline moved to evals
- Did: `agent/dataset/` moved to `evals/dataset/` (entries below keep the old path)
- Exposes: none
- Needs: none
- Affects: evals
- Open: none

### 2026-12-18 · Test-clip dataset v1 exported
- Did: all 12 clips approved; C05 regenerated (was the dropped raita script), C06 T1 retaken (76.6 s junk)
- Did: `agent/dataset/export_dataset.py` -> `agent/dataset/release/v1/` (clips.jsonl, dataset.json, schema.json, audio/)
- Exposes: `release/v1/clips.jsonl` — output — one record per clip: transcript, timed turns, truth, labels with `action`, expected_questions, split — stable
- Needs: `context/recipe-schema.md` to turn judge checks into rule checks
- Affects: evals (eval design in `agent/dataset/release/README.md`; holdout C06 C07 C09 C12)

### 2026-12-18 · Test clips: Hinglish + Dadi-only clips
- Did: C03–C16 scripts rewritten in proper Hinglish (spec 3.1); C04, C07, C12, C13 are Dadi only (`- Speakers: Dadi only`); C01–C02 kept as generated
- Did: `generate.py` turns run in parallel, continuation off, 90 s hard limit + retry; `clips.py` checks 0 Riya lines for solo clips
- Exposes: none
- Needs: none
- Did: cut to 12 clips (dropped old C05, C06, C08, C09; renumbered); `clips.EXPECTED_CLIPS = 12`
- Open: C01–C02 stay Hindi-heavy (already approved/generated)

### 2026-12-18 · Test-clip generation pipeline
- Did: `agent/dataset/review_server.py` + `review.html`: local approve-each-clip app (127.0.0.1:8765)
- Did: `agent/dataset/` scripts: `clips.py` (parses spec, re-runs 10.1 checks, 16/16 pass), `estimate_cost.py`, `create_voices.py`, `generate.py`, `validate_audio.py`; see `agent/dataset/README.md`
- Exposes: `agent/dataset/out/audio/Cxx.wav` + `out/manifests/Cxx.json` (per-turn timestamps) — output — planned (no API key yet)
- Needs: `GEMINI_API_KEY` in repo-root `.env`
- Affects: tests (clips + labels are the scoring set for B2–B4)
- Open: `<chuckle>` not a documented tag; hi-IN voice language untested; transcript checks of 10.2 not automated
