# evals/ notes

**What it is for:** The only reliable way to tell whether a prompt change made recipes better or worse. Run by hand, not in the test suite.
**Status: ON** (since 2026-12-18). Dataset pipeline in `evals/dataset/`; scoring harness `evals/run.py` (rule-based).
**Owner:** _unassigned_ · **Last updated:** 2026-12-19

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
| Scoring method | rule-based `evals/score.py` | | decided | unsure matches flagged `needs_judge` (count as missed); rules in `evals/README.md` |
| Test-clip TTS | google-genai, `gemini-3.8-flash-tts` | >=2.25.0 (3.11.1 tested) | decided | `dataset/` only; key `GEMINI_API_KEY` in repo-root `.env` |
| Transliteration | `indic-transliteration` | 2.7.4 | decided | hearing eval: Devanagari → Roman (`evals/hearing/normalise.py`); `evals/requirements.txt` |
| Dataset tools | stdlib only (`dataset/*.py`), local venv `dataset/.venv` | Python 3.14 tested | decided | `pip install -r dataset/requirements.txt` |

## Handoff
What other folders need to know about this one.

- **Dataset:** `evals/dataset/release/v1/clips.jsonl` — output — 12 clips (dev 8, holdout C06 C07 C09 C12), 45 labels, 13 expected questions — stable
- **Latest score:** 2026-12-19, split all (dev + holdout), recipe schema v2 + content decisions (stories dropped, original-script title/cues, amounts in digits), `nvidia/nemotron-3.5-super-vl:free` via OpenRouter, agent commit `fd7d91f`, run `evals/runs/20261219T103530Z.json`: labels 43/45 (dev 30/31, holdout 13/14), expected questions 12/13, false alarms 1 (C06; clean control 0), ingredients 84/85, amounts 84/85, steps 87/93, order 264/266 (tau 0.98), riya violations 0, failures 0/12, needs judge 0. Hearing (Fish, all 12): terms 168/168, evidence 45/45, other->main 20%. Report: `evals/reports/2026-12-19-tech-report.md`; page: `evals/samples/2026-12-19/index.html`. The page's Checks table scores the end-to-end recipes (Fish transcript) with the same scorer, after two scorer fixes (Devanagari text keyed against the Roman answer key; Fish segment ids mapped to key ids by time): traps 42/45 (was 30/45 before the fixes), needs-look 0, expected questions 10/13, false alarms 2, amounts 81/85, steps found 87/93, riya 0. Remaining: C07-L2 and C11 come from Fish speaker boundaries splitting a phrase (काली / मिर्च, 2 / tablespoon); C07-L3 and C12-L2 are model misses. Rescoring the official run with the new scorer leaves it at 43/45
- **Recipe schema:** scorer reads schema v2 (`agent/schema.py`); rules in `evals/README.md` "Matching rules"
- **Change since last run:** vs v2 before decisions (36/45): N 5/12->11/12 (stories dropped), X 2/4->3/4 (C03 fixed); still missed C04-L3 (cue folded into step text), C12-L2 (unsaid water); new false alarm C06
- **Run command:** `agent/.venv/bin/python -m evals.run` (dev split; `--fake` = perfect output, no model; results in `evals/runs/`, gitignored)
- **Cases:** `evals/cases/C01..C12/{segments,truth,labels}.json`, built by `python -m evals.build_cases` (`--check` to verify)
- **Hearing eval:** `python -m evals.hearing.run --mode identify|multi` (needs `EVAL_BUCKET` + AWS creds; `--fake` = perfect hearing, `--offline` = rescore saved runs); cases `evals/hearing/cases/` from `terms.json` — working (not yet run on AWS)

## Dev context
What an agent with no prior context needs to start work here.

