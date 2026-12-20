# frontend/ notes

**What it is for:** The only part the user sees: sign in, upload audio, wait, read the recipe, answer questions. Every screen is described in `context/overview.md`.
**Owner:** _unassigned_ · **Last updated:** 2026-12-20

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
| UI library | React | ^19.0.0 | decided | |
| Language | TypeScript | ^5.8.2 | decided | strict mode, `.tsx` |
| Build tool | Vite | ^6.2.0 | decided | `@vitejs/plugin-react` ^4.3.4 |
| Node.js | 20.x | v20.19.6 | decided | npm 10.8.2 |
| Routing | react-router-dom | ^7.5.0 | decided | `/login`, `/my-recipes`, `/other-recipes`, `/upload`, `/recipes/:id` |
| Auth client | Mock adapter (`src/auth/authClient.ts`) | — | likely | Cognito SDK deferred until pool ID / client ID exist |
| Data fetching | React hooks + `src/api/client.ts` | — | decided | `// MOCK` guard via `VITE_USE_MOCK` |
| Styling | Plain CSS + design tokens | — | decided | `src/styles/tokens.css`, `src/styles/global.css`, mobile-first + print rules |
| Tests | Vitest + React Testing Library + jsdom | ^3.0.9 | decided | in `frontend/src/__tests__/` (repo rule keeps edits inside `frontend/`) |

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
- **Status handling:** placeholder union `uploading | processing | needs_review | finalised | failed` in `src/types/recipe.ts` (`// MOCK`); final names come from backend
- **Error shape expected:** `ApiError` accepts `{ error: string | { code, message } }` or `{ code, message }` in `src/api/client.ts`; must match `backend/shared/responses.py` once written
- **Settings needed:** `VITE_USE_MOCK`, `VITE_API_BASE_URL`, `VITE_COGNITO_REGION`, `VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_CLIENT_ID`, `VITE_POLL_INTERVAL_MS` (see `frontend/.env.example`)
- **Build output:** `frontend/dist`

## Dev context
What an agent with no prior context needs to start work here.

- **Install / run / build:** from `frontend/`: `npm install`, `npm run dev`, `npm run typecheck`, `npm test`, `npm run build` (docs: `frontend/README.md`, `TECHNICAL_DOCUMENTATION.md`, `TESTING_REPORT.md`, `IMPLEMENTATION_STATUS.md`)
- **Backend during dev:** `src/api/mockAdapter.ts` (`// MOCK`, active while `VITE_USE_MOCK !== 'false'`)
- **Login token:** mock session stored in `localStorage` (`andaaz_se_mock_session`), sent as `Authorization: Bearer <token>` by `src/api/client.ts`
- **Screens** (from `context/overview.md`; mark each `not started | in progress | done`):
  - App shell (top bar, three tabs, redirect when signed out, skip link): done
  - My recipes → `features/my-recipes/`: done (auto-polls `uploading`/`processing`, empty CTA, error retry, upload/delete notices)
  - Other recipes → `features/public-recipes/`: done (newest first, author name, read-only link)
  - Upload → `features/upload/`: done (title/file validation, progress bar, `POST /recipes` + `uploadAudioToUrl`, retry reuses URL)
  - Recipe page, questions panel, recipe actions → `features/recipe/`: done (details, timestamped owner-only audio playback, uncertainty highlights, separate warnings/notes, questions panel, finalise, manual edit, visibility toggle, share, print, delete confirmation)
  - Common states (loading, empty, error with retry, phone layout): done (`src/components/StateViews.tsx`, `src/styles/global.css`)
- **Overview facts:** audio goes straight to S3 through the upload link, not through the API. Cards that are still processing refresh on their own. Other users' recipes open read-only, without the recording.

Rules:
- Every backend call lives in `src/api/client.ts`, nowhere else.
- `src/components/` holds only UI used by two or more features. Everything else stays in its feature folder.
- Cognito setup and sign-in screens live in `src/auth/`.
- Until `context/api-contract.md` exists, use mock data in `src/api/client.ts` shaped like the overview, and mark it `// MOCK`.

## Open

- `context/api-contract.md`, `context/recipe-schema.md`, and `backend/shared/responses.py` missing — mock adapter active behind `VITE_USE_MOCK=true`
- Cognito pool ID / client ID / API URL not provisioned yet — `src/auth/authClient.ts` uses local mock session
- Move/link `frontend/src/__tests__/` to `tests/frontend/` later when edits outside `frontend/` are allowed

## Log

