# Andaaz Se Frontend — Technical Documentation

**Scope:** Strictly inside `frontend/`  
**Backend contract:** Backend A (`backend/shared/recipes.py`, `backend/functions/api/handler.py`, handoff contract at `context/api-contract.md` in the backend handoff branch)

## 1. Architecture Overview

The frontend is a client-side **React 19 + TypeScript + Vite** single-page application:

- **Routing:** `react-router-dom` v7 (`BrowserRouter`, `/login`, protected `/my-recipes`, `/other-recipes`, `/upload`, `/recipes/:id` via `RequireAuth`).
- **State:** React Context for authentication (`AuthContext`), local component state and hooks for screens. No external state library.
- **Data access:** `src/api/client.ts` is the only module that performs backend HTTP or direct upload requests. It supports three modes (`mock`, `demo`, `aws`), wraps Backend A envelopes, and delegates payload validation to `src/api/mappers.ts`.
- **Mock store:** `src/api/mockAdapter.ts` is an in-memory mirror of Backend A's A2/A5 rules (statuses, version increments, template substitution, skip retains uncertainty, finalise/visibility gating, owner-only questions/audio, permanent delete tombstones).
- **Styling:** Plain CSS with design tokens (`src/styles/tokens.css`, `src/styles/global.css`), mobile-first layout, focus-visible rings, skip-to-content link, `prefers-reduced-motion`, and `@media print` exclusions.

## 2. Modes

Mode precedence is identical in `getApiMode()` (`src/api/client.ts`) and `getAuthMode()` (`src/auth/authClient.ts`):

1. `VITE_DEMO === 'true'` → **demo**
2. `VITE_USE_MOCK === 'false'` → **aws** (API) / **cognito** (auth)
3. otherwise → **mock**

| Mode | API base | Credentials | Sign-up |
|---|---|---|---|
| mock | none (in-memory adapter) | Local mock session (`andaaz_se_mock_session`) | Local mock account tab only |
| demo | `http://127.0.0.1:5000` unless `VITE_API_BASE_URL` is set | `demo-a` or `demo-b` via buttons; no password | Hidden |
| aws | `VITE_API_BASE_URL` | Cognito `AccessToken` as Bearer; `REFRESH_TOKEN_AUTH` refresh; `NEW_PASSWORD_REQUIRED` challenge | Hidden (administrator-created pool accounts) |

`getAuthMode()` returns `'cognito'` whenever `VITE_USE_MOCK === 'false'` (and demo is off). A missing `VITE_COGNITO_CLIENT_ID` produces a clear auth error at sign-in/refresh time rather than silently falling back to local mock auth. `VITE_COGNITO_REGION` defaults to `ap-south-1`.

`isSelfSignUpEnabled()` is true only in `mock` mode.

## 3. Folder Structure

```text
frontend/
├── index.html
├── package.json
├── tsconfig.json / tsconfig.node.json
├── vite.config.ts                    # Vite + Vitest (jsdom, setup, timeouts)
├── .env.example
├── README.md
├── NOTES.md
├── TECHNICAL_DOCUMENTATION.md
├── TESTING_REPORT.md
├── IMPLEMENTATION_STATUS.md
└── src/
    ├── main.tsx
    ├── App.tsx                       # Route definitions
    ├── styles/
    │   ├── tokens.css                # Palette, typography, spacing, radii
    │   └── global.css                # Layout, cards, editor, dialog, status pills, print
    ├── types/
    │   ├── auth.ts                   # AuthUser, AuthSession, AuthMode, challenge types
    │   └── recipe.ts                 # Backend A contract types, limits, ApiError, VersionConflictError, gating helpers
    ├── utils/
    │   ├── formatDate.ts             # Locale-aware short date
    │   └── useVisiblePolling.ts      # Interval polling hook (visibility-aware, no overlap)
    ├── api/
    │   ├── client.ts                 # Single gateway: mode detection, endpoints, uploads, playback, errors
    │   ├── mappers.ts                # Wire → app mapping, malformed optional dropping, 502 INVALID_RESPONSE
    │   └── mockAdapter.ts            # In-memory Backend A mirror for mock mode
    ├── auth/
    │   ├── authClient.ts             # Mode detection + mock/demo/Cognito REST flows, session storage
    │   ├── AuthContext.tsx           # Session restore, token provider, 401 refresh handler
    │   ├── LoginPage.tsx             # Mock sign-in/sign-up, demo buttons, Cognito challenge form
    │   └── RequireAuth.tsx           # Protected route guard
    ├── components/
    │   ├── AppShell.tsx              # Skip link, mode banner, header, 3 tabs, <main>
    │   ├── Icons.tsx                 # Inline SVG icons
    │   ├── StateViews.tsx            # LoadingState, EmptyState, ErrorState
    │   └── StatusBadge.tsx           # Mapping of six Backend A statuses to labels
    ├── features/
    │   ├── my-recipes/MyRecipesPage.tsx
    │   ├── public-recipes/PublicRecipesPage.tsx
    │   ├── upload/validation.ts + UploadPage.tsx
    │   └── recipe/RecipeDetailPage.tsx, QuestionsPanel.tsx, RecipeActions.tsx, RecipeEditor.tsx
    └── __tests__/                    # Vitest + React Testing Library (8 test files + setup)
```

