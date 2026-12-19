# Andaaz Se: tech report (bird's-eye view)

**Date:** 2026-12-19 · **Branch:** `feature/agent-recipe-format-v2` · **Dataset:** v1 (12 clips) · **Tests:** 797 passing

---

## 1. In one paragraph

A recording of Dadi cooking (Hinglish, with Riya chatting) becomes a recipe file with
questions for what she didn't say. The pipeline works end to end on real services, on
all 12 test clips. **Hearing is very good**: Fish Audio caught every amount, ingredient and
cue (168/168 terms). **Recipes are good**: 0 failures, 99% of amounts right, 36/45 traps
handled, and 0 pointless questions. The 7 traps it misses are all family stories it
kept in the free-text notes; whether that is a mistake is a product decision (§6). The
**weak spots** are speed (about 1.5 min per recipe on the free model) and telling Riya
apart from Dadi (20% of Riya's words were labelled Dadi's). Cost so far: about **$0.03**.

---

## 2. How a recording flows

```
 🎙️ audio (Dadi + Riya)
   │
   ▼  1. HEAR      Fish Audio ASR (transcribe-2-pro)                ~6.6 s per 1-min clip
   │               → words + exact times + who spoke (no confidence scores)
   ▼  2. PREPARE   words → sentences, "main" (Dadi) / "other" (Riya)    ~0.2 ms
   ▼  3. EXTRACT   one model call: nvidia/nemotron-3.5-super-vl:free     ~86 s
   │               via OpenRouter, Strands Agents structured output
   ▼  4. CHECK     plain rules: ids, every item traceable to Dadi,       ~0.1 ms
   │               every unknown amount has a question
   ▼
 📄 recipe file (schema v2)  →  app shows it, family answers the questions
```

| Piece | Choice | Why |
|---|---|---|
| Speech to text | Fish Audio ASR (`HEAR_PROVIDER=fish_audio`) | AWS Transcribe is blocked on the project's AWS Free plan |
| Model | `nvidia/nemotron-3.5-super-vl:free` on OpenRouter (`MODEL_PROVIDER=openrouter`) | Bedrock is not authorised on the AWS account; free; supports forced tool calls |
| Backups | Amazon Transcribe and Bedrock, still in the code | Switch with one setting if AWS is unblocked |
| Framework | Python 3.14, Strands Agents 1.70, pydantic 2.14 | One structured model call, strict validation |

---

## 3. Recipe file format (v2, trimmed today)

```json
{"schema_version": 2, "recipe_id": "…", "title": "Masala chai",
 "ingredients": [{"id": "i1", "name": "ginger", "amount": null, "note": "Crushed.", "from_segments": [3]}],
 "steps": [{"id": "s1", "text": "…", "cue": "jab tak rang gehra na ho", "note": null,
            "start_seconds": 21.3, "from_segments": [4]}],
 "notes": "Free text for the whole recipe.",
 "questions": [{"id": "q1", "text": "How much ginger?", "about": "i1", "answer": null}]}
```

- **Removed:** `optional`, `certain`, step `order`, question `fills`, `reason` and `state`, and the old note objects.
- **Where their information went:**
  - an optional extra gets a note on the ingredient;
  - `amount: null` means "not known";
  - the list order is the cooking order;
  - `answer: null` means the question is open.
- **Kept:** `from_segments` (which links each item to what Dadi said) and `start_seconds` (to play the recording from a step).
- **Rule:** every ingredient with no amount gets **exactly one** question about it.

---

## 4. The dataset: ready?

| | |
|---|---|
| What | 12 synthetic clips (TTS voices), 48–65 s each, 8 for tuning + 4 held back (C06 C07 C09 C12) |
| Answer key | Transcript, true recipe, 45 planted traps, 13 expected questions, 168 key terms |
| Integrity | Frozen as v1, every hash verified (`export_dataset.py --verify`: 0 problems), in git |
| **Ready for** | Tuning and comparing versions: **yes** |
| **Not ready for** | Proving it works on real families. The audio is clean TTS, with no kitchen noise or real overlapping speech, and 12 clips is small (one clip moves a score by about 8%). Next: record 3–5 real kitchen clips as v2 |

