# Hearing eval: how well does speech-to-text hear the clips?

Scores pipeline steps 1-2 only (`hear` + `prepare`) on the 12 synthetic Hinglish cooking clips in
`evals/dataset/release/v1/`. No model call. Two providers (`--provider`):

- **`fish_audio`** (default): Fish Audio's ASR API, the app's speech-to-text now. Sends each local clip WAV to Fish
  via `agent.contracts.transcribe_file_for_eval`. No S3, no AWS. It measures how well Fish (model from
  `FISH_ASR_MODEL`, language hint from `FISH_ASR_LANGUAGE`, both read by `agent.config`) hears code-switched
  Hinglish, with the same five metrics as Transcribe, so the two can be compared.
- **`transcribe`**: Amazon Transcribe, with `--mode identify|multi` (required) to pick the language mode:
  **`identify`** (IdentifyLanguage: one language per file) vs **`multi`** (IdentifyMultipleLanguages:
  code-switched), both over `hi-IN` / `en-IN`. Uses `agent.contracts.transcribe_for_eval` through S3.

## Metrics (scored by `score.py`)

Not WER. Each metric asks whether hearing kept what the later steps need.

| Metric | What it measures | Good |
|---|---|---|
| **Critical-term recall** | Hand-picked terms per clip (`terms.json`, 168 in v1), by category: **amount** as spoken ("dedh cup", "do chhote chammach", spoken times like "twelve minute"), **ingredient** ("adrak", "haldi"), **cue** (doneness cues inside F labels, e.g. "rang achha gehra"). A term is found if any spelling variant appears among the words heard in its turn (or the turn before/after). Devanagari output is romanised first. | high |
| **Label-evidence survival** | For each planted label (U F O S N X), the share of its phrase's content words that were heard; it survives at 70% or more. If hearing loses the evidence, extraction cannot catch the label. | high |
| **Speaker attribution** | Each heard word's segment role (main/other from `prepare`) vs the reference speaker. `other->main` (Riya's words given to Dadi) is the dangerous error, because her questions would turn into instructions. Solo clips should have no `other` segments. | other->main low |
| **Confidence flags** | Does `confidence < 0.6` (prepare's `low_confidence_words`) point at the words that are actually wrong? Precision and recall of the flag, plus deleted words, which a flag can never catch. **Fish gives no per-word confidence**, so for Fish runs flag P and flag R are `n/a` (nothing is ever flagged), and the run prints a note saying so. `deleted` is still measured. | both high |
| **Timing** | Onset offset per turn (first heard word vs turn start) and segment-boundary recall (a `prepare` segment starts within 0.5 s of each turn start). Turn starts that `prepare` merges by design (same speaker, short pause) are not counted as boundaries. | offsets small |

Each hypothesis's `meta.job_seconds` holds the wall time per clip, including polling.

## Setup (real runs only)

### Fish Audio (`--provider fish_audio`)

1. **Key:** put `FISH_AUDIO_API_KEY=<key>` in the repo-root `.env` (or the environment). Without it the run stops
   with a setup message before any request. Optional: `FISH_ASR_MODEL`, `FISH_ASR_LANGUAGE` (read by `agent.config`).
2. **Credit:** Fish ASR is paid, with no free ASR allowance listed. The account needs credit, or requests fail with
   HTTP 402 (recorded as failed clips). Pricing is **per audio hour**, see
   <https://docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits> (on 2026-12-19: transcribe-2-pro
   $0.06/h until 2026-12-31, $0.16/h after). All 12 clips are about 11.6 min, so about $0.01 at the current price.
   The script prints the audio minutes and hours. For a money line set `FISH_ASR_PRICE_PER_MINUTE` (USD per minute =
   hourly price / 60) or pass `--price-per-minute`. **No price is built in.** Every request is billed, reruns included.

### Amazon Transcribe (`--provider transcribe`)

1. **Bucket:** an S3 bucket in the **same region as Transcribe** (`AWS_REGION`). Put `EVAL_BUCKET=<name>` in the
   repo-root `.env` or pass `--bucket`. Use a bucket **without** the app's `audio/` upload trigger (not
   `RECIPE_BUCKET`). Clips are uploaded under `audio/eval/`, which would otherwise start the pipeline Lambda.
2. **Credentials:** any normal AWS credentials (`aws login`, `AWS_PROFILE`, env keys). The identity needs:
   - `transcribe:StartTranscriptionJob`, `transcribe:GetTranscriptionJob`
   - `s3:PutObject`, `s3:GetObject` on `arn:aws:s3:::<bucket>/*`. The script uploads the audio, and Transcribe reads it and
     writes its output into the bucket under `transcripts/eval/...` with your permissions. Then hear reads the output back.
   - `s3:ListBucket` on `arn:aws:s3:::<bucket>`, so a missing object returns 404, not 403 (the upload check)
