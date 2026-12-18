# infra/ notes

**What it is for:** Creates every AWS resource and wires them together. If it is wrong, nothing runs or permissions fail.
**Owner:** _unassigned_ · **Last updated:** _never_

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
| Flask API hosting | _TBD_ | | TBD | decided in `backend/NOTES.md` |
| Frontend hosting | _TBD_ | | TBD | e.g. S3 + CloudFront or Amplify Hosting |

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
- **Packaging:** _TBD_ (how each Lambda is bundled, including `agent/` into `run_agent`)
- **Deployed now:** _TBD_ (stage, date, smoke check pass or fail)
- **Idle cost:** _TBD_ (resources that cost money while unused)

Rules:
- Every env var a Lambda reads must be listed in `.env.example`.
- Give each function only the IAM permissions that `backend/NOTES.md` says it needs.


## Open

_None yet._

## Log

_No entries yet._
