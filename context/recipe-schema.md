Status: draft

# Andaaz Se | Agent B integration guide

### Mumbai worker · provider setup

The shared Lambda `AndaazSeAudioWorkerDev` stays on `AGENT_HANDLER=test_agent:generate`. Uploading parameters alone never turns on paid calls. Sample mode does not read SSM.

In **Systems Manager → Parameter Store** in **ap-south-1**, create three Standard parameters. Use the default AWS managed SSM key for SecureString.

| Full name | Type | Content |
|---|---|---|
| `/andaaz-se/dev/FISH_AUDIO_API_KEY` | SecureString | Fish Audio API key |
| `/andaaz-se/dev/OPENROUTER_API_KEY` | SecureString | OpenRouter API key |
| `/andaaz-se/dev/OPENROUTER_MODEL` | String | Tested model ID |

- Worker settings: `AGENT_SSM_PREFIX=/andaaz-se/dev`, `HEAR_PROVIDER=fish_audio`, `MODEL_PROVIDER=openrouter`, 300 s, 512 MB.
- Role: `ssm:GetParameters` on only those three ARNs. No write, list or history access in the worker policy.
- After team approval and valid credentials, change only `AGENT_HANDLER` to `agent.pipeline:generate`. Test with one short, consented recording. Audio goes to Fish Audio and text goes to OpenRouter.
- For sample mode, restore `test_agent:generate`. No ZIP rebuild needed. Missing or invalid settings in live mode fail the job. They never substitute a sample recipe.
- Local agent work: leave `AGENT_SSM_PREFIX` unset for local provider environment variables. Never put keys in frontend settings or Git.


### Start here · Agent B team

Implement `generate(*, recipeId: str, audioKey: str) -> dict` in `agent/pipeline.py` or provide another importable entry point. A4 calls it directly. There is no callback API. B owns transcription and inference. A owns persistence and answers.

| Input or result | Contract |
|---|---|
| Input | Read `audioKey` from `AUDIO_BUCKET`. No filename extension or transcript supplied. |
| Result | Return the shape in [sample-recipe.json](../tests/fixtures/sample-recipe.json). Always include title, ingredients, steps, highlights and questions. |
| Questions | One per step at most. Use a unique questionId, matching stepId, prompt and a full step template containing exactly one `{answer}`. |
| Storage | A4 writes `recipes/{recipeId}.json` and updates DynamoDB by `recipeId`. Do not write either from B. |

### Quick setup · Windows PowerShell

