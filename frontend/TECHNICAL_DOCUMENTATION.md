# Andaaz Se Frontend — Technical Documentation

**Scope:** Strictly inside `frontend/`  
**Source of truth:** `context/overview.md` (`Andaaz-Se-Overview.md` is not in the repository)

## 1. Architecture Overview

The frontend is a client-side **React 19 + TypeScript + Vite** single-page application using:
- **Routing:** `react-router-dom` v7 (`BrowserRouter`, protected routes via `RequireAuth`).
- **State management:** React Context for authentication (`AuthContext`) and local component state + hooks for screens. No external state library was added to keep the app approachable for beginners.
- **Data access:** One central service module (`src/api/client.ts`). No UI component calls `fetch` or `XMLHttpRequest` directly.
- **Mock guard:** `isMockMode()` returns `import.meta.env.VITE_USE_MOCK !== 'false'`. While backend contracts are missing, calls route to `src/api/mockAdapter.ts` (all provisional shapes and mock handlers carry `// MOCK` comments).
- **Styling:** Plain CSS with design tokens (`src/styles/tokens.css`, `src/styles/global.css`), mobile-first responsive grids, visible keyboard focus rings, skip-to-content link, and dedicated `@media print` rules.

## 2. Folder Structure

```text
frontend/
├── index.html
├── package.json
├── tsconfig.json
├── tsconfig.node.json
├── vite.config.ts
├── .env.example
├── README.md
├── IMPLEMENTATION_STATUS.md
├── TECHNICAL_DOCUMENTATION.md
├── TESTING_REPORT.md
├── NOTES.md
└── src/
    ├── main.tsx
    ├── App.tsx                       # Route definitions
    ├── styles/
    │   ├── tokens.css                # Palette, typography, spacing, radii, shadows
    │   └── global.css                # Base styles, layout, cards, editor, dialog, print
    ├── types/
    │   ├── auth.ts                   # AuthUser, AuthSession, SignInInput, SignUpInput
    │   └── recipe.ts                 # // MOCK provisional recipe & API DTO types + ApiError
    ├── utils/
    │   ├── formatDate.ts             # Locale-aware date formatting
    │   └── formatTimestamp.ts        # Seconds → M:SS / H:MM:SS
    ├── api/
    │   ├── client.ts                 # Single API boundary (7 endpoints + direct PUT upload)
    │   └── mockAdapter.ts            # // MOCK in-memory recipe store
    ├── auth/
    │   ├── authClient.ts             # Cognito-ready adapter (// MOCK localStorage session)
    │   ├── AuthContext.tsx           # Session state, wires token & 401 handler into client.ts
    │   ├── LoginPage.tsx             # Sign-in / Sign-up screen
    │   └── RequireAuth.tsx           # Protected route guard
    ├── components/                   # Shared UI used by 2+ features
    │   ├── AppShell.tsx              # Skip link, mock banner, top bar, 3 tabs, <main>
    │   ├── Icons.tsx                 # Minimal inline SVG icons
    │   ├── StateViews.tsx            # LoadingState, EmptyState, ErrorState (with retry)
    │   └── StatusBadge.tsx           # Recipe status pill
    ├── features/
    │   ├── my-recipes/               # MyRecipesPage (cards, auto-polling, notices)
    │   ├── public-recipes/           # PublicRecipesPage (newest first, read-only)
    │   ├── upload/                   # UploadPage + validation.ts (progress, retry reuses URL)
    │   └── recipe/                   # RecipeDetailPage, QuestionsPanel, RecipeActions, RecipeEditor
    └── __tests__/                    # Vitest + React Testing Library suite (7 files, 37 tests)
```

## 3. Component & Module Responsibilities

