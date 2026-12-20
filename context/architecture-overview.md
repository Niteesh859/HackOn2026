# Andaaz Se: architecture overview

Andaaz Se turns an audio recording of someone cooking and talking into a written recipe. This page shows the parts of the system, where each one lives, and what each one does.

## Diagram

```
                FRONTEND
          │                 │
   requests (token)    audio upload
          │            (presigned link)
          ▼                 │
     API Gateway            │
          │                 │
          ▼                 ▼
   BACKEND A - clerical  (runs on Lambda)
  ┌──────────────────────────────┐
  │ A1 Permissions     Cognito   │
  │ A2 Recipe records  DynamoDB  │
  │ A3 Files           S3        │
  │ A4 Jobs            hand-off  │
  │ A5 Clarification   Q and A   │
  └──────────────┬───────────────┘
                 │  A4 only
          audio reference
                 ▼
   BACKEND B - intelligent
  ┌──────────────────────────────┐
  │ B1 Hearing       Transcribe  │
  │ B2 Understanding             │
  │ B3 Composing                 │
  │ B4 Gap finding               │
  │ B5 Packaging                 │
  └──────────────┬───────────────┘
                 │
     recipe file reference
     (or failure reason)
                 ▼
   A4 stores it and sets the status
                 │
   frontend polls the status, then
   reads the recipe through A
```

## How to read it

- The frontend only ever talks to Backend A.
- Backend A does rule-following work: checking, storing, fetching and tracking.
- Backend B does the interpreting: audio in, recipe file out.
- A4 is the only link between A and B.
- B takes time, so the frontend does not wait for it. It checks the recipe's status until it is ready.

## Where each thing lives

| Part | AWS service | Folder in the repo | Owner |
|---|---|---|---|
| Frontend | Amplify Hosting | `frontend/` | Frontend |
| Front door | API Gateway | `infra/` | Backend A |
| A1 Permissions | Cognito | `backend/shared/auth.py` | Backend A |
| A2 Recipe records | DynamoDB | `backend/shared/recipes_table.py` | Backend A |
| A3 Files | S3 | `backend/shared/storage.py` | Backend A |
| A4 Jobs | Lambda `run_pipeline` | `backend/functions/run_pipeline/` | Backend A |
| A5 Clarification | Lambda `api` | `backend/functions/api/` | Backend A |
| All HTTP routes | Lambda `api` | `backend/functions/api/` | Backend A |
| B1 Hearing | Amazon Transcribe | `agent/hear.py` | Backend B |
| B2 to B4 | Amazon Bedrock | `agent/prepare.py`, `agent/extract.py` | Backend B |
| B5 Packaging | Plain code | `agent/check.py` | Backend B |
| The A to B boundary | None | `agent/contracts.py` | Backend B, called by A4 |
| Infrastructure | AWS CDK | `infra/` | Whoever deploys |

What is stored where:

| Data | Location |
|---|---|
| User accounts | Cognito user pool |
| Recipe records and status | DynamoDB table |
| Audio recordings | S3, under `audio/` |
| Recipe files | S3, under `recipes/` |
| Working transcripts (B only) | S3, under `transcripts/` |

## What each part does

### Frontend

- Sign-up and sign-in.
- Shows My recipes, Other recipes and Upload.
- Uploads audio straight to S3 using a link from A.
- Shows the recipe, its highlighted gaps and the follow-up questions.

### Backend A: clerical

| Part | What it does |
|---|---|
| A1 Permissions | Confirms who is asking and that the recipe is theirs, or public |
| A2 Recipe records | Creates, lists, reads, edits and deletes recipe records |
| A3 Files | Issues upload and playback links; removes files of deleted recipes |
| A4 Jobs | Notices new audio, starts B, records status, stores the result or the failure |
| A5 Clarification | Serves the open questions; writes each answer into the recipe line it belongs to |

### Backend B: intelligent

| Part | What it does |
|---|---|
| B1 Hearing | Turns audio into text with timestamps and word confidence |
| B2 Understanding | Works out what each part of the speech is: instruction, tangent, correction and so on |
| B3 Composing | Builds the ingredients, the steps in true order, and the notes |
| B4 Gap finding | Writes a question for every vague, missing or unclear item |
| B5 Packaging | Checks the result and writes one recipe file |

In the first version, B2, B3 and B4 are a single model call. They are split apart only if testing shows a need.

## Rules of the boundary

- A passes B the location of the audio. It never passes the audio itself.
- B returns the location of the recipe file with a question count, or a failure reason.
- A never sees a transcript. B never touches recipe records.
- B runs once per recording. Answering a question is handled by A5 alone.
- A imports only `agent/contracts.py` from B's code.

## The life of one recording

1. The user picks a file. A creates a recipe record and returns an upload link.
2. The browser uploads the audio to S3.
3. A4 sees the new file, sets the status to processing and calls B.
4. B hears, understands, composes, finds gaps and packages.
5. A4 stores the recipe file reference and sets the status to "questions waiting" or "final".
6. The frontend, which has been polling, shows the recipe and its questions.
7. The user answers. A5 fills each answer into the recipe.
8. The user finalises, and can make the recipe public.
