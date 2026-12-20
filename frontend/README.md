# Andaaz Se — Frontend

React + TypeScript + Vite web app for **Andaaz Se**, turning cooking audio recordings into clear, step-by-step written recipes.

The frontend is integrated with **Backend A** (`backend/shared/recipes.py`, `backend/functions/api/handler.py`): camelCase recipe fields, uppercase statuses, `{"data": ...}` success envelopes, `{"error": {"code": "..."}}` errors, `204` delete responses, owner-only questions/audio, versioned PATCH, and direct-to-storage uploads.

## Prerequisites

- **Node.js** 20.x (built & tested on `v20.19.6`)
- **npm** 10.x (built & tested on `10.8.2`)

## Installation

```bash
cd frontend
npm install
```

## Modes

The mode is chosen in this order (see `getApiMode()` in `src/api/client.ts` and `getAuthMode()` in `src/auth/authClient.ts`):

| Mode | How to select | Auth | Backend |
|---|---|---|---|
| **Mock** (default) | No env, or `VITE_USE_MOCK` is anything other than `false`, and `VITE_DEMO` is not `true` | Local email/password + **Create an account** (mock session only, no server) | In-memory `src/api/mockAdapter.ts` mirroring Backend A rules (amber "Mock data mode" banner) |
| **Demo** | `VITE_DEMO=true` | Two buttons: **Continue as Demo Cook A** (`demo-a`) and **Continue as Demo Cook B** (`demo-b`); no password, no sign-up | Local Flask demo backend at `http://127.0.0.1:5000` (override with `VITE_API_BASE_URL`) |
| **AWS / Cognito** | `VITE_USE_MOCK=false` and `VITE_DEMO` is not `true` | Amazon Cognito with `VITE_COGNITO_CLIENT_ID` (region defaults to `ap-south-1`), AccessToken Bearer, refresh, `NEW_PASSWORD_REQUIRED`; email sign-up and password recovery | Deployed Backend A via `VITE_API_BASE_URL` |

## Environment Variables

Copy `.env.example` to `.env.local` for local overrides. Never commit `.env.local`, secrets, tokens, or private keys.

| Variable | Default | Purpose |
|---|---|---|
| `VITE_DEMO` | *(empty)* | `true` selects demo mode against the local Flask backend and shows the demo account buttons. |
| `VITE_USE_MOCK` | `true` | `false` selects AWS/Cognito mode. Any other value keeps mock mode (unless `VITE_DEMO=true`). |
| `VITE_API_BASE_URL` | *(empty)* | Backend base URL. Required for AWS mode; optional for demo mode (defaults to `http://127.0.0.1:5000`). |
| `VITE_COGNITO_REGION` | `ap-south-1` | Cognito region used to build `https://cognito-idp.<region>.amazonaws.com/`. |
| `VITE_COGNITO_CLIENT_ID` | *(empty)* | Public Cognito app client ID for sign-in, refresh, and new-password challenge calls. |
| `VITE_POLL_INTERVAL_MS` | `4000` | Polling interval (ms) while recipes are `AWAITING_UPLOAD` or `PROCESSING`. Polling pauses on hidden tabs. |

No AWS secret keys or private credentials belong in frontend env vars.

## Running Locally

```bash
cd frontend
npm run dev
```

Open the URL Vite prints (default `http://localhost:5173`).

### Default mock mode

- Sign in with any valid email (pre-filled with `demo@andaazse.app`) and any password of **6+ characters**, or use **Create an account**.
- Seeded sample data includes owned recipes in `NEEDS_INPUT`, `READY`, and `FINALISED` states plus public recipes from another cook under **Other recipes**.

### Local Backend A demo (`VITE_DEMO=true`)

1. Start Backend A's local Flask demo server on `http://127.0.0.1:5000`.
2. Set `VITE_DEMO=true` in `.env.local` and restart `npm run dev`.
3. Use **Demo Cook B** to check access against recipes owned by another account (private recipes from another owner appear as not found; public ones open read-only).
4. Uploads create a record with `POST /recipes`, PUT bytes straight to the returned URL, then poll `GET /recipes/{id}` every 4 seconds until the status leaves `AWAITING_UPLOAD`/`PROCESSING`.
5. Demo mode uses the demo token as `Authorization: Bearer demo-a` (or `demo-b`) for Flask requests and for the local upload URL (`/local/audio/...` on `http://127.0.0.1:5000`). The same token is **never** attached to S3 URLs.