## 4. Backend A Wire Contract

### Envelopes and errors

- Success bodies: `{"data": ...}` (except `DELETE` and demo local upload `PUT`, which return `204` with an empty body; demo audio returns raw bytes).
- Errors: `{"error":{"code":"..."}}` with no required message. The client maps codes to friendly messages (`INVALID_TOKEN`, `ACCESS_DENIED`, `RECIPE_NOT_FOUND`, `VERSION_CONFLICT`, `INVALID_STATE`, `QUESTION_ALREADY_RESOLVED`, `QUESTION_NOT_FOUND`, `AUDIO_NOT_READY`, `FILE_TOO_LARGE`, `INVALID_FILE_TYPE`, `INVALID_UPLOAD`, `RATE_LIMITED`, `SERVICE_UNAVAILABLE`, `INVALID_INPUT`/`VALIDATION`). Unknown codes fall back to `Request failed (<code>).`
- `VERSION_CONFLICT` (409) on `PATCH /recipes/{id}` or `POST /recipes/{id}/answers` triggers a `GET /recipes/{id}` refetch and throws `VersionConflictError` carrying `latest: RecipeDetail | null`. Screens reload `latest` and display the conflict message.
- Malformed success payloads throw `ApiError(502, 'INVALID_RESPONSE', ...)` via `src/api/mappers.ts`; malformed optional detail fields are dropped rather than rendered as `undefined`.

### Types

- Statuses: `AWAITING_UPLOAD | PROCESSING | NEEDS_INPUT | READY | FINALISED | FAILED`.
- Summary: `recipeId`, `title`, `status`, `visibility` (`private|public`), `version`, `createdAt`, `publishedAt?` (only while public), `isOwner`, plus owner-only `openQuestionCount?` and `errorCode?`.
- Detail adds optional `ingredients?: string[]`, `highlights?: string[]`, `steps?: { id, text, uncertain }[]`, `questions?: RecipeQuestion[]` (owner-only).
- Question: `questionId`, `stepId`, `prompt`, `template` (one `{answer}` placeholder), `status: OPEN | ANSWERED | SKIPPED`, optional `answer`.
- The UI intentionally renders no author names, quantities, `updatedAt`, or audio timestamps because Backend A does not supply them.

### Endpoints used by `src/api/client.ts`

| Function | Request | Success data |
|---|---|---|
| `createRecipeUpload` | `POST /recipes` body `{ title?, fileName, contentType, fileSize }` | Upload summary + `uploadMethod: "PUT"`, `uploadUrl`, `requiredHeaders` |
| `renewUploadUrl` | `POST /recipes/{id}/upload-url` (no body, owner, `AWAITING_UPLOAD` only) | Fresh upload details for the same `recipeId` |
| `uploadAudioToUrl` | Direct `PUT` via `XMLHttpRequest` using only `requiredHeaders`; progress 0–100 | No response body used |
| `listMyRecipes` | `GET /recipes` | Own summaries (newest created first per backend) |
| `listPublicRecipes` | `GET /recipes/public` | Public summaries (sorted newest `publishedAt` first in UI) |
| `getRecipe` | `GET /recipes/{id}` | `RecipeDetail` |
| `answerQuestion` | `POST /recipes/{id}/answers` body `{ version, questionId, action: "answer"\|"skip", answer? }` | Updated `RecipeDetail` |
| `updateRecipe` | `PATCH /recipes/{id}` body `{ version, title?, ingredients?, highlights?, steps?: Record<stepId, text>, finalise?: true, visibility? }` | Updated `RecipeDetail` |
| `deleteRecipe` | `DELETE /recipes/{id}` (`204`) | none |
| `getPlaybackSource` | `GET /recipes/{id}/audio` (owner only) | AWS: `{ data: { audioUrl } }` → `{ kind: 'url', url }`; demo: raw bytes → `{ kind: 'blob', url: URL.createObjectURL(blob) }` |

### Upload handling