Run from the repository root with Python 3.12 and AWS CLI v2. Use your own shared-project login. Run these commands in one terminal. The values stay in this session. No .env file is required.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend/requirements-dev.txt
$env:AWS_PROFILE = 'andaaz-dev'
$env:AWS_DEFAULT_REGION = 'ap-south-1'
aws login --profile andaaz-dev --region ap-south-1
aws sts get-caller-identity --query Account --output text
```

Select the shared Mumbai project and compare the account with the project owner. Stop if it differs. Cognito app tokens are for the recipe API, not AWS CLI access.

**Load the exact existing bucket and table.** This reads only the three named worker settings. No manual bucket lookup or new infrastructure is needed.

```powershell
$worker = 'AndaazSeAudioWorkerDev'
$settings = aws lambda get-function-configuration --function-name $worker --query 'Environment.Variables.{bucket:AUDIO_BUCKET,table:RECIPES_TABLE,agent:AGENT_HANDLER}' --output json --no-cli-pager | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$settings.bucket -or $settings.table -ne 'AndaazSeRecipesDev') { throw 'Check project, region and Lambda read access' }
$env:AUDIO_BUCKET = $settings.bucket
$env:RECIPES_TABLE = $settings.table
$env:AGENT_HANDLER = $settings.agent
$settings
```

At handoff the deployed setting is `test_agent:generate`. The full worker ZIP includes the sample module and the real pipeline. For local work set `$env:AGENT_HANDLER = 'agent.pipeline:generate'` once your package exists. This does not change Lambda.

<details>
<summary>Check AWS access and prepare the switch to Agent B</summary>

These checks read configuration only. They do not invoke Lambda, start transcription or call a model.

```powershell
aws s3api get-bucket-location --bucket $env:AUDIO_BUCKET --query LocationConstraint
aws dynamodb describe-table --table-name $env:RECIPES_TABLE --query 'Table.[TableStatus,GlobalSecondaryIndexes[].IndexName]'
aws lambda get-function-configuration --function-name $worker --query '[State,Runtime,Handler,Timeout,MemorySize]'
aws iam list-attached-role-policies --role-name AndaazSeWorkerRole --query 'AttachedPolicies[].PolicyName'
aws iam get-role-policy --role-name AndaazSeWorkerRole --policy-name AndaazSeWorkerDataAccess --query 'PolicyDocument.Statement[].Action'
```

Expect Mumbai, an ACTIVE table with ownerId and publicFeed, and an Active Python 3.12 worker. If a read is denied, ask the project owner for the specific read permission or the values privately. Do not share access keys, CLI login links or command output containing account identifiers.

| Identity | Access |
|---|---|
| Developer | Uses their own temporary CLI session. Personal permissions do not transfer to Lambda. |
| Worker now | AWSLambdaBasicExecutionRole for logs. Inline AndaazSeWorkerDataAccess grants DynamoDB GetItem and PutItem, audio GetObject and recipe PutObject, plus DeleteObject and DeleteObjectVersion on both prefixes. |
| Proposed Bedrock | Review bedrock:InvokeModel for the selected model or inference profile and its required destinations. Include bedrock:InvokeModelWithResponseStream only if streaming. Confirm actual model access separately. |
| Proposed batch Transcribe | Review transcribe:StartTranscriptionJob and transcribe:GetTranscriptionJob, audio input access and any output or service-role permissions. Streaming uses different actions. Keep transcript output outside audio/ and recipes/. |

**Release sequence for the shared team**

1. Send Backend A the module path, pinned dependencies, model and region, minimum permissions, expected duration and cost per recording. Get agreement before a paid test.
2. Run the validator below and `.\.venv\Scripts\python -m pytest -q tests/backend`. Mock external inference in unit tests.
3. Build a Linux x86_64 Python 3.12 ZIP containing the existing backend worker, the agent package and dependencies at the ZIP root. Keep the existing Lambda entry point. First test imports and runtime in isolation. A 30-second worker must finish the entire job including persistence. Resolve long-running jobs with A before switching.
4. Coordinate a deployment window. Preserve the prior ZIP and environment. Keep the fixture callable available during transition. Change only AGENT_HANDLER to the agreed callable after deploying the compatible code. Preserve AUDIO_BUCKET and RECIPES_TABLE. Never point CLI credentials at a runtime environment variable.
5. Use one authorised test recording through POST /recipes and the returned PUT URL. Check GET /recipes/{id} for NEEDS_INPUT or READY and confirm the content reflects the recording. Resolve a question, verify the step changed, and check that B did not run again. If the worker fails, restore the known-good package and settings together.

</details>

Validate a synthetic response from the repository root. Replace the fixture path with your candidate JSON to test your output.

```powershell
.\.venv\Scripts\python -c "import json; from backend.shared.jobs import package; print(package(json.load(open('tests/fixtures/sample-recipe.json',encoding='utf-8-sig')))['status'])"
```

Expect `NEEDS_INPUT`. The current Lambda timeout is 30 seconds. Coordinate with A before changing the worker or moving to asynchronous transcription. Never commit recordings, credentials or model transcripts.

<details>
<summary>Full contract, examples and acceptance checks</summary>

**For the shared AWS team · Mumbai · Backend A to Agent B**

Deliver a Python package that reads a private audio object and returns one structured recipe. The current deployed worker always produces a sample halwa recipe. The real agent, its dependencies and inference permissions are the next integration milestone. Develop offline against the sample first. No frontend changes are required if you keep this contract.

## 1. Boundary and entry point

A1 authenticates the cook. A2 owns recipe records and permissions. A3 signs the direct PUT. A4 accepts the S3 event, claims the job, checks size and content type, calls B, validates its result and persists it. A5 resolves questions deterministically. Only A4 invokes B. There is no HTTP endpoint for submitting an agent result.

| Agent stage | Deliverable |
|---|---|
| B1 Hearing | Decode actual audio and transcribe. Handle unsupported or silent input explicitly. Metadata alone cannot prove the recording is valid. |
| B2 Understanding | Identify actions, sequence, ingredients and sensory cues. Keep transcript and intermediate prompts inside B. |
| B3 Composing | Ordered, beginner-readable instructions with stable IDs. Preserve cues such as when water has evaporated. |
| B4 Gap finding | Ask about missing quantities, duration or gestures. Never infer an exact measurement from “thoda sa”. |
| B5 Packaging | Return the strict Python dictionary below. Do not log voices, transcripts or signed URLs. |

Proposed real module `agent/pipeline.py`. Package it at the Lambda ZIP root alongside `backend/`. Set `AGENT_HANDLER=agent.pipeline:generate` only once that callable is shipped. The current setting is `test_agent:generate`. The following illustrates the interface, with the implementation left to Agent B.

```python
def generate(*, recipeId: str, audioKey: str) -> dict:
    """Read audioKey from the configured AUDIO_BUCKET and return a recipe."""
    raise NotImplementedError("Replace with B1 through B5 before deployment")
