# Decisions

Settled choices. Newest first. Each says who decided, when and why.

## 2026-12-20 · Backend + agent integration on a local AWS stack
- Decided by: the user (Lambda shape, model replay, error codes); the emulator by the agent after a check.
- **One worker Lambda:** backend worker + agent in one ZIP (`infra/local/build_zip.py`), entry point unchanged (`backend.functions.audio_received.lambda_handler`), `AGENT_HANDLER=agent.pipeline:generate`. The Flask API is not in it; the tests run it in process against the same stack.
- **Emulator: moto server**, not LocalStack. Since 2026 the LocalStack image quits without an account token (`License activation failed`). moto runs the Lambda in a Python 3.12 Lambda container through Docker. Two moto gaps, handled in the tests: it fires S3 notifications before storing the object's Content-Type, so the tests deliver the S3 event after the upload; it does not enforce Lambda timeouts, so the stuck-job test sets the stall in the table.
- **Model in tests:** saved real model replies by default (dev clips C01, C04); one opt-in live test (`RUN_LIVE=1`) calls the real OpenRouter model. Hearing is always replayed from saved real Fish segments.
- **Error codes:** the backend records `NO_SPEECH` and `NOT_A_RECIPE` (new) and `INVALID_AGENT_OUTPUT` from an agent exception's `error_code`; anything else stays `PROCESSING_FAILED`. Backend change in `backend/shared/jobs.py`; needs Avula Ram Swaroop's review.
- **v2 → backend shape** (`agent/pipeline.py:to_backend`): ingredients become "amount name — note" strings; step cues and notes, and the recipe notes, become highlights; questions go one per step: about a step → that step; about an ingredient → the nearest step by transcript segment; general → the first free step; two on one step → merged (prompts joined, first id kept).

## 2026-12-19 · One branch for the agent v0 work
- Decided by: the user. The five stacked branches (evals-dataset, agent-extraction-pipeline, agent-transcribe, agent-free-providers, agent-recipe-format-v2) became one branch, `feature/agent-pipeline-v0` (49 commits, nothing lost), with one PR to `dev`. A one-off exception to "one feature per branch"; new work goes back to one branch per feature.

## 2026-12-19 · Recipe content rules
- Decided by: the user
- Tangents (family stories, memories, gossip) are **dropped**, never kept in `notes`. Notes hold only cooking-relevant tips, warnings, variations and serving ideas.
- The dish **title and cues stay in the original language and script** of the transcript (Fish writes Hindi in Devanagari), never translated or transliterated. Step text, notes and questions stay in simple English.
- Every ingredient with no amount gets **exactly one** question about it; its answer becomes the amount.

## 2026-12-19 · Recipe file schema v2
- Decided by: the user. Trimmed fields (optional, certain, order, fills, reason, state, note objects); free-text `note` on ingredients and steps, free-text recipe `notes`. Details: `context/extraction-pipeline.md` §7.

## 2026-12-19 · Speech to text: Fish Audio ASR; extraction model: OpenRouter free model
- Decided by: the user
- Why: the project AWS account is on the Free plan. Amazon Transcribe is denied by its `FreeTierSCP`, and every Bedrock model is `NOT_AUTHORIZED` with zero quota.
- What: `HEAR_PROVIDER=fish_audio` (default) and `MODEL_PROVIDER=openrouter` (default). Transcribe and Bedrock stay available as second providers. Spec §2 updated.
- Cost: OpenRouter free models cost nothing (limited to 50 requests a day). Fish ASR is paid per audio hour (about $0.01 for the 12 eval clips).

## Earlier
- Audio only, no video; no custom vocabulary (spec §2).
