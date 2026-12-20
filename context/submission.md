# Andaaz Se — Winter Hacks 2026 submission

**Team Arise** · Winter Hacks 2026 (Bharat Builds Tour, WeMakeDevs)

**Tagline:** Turn a family cooking recording into a recipe a first-time cook can follow.

**Pitch:** Upload a Hinglish cooking voice note. Andaaz Se returns clean, ordered steps, keeps the cook's sensory cues in her own words, and turns every missing quantity into a question for the family instead of guessing.

- Live app (AWS Amplify, Mumbai `ap-south-1`): https://dev.d32b0r4c6g99zd.amplifyapp.com/
- Code (`dev` branch): https://github.com/Niteesh859/HackOn2026/tree/dev

## 1. Problem

Dadi is making gajar ka halwa. She says *thoda sa* ghee, adds the milk "once the carrots are ready", mentions the ginger late, corrects herself mid-sentence and chats with Riya beside her. Someone in the kitchen can see the spoon. Someone playing the voice note a week later has to guess.

Plain transcription plus an LLM summary either **invents the missing amounts** or **flattens the cues** ("cook until done"). Andaaz Se keeps the cues next to the steps and turns each gap into an **explicit question** for the cook to answer later.

## 2. What it does

1. **Sign in** with Amazon Cognito: email sign-up, verification, password recovery.
2. **Upload** MP3, M4A/MP4, WAV or WebM up to 25 MiB. The file goes straight to S3 through a 300 s presigned `PUT`. Auth tokens are never sent to S3.
3. **Watch progress:** `AWAITING_UPLOAD → PROCESSING → NEEDS_INPUT → READY → FINALISED`, or `FAILED` with a safe code (`NO_SPEECH`, `NOT_A_RECIPE`, `INVALID_UPLOAD`, `INVALID_AGENT_OUTPUT`, `PROCESSING_FAILED`, `PROCESSING_TIMEOUT`). Polling pauses on hidden tabs.
4. **Answer or skip questions** with a live preview. Answers fill the step text, and a single-ingredient amount is also added to the ingredient line. This runs as plain code, with no second AI call. A skipped step stays flagged **Needs check**.
5. **Review and share:** play the original audio, edit with version-checked saves, finalise, publish to **Other recipes**, search by title, share, and **Print / Save PDF** as an A4 kitchen sheet.
6. **Privacy:** recipes start private. Audio and questions stay owner-only even after publishing. Editing a finalised recipe makes it private again.

## 3. How we built it

**Frontend:** React 19, TypeScript and Vite on AWS Amplify.

**Design rule — does this step need judgement?**

| Backend A — clerical (`backend/`) | Agent B — intelligent (`agent/`) |
| --- | --- |
| API Gateway (HTTP API v2) → Lambda running Flask via `apig-wsgi` | Entry point: `agent/pipeline.py:generate`, called by A's worker |
| Cognito access-token checks and owner/public rules | Never touches DynamoDB |
| DynamoDB with `version` compare-and-swap and two GSIs (owner, public feed) | A never sees raw transcripts |
| Versioned S3: presigned URLs; delete also removes old versions | Provider keys from SSM Parameter Store (`SecureString`) |
| S3 `ObjectCreated` worker: claims the job, validates the result (≤ 50 items, ≤ 200 KB, one `{answer}` per question, one question per step), recovers jobs stuck over 16 min | |

**Agent pipeline:** `hear → prepare → extract → check`

1. **Hear:** Fish Audio ASR (`transcribe-2-pro`) with speakers and word timings, mapped to an Amazon Transcribe-shaped result so later stages don't depend on the provider.
2. **Prepare:** pure Python. Numbered segments split by speaker turn or a pause over 1 s. The dominant voice is `main`, others `other`.
3. **Extract:** one structured-output call through **Strands Agents** and OpenRouter (`nvidia/nemotron-3.5-super-vl:free`) into a strict Pydantic model. At most one retry if the checks fail. The title and cues stay in the spoken language and script; steps and questions are in simple English.
4. **Check:** pure-Python rules on schema v2:
    - unique IDs, and no instructions taken from the `other` speaker
    - a question for every unknown amount
    - `start_seconds` worked out from the source segments
    - tangents dropped
    - the result adapted to Backend A's shape