```

A4 calls `agent(recipeId=rid, audioKey="audio/"+rid)` synchronously. Read the bucket name from `AUDIO_BUCKET`. The key has no file extension. No user ID, URL, credentials, filename, language hint, transcript, object version or job ID is passed. Return a dict directly. A JSON string, coroutine, HTTP response wrapper or file reference fails validation. Let an unrecoverable processing error raise an exception. A4 maps it to a safe failure code.

## 2. Reference payload

This is the complete output of the current fixture before A4 enriches it. Copy the JSON block to `candidate.json` for validation.

```json
{
  "title": "Gajar ka halwa",
  "ingredients": ["Grated carrots", "Ghee", "Milk"],
  "steps": [
    {"id":"roast","text":"Cook the grated carrots with a little ghee."},
    {"id":"milk","text":"When the carrots soften and the pan has no watery puddles, add milk."}
  ],
  "highlights": ["Look for the water to evaporate before adding milk."],
  "questions": [
    {"questionId":"ghee","stepId":"roast","prompt":"How much ghee did you use?","template":"Cook the grated carrots with {answer} of ghee."}
  ]
}
```

| Required field | Shape and constraints |
|---|---|
| title | Nonblank string, up to 120 characters. Replaces the upload title. |
| ingredients | List of 0–50 plain strings, each 1–500 characters. Keep uncertain amounts in the target step so ingredient text cannot contradict a later answer. |
| highlights | List of 0–50 strings of 1–500 characters. Preserve the most useful cues. |
| steps | 1–50 objects in cooking order. Unique `id` up to 40 characters, `text` up to 500. |
| questions | 0–50 objects. Return an empty list when complete. At most one per step. |
| questionId / stepId | Nonblank strings up to 40 characters. Unique question ID and an existing, unused step ID. |
| prompt / template | Each 1–500 characters. Template must contain exactly one literal `{answer}`. |

A4 trims strings and checks the normalized output against 200,000 UTF-8 bytes using Python JSON serialization with ensure_ascii=False. This includes generated flags and question statuses before final status and count. Extra fields are discarded. Supply all five top-level fields. Do not rely on quantities, timestamps, audio offsets or servings in extra fields appearing in the UI.

**Why the template matters.** With the sample and answer `2 tablespoons`, step `roast` becomes “Cook the grated carrots with 2 tablespoons of ghee.” The template replaces the whole line. Preserve all original cues and tell the user which unit to include. A5 does not update the ingredients list or call the model. For two independent gaps, split into two meaningful steps or ask a single combined question. Skipping retains the original line with `uncertain=true`. After the final resolution the recipe is READY, even if a gap was skipped.

## 3. Validate before using AWS

From the repository root on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -c "import json; from backend.shared.jobs import package; print(package(json.load(open('candidate.json',encoding='utf-8-sig')))['status'])"
```

Use `tests/fixtures/sample-recipe.json` as an alternative input. Expect NEEDS_INPUT with the sample, READY with an empty questions list. Reject duplicate step IDs, missing step targets, multiple gaps on one step and malformed templates. Also unit-test the real callable against mocked transcription and model clients. The existing suite tests Backend A and the fixture only.

## 4. Shared AWS resources and data ownership

| Resource | Current development setup | Agent B responsibility |
|---|---|---|
| Region | `ap-south-1` Mumbai | Confirm model and transcription availability with the owner before spending credits. |
| Lambda | `AndaazSeAudioWorkerDev`, Python 3.12 x86_64, 128 MB, 30 seconds | Fit the whole call within remaining time, including initialization and A4 writes. |
| Lambda entry | `backend.functions.audio_received.lambda_handler` | Keep the existing entry point. Only the agent module is pluggable. |
| Role | `AndaazSeWorkerRole` | Use the execution role. Current policy covers storage, records and logging. Inference access needs separate review. |
| S3 | Private, versioned bucket from `AUDIO_BUCKET` | Read `audio/{recipeId}`. A4 writes `recipes/{recipeId}.json`. Do not write under audio/. |
| Trigger | `s3:ObjectCreated:*` with prefix `audio/` | Output must stay outside the input prefix. Never upload to arbitrary audio keys. |
| DynamoDB | `AndaazSeRecipesDev` from `RECIPES_TABLE`, on demand | A2/A4 own reads and conditional writes. No direct agent database mutation. |
| CloudWatch | `/aws/lambda/AndaazSeAudioWorkerDev` | Use request IDs, elapsed time and coarse error categories only. |

