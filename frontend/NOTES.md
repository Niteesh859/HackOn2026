# frontend/ notes

**What it is for:** The only part the user sees: sign in, upload audio, wait, read the recipe, answer questions. Every screen is described in `context/overview.md`.
**Owner:** _unassigned_ · **Last updated:** 2026-12-20

## Instructions for agents

- Read `context/NOTES.md` first. It has the workflow every folder follows.
- **Read `context/overview.md` before you build any screen.** It lists every screen and element, the common states, and the endpoints the frontend expects. Build what it describes. If you need to change it, ask the user first.
- Backend A's contract is the source of truth for API shapes: camelCase recipe fields, uppercase statuses, `{ "data": ... }` success envelopes, `{ "error": { "code": "..." } }` errors, and `204` delete. Contract reference: `context/api-contract.md` on the backend handoff branch / `backend/shared/recipes.py` / `backend/functions/api/handler.py`.
- Keep this file current while you work, not only at the end:
  - Replace `_TBD_` as soon as you know the answer. If you don't know, leave it. Never guess.
  - When you add a library, tool or version, add it to **Tech stack** in the same commit.
  - Anything the next agent would have to work out again goes in **Dev context**.
- **Tech stack**, **Handoff** and **Dev context** show how things are now, so overwrite them. **Log** is the history: add entries at the top, keep the 10 newest and delete older ones.
- Write fragments, not sentences. No more than 5 bullets per log entry. Use exact names: paths, functions, endpoints, env vars, fields. Never write secrets or real user data.
- **Every error becomes a test.** Add a test reproducing the error with the fix so it cannot come back.
- **Before opening a PR to `dev`:** type check, tests, and build must pass, and docs updated. Frontend tests live in `frontend/src/__tests__/` (repo rule keeps edits inside `frontend/`).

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
| Build tool | Vite | ^6.2.0 (resolved 6.4.6) | decided | `@vitejs/plugin-react` ^4.3.4 |
| Node.js | 20.x | v20.19.6 | decided | npm 10.8.2 |
| Routing | react-router-dom | ^7.5.0 | decided | `/login`, `/my-recipes`, `/other-recipes`, `/upload`, `/recipes/:id` |
| Auth client | REST adapter in `src/auth/authClient.ts` | — | decided | mock session, demo `demo-a`/`demo-b`, Cognito `InitiateAuth`/`RespondToAuthChallenge`/`REFRESH_TOKEN_AUTH` without SDK |
| Data fetching | `src/api/client.ts` + `src/api/mappers.ts` | — | decided | modes via `VITE_DEMO` / `VITE_USE_MOCK`; in-memory mirror in `mockAdapter.ts` |
| Styling | Plain CSS + design tokens | — | decided | `src/styles/tokens.css`, `src/styles/global.css`, mobile-first + print rules |
| Tests | Vitest + React Testing Library + jsdom | ^3.0.9 (resolved 3.2.7) | decided | `src/__tests__/` (8 files, 85 tests), offline only |

## Testing

- Run from `frontend/`: `npm run typecheck`, `npm test`, `npm run build`.
- Tests live in `frontend/src/__tests__/` (8 files, 85 tests) because repo rule keeps edits inside `frontend/`.
- Network is faked (`fetch` / `XMLHttpRequest` mocks) or served by `src/api/mockAdapter.ts`; no live backend/AWS calls.
- Coverage: mode precedence, mappers, API envelopes/errors/401 retry/conflict refetch/upload XHR mapping/demo URL safety/playback; mock/demo/Cognito auth flows; upload validation/renewal/412; lists + visible polling; detail + lazy playback; questions; actions gating; editor; share/print/delete; read-only.
- By hand: one phone pass + print preview before demo; `TESTING_REPORT.md` has latest results.

## Handoff

What other folders need to know about this one.

- **Mode selection** (`getApiMode()` in `src/api/client.ts` and `getAuthMode()` in `src/auth/authClient.ts`, same precedence):
  - `VITE_DEMO === 'true'` → demo mode; passes are `demo-a`/`demo-b` as `Authorization: Bearer`; API base defaults to `http://127.0.0.1:5000` (override `VITE_API_BASE_URL`); no password/sign-up.
  - `VITE_USE_MOCK === 'false'` → AWS/Cognito mode; API base `VITE_API_BASE_URL`; Cognito `VITE_COGNITO_CLIENT_ID` (+ optional region, default `ap-south-1`); email sign-up and password recovery.
  - otherwise → mock mode (default); in-memory `src/api/mockAdapter.ts` + local email/password/self sign-up; no live calls.