### AWS / Cognito mode (`VITE_USE_MOCK=false`)

1. Set `VITE_API_BASE_URL`, `VITE_COGNITO_CLIENT_ID`, and optionally `VITE_COGNITO_REGION` in `.env.local` (or deployment config).
2. Choose **Create an account**, enter an email and password, verify the emailed code, then sign in. Use **Resend code** if needed or **Forgot password?** for recovery.
3. Invited users can still sign in with a temporary password. If Cognito returns `NEW_PASSWORD_REQUIRED`, the app asks for a new password (minimum 8 characters, entered twice) before continuing.
4. Access tokens are sent as `Authorization: Bearer <accessToken>`. A 401 triggers one refresh (`REFRESH_TOKEN_AUTH`) and one request retry; a failed refresh signs the user out.
5. Upload URLs are S3 presigned `PUT` URLs: send exactly the backend's `requiredHeaders` (`Content-Type`, `If-None-Match: *`), never the API token.

## Save a recipe

Open a recipe with steps, finish editing, then choose **Print / Save PDF**. Select **Save as PDF** and disable browser headers and footers. The A4 layout includes ingredients, steps, uncertainty flags and highlights. It omits the recording, account and questions.

## What the Screens Support

- **AppShell:** signed-out redirect, 3 tabs (**My recipes**, **Other recipes**, **Upload**), user name, sign out, mode banner, skip link, focus management.
- **My recipes / Other recipes:** Backend A statuses with badges, `Private`/`Public` visibility pill, owner-only open-question count and safe error code, dates from `createdAt` (no invented author names, quantities, `updatedAt`, or audio timestamps), newest published first on Other recipes, loading/empty/error+retry, background polling with a retryable error notice.
- **Upload:** optional title (≤ 120 chars), audio file validation (25 MiB max; MP3/M4A/MP4/WAV/WebM with alias normalization), XHR progress, pending-record reuse on direct-upload retry, `POST /recipes/{id}/upload-url` renewal when the upload link expires, refetch-and-open when the object already exists (412).
- **Recipe page:** owner-only lazy playback (`GET /recipes/{id}/audio`: JSON `audioUrl` on AWS, raw bytes → revoked blob URL on demo), uncertain-step `Needs check` markers, owner-only questions panel, gated actions. No unsupported timestamp seek, step reorder/insert/delete, or public retry controls.
- **Questions:** answer or **Not sure** (skip), live `{answer}` template preview, per-question validation (≤ 160 chars), error retry, and `VERSION_CONFLICT` handling that reloads the latest detail.
- **Actions:** **Finalise** only on `READY` with `openQuestionCount === 0`; **Publish/Unpublish** only on `FINALISED`; **Edit** on `READY`/`FINALISED` (saving content on a `FINALISED` recipe resets it to private `READY`); **Delete** with confirmation dialog; **Share** (Web Share → clipboard → manual copy fallback) and **Print**.
- **Editor:** title, string ingredient/highlight lists (add/remove), and text edits to existing steps by step `id` (no insert/delete/reorder).

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Starts the Vite dev server |
| `npm run typecheck` | Runs strict TypeScript checks (`tsc --noEmit`) |
| `npm test` | Runs the Vitest suite once |
| `npm run test:watch` | Runs Vitest in watch mode |
| `npm run build` | Type-checks and builds the production bundle into `frontend/dist/` |
| `npm run preview` | Serves the built `frontend/dist/` bundle locally |

## Verification

Latest local results and coverage notes are in `frontend/TESTING_REPORT.md`; architecture and API details are in `frontend/TECHNICAL_DOCUMENTATION.md`.

## Known Limitations

- No automated browser E2E suite or physical-phone walkthrough is included; run one manual pass on a phone before a demo.
- Demo audio playback returns raw bytes from `/recipes/{id}/audio`; S3 playback returns a signed URL at load time (reloading the recipe page requests a fresh link if it has expired).
- `GET /recipes/{id}/audio` is owner-only and lazily loaded on request; signed URLs and API tokens are never logged or rendered as text.