---

## 5. Hearing eval: Fish Audio, all 12 clips

| Measure | Tuning (8) | Holdout (4) | All 12 |
|---|---|---|---|
| Amounts heard | 52/52 | 28/28 | **100%** |
| Ingredient names | 51/51 | 23/23 | **100%** |
| Cooking cues | 9/9 | 5/5 | **100%** |
| Trap evidence still in the transcript | 31/31 | 14/14 | **100%** |
| Words given to the right speaker | 98% | 97% | **97.5%** |
| Riya's words labelled as Dadi's | 14% (10/69) | 32% (11/34) | **20%** ⚠️ |
| Dadi's words labelled as Riya's | 2% | 1% | 1.4% |
| Words dropped | 4% | 2% | 3.5% |
| Speaker changes or pauses found | 74% | 73% | 73% |
| Confidence flags | n/a | n/a | n/a (Fish gives no confidence scores) |

**What this means:** the words are right. The risk is **who said them**: Fish switches
speaker a word or two late, so Riya's chatter can sit inside one of Dadi's sentences.
The recipe check didn't trip on this today (0 Riya violations), but real audio will be
harder.

**Bug found and fixed:** Fish's per-word list drops Hindi vowel signs ("बनाना" came back as
"बन" + "न") and changes "3.5" to "35". Words are now taken from Fish's clean transcript,
and only their timing from that list. Term recall went from **47% to 100%** on C05.
A regression test was added.

---

## 6. Recipe eval: model only, perfect transcript, all 12 clips

| Measure | v1 format, 8 tuning clips (morning) | **v2 format, all 12** |
|---|---|---|
| Traps handled | 26/31 | **36/45** (tuning 24/31, holdout 12/14) |
| Unsaid amount → question | 6/6 | **9/9** |
| Feel cue kept, no invented time | 7/7 | **10/10** |
| Out-of-order step put right | 2/3 | **5/5** |
| Self-correction keeps only the new value | 2/3 | **5/5** |
| Skipped step → question | 1/2 | 2/4 |
| Noise dropped / optional marked | 8/10 | 5/12 ⚠️ (see below) |
| Expected questions asked | 7/8 | **11/13** |
| Pointless questions | 1 | **0** (clean clip C11: 0) |
| Ingredients found / amounts exactly right | 54/55 | **84/85** (99%) |
| Steps found / order right | 55/59 / 99% | **88/93 / 99%** (tau 0.99) |
| Riya's chatter used as an instruction | 0 | **0** |
| Failures | 0/8 | **0/12** |

**The 9 misses:**
- **7 are family stories kept in notes**: dada ji loved this chai, the halwai at a wedding, the
  shikanji seller at the station, and so on. The dataset says tangents should be
  **dropped**, but the new free-text notes invite the model to keep them. **This is your call:**
  if family stories belong in the notes (a nice heritage touch), these become passes and
  the score is **43/45**. If not, I tighten the prompt to drop them.
- **2 real misses (both "skipped step → question"):**
  - C03: the rice was soaked, which Dadi never says.
  - C07: the cumin was roasted and ground beforehand.

  The model didn't ask about either.

**Bug found and fixed:** on the first v2 run, 5 of 12 recipes were thrown away because
the model wrote `"questions": null` instead of `[]`. Drafts now accept null as empty;
the saved file still always has lists. A regression test was added.

---

## 7. Time taken

**Per step, per clip** (clips are 48–65 s of audio):

| Step | Time | Notes |
|---|---|---|
| 1. Hear (Fish) | 3.6–13.1 s, **mean 6.6 s** | About 9× faster than real time |
| 2. Prepare | **0.2 ms** | Pure Python |
| 3. Extract (model) | 74–98 s, **mean 86 s** (4 in parallel); 48–163 s one at a time | Free model; the bottleneck |
| 4. Check | **0.1 ms** | Pure rules |
| **End to end** | **56–183 s, typically about 1.5 min** | One outlier of 431 s happened under parallel load |

