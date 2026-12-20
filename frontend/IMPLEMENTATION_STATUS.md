# Andaaz Se Frontend — Implementation Status

**Last updated:** 2026-12-20 — Backend A integration complete on `feature/frontend-backend-integration` (frontend-only changes)  
**Scope:** Strictly inside `frontend/`

## Completed Integration Work

- **Backend A types + mapping layer**
  - `src/types/recipe.ts` matches the Backend A handoff contract: camelCase IDs/fields, six uppercase statuses, `private|public` visibility, version, `publishedAt`, owner-only `openQuestionCount`/`errorCode`/`questions`, string-list ingredients/highlights, `steps: { id, text, uncertain }[]`, question templates/status, request/response types, limits, `ApiError`, `VersionConflictError`.
  - `src/api/mappers.ts` validates responses, drops malformed optional content, and throws `ApiError(502, 'INVALID_RESPONSE')` for contract drift.
- **API client (`src/api/client.ts`)**
  - Three modes with precedence: `VITE_DEMO=true` (demo at `http://127.0.0.1:5000`) → `VITE_USE_MOCK=false` (AWS + Cognito) → default mock.
  - All endpoints implemented: `POST /recipes`, `POST /recipes/{id}/upload-url`, lists (`/recipes`, `/recipes/public`), `GET /recipes/{id}`, `POST /recipes/{id}/answers`, `PATCH /recipes/{id}`, `DELETE /recipes/{id}`, `GET /recipes/{id}/audio`, plus direct XHR `PUT` upload.
  - `{"data": ...}` success envelopes, `{"error":{"code":"..."}}` error mapping, empty 204 handling, optional `title`, 25 MiB and MIME normalization/validation, upload `requiredHeaders` only (no API token to S3), demo-token scoping to local demo URLs, upload URL renewal, 412 handling, `VERSION_CONFLICT` refetch, 401 refresh-and-retry-once handler, blob URL playback for demo raw bytes.
- **Auth (`src/auth/*`)**
  - Mock mode: local email/password + mock-only self sign-up.
  - Demo mode: `demo-a` / `demo-b` account buttons (no password, no sign-up).
  - Cognito mode: public REST `InitiateAuth` (`USER_PASSWORD_AUTH`), `NEW_PASSWORD_REQUIRED` challenge with confirm/≥8-char check, `REFRESH_TOKEN_AUTH`, `ensureFreshSession`, AccessToken as Bearer; hides self sign-up; default region `ap-south-1`.
  - `AuthContext` wires token/user providers and a 401 handler that refreshes and returns `true` for one retry or signs out on failure.
- **Feature screens**
  - `MyRecipesPage` / `PublicRecipesPage`: Backend A statuses, visibility pills, owner-only badges/error codes, published-date sorting, read-only route state, notices, error retry, visibility-aware polling that stops once idle.
  - `UploadPage` + `validation.ts`: optional title, MIME/size validation, progress, pending-record reuse on retry, URL renewal, 412 refetch/navigation.
  - `RecipeDetailPage`: lazy owner-only playback, polling while `AWAITING_UPLOAD`/`PROCESSING`, uncertain-step highlighting, status/error feedback, stale-detail reload on 4xx playback failure, blob revocation.
  - `QuestionsPanel`: answer/skip with `{version, questionId, action, answer?}`, live template preview, per-question validation/error retry, conflict reload.
  - `RecipeActions`: **Finalise** only on `READY` with `openQuestionCount === 0`; **Publish/Unpublish** only on `FINALISED`; **Edit** on `READY`/`FINALISED`; **Delete** with confirmation; **Share/Print**.
  - `RecipeEditor`: title, string ingredients/highlights add/remove, existing-step text edits keyed by step ID only; resets FINALISED recipes to private READY per backend (message shown); no step insert/delete/reorder.
  - Unsupported controls removed/hidden: timestamp audio seek, step insert/delete/reorder, public retry; unused `formatTimestamp.ts` removed.
- **Mock adapter** mirrors Backend A A2/A5 semantics (versioning, templates, skip uncertainty, gating, owner-only questions/audio, tombstones).
- **Styling** updated for the six Backend A status classes and new question template preview (print and focus rules preserved).
- **Tests & docs**
  - Rewrote/added 8 Vitest files (85 tests), final results: typecheck pass, 85/85 tests pass, production build passes.
  - Updated `frontend/.env.example`, `README.md`, `TECHNICAL_DOCUMENTATION.md`, `TESTING_REPORT.md`, `NOTES.md`, `IMPLEMENTATION_STATUS.md`; no secrets.

## Current Blockers (External / Manual)

- Live browser smoke against a running Backend A (`http://127.0.0.1:5000` demo or deployed HTTPS API) has not been executed in this environment.
- Real Cognito sign-in/challenge/refresh requires the owner's public client ID and region configuration; not available in this workspace.
- Manual phone layout and print-preview walkthrough still recommended before demo day.
- Frontend tests remain in `frontend/src/__tests__/` until repo rules allow edits under `tests/frontend/`.

## Known Bugs / Limitations

- No known functional bugs under the mocked/contract test suite.
- Demo playback raw bytes become a blob URL; AWS playback signed URLs are fetched on demand and are not auto-renewed while playing.
- `npm audit` previously reported 3 transitive dev-dependency vulnerabilities; not force-upgraded.