### 2026-12-20 · Phases 8–10 readiness check, a11y/regression fixes, and final docs
- Did: re-checked backend/context contracts (still missing), kept `// MOCK` guards, added skip link + delete dialog focus + route-change state reset + print exclusions + regression tests (37/37 passing), created `README.md`, `TECHNICAL_DOCUMENTATION.md`, `TESTING_REPORT.md`
- Exposes: complete mock-backed app + `frontend/dist` build output (JS 321.35 kB, CSS 23.12 kB)
- Needs: `context/api-contract.md`, `context/recipe-schema.md`, `backend/shared/responses.py`, `infra/` env outputs
- Affects: none
- Open: live backend & Cognito integration; manual phone & print walkthrough

### 2026-12-20 · Phase 7 manual editing, visibility, share, print, and delete
- Did: built `src/features/recipe/RecipeEditor.tsx` and `RecipeActions.tsx` (edit title/ingredients/steps/notes with validation & retry, public/private toggle, share with clipboard + fallback, print + `@media print`, delete with confirmation modal), wired into `RecipeDetailPage.tsx` and `MyRecipesPage.tsx`, added `src/__tests__/recipeActions.test.tsx`
- Exposes: `RecipeEditor` and `RecipeActions` exported from `src/features/recipe/index.ts`
- Needs: real `PATCH /recipes/{id}` and `DELETE /recipes/{id}` shapes from `context/api-contract.md`
- Affects: none
- Open: Phase 8 live backend & Cognito integration (blocked on contract/env outputs); Phases 9–10 polish & final docs

### 2026-12-20 · Phase 6 Questions Panel and finalisation
- Did: built `src/features/recipe/QuestionsPanel.tsx` (one question per gap, typed answer + "Not sure", inline validation, retry, `POST /recipes/{id}/answers`, highlight clearing, `Finalise` via `PATCH /recipes/{id}` with early-finalise confirmation), integrated into `RecipeDetailPage.tsx`, added `src/__tests__/questionsPanel.test.tsx`
- Exposes: `QuestionsPanel` exported from `src/features/recipe/index.ts`
- Needs: real `POST /recipes/{id}/answers` and `PATCH /recipes/{id}` shapes from `context/api-contract.md`
- Affects: none
- Open: Phase 7 (edit, visibility, share, print, delete) pending

### 2026-12-20 · Phase 5 Recipe Details and timestamped audio playback
- Did: built `src/features/recipe/RecipeDetailPage.tsx` and `src/utils/formatTimestamp.ts` (ingredients, sorted steps, separate warnings/notes, uncertainty highlights, owner-only audio player + timestamp seek, 404/error retry, read-only guard), added `PlayIcon`, wired `/recipes/:id` in `src/App.tsx`, added `src/__tests__/recipeDetail.test.tsx`
- Exposes: route `/recipes/:id`
- Needs: real `GET /recipes/{id}` recipe schema & owner-only presigned playback URL from `context/api-contract.md` / `context/recipe-schema.md`
- Affects: none
- Open: Phase 6 (questions panel & finalise) and Phase 7 (edit, visibility, share, print, delete) pending

### 2026-12-20 · Phase 4 Audio Upload
- Did: built `src/features/upload/UploadPage.tsx` and `validation.ts` (format/size validation, progress bar, `POST /recipes` + `uploadAudioToUrl`, retry reusing issued upload URL), wired into `src/App.tsx`, added upload confirmation notice in `MyRecipesPage.tsx`, added `src/__tests__/uploadPage.test.tsx`
- Exposes: route `/upload`
- Needs: real `POST /recipes` upload URL shape & S3 CORS rules from `context/api-contract.md` / `infra/`
- Affects: none
- Open: Phases 5–7 pending

### 2026-12-20 · Phase 3 My Recipes and Other Recipes
- Did: built `src/features/my-recipes/MyRecipesPage.tsx` (cards, `StatusBadge`, auto-polling for processing recipes, empty CTA, error retry), `src/features/public-recipes/PublicRecipesPage.tsx` (newest-first, author, read-only), `src/utils/formatDate.ts`, wired into `src/App.tsx`, added card styles and `src/__tests__/recipesLists.test.tsx`
- Exposes: routes `/my-recipes` and `/other-recipes`
- Needs: real `GET /recipes` and `GET /recipes/public` shapes from `context/api-contract.md`
- Affects: none
- Open: Phases 4–7 pending

### 2026-12-20 · Phase 2 foundation, auth, API client, and AppShell
- Did: created Vite + React 19 + TS scaffold, design tokens, `src/types/`, `src/api/client.ts` (`// MOCK` guard), `src/api/mockAdapter.ts`, `src/auth/`, `src/components/AppShell.tsx`, `StateViews.tsx`, `StatusBadge.tsx`, `App.tsx`, and Vitest tests
- Exposes: `frontend/dist` build output, env var names in `frontend/.env.example`
- Needs: `context/api-contract.md`, `context/recipe-schema.md`, API URL, Cognito IDs
- Affects: none
- Open: Phases 3–7 feature screens pending
