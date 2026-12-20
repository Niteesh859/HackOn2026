# Andaaz Se Frontend — Testing Report

**Date:** 2026-12-20  
**Environment:** Windows, Node.js `v20.19.6`, npm `10.8.2`, Vitest `3.2.7`, jsdom `26`, React Testing Library `16`  
**Network / AWS / LLM calls in tests:** None (100% mocked/offline)

## Automated Checks Executed

| Check | Command | Result |
|---|---|---|
| Type check | `npm run typecheck` (`tsc --noEmit`) | **PASS** — 0 errors |
| Unit & integration tests | `npm test` (`vitest run`) | **PASS** — **7/7 test files, 37/37 tests passed** in 23.47s |
| Production build | `npm run build` (`tsc --noEmit && vite build`) | **PASS** — built in 3.12s (`dist/index.html` 0.57 kB, CSS 23.12 kB, JS 321.35 kB) |
| Repo boundary check | `git status --short` | **PASS** — only files inside `frontend/` modified/added |

## Test Coverage by File

| Test File | Tests | What Is Verified |
|---|---|---|
| `src/__tests__/client.test.ts` | 5 | Live mode `Authorization: Bearer` header & `POST /recipes` body; JSON error normalization into `ApiError`; HTTP `401` triggers unauthorized handler; public recipes hide `audioUrl` & `questions`; double-answering a question returns `409 ALREADY_ANSWERED`. |
| `src/__tests__/authAndShell.test.tsx` | 2 | Signed-out redirect to `/login`; sign-in renders AppShell (3 tabs, user name, skip-to-main-content link, `<main id="main-content">`) and sign-out returns to `/login`. |
| `src/__tests__/recipesLists.test.tsx` | 7 | My Recipes cards (title, date, `StatusBadge`, link); empty state CTA to `/upload`; error + retry; auto-polling stops once processing completes; Other Recipes sorted newest first with author & read-only state; public empty state; public error + retry. |
| `src/__tests__/uploadPage.test.tsx` | 5 | Audio validation (missing, empty, unsupported format, > 50 MB); valid formats including `.m4a` without MIME type; inline form validation; `POST /recipes` + direct upload with progress bar + redirect showing `Processing`; direct-upload failure retry reuses issued `uploadUrl` without creating a duplicate recipe. |
| `src/__tests__/recipeDetail.test.tsx` | 6 | `formatTimestamp` (`M:SS` & `H:MM:SS`); owner view renders details, sorted steps, separate **Warnings** & **Notes & tips**, uncertainty highlights, owner-only `<audio>`, and timestamp jump (`currentTime` + `play()`); non-owner read-only hides `<audio>`, `audioUrl`, and Play buttons; 404 not-found view; error + retry; navigating between recipes resets edit mode (**Phase 9 regression test**). |
| `src/__tests__/questionsPanel.test.tsx` | 5 | Typed answer submission + highlight clearing; `"Not sure"` skip + highlight clearing; empty answer validation; error + retry; confirmation before early finalise; one-click finalise updating badge to `Finalised`; read-only mode hides panel & Finalise. |
| `src/__tests__/recipeActions.test.tsx` | 7 | Manual editing (validation, add ingredient, save); save error + **Retry save**; public/private visibility toggle; Share clipboard copy + manual copy fallback; Print calls `window.print()`; Delete dialog focuses **Cancel** & closes on `Escape` (**Phase 9 regression test**), confirms deletion & redirects to `/my-recipes` with notice; read-only hides Edit/visibility/Delete while keeping Share & Print. |

## Phase 9 Fixes & Regression Tests Added

1. **Delete dialog keyboard focus (`RecipeActions.tsx`):** Automatically focuses the safe **Cancel** button when opening the delete confirmation modal; verified alongside `Escape` dismissal in `recipeActions.test.tsx`.
2. **Stale edit/feedback state across recipe navigation (`RecipeDetailPage.tsx`):** Resets `isEditing`, `activeStepId`, `lastSeekLabel`, `audioPlaybackError`, and `statusFeedback` whenever `:id` changes; verified with a regression test in `recipeDetail.test.tsx`.
3. **Skip-to-main-content landmark (`AppShell.tsx` & `global.css`):** Added keyboard-focusable skip link and `<main id="main-content" tabIndex={-1}>`; verified in `authAndShell.test.tsx`.
4. **Flash banner reset (`MyRecipesPage.tsx`):** Resets `dismissedNotice` when `location.key` changes so consecutive upload/delete notices always display.
5. **Print polish (`global.css`):** Added `.skip-link`, `.dialog-backdrop`, `.polling-indicator`, and `.inline-error` to `@media print` exclusions.

## Known Limitations

- **No live backend / Cognito tests yet:** All tests run offline against fakes or `mockAdapter.ts` because `context/api-contract.md`, `context/recipe-schema.md`, API URL, and Cognito IDs do not exist yet.
- **No browser E2E or real-phone test run in this session:** Layout responsiveness and print preview should be clicked through once on a physical phone and desktop browser before the hackathon demo.
- **Mock audio preview:** `mock://` recording URLs intentionally omit the `<audio src>` attribute to avoid browser decode errors; real audio playback works once S3 playback URLs are connected.
- **`npm audit` notice from Phase 2 install:** `npm install` reported 3 vulnerabilities (1 moderate, 2 critical) inside transitive dev dependencies; left untouched rather than running `npm audit fix --force` blindly.