Use the existing shared project and the exact bucket name supplied by the backend owner in the worker environment. No second table, bucket, Cognito client or trigger is needed for this contract.

### Table shape for debugging

| Key or attribute | Meaning |
|---|---|
| recipeId (String) | Primary partition key, generated 32-character lowercase hex ID. No sort key. |
| ownerId / createdAt | GSI `ownerId` with String partition and UTC ISO String sort key. |
| publicFeed / publishedAt | Sparse GSI `publicFeed`, partition value `published` on public records, UTC ISO String sort key. |
| version | Conditional write counter. Always use the live version. Both indexes project keys only. |
| contentType / fileSize | audio/mpeg, audio/mp4, audio/wav or audio/webm. 1–26,214,400 bytes. |
| status / visibility | Worker state and private/public visibility are separate. DELETING hides the record. |
| startedAt / errorCode | Processing start and safe failure code when applicable. |
| title / ingredients / steps / highlights / questions / openQuestionCount | Current editable content. The S3 JSON is an initial archive and does not track later edits. |

## 5. State, failures and retries

1. POST /recipes creates AWAITING_UPLOAD. Client PUT triggers A4. A conditional versioned write claims PROCESSING. Duplicate notifications are not an exactly-once guarantee. Avoid non-idempotent external side effects.
2. A4 checks the object against declared metadata, runs B and validates via `backend.shared.jobs.package`. A4 supplies OPEN, uncertain flags and openQuestionCount. The result is archived before the DynamoDB commit. An archive alone does not prove completion.
3. NEEDS_INPUT goes through POST /recipes/{id}/answers. READY can be finalised using PATCH /recipes/{id}. A content edit returns a finalised recipe to private READY. DELETE /recipes/{id} removes the exact audio and archive versions. Respect deleted records.
4. FAILED may include INVALID_UPLOAD, INVALID_AGENT_OUTPUT, NO_SPEECH, NOT_A_RECIPE or PROCESSING_FAILED. The agent raises an exception whose `error_code` is one of INVALID_AGENT_OUTPUT, NO_SPEECH or NOT_A_RECIPE; any other exception is PROCESSING_FAILED. Owner polling can mark abandoned PROCESSING as PROCESSING_TIMEOUT after 16 minutes. Lambda's current 30-second execution deadline is separate. There is no scheduled sweep or public retry route.
5. A trusted operator may invoke the worker directly with `{"retryRecipeId":"<actual id>","version":5}` using the current failed version. Only FAILED is eligible. A stale supplied version is ignored. Retries can repeat paid calls, so diagnose the failure first.

**Integration blocker to resolve early.** A4 requires the final dictionary before the call returns. If Transcribe or inference is asynchronous and cannot fit within the worker deadline, agree on a separate completion event, attempt ID, timeout and conditional commit with Backend A before rollout. Returning a job ID now will mark the result invalid. Do not send the transcript through Backend A.

## 6. Release checklist for the shared team

- Deliver the Python package, dependency versions, model ID, region, estimated calls per recording, minimum IAM actions and required configuration names. Keep credentials out of code. Use synthetic input first.
- Build a Linux-compatible Python 3.12 x86_64 package containing the worker and agent dependencies. Keep the fixture-only deployment package separate from the real agent build.
- Coordinate with the backend owner before changing the shared role, ZIP or AGENT_HANDLER. Preserve the previous ZIP and settings for rollback. The agent controls no Flask endpoint.
- Test two distinct recordings, one clear and one ambiguous. Verify different output, retained cues, a useful question, A5 answer and skip, invalid media failure, and safe duplicate-event handling. Check the live recipe using owner GET /recipes/{id}. Confirm no raw transcript appears in either the response or the archive.
- Share only redacted statuses and request IDs. Report duration and memory before raising limits. Roll back the package and handler setting together if the real pipeline cannot complete.

</details>