- **Endpoints called** — all in `src/api/client.ts`, `{ "data": ... }` envelope:
  - `createRecipeUpload` — `POST /recipes` — body `{ title?, fileName, contentType, fileSize }` → upload summary + `uploadMethod:"PUT"`, `uploadUrl`, `requiredHeaders` — working
  - `renewUploadUrl` — `POST /recipes/{id}/upload-url` — no body, owner, `AWAITING_UPLOAD` → fresh upload details, same `recipeId` — working
  - `uploadAudioToUrl` — direct `PUT uploadUrl` via `XMLHttpRequest` — raw bytes + exactly `requiredHeaders`; demo adds demo Bearer only for local `/local/audio/...`; never API token to S3 — working
  - `listMyRecipes` / `listPublicRecipes` — `GET /recipes`, `GET /recipes/public` — summaries (`public` sorted newest `publishedAt` first in UI) — working
  - `getRecipe` — `GET /recipes/{id}` — `RecipeDetail`; non-owner private → 404 — working
  - `answerQuestion` — `POST /recipes/{id}/answers` — body `{ version, questionId, action: "answer" | "skip", answer? }` → updated `RecipeDetail` — working
  - `updateRecipe` — `PATCH /recipes/{id}` — body `{ version, title?, ingredients?, highlights?, steps?: Record<stepId, text>, finalise?: true, visibility?: "public" | "private" }` → updated `RecipeDetail` — working
  - `deleteRecipe` — `DELETE /recipes/{id}` — `204` empty body — working
  - `getPlaybackSource` — `GET /recipes/{id}/audio` — owner-only; AWS `{data:{audioUrl}}`, demo raw bytes → blob URL — working
- **Statuses:** `AWAITING_UPLOAD | PROCESSING | NEEDS_INPUT | READY | FINALISED | FAILED` (labels: Awaiting upload / Processing / Needs your answers / Ready to finalise / Finalised / Failed).
- **Errors:** `ApiError { status, code, message }` parsed from `{ "error": { "code": "..." } }`; malformed success payloads → `502 INVALID_RESPONSE`; `409 VERSION_CONFLICT` refetches detail and throws `VersionConflictError` carrying `latest: RecipeDetail | null`; XHR 412→`UPLOAD_ALREADY_EXISTS`, 403/400→`UPLOAD_URL_EXPIRED`, 413→`FILE_TOO_LARGE`.
- **Gating:** Finalise only when `status === 'READY'` and `openQuestionCount === 0`; Publish/Unpublish only when `FINALISED`; Edit on `READY`/`FINALISED` with content save resetting to private `READY` server-side; questions/audio/owner fields owner-only; public recipe links pass `state: { readOnly: true }`.
- **Settings:** `VITE_DEMO`, `VITE_USE_MOCK`, `VITE_API_BASE_URL`, `VITE_COGNITO_REGION`, `VITE_COGNITO_CLIENT_ID`, `VITE_POLL_INTERVAL_MS` (see `frontend/.env.example`; no secrets).
- **Build output:** `frontend/dist` (latest build: JS 341.80 kB / gzip 105.01 kB, CSS 23.28 kB / gzip 4.31 kB).

## Dev context

What an agent with no prior context needs to start work here.