**AWS services:** Amplify, Cognito, API Gateway, Lambda, S3, DynamoDB, SSM Parameter Store, IAM, CloudWatch.

## 4. Challenges

- **Free-plan blocks:** Amazon Transcribe (blocked by the plan's policy) and Bedrock (`NOT_AUTHORIZED`) were not usable. Providers already sat behind clean interfaces, so the defaults became Fish Audio and OpenRouter through Strands, with Transcribe and Bedrock still in the code. Keys live in SSM with least-privilege `ssm:GetParameters`. The worker ZIP ships both the sample handler and the real pipeline, for rollback.
- **Devanagari timing bug:** Fish's per-word list dropped vowel signs (`बनाना` → `बन` + `न`) and changed decimals (`3.5` → `35`). We take the words from Fish's clean transcript and only the timing from the word list. Key-term recall on clip C05 rose from **47% to 100%**.
- **Testing Lambda offline:** LocalStack now needs an account token, so we run **Moto in Docker**. The packaged worker runs inside `lambda-python:3.12`. Moto fires S3 events before saving metadata, so tests deliver the event themselves.
- **Building for Linux on Windows:** `infra/local/build_zip.py` builds a Linux x86_64 Python 3.12 ZIP, using `uv` to resolve platform markers on Windows.
- **Simpler data and safe edits:** schema v2 removed little-used fields and added free-text notes. Every write uses an optimistic `version` check and returns `409` on conflict.

## 5. Evaluation and testing

**Dataset:** a frozen set of 12 synthetic Hinglish clips (`evals/dataset/release/v1`).

- Made with Gemini 3.8 Flash TTS in two voices: Dadi (brisk or chatty) and Riya.
- 7 dishes; 8 tuning clips and 4 held-out clips (C06, C07, C09, C12).
- **45 planted traps** of 6 types: vague amount, sensory cue, out-of-order step, self-correction, tangent, unsaid prep step. C11 is a clean control.

**Results** (12 clips, report `evals/reports/2026-12-19-tech-report.md`):

| Stage | Result |
| --- | --- |
| Hear (Fish) | 168/168 key terms (100%), all trap evidence kept, 97.5% of words given to the right speaker, ~6.6 s per 1-min clip |
| Extract (reference transcript) | **43/45 traps** (tuning 30/31, holdout 13/14), 84/85 amounts exact, 99% step order (Kendall tau 0.98), 12/13 expected questions, 0 failures, 0 instructions from the other speaker, 12/12 tangents dropped |
| End to end (Fish → recipe) | 42/45 traps |
| Spend | about $0.05 in API and ASR calls |

These are results on our synthetic dataset, not on real kitchen audio.

**Tests:**

- 819 agent and eval unit tests, all with fakes.
- 85 frontend Vitest tests.
- Offline backend tests.
- Docker and Moto integration tests in GitHub Actions, in three jobs: agent, backend, integration.

## 6. Try it

- **Live:** https://dev.d32b0r4c6g99zd.amplifyapp.com/. Sign up, upload a short voice note, answer the questions, finalise. Live uploads send audio to Fish Audio and the transcript to OpenRouter.
- **Local, no cloud:** run `python demo.py` (an in-memory Flask API) and `VITE_DEMO=true npm run dev` in `frontend/`, then choose Demo Cook A or B. Steps are in the README on `dev`.

## 7. What's next

- **v2 evals on real kitchen recordings:** noise, overlapping speech, longer clips.
- **Jump to the moment:** pass `start_seconds` through the API so each step can play its moment in the original audio.
- **Longer recordings:** an async callback flow instead of a single worker run.

## Team

Ram Swaroop Avula, Sambaladeevi Ravi Kiran, Velagala Sri Ram Manohar Reddy, Niteesh Reddy. Built with OpenAI Codex for development, testing, deployment and documentation, on AWS, Strands Agents, Fish Audio and OpenRouter.
