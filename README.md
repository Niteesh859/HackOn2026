# Andaaz Se

**Turn a family cooking recording into a recipe a first-time cook can follow.**

[Try the live app](https://dev.d32b0r4c6g99zd.amplifyapp.com/) · [Run the local demo](#run-the-local-demo) · [Architecture](#architecture) · [API contract](context/api-contract.md) · [Submission writeup](context/submission.md)

Team Arise · [Winter Hacks 2026](https://www.wemakedevs.org/aws/winter) · Bharat Builds Tour

## When does the milk go in?

On a winter afternoon, Dadi is making gajar ka halwa. She says to use *thoda sa* ghee and to add the milk once the carrots are ready. Someone beside her can see the spoon and the pan. Someone following a voice note a week later has to guess.

Andaaz Se keeps spoken cues alongside the steps and asks about missing details. A microphone cannot see a gesture. The cook can fill in what the recording leaves out.

| From the [halwa demo](tests/fixtures/sample-recipe.json) | What the next cook sees |
| --- | --- |
| A little ghee | **How much ghee did you use?** Answering “2 teaspoons” puts that amount into the roasting step. |
| When to add milk | **Look for the water to evaporate.** The carrots should be soft, with no watery puddles left in the pan. |

## Try it on AWS

1. **Sign in** or create an account and verify your email. Use a recording you have permission to process.
2. **Upload** an MP3, M4A/MP4, WAV or WebM file up to 25 MB. A short voice note with a quantity, a sensory cue and a vague instruction makes a useful test.
3. **Review the draft.** The page refreshes while the worker runs. Check the ingredients, ordered steps and highlights against the original audio. Answer or skip any questions, then edit the draft as needed.
4. **Finalise and save.** The recipe stays private. Reopen it through title search or choose **Print / Save PDF** to keep a kitchen copy. Disable browser headers and footers for a clean printout.
5. **Publish only if you want to share.** Other signed-in cooks can read published recipes. The app keeps audio playback and clarification questions restricted to the owner.

**Data flow and limits.** The live worker sends audio to Fish Audio and transcript content through OpenRouter for recipe extraction. A private recipe still uses these services. Generated quantities and wording need human review. Check for repeated ingredient names or missing amounts before finalising.

## Architecture

The browser uploads directly to Amazon S3. A separate worker processes the recording, so the API can return immediately and serve progress updates.

```mermaid
flowchart TD
    UI["React app on AWS Amplify"] -->|Sign in| Auth["Amazon Cognito"]
    UI -->|Access token and recipe requests| GW["Amazon API Gateway"]
    GW --> API["AWS Lambda · Flask API"]
    API -->|Validate access token| Auth
    API -->|Read and write recipes| DB[("Amazon DynamoDB")]
    API -->|Presigned upload URL| UI
    UI -->|Upload audio| S3[("Amazon S3")]
    S3 -->|Object created under audio/| Worker["AWS Lambda · Audio worker"]
    Worker -->|Read provider settings| SSM["Systems Manager Parameter Store"]
    Worker -->|Read recording| S3
    Worker -->|Transcribe audio| Fish["Fish Audio"]
    Fish -->|Transcript| Worker
    Worker --> Agent["Strands Agents inside the worker"]
    Agent -->|Extract structured recipe| OR["OpenRouter"]
    OR -->|Draft| Agent
    Agent -->|Checked recipe and questions| Worker
    Worker -->|Save result and status| DB
```

### AWS services and responsibilities

| Component | Role in the deployed app |
| --- | --- |
| Amplify Hosting and Cognito | Serve the React, TypeScript and Vite frontend. Handle email signup, verification, sign-in and password recovery. |
| API Gateway and Lambda | Route HTTP requests to [Flask](backend/functions/api/handler.py). Check ownership, issue temporary upload and playback URLs, and handle edits, answers and publishing. |
| S3 and Lambda | Store recordings under `audio/`. An [object-created event](backend/functions/audio_received.py) runs the worker, which invokes [the agent pipeline](agent/pipeline.py). |
| DynamoDB | Store recipe ownership, visibility, processing state, ingredients, steps, questions and version numbers for conflict detection. |
| Systems Manager Parameter Store, IAM and CloudWatch | Supply provider settings to the worker, control AWS resource access and collect operational logs. |

The [Strands agent](agent/model.py) requests structured output through OpenRouter. The [pipeline](agent/contracts.py) prepares transcript segments and checks the result before the backend stores it. The deployed path uses [Fish Audio](agent/hear_fish.py) for speech recognition.

**Recipe lifecycle**

`AWAITING_UPLOAD` → `PROCESSING` → `NEEDS_INPUT` (when questions remain) → `READY` → `FINALISED`. Processing can also end in `FAILED`. Visibility is separate from status.

## Run the local demo

Use Python 3.12, Node.js 20.19+ and npm 10. This demo uses an in-memory Flask API, two demo accounts and a fixed halwa recipe for every upload. It needs no cloud credentials. Restarting Flask clears demo data.

**Terminal 1** — clone the project and start Flask.

```bash
git clone --branch dev https://github.com/Niteesh859/HackOn2026.git
cd HackOn2026
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements-dev.txt
python demo.py
```

On Windows PowerShell, replace the activation line with `.\.venv\Scripts\Activate.ps1`. Keep Flask running on `http://127.0.0.1:5000`.

**Terminal 2** — from the repository root, start the frontend.

```bash
cd frontend
npm ci
VITE_DEMO=true npm run dev -- --port 5173 --strictPort
```

In PowerShell, replace the last line with the following two commands.

```powershell
$env:VITE_DEMO = "true"
npm run dev -- --port 5173 --strictPort
```

Open [localhost:5173](http://localhost:5173), choose **Continue as Demo Cook A**, upload a short recording and answer the ghee question. Finalise the recipe and try the PDF. Switch to **Demo Cook B** to check which recipes are visible after publishing.

### Configuration for a live deployment

The hosted app runs in Mumbai (`ap-south-1`). For a separate deployment, see the [frontend settings](frontend/.env.example), [API configuration](backend/shared/config.py) and [agent configuration](agent/config.py).

| Location | Settings |
| --- | --- |
| Frontend | Leave `VITE_DEMO` unset. Set `VITE_USE_MOCK=false`, `VITE_API_BASE_URL`, `VITE_COGNITO_REGION` and `VITE_COGNITO_CLIENT_ID`. With neither mode configured, the UI uses mock data. |
| API Lambda | `RECIPES_TABLE`, `AUDIO_BUCKET`, `COGNITO_CLIENT_ID`, `FRONTEND_ORIGIN` |
| Audio worker | `RECIPES_TABLE`, `AUDIO_BUCKET`, `AGENT_HANDLER=agent.pipeline:generate` and `AGENT_SSM_PREFIX` |
| Parameter Store under the worker prefix | `FISH_AUDIO_API_KEY` and `OPENROUTER_API_KEY` as SecureString parameters, plus `OPENROUTER_MODEL` as a String or SecureString |

Keep credentials out of Git and all `VITE_` variables. Live uploads can incur AWS and external provider charges. The [local infrastructure](infra/local/) is for integration testing.

## Tests and project references

With the demo's Python 3.12 environment active, run the backend checks from the repository root. The frontend build also runs the TypeScript compiler.

```bash
python -m pip install -r agent/requirements.txt
python -m pytest tests/backend tests/infra -q
npm --prefix frontend test
npm --prefix frontend run build
```

For the agent and evaluation suites, use **Python 3.14 on x86-64 Ubuntu** as in CI. The [pinned transliteration package](https://pypi.org/project/indic-transliteration/2.7.4/#files) ships a Linux wheel only. On Windows, use an x86-64 Ubuntu environment in WSL for these suites. The Flask demo does not require this package.

```bash
python -m pip install -r agent/requirements.txt -r evals/requirements.txt pytest
python -m pytest tests/agent tests/evals -q
```

The [CI workflow](.github/workflows/ci.yml) also runs [integration tests](tests/integration/) using Docker, Moto and replayed provider responses. See the [testing plan](context/testing.md), [recipe schema](context/recipe-schema.md) and [evaluation guide](evals/README.md) for more detail.

## Submission writeup

The Winter Hacks submission is in `context/`:

- Full writeup: [Markdown](context/submission.md) · [PDF](context/submission.pdf)
- Short summary (about 230 words): [Markdown](context/submission-short.md) · [PDF](context/submission-short.pdf)

## Team and credits

**Team Arise** — Ram Swaroop Avula, Sambaladeevi Ravi Kiran, Velagala Sri Ram Manohar Reddy and Niteesh Reddy.

Built during Winter Hacks, December 2026, using the [Andaaz Se idea from WeMakeDevs](https://www.wemakedevs.org/aws/winter). We used OpenAI Codex for development, testing, deployment and documentation.

The project uses [Strands Agents](https://github.com/strands-agents/sdk-python), [Fish Audio](https://fish.audio/) and [OpenRouter](https://openrouter.ai/). Dependency manifests list the [frontend](frontend/package.json), [backend](backend/requirements.txt) and [agent](agent/requirements.txt) libraries.
