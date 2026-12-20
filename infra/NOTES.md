# infra/ notes

**What it is for:** Creates every AWS resource and wires them together. If it is wrong, nothing runs or permissions fail.
**Owner:** _unassigned_ · **Last updated:** 2026-12-20

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- **After each deploy, run the smoke check** (`context/testing.md`): sign in, list recipes, get one. It lives in `tests/smoke/` and runs against the real stack, so it isn't part of the suite. Log the result under **Deployed now**.
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Every error becomes a test.** If you hit an error (crash, wrong result, bad reply) and it can be tested, add a test that reproduces it to `tests/infra/` with the fix, so it can never come back. Never fix a testable error without one.
- **Before you open a PR to `dev`:** make sure `cdk synth` succeeds, and run `tests/infra/` if it exists. Then update this file and the `infra/` block in `context/NOTES.md`.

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
| IaC | AWS CDK | _TBD_ | decided | |
| CDK language | _TBD_ | | TBD | TypeScript or Python |
| Node.js | _TBD_ | _TBD_ | decided | the CDK CLI needs it |
| Flask API hosting | Lambda + HTTP API v2 | Python 3.12 | decided | apig-wsgi 2.20.0 |
| Windows packaging | uv | 0.14.0 | decided | build machine only, python -m pip install uv |
| Frontend hosting | _TBD_ | | TBD | e.g. S3 + CloudFront or Amplify Hosting |
| Local AWS | moto server (Docker) | 5.2.7 | decided | `infra/local/docker-compose.yml`; LocalStack needs an account token since 2026 |
| Local Lambda image | ghcr.io/shogo82148/lambda-python | 3.12 | decided | moto runs each invocation in it |

## Handoff
What other folders need to know about this one.

- **Stacks:** _TBD_
- **Outputs:** _TBD_ (API URL, Cognito user pool ID, client ID, bucket name, table name)
- **Lambda settings:** _TBD_ (env vars injected into each function; must match `.env.example`)
- **Triggers:** _TBD_ (planned: S3 upload → `start_transcription`; Transcribe done, via EventBridge → `run_agent`)
- **Deploy:** _TBD_ (command and region; never secrets)

## Dev context
What an agent with no prior context needs to start work here.

- **First-time setup:** _TBD_ (bootstrap command, AWS profile name)
- **Stages:** _TBD_ (e.g. dev, prod)
- **Packaging:** worker = one ZIP: `python infra/local/build_zip.py` → `infra/local/build/worker.zip` (backend + agent + `agent/requirements.txt` deps for manylinux x86_64 CPython 3.12; ~40 MB zipped, 150 MB unzipped, so upload through S3, not direct). Handler `backend.functions.audio_received.lambda_handler`, `AGENT_HANDLER=agent.pipeline:generate`. `--with-fakes` adds the test agent, local stack only
- **Local stack:** `docker compose -f infra/local/docker-compose.yml up -d`, then `RUN_INTEGRATION=1 python -m pytest tests/integration` (~2 min; `IT_KEEP_STACK=1` keeps moto running; `RUN_LIVE=1` adds the real model, ~3 min)
- **Deployed now:** 2026-12-20 Mumbai dev, AndaazSeApiDev, HTTP API default stage, nine-route AWS smoke passed with sample worker and two disposable accounts
- **Idle cost:** _TBD_ (resources that cost money while unused)

Rules:
- Every env var a Lambda reads must be listed in `.env.example`.
- Give each function only the IAM permissions that `backend/NOTES.md` says it needs.


## Open

_None yet._

## Log

### 2026-12-20 · Dual-mode worker ZIP
- Did: include sample_agent.py as test_agent.py plus sample-recipe.json in worker ZIP
- Exposes: test_agent:generate and agent.pipeline:generate in the same package
- Needs: AGENT_SSM_PREFIX and constrained ssm:GetParameters for live mode
- Affects: Mumbai worker only, keep test_agent:generate until explicitly switched
- Open: live provider test after activation

### 2026-12-20 · Windows worker build and API smoke
- Did: Linux dependency resolution on Windows, avoid pywin32 in Lambda
- Exposes: same build_zip.py commands, Python 3.12 x86_64
- Needs: Windows builders only, python -m pip install uv
- Affects: local packaging, Linux CI path unchanged
- Open: live provider smoke pending credentials

### 2026-12-20 · Local stack and worker ZIP
- Did: `infra/local/docker-compose.yml` (moto on 127.0.0.1:4566 with the Docker socket), `infra/local/build_zip.py`; tests `tests/infra/`, `tests/integration/`; CI jobs `backend`, `integration`
- Exposes: worker ZIP build command
- Needs: Docker for the local stack
- Affects: backend, agent (both run inside the ZIP)
- Open: CDK app; real worker deploy needs Timeout ~300 s, 512 MB+, FISH_AUDIO_API_KEY, OPENROUTER_API_KEY, OPENROUTER_MODEL