3. **Cost:** Transcribe charges per audio minute. Before a real run the script prints the total audio minutes
   (v1: about 11.6 min for all 12 clips, per mode). For a money estimate, set `TRANSCRIBE_PRICE_PER_MINUTE` (USD) or pass
   `--price-per-minute`. **No price is built in. Check the current Amazon Transcribe batch price for your region
   yourself.** Each mode runs one job per clip. A rerun of the same mode and clip rejoins the existing job
   (`andaaz-se-<mode>-<clip>-v1`), so it isn't charged again.

`run.py` reads `.env` itself, with the same rules as `agent/config.py`. Real environment variables win.

## Run

```
agent/.venv/bin/python -m evals.hearing.build_cases          # once; --check verifies cases/ is current
agent/.venv/bin/python -m evals.hearing.run --provider fish_audio --fake --split all   # harness check, no network

# Fish Audio (default provider): local WAVs, needs FISH_AUDIO_API_KEY + credit
agent/.venv/bin/python -m evals.hearing.run --provider fish_audio            # real: dev split (8 clips)
agent/.venv/bin/python -m evals.hearing.run --provider fish_audio --split holdout
agent/.venv/bin/python -m evals.hearing.run --provider fish_audio --offline  # rescore runs/fish_audio/, no network

# Amazon Transcribe: needs --mode, a bucket and AWS credentials
agent/.venv/bin/python -m evals.hearing.run --provider transcribe --mode identify
agent/.venv/bin/python -m evals.hearing.run --provider transcribe --mode multi
agent/.venv/bin/python -m evals.hearing.run --provider transcribe --mode multi --offline   # rescore runs/multi/
```

Flags: `--provider fish_audio|transcribe` (default fish_audio), `--mode identify|multi` (transcribe only, required
there; rejected with fish_audio), `--split dev|holdout|all` (default dev), `--cases C01,C03`, `--bucket NAME`
(transcribe only), `--price-per-minute USD`, `--offline` or `--fake`.

Run label: `fish_audio` for Fish, the mode for Transcribe. It names the hypothesis folder (`runs/<label>/`) and the
summary file.

- A real Fish run sends `evals/dataset/release/v1/audio/<clip>.wav` to Fish (recipe id `fish_audio-<clip>-v1`) and
  saves `runs/fish_audio/<clip>.json` = `{"raw": <Fish result in Transcribe shape>, "segments": [...], "meta":
  {"provider", "model", "job_seconds", "dataset_version", ...}}`.

- A real Transcribe run uploads `evals/dataset/release/v1/audio/<clip>.wav` to `s3://<bucket>/audio/eval/<mode>-<clip>-v1.wav`.
  It skips the upload if the object is already there with the same size and MD5. It sets `TRANSCRIBE_LANGUAGE_MODE=<mode>` for the call
  and saves `runs/<mode>/<clip>.json` = `{"raw": <Transcribe result>, "segments": [...], "meta": {...}}`.
- A failing clip is recorded, then scored at the floor (all its terms missed) so every run keeps the same denominator.
  The run goes on, and failures are listed under the table.
- Every run writes a summary `runs/<UTC stamp>-<label>[-offline|-fake].json` (scores, aggregate, table, failures).
  `runs/` is gitignored.
- `--fake` scores `fake.perfect_hypothesis`: the reference as perfect Transcribe output, run through
  prepare's rules. Every metric is perfect (flag P / R are n/a: no word is wrong and none is flagged). The fake is the
  same for both providers.

## Holdout rule

Dev clips: C01 C02 C03 C04 C05 C08 C10 C11. Holdout: **C06 C07 C09 C12**. Pick the provider / mode (and any Fish
setting such as `FISH_ASR_LANGUAGE`) on dev, then run holdout once to confirm the choice. Holdout ids need `--split holdout` or `--split all`.

## Caveat: clean TTS audio

The clips are synthetic TTS: one clean voice per speaker, no kitchen noise, no overlap, no accent drift.
Real recordings will hear worse. Treat these scores as an upper bound for comparing providers and modes, not as a
prediction of real-world accuracy.

## Files

| File | What |
|---|---|
| `terms.json` | Hand-curated critical terms per clip: text as spoken, plus spelling variants. The variants include the forms `normalise.to_roman` gives for a likely Devanagari spelling (cup -> कप -> "kap", tablespoon -> टेबलस्पून -> "teblaspun", minute -> मिनट -> "minat"), because under hi-IN Transcribe writes English loanwords in Devanagari. Edit by hand. |
| `build_cases.py` | Builds `cases/Cxx.json` from the dataset and `terms.json`. Fails loudly if a term or label phrase isn't in its turn, or a cue isn't inside an F label. |
| `cases/` | Generated references (`turns`, `terms`, `evidence`). Never edit by hand. |
| `fake.py` | `perfect_hypothesis(ref, devanagari=False)`. `devanagari=True` writes a few words (adrak, paani, haldi...) in Devanagari to exercise transliteration. |
| `run.py` | The CLI above. |
| `normalise.py`, `score.py` | Text normalisation and transliteration, and the five metrics. |