**Per eval run:**

| Run | Wall clock |
|---|---|
| Hearing eval, 8 clips (one at a time) | about 1 min |
| Hearing eval, 4 holdout clips | about 40 s |
| Recipe eval, 8 clips, one at a time (v1) | about 12 min |
| **Recipe eval, 12 clips, 4 at once (v2)** | **about 5–6 min** |
| End-to-end samples, 9 clips, 4 at once | about 7.5 min |
| All 797 unit tests | **2.3 s** (no network) |

---

## 8. Cost and limits

| | Spent today | Limits in place |
|---|---|---|
| Fish Audio | about **$0.03** (about 25 min of audio) | Prepaid balance; $0.06/audio hour until 31 Dec, then $0.16 |
| OpenRouter | **$0** (about 60 requests) | Key cap $1, workspace $5/day, 1,000 free requests/day |
| AWS | $0 | Blocked (Free plan) |

**Hackathon estimate:** under **$5 in total**. One full 12-clip pipeline run costs about $0.01.

---

## 9. Tests: 797, all fakes, 2.3 s

| Step | Tests |
|---|---|
| Settings and providers (`config`) | 103 |
| 1. Hear: Fish 32, Transcribe 48 | 80 |
| 2. Prepare | 27 |
| 3. Extract: prompt 7, model call 22, retry logic 20 | 49 |
| 4. Check | 33 |
| Recipe format (`schema`) | 95 |
| Whole pipeline (`contracts`) 44, local runner 7 | 51 |
| Recipe eval: cases 34, scorer 146, perfect fake 33, runner 23, samples 7 | 243 |
| Hearing eval: normaliser 42, scorer 17, cases 9, fake 16, runner 32 | 116 |

Every bug found today has a regression test: the Hindi vowel signs, "3.5" → "35",
"butter, not oil" scored as a miss, and `questions: null`.

---

## 10. Risks and decisions

| # | Item | Proposal |
|---|---|---|
| 1 | **Family stories in notes:** keep them (score 43/45) or drop them (as the dataset says)? | **Your call** |
| 2 | Exactly one question per unknown amount (the app always knows which answer is the amount) | Keep it |
| 3 | Speed: about 1.5 min per recipe on the free model | Fine for a demo; try a faster free or cheap model as a comparison |
| 4 | Riya vs Dadi: 20% of Riya's words were labelled Dadi's | Watch it on real audio; a prompt rule "ignore questions/chatter inside main segments" if it hurts |
| 5 | No confidence scores, so no "did I hear that right?" questions | Accept for now (Fish limitation) |
| 6 | Titles and cues come out in Devanagari ("चाय") | Ask the model for a Roman/English title, and keep cues in her words (choose a script) |
| 7 | Synthetic dataset only | Record 3–5 real kitchen clips as v2 |

**Next steps:**
1. Decide on 1 and 6.
2. Prompt fixes for "skipped step → question".
3. Open the PRs to `dev`: dataset → pipeline → transcribe/free providers → recipe v2.

---

## Where things are

- **Samples, all 12 clips:** `evals/samples/2026-12-19/README.md`. Per-clip JSON (segments + recipe) sits next to it.
- **Recipe eval runs:**
  - v2, all 12: `evals/runs/20261219T085713Z.json`
  - v1, dev: `evals/runs/20261219T080951Z.json`
- **Hearing eval runs:**
  - dev: `evals/hearing/runs/20261219T081034Z-fish_audio.json`
  - holdout: `evals/hearing/runs/20261219T084022Z-fish_audio.json`
- **Spec and decisions:**
  - spec: `context/extraction-pipeline.md`
  - decisions: `context/decisions.md`
  - contract changes: `context/NOTES.md`
- **Commands:**
  - recipe eval: `agent/.venv/bin/python -m evals.run --split dev --workers 4`
  - hearing eval: `agent/.venv/bin/python -m evals.hearing.run --provider fish_audio`
  - end-to-end samples: `agent/.venv/bin/python -m evals.samples --split all --workers 4`
