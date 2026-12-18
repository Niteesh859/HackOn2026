# frontend/ notes

**What it is for:** The only part the user sees: sign in, upload audio, wait, read the recipe, answer questions. Every screen is described in `context/overview.md`.
**Owner:** _unassigned_ · **Last updated:** _never_

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- **Read `context/overview.md` before you build any screen.** It lists every screen and element, the common states, and the endpoints the frontend expects. Build what it describes. If you need to change it, ask the user first.
- Read the **Frontend** part of `context/testing.md`. Keep testing light.
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Every error becomes a test.** If you hit an error (crash, wrong result, bad reply) and it can be tested, add a test that reproduces it to `tests/frontend/` with the fix, so it can never come back. Never fix a testable error without one.
- **Before you open a PR to `dev`:** the type check and build must pass, and `tests/frontend/` must pass. If there are no tests yet, skip that part. Then update this file and the `frontend/` block in `context/NOTES.md`.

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
| UI library | React | _TBD_ | decided | |
| Language | TypeScript | _TBD_ | decided | the structure uses `.tsx` |
| Build tool | Vite | _TBD_ | likely | |
| Node.js | _TBD_ | _TBD_ | TBD | |
| Routing | _TBD_ | | TBD | tabs and the recipe page |
| Auth client | _TBD_ | | TBD | Cognito; e.g. Amplify Auth |
| Data fetching | _TBD_ | | TBD | needs polling for cards that are still processing |
| Styling | _TBD_ | | TBD | must work on a phone |
| Tests | _TBD_ | | TBD | Vitest likely (it fits Vite) |

## Testing

Full plan: `context/testing.md`. Your part:

- **Type check and build must pass.** This catches most breakages for free.
- **`client.ts` tests** in `tests/frontend/`: 3 or 4, with the network faked. Check that each call sends the right request and handles an error reply.
- **One render test for the recipe page:** given `tests/fixtures/sample-recipe.json`, the steps, highlights and questions appear.
- **Nothing else.** No browser-driving tests and no visual snapshots.
- **By hand:** try it on one phone.

## Handoff
What other folders need to know about this one.

- **Endpoints called** (placeholders from `context/overview.md`; real shapes come from `context/api-contract.md`):
  - `POST /recipes` — endpoint — start an upload, returns an upload link — planned
  - `GET /recipes` — endpoint — my recipes — planned
  - `GET /recipes/public` — endpoint — public recipes, newest first — planned
  - `GET /recipes/{id}` — endpoint — one recipe, with its status — planned
  - `POST /recipes/{id}/answers` — endpoint — answer a question — planned
  - `PATCH /recipes/{id}` — endpoint — edit, finalise, change visibility — planned
  - `DELETE /recipes/{id}` — endpoint — delete — planned
- **Status handling:** _TBD_ (what the UI shows for each status, and how often it polls; status names come from the backend)
- **Error shape expected:** _TBD_ (must match `backend/shared/responses.py`)
- **Settings needed:** _TBD_ (API URL, Cognito user pool ID, client ID, region; names as in `.env.example`)
- **Build output:** _TBD_ (the folder `infra/` deploys, e.g. `frontend/dist`)

## Dev context
What an agent with no prior context needs to start work here.

- **Install / run / build:** _TBD_ (exact commands)
- **Backend during dev:** _TBD_ (the deployed dev stack, or mock data in `src/api/client.ts`)
- **Login token:** _TBD_ (where it is stored, and which header it goes in)
- **Screens** (from `context/overview.md`; mark each `not started | in progress | done`):
  - App shell (top bar, three tabs, redirect when signed out): not started
  - My recipes → `features/my-recipes/`: not started
  - Other recipes → `features/public-recipes/`: not started
  - Upload → `features/upload/`: not started
  - Recipe page, questions panel, recipe actions → `features/recipe/`: not started
  - Common states (loading, empty, error with retry, phone layout): not started
- **Overview facts:** audio goes straight to S3 through the upload link, not through the API. Cards that are still processing refresh on their own. Other users' recipes open read-only, without the recording.

Rules:
- Every backend call lives in `src/api/client.ts`, nowhere else.
- `src/components/` holds only UI used by two or more features. Everything else stays in its feature folder.
- Cognito setup and sign-in screens live in `src/auth/`.
- Until `context/api-contract.md` exists, use mock data in `src/api/client.ts` shaped like the overview, and mark it `// MOCK`.

## Open

_None yet._

## Log

_No entries yet._