- Validation before any request: `contentType` in `audio/mpeg`, `audio/wav`, `audio/mp4`, `audio/webm`; `fileSize` is an integer `>= 1` and `<= 26_214_400` bytes (25 MiB); optional title trimmed and `<= 120` chars. Invalid input throws `ApiError` with `415 INVALID_FILE_TYPE` / `413 FILE_TOO_LARGE` / `422 VALIDATION`.
- `validation.ts` strips MIME parameters (`audio/webm;codecs=opus` → `audio/webm`), accepts common aliases (`audio/x-m4a`, `audio/x-wav`), and only falls back to file extension when the browser MIME is empty.
- Demo upload URLs must match the demo origin (`http://127.0.0.1:5000` or configured base) and path starting `/local/audio/`; a demo Bearer token is added only to such URLs. In AWS mode the `Authorization` header is never added to upload requests; only `requiredHeaders` (e.g. `Content-Type`, `If-None-Match: *`) are sent.
- XHR failures map locally: `412` → `UPLOAD_ALREADY_EXISTS`, `400`/`403` → `UPLOAD_URL_EXPIRED`, `413` → `FILE_TOO_LARGE`, network errors → `NETWORK_ERROR`. Screens act on these:
  - `UPLOAD_URL_EXPIRED`: call `renewUploadUrl(recipeId)` once and re-PUT the same pending record and file.
  - `UPLOAD_ALREADY_EXISTS`: refetch detail and navigate to the recipe instead of retrying.
  - Network failure: keep the pending recipe record and show **Retry upload**, which reuses it (no duplicate `POST /recipes`).
- `UploadPage` reads the returned `uploadUrl` verbatim; API route IDs are encoded with `encodeURIComponent`.

### Polling

`useVisiblePolling` (`src/utils/useVisiblePolling.ts`):

- Default interval `4000` ms; overridden by numeric `VITE_POLL_INTERVAL_MS` when valid.
- Uses `setTimeout` recursion (never overlaps an in-flight poll).
- Skips firing while `document.hidden`, and on `visibilitychange` to visible clears/reschedules promptly (`0` ms) and polls.
- Stops when disabled or unmounted. Used by `RecipeDetailPage` (owner detail while status is `AWAITING_UPLOAD`/`PROCESSING`) and `MyRecipesPage` (while any owned recipe is pending).

## 5. Module Responsibilities