| File | Responsibility |
|---|---|
| `src/api/client.ts` | Single gateway for `POST /recipes`, `GET /recipes`, `GET /recipes/public`, `GET /recipes/{id}`, `POST /recipes/{id}/answers`, `PATCH /recipes/{id}`, `DELETE /recipes/{id}`, and direct-to-S3 `PUT` with progress (`XMLHttpRequest`). Injects `Authorization: Bearer <token>`, normalizes errors into `ApiError`, and triggers `onUnauthorizedHandler` on HTTP `401`. |
| `src/auth/authClient.ts` | Isolates session restore, sign-in, sign-up, and sign-out so Amazon Cognito can be plugged in without modifying any screen. |
| `src/auth/AuthContext.tsx` | Restores session on load, registers token/user providers & 401 expiry callback with `client.ts`, exposes `useAuth()`. |
| `src/components/AppShell.tsx` | Sticky header (app name, user name, Sign out), 3 navigation tabs (**My recipes**, **Other recipes**, **Upload**), mock banner when active, skip-to-main link. |
| `src/features/my-recipes/MyRecipesPage.tsx` | Loads owner recipes, shows title/date/`StatusBadge`/visibility, auto-polls while any recipe is `uploading` or `processing` (stops once idle or on unmount), renders upload/delete flash notices (reset on route key change), loading/empty CTA/error retry. |
| `src/features/public-recipes/PublicRecipesPage.tsx` | Loads public recipes, sorts defensively newest first by `createdAt`, shows title/author/date/`Read-only` pill, navigates with `state: { readOnly: true }`. |
| `src/features/upload/UploadPage.tsx` | Title + file validation (MIME + extension fallback, non-empty, ≤ 50 MB), accessible progress bar, `POST /recipes` then direct `PUT` to returned URL. Reuses issued `uploadUrl` on direct-upload retry to avoid duplicate records. |
| `src/features/recipe/RecipeDetailPage.tsx` | Displays title, date, status, ingredients, steps sorted by `order`, separate **Warnings** and **Notes & tips** sections, uncertainty highlights (`Needs check`), owner-only audio player + timestamp jump, processing auto-poll, 404/error retry. Resets edit/audio/feedback state when `:id` changes. |
| `src/features/recipe/QuestionsPanel.tsx` | Owner-only panel showing one card per open question with typed answer input + **Save answer**, **Not sure**, validation, per-question retry, highlight clearing on update, and **Finalise** (inline confirmation when questions remain). |
| `src/features/recipe/RecipeActions.tsx` | Action bar with owner-only **Edit**, **Make public/private**, **Delete** (confirmation modal with Escape & initial focus on **Cancel**), plus **Share** (Web Share → clipboard → manual copy fallback) and **Print** (`window.print()`). |
| `src/features/recipe/RecipeEditor.tsx` | Owner-only inline editor for title, ingredients, steps (with optional timestamps, auto-reordered), and notes/warnings (`tip` / `warning` / `note`), with validation, Cancel, and **Retry save**. |

## 4. API Integration Status (Phase 8 Audit)

Checked on `2026-12-20`:
- `context/api-contract.md`: **does not exist**
- `context/recipe-schema.md`: **does not exist**
- `backend/shared/responses.py`: **does not exist**

Provisional endpoints waiting on backend contracts (no payloads guessed as final):
- `POST /recipes` → `{ title, fileName, contentType, sizeBytes? }` → `{ recipeId, uploadUrl, status }`
- `GET /recipes` → `{ recipes: RecipeSummary[] }` (also tolerates raw array in live mode)
- `GET /recipes/public` → `{ recipes: RecipeSummary[] }` (also tolerates raw array in live mode)
- `GET /recipes/{id}` → `RecipeDetail` (owner-only `audioUrl`)
- `POST /recipes/{id}/answers` → `{ questionId, answer?, skipped? }` → `RecipeDetail`
- `PATCH /recipes/{id}` → partial edit / `{ isPublic }` / `{ finalise: true }` / `{ retry: true }` → `RecipeDetail`
- `DELETE /recipes/{id}` → `204 No Content` (or JSON ignored)

Env vars waiting on `infra/` outputs:
- `VITE_API_BASE_URL`
- `VITE_COGNITO_REGION`
- `VITE_COGNITO_USER_POOL_ID`
- `VITE_COGNITO_CLIENT_ID`

Status names currently provisional (`// MOCK`):
- `uploading | processing | needs_review | finalised | failed` (must be reconciled with `context/recipe-schema.md` / backend A4 state machine once written).

## 5. Key Decisions

- **Tests inside `frontend/src/__tests__/`:** Repo instructions restricted edits strictly to `frontend/`, so Vitest tests live inside `frontend/` rather than `tests/frontend/`. They can be moved or re-exported from `tests/frontend/` later when permitted.
- **No Cognito SDK installed yet:** Avoids adding heavy AWS dependencies before pool/client IDs and auth flow details exist.
- **Owner-only audio protection on client + mock server:** `RecipeDetailPage` requires `recipe.isOwner && !forcedReadOnly && recipe.audioUrl` before rendering `<audio>` or timestamp play buttons, and `mockAdapter.ts` strips `audioUrl` and `questions` for non-owners.
- **Safe default focus on delete modal:** Opening the delete confirmation modal focuses **Cancel** first and supports `Escape` to avoid accidental deletion.