- **Case format:** one JSON record per clip in `dataset/release/<version>/clips.jsonl` (schema: `schema.json`): audio path + sha256, reference transcript, timed turns, recipe truth, labels with `action`, expected questions.
- **Scoring:** per-label `action` + per-clip measures, defined in `dataset/release/README.md` §3. Some checks wait on `context/recipe-schema.md`.
- **Cases:** v1 = 12 clips. Hard: C10. Clean control: C11 (any extra question is a false alarm). Dadi only: C04 C05 C08 C09. Held back: C06 C07 C09 C12.
- **Making data:** edit `dataset/Andaaz-Se-Test-Clips.md` → `dataset/review_server.py` (generate + approve each clip) → `dataset/export_dataset.py --version vN`. Versions are frozen; `--verify` checks hashes.
- **Cost per run:** dataset v1 cost $0.18 to generate (TTS). Scoring cost _TBD_.

Rules:
- Keep a held-back set of cases. Never tune prompts on it.
- After every run, copy the latest score into the `evals/` block of `context/NOTES.md`.


## Open

_None yet._

## Log

### 2026-12-19 · Scorer for recipe v2
- Did: `score.py` reads schema v2: order = list position; notes = recipe `notes` + ingredient/step `note`; `is_amount_question` (about a null-amount ingredient, or how-much words) replaces `fills`
- Did: `mark_optional` passes on note "optional" or item only in notes (not in steps); `move_to_notes` reads all notes; `drop` fails on any note (dataset: "nothing ... in notes"); excused = optional null-amount (note or truth)
- Did: bug fix C05-L2: superseded item under a negation ("butter, not oil", "instead of oil", "oil nahi") is not a use (`used_not_negated`), regression test with the real-run step
- Did: `fake.py` writes v2 (note "Optional.", joined notes, no order/fills); fake --split all still 45/45, 13/13, 0 FA, 85/85, 93/93, tau 1.00, 0 judge; dataset and `evals/cases/` unchanged
- Open: rerun the real dev baseline once the agent emits v2 (the v1 run file cannot be rescored as-is)

### 2026-12-18 · Hearing (Transcribe) eval
- Did: `evals/hearing/`: normalise (Devanagari → Roman, phonetic keys), score (5 metrics), terms.json (168 critical terms), run CLI, perfect-hearing fake
- Did: metrics chosen by user: critical-term recall, label-evidence survival, speaker attribution, confidence flags, timing; modes `identify` vs `multi`
- Exposes: `agent.contracts.transcribe_for_eval` used by `evals/hearing/run.py`
- Needs: an eval S3 bucket without the app's `audio/` trigger; Transcribe + S3 IAM
- Open: first real run; boundary recall counts only splits prepare can make

### 2026-12-18 · Every function cased and tested
- Did: `Cases:` docstrings; tests `tests/evals/` test_score 113, test_build_cases 34, test_fake 30, test_run 17
- Did: 16 bugs fixed (amount parsing ½/a half/a few/kg, holdout guard on `--cases`, repeated clip ids, empty split)
- Exposes: `run.py` refuses holdout ids unless `--split holdout|all`
- Affects: none
- Open: none

### 2026-12-18 · Scoring harness
- Did: `evals/build_cases.py`, `score.py`, `fake.py`, `run.py`, `README.md`; cases C01–C12 from `release/v1`
- Exposes: `python -m evals.run [--split dev|holdout|all] [--cases ..] [--fake]` — CLI — working
- Needs: `agent.contracts.build_recipe_from_segments`; Bedrock creds for real runs
- Affects: agent (baseline score pending)
- Open: thresholds set without real output; v1 truth needs hand annotations (in `build_cases.py`)

### 2026-12-18 · Evals switched on; dataset v1
- Did: test-clip pipeline moved here from `agent/dataset/` → `evals/dataset/`; dataset `release/v1` (12 clips) with audio committed
- Exposes: `evals/dataset/release/v1/clips.jsonl`, `schema.json`, `dataset.json`
- Needs: `agent/contracts.py` entry point; `context/recipe-schema.md`
- Affects: agent (score prompt changes on v1), context/testing.md
- Open: scoring harness; C01–C02 Hindi-heavy; C05 48.3 s (under 50 s guide)