| Module | Responsibility |
|---|---|
| `src/types/recipe.ts` | Exact contract types, limits (`MAX_AUDIO_FILE_SIZE_BYTES`, `MAX_TITLE_LENGTH`, `MAX_ANSWER_LENGTH`, `MAX_STEP_LENGTH`, `MAX_LIST_ENTRIES`, accepted MIME list), `ApiError`, `VersionConflictError`, gating helpers (`isPendingStatus`, `isTerminalStatus`, `isEditableStatus`, `canFinaliseRecipe`, `canChangeVisibility`, `canAnswerQuestions`). |
| `src/api/mappers.ts` | Validates mandatory summary fields, maps camelCase wire fields, filters malformed optional arrays/items, validates upload method/URL/headers, rejects unknown statuses with `502 INVALID_RESPONSE`. |
| `src/api/client.ts` | Mode detection, base URL resolution, token/user/401 provider hooks, authorized fetch with one refresh retry, all endpoints above, client-side validation, upload URL safety, XHR upload progress, playback source handling. |
| `src/auth/authClient.ts` | Session persistence per mode (`andaaz_se_mock_session`, `andaaz_se_demo_session`, `andaaz_se_cognito_session`), mock sign-in/sign-up, demo accounts, Cognito REST calls (`InitiateAuth` `USER_PASSWORD_AUTH`, `RespondToAuthChallenge` `NEW_PASSWORD_REQUIRED`, `InitiateAuth` `REFRESH_TOKEN_AUTH`), fresh-token check (`ensureFreshSession`). |
| `src/auth/AuthContext.tsx` | Restores stored session, registers token/user providers and 401 handler with the API client, exposes `signIn`, `signUp`, `signInDemo`, `completeNewPassword`, `cancelChallenge`, `signOut`, pending challenge state. On 401 it refreshes when possible and returns `true` so the client retries once; otherwise clears the session. Pending challenge stays visible on failed new-password submission. |
| `src/auth/LoginPage.tsx` | Redirects authenticated users; demo two-button screen; mock sign-in/sign-up tabs; Cognito email/password sign-in and `NEW_PASSWORD_REQUIRED` form (confirmation + ≥ 8 chars client check). Hides sign-up switch when disabled. |
| `src/components/AppShell.tsx` | Accessible shell: skip link, mode banners (mock amber / demo blue), brand, user name, **Sign out**, three nav links, `<main id="main-content">`. |
| `src/components/StatusBadge.tsx` | Six uppercase statuses → human labels (`Awaiting upload`, `Processing`, `Needs your answers`, `Ready to finalise`, `Finalised`, `Failed`). |
| `src/features/my-recipes/MyRecipesPage.tsx` | Own recipe cards: title, created date, status badge, visibility pill, open-question count, error code; pending-only polling with background error notice + retry; uploaded/deleted route-state notices; loading/empty/error states. Links pass `state: { readOnly: false }`. |
| `src/features/public-recipes/PublicRecipesPage.tsx` | Public recipe cards sorted by `publishedAt` newest first; published date; **Your recipe** vs **Read-only** pill; links to other owners' recipes pass `state: { readOnly: true }`. |
| `src/features/upload/validation.ts` | MIME normalization, alias handling, codec stripping, empty-MIME extension fallback, size/type/missing validation messages, `formatFileSize` for display. |
| `src/features/upload/UploadPage.tsx` | Optional title + file inputs, client validation, progress bar, pending-record reuse on retry, one-time upload URL renewal on `UPLOAD_URL_EXPIRED`, 412 refetch + navigate, reset, navigation to `/recipes/:id` with uploaded notice state. |
| `src/features/recipe/RecipeDetailPage.tsx` | Loads detail, status/error/uploaded feedback, owner-only polling while pending, lazy owner-only playback load (blob URL revoked on change/unmount; stale detail reload on 4xx playback errors), uncertain step highlighting, questions panel/editor/actions wiring, resets state on `:id` change, 404/error retry states. |
| `src/features/recipe/QuestionsPanel.tsx` | One card per `OPEN` question with prompt, live template preview, bounded input, **Save answer** / **Not sure** (`skip`), inline validation, per-question error retry, and `VERSION_CONFLICT` propagation. |
| `src/features/recipe/RecipeActions.tsx` | Owner-only actions with gating: **Edit** (`READY`/`FINALISED`), **Finalise** (`READY` + `openQuestionCount === 0`), **Publish/Unpublish** (`FINALISED`), **Delete** (confirmation dialog, Escape/Cancel focus). **Share** (navigator.share → clipboard → manual copy fallback) and **Print** for all viewers. Retryable action errors and stale-detail callback. |
| `src/features/recipe/RecipeEditor.tsx` | Edits title, string ingredient list (add/remove), string highlight list (add/remove), and `text` of existing steps keyed by `stepId` (no step insert/delete/reorder). Sends one `PATCH` with `version`; resets a `FINALISED` recipe to `READY` private (message shown). Validation for empty title/rows and backend limits; error retry and stale handling. |

## 6. Gating Rules in the UI

- **Finalise:** visible and enabled only when `status === 'READY'` and `openQuestionCount === 0` (and owner/not read-only). Sends `{ version, finalise: true }`.
- **Publish/Unpublish:** visible only when `status === 'FINALISED'`. Sends `{ version, visibility: 'public' | 'private' }` as its own patch.
- **Edit:** visible for owner on `READY` or `FINALISED`. Saving content on `FINALISED` sends no `finalise` or `visibility` fields; the backend resets the recipe to private `READY`, and the UI displays that message.
- **Read-only / non-owner:** hides questions, audio, Edit, Finalise, Publish/Unpublish, and Delete; keeps Share, Print and readable content.
- **Visibility pill:** `Private` / `Public` from backend `visibility`; no `isPublic` guessing.
- **Status feedback:** only messages derived from real responses and route state; no fabricated values.

## 7. Security & Privacy Notes

- No secrets, tokens, or private keys live in source or docs. Cognito client ID and API URL are public configuration via Vite env vars.
- API tokens are sent only to the configured API base (or demo Flask base). They are never attached to S3 presigned upload URLs; only the backend-issued `requiredHeaders` are used.
- `getPlaybackSource` hits an authenticated owner-only endpoint; demo blob URLs are revoked on change/unmount.
- Signed playback URLs and upload URLs are never rendered as visible text or logged by the app.

## 8. Testing

- Vitest 3.2.7 + React Testing Library 16 + jsdom 26, configured in `vite.config.ts` (`globals: true`, `setupFiles: src/__tests__/setup.ts`, `css: true`, generous async/test timeouts for slow CI machines).
- 8 test files, 85 tests covering mode precedence, mappers, HTTP contract/errors/retries, XHR upload mapping, auth flows (mock/demo/Cognito challenge/refresh/sign-out), validation, uploads, lists + polling, detail + lazy playback, questions, actions gating, editor, share/print/delete, read-only behavior.
- All network calls are mocked or served by `mockAdapter.ts`; no live backend, AWS, or LLM calls occur in tests.