- **Install / run / build:** from `frontend/`: `npm install`, `npm run dev`, `npm run typecheck`, `npm test`, `npm run build`. Docs: `README.md`, `TECHNICAL_DOCUMENTATION.md`, `TESTING_REPORT.md`, `IMPLEMENTATION_STATUS.md`.
- **Session storage keys:** `andaaz_se_mock_session`, `andaaz_se_demo_session`, `andaaz_se_cognito_session` (mode, user, accessToken, expiresAt, refreshToken in Cognito). `AuthContext` wires token/user providers and a 401 handler into `client.ts`.
- **Cognito flow:** SignUp, ConfirmSignUp, ResendConfirmationCode, ForgotPassword, ConfirmForgotPassword via requestAccount. Existing login via `InitiateAuth` `USER_PASSWORD_AUTH`; `RespondToAuthChallenge` for `NEW_PASSWORD_REQUIRED` (form validates confirm + ≥8 chars); `InitiateAuth` `REFRESH_TOKEN_AUTH` on refresh or expired token; AccessToken sent to Flask. Pending challenge stays visible after a failed new-password submit.
- **Polling:** `src/utils/useVisiblePolling.ts` default 4000 ms (`VITE_POLL_INTERVAL_MS` override), pauses while `document.hidden`, polls promptly on visible, no overlapping requests, stops when no `AWAITING_UPLOAD`/`PROCESSING` recipes.
- **Uploads:** `src/features/upload/validation.ts` normalizes MIME (strip params, `audio/x-m4a`→`audio/mp4`, `audio/x-wav`→`audio/wav`, extension fallback only if MIME empty), enforces >0 and ≤ 26,214,400 bytes (25 MiB), accepted `audio/mpeg|audio/wav|audio/mp4|audio/webm`. `UploadPage` keeps the pending record on direct-upload failure, renews `upload-url` once on expiry, refetches/navigates on 412, and omits blank title.
- **Playback:** lazy `GET /recipes/{id}/audio` on owner request; demo blob URLs revoked on change/unmount; 4xx playback errors trigger detail reload; no timestamp seek UI.
- **Screens:** AppShell (banner, 3 tabs, user, sign out, skip link), My recipes (cards, notices, pending polling, error retry), Other recipes (newest published first, Your recipe/Read-only), Upload, Recipe detail (questions panel, editor, actions, share/print/delete, read-only mode).
- **Mock adapter:** `src/api/mockAdapter.ts` mirrors Backend A A2/A5 semantics; seeded owned recipes (`rec-halwa-needs-input`, `rec-chai-ready`, `rec-dal-finalised`) and public recipes (`rec-poha-public`, etc.). Exports `resetMockStore` for tests.
- **Removed unsupported controls:** no timestamp audio seek, no step insert/delete/reorder, no public retry; `src/utils/formatTimestamp.ts` deleted; editor only edits text of existing steps by ID.

Rules:
- Every backend call lives in `src/api/client.ts`, nowhere else.
- `src/components/` holds only UI used by two or more features. Everything else stays in its feature folder.
- Auth flows and sign-in screens live in `src/auth/`.
- Never render fabricated quantities, author names, `updatedAt`, or audio timestamps; never log or display tokens/signed URLs.
- Never send the API/demo token to S3; uploads use only backend `requiredHeaders`.

## Open

- **Live smoke test pending:** run against Backend A at `http://127.0.0.1:5000` (`VITE_DEMO=true`) or deployed API + real Cognito pool/client (`VITE_USE_MOCK=false`, `VITE_API_BASE_URL`, `VITE_COGNITO_CLIENT_ID`); not possible in this workspace.
- **Manual device check pending:** phone layout before demo.
- **Tests location:** `frontend/src/__tests__/` until edits outside `frontend/` (e.g. `tests/frontend/`) are allowed.
- **Signed playback URLs:** fetched on demand; no automatic renewal timer while an S3 URL expires.

## Log

### 2026-12-20 · Email registration and printable recipes
- Did: CognitoForm, signup, email codes, password reset, A4 print styles
- Exposes: requestAccount, Print / Save PDF
- Needs: Cognito self-registration and email verification
- Affects: existing Cognito app client, no Flask API changes
- Open: verify inbox delivery with a real mailbox

### 2026-12-20 · Recipe title search and sign-in guidance
- Did: shared RecipeSearch and useRecipeSearch for My recipes and Other recipes
- Exposes: title filter on loaded cards, clear button, result count and no-match state
- Needs: existing summary titles only, no extra API requests
- Affects: Cognito sign-in guidance for invite-only accounts and temporary passwords
- Open: none

### 2026-12-20 · Backend A full integration, tests, and docs
- Did: aligned `types/recipe.ts`, added `api/mappers.ts`, rewrote `api/client.ts` + `api/mockAdapter.ts` for Backend A envelopes/statuses/uploads/playback/polling; updated auth (demo buttons, Cognito REST challenge/refresh, sign-up gating) and all features; removed timestamp seek and step insert/delete/reorder; rewrote 8 test files (85 tests) and frontend docs (no secrets)
- Exposes: `getApiMode()`, `getAuthMode()`, `isSelfSignUpEnabled()`, `VersionConflictError`, `useVisiblePolling`, `getPlaybackSource`, `renewUploadUrl`, `uploadAudioToUrl`; env `VITE_DEMO`, `VITE_USE_MOCK`, `VITE_API_BASE_URL`, `VITE_COGNITO_REGION`, `VITE_COGNITO_CLIENT_ID`, `VITE_POLL_INTERVAL_MS`
- Needs: running Backend A (`http://127.0.0.1:5000` demo or deployed API + Cognito client config) for manual smoke
- Affects: docs (`frontend/README.md`, `TECHNICAL_DOCUMENTATION.md`, `TESTING_REPORT.md`, `IMPLEMENTATION_STATUS.md`, `.env.example`)
- Open: live browser smoke + phone/print manual pass; signed playback URLs not auto-renewed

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
