# Andaaz Se — Frontend

React + TypeScript + Vite web app for **Andaaz Se**, turning cooking audio recordings into clear, step-by-step written recipes.

> **Mock mode notice:** `context/api-contract.md`, `context/recipe-schema.md`, and `backend/shared/responses.py` do not exist in this repo yet. The frontend therefore defaults to `VITE_USE_MOCK=true` and routes API calls to `src/api/mockAdapter.ts` (clearly marked `// MOCK` and flagged by an amber banner in the UI). Do not treat mock mode as a live backend connection.

## Prerequisites

- **Node.js** 20.x (built & tested on `v20.19.6`)
- **npm** 10.x (built & tested on `10.8.2`)

## Installation

From the repository root:

```bash
cd frontend
npm install
```

## Environment Variables

Copy `.env.example` to `.env.local` if you want to override defaults. Never commit `.env.local`, secrets, API keys, or tokens.

| Variable | Default | Purpose |
|---|---|---|
| `VITE_USE_MOCK` | `true` | Keep `true` while backend contracts/API are unavailable. Set `false` to call the real API. |
| `VITE_API_BASE_URL` | *(empty)* | Base URL of the Flask/API Gateway backend (used when `VITE_USE_MOCK=false`). |
| `VITE_COGNITO_REGION` | *(empty)* | AWS region for Amazon Cognito (optional while mock auth is enabled). |
| `VITE_COGNITO_USER_POOL_ID` | *(empty)* | Cognito User Pool ID. |
| `VITE_COGNITO_CLIENT_ID` | *(empty)* | Cognito App Client ID. |
| `VITE_POLL_INTERVAL_MS` | `4000` | Polling interval (ms) for recipes in `uploading` or `processing` status. |

## Running Locally

```bash
cd frontend
npm run dev
```

Open the local URL shown by Vite (default `http://localhost:5173`).

In mock auth mode (when Cognito env vars are empty):
- Sign in with any valid email (pre-filled with `demo@andaazse.app`) and any password of **6+ characters**.
- You'll start with seeded sample recipes (`Nani's Yellow Dal Tadka` in `Needs review` with 2 open questions, `Ginger Cardamom Masala Chai` in `Finalised`, plus 2 read-only public recipes under **Other recipes**).

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Starts the Vite dev server |
| `npm run typecheck` | Runs strict TypeScript checks (`tsc --noEmit`) |
| `npm test` | Runs all Vitest unit and component tests once |
| `npm run test:watch` | Runs Vitest in watch mode |
| `npm run build` | Type-checks and builds production bundle into `frontend/dist/` |
| `npm run preview` | Serves the built `frontend/dist/` bundle locally |

## Switching to the Live Backend (Phase 8 Checklist)

1. Confirm `context/api-contract.md`, `context/recipe-schema.md`, and `backend/shared/responses.py` exist.
2. Reconcile any field/status/error shape differences in `src/types/recipe.ts` and `src/api/client.ts`.
3. Connect the Amazon Cognito SDK inside `src/auth/authClient.ts` only.
4. Set `VITE_USE_MOCK=false`, `VITE_API_BASE_URL`, and the `VITE_COGNITO_*` vars in `.env.local` (or deployment config).
5. Ensure S3 upload bucket CORS allows `PUT` from the frontend origin and S3 playback URLs are issued for owners only.
