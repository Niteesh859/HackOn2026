Status: draft

# Andaaz Se | Frontend integration guide

### Start here · React team

Run from the repo root in PowerShell. No AWS login needed for the demo.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend/requirements.txt
.\.venv\Scripts\python demo.py
```

Use these suggested settings in your private frontend environment. No secrets belong in Vite.

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:5000
VITE_DEMO=true
```

1. Open React on `http://localhost:5173`. In `src/api/client.ts`, send `Authorization: Bearer demo-a`. Try `GET /recipes` and expect `{"data":[]}`. Switch to `demo-b` for access tests.
2. `POST /recipes` with `{"contentType":"audio/mpeg","fileSize":3}`. PUT raw `abc` to `data.uploadUrl` with `data.requiredHeaders`. Add demo auth only for the local upload. Never send a token to S3.
3. `GET /recipes/{id}` until NEEDS_INPUT, READY or FAILED. Show cues and open questions. `POST /recipes/{id}/answers` with `{"version":4,"questionId":"ghee","action":"answer","answer":"2 tablespoons"}`. Use the latest version each time.
4. `PATCH /recipes/{id}` to finalise, then publish in a separate PATCH. `GET /recipes/public` lists published recipes. For editing, playback, link renewal and deletion expand below.

**AWS switch:** use the team's API URL and a Cognito access token. Obtain the Mumbai pool ID and public app client ID from the owner. Port 5052 is local to the backend machine. Shared HTTPS hosting is pending.

<details>
<summary>Full contract, examples and acceptance checks</summary>

**For the React + TypeScript team · Backend A · Mumbai development**

Start with the local fixture. One recording becomes one private recipe. The cook answers any gaps, reviews the result, finalises it and optionally publishes it. A public reader can see the instructions and uncertainty flags. Only the owner gets questions and recording access.

## 1. Connect the client

| Mode | Base URL | Authentication | What actually runs |
|---|---|---|---|
| Local demo | `http://127.0.0.1:5000` | Bearer `demo-a` or `demo-b` | Memory only. Reset on restart. Upload immediately returns the halwa fixture through the subsequent GET. |
| AWS development | `http://127.0.0.1:5052` | Cognito access token | Flask on the backend developer's machine, real Mumbai storage and Lambda, fixed sample agent. |
| Shared deployment | Pending | Cognito | Remote teammates need a reachable API host. Localhost points to the browser user's own machine. |

From the backend repository root on Windows, run the demo without any AWS account.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend/requirements.txt
.\.venv\Scripts\python demo.py
```

Open Vite at `http://localhost:5173`. Both Flask and S3 allow this exact origin. A different host, scheme or port requires coordinated CORS updates. Keep calls in `src/api/client.ts`, sign-in in `src/auth/`. Suggested frontend settings are `VITE_API_BASE_URL` and `VITE_DEMO`. These are client conventions, not existing server variables.

**Login.** For AWS, get the pool ID and SPA client ID from the project owner for `AndaazSeFrontendDev` in `ap-south-1`. The pool currently uses administrator-created email accounts. Handle temporary-password challenges before loading the app. Use the access token authorized for Cognito GetUser (scope `aws.cognito.signin.user.admin`). Keep tokens in the auth client. Never send the ID token, AWS keys, client secrets or an owner ID to Flask. Demo identities work only in demo mode.

## 2. Wire the screens

Use `Authorization: Bearer <accessToken>` on every Flask request. Set `Content-Type: application/json` for JSON bodies. Replace `{id}` with `data.recipeId`. Success uses `{"data": ...}` except raw local audio and 204 responses. Errors use `{"error":{"code":"..."}}`. Public routes also require login.

| Screen / action | Request | Input | Success |
|---|---|---|---|
| Upload | POST /recipes | File metadata | 201 · summary plus upload details |
| Renew pending upload | POST /recipes/{id}/upload-url | No body, owner | 200 · same ID, fresh upload details |
| My recipes | GET /recipes | None | 200 · own summaries, newest created first |
| Other recipes | GET /recipes/public | None | 200 · all public summaries, newest published first, may include own |
| Recipe page / poll | GET /recipes/{id} | None | 200 · detail appropriate to viewer |
| Playback | GET /recipes/{id}/audio | Owner only | 200 · demo bytes or AWS `data.audioUrl` |
| Clarify or skip | POST /recipes/{id}/answers | One question, action and latest version | 200 · updated detail |
| Edit, finalise or publish | PATCH /recipes/{id} | One operation and latest version | 200 · updated detail |
| Delete | DELETE /recipes/{id} | No body, owner | 204 · empty body, remove from UI |

The upload PUT is separate from these nine routes. The list APIs return arrays without pagination. An empty account receives `{"data":[]}`. An index may lag briefly after a write. Use the returned detail immediately and refresh the list.

## 3. Types to implement

```ts
type Status = "AWAITING_UPLOAD" | "PROCESSING" | "NEEDS_INPUT" |
              "READY" | "FINALISED" | "FAILED";
type Summary = {
  recipeId: string; title: string; status: Status;
  visibility: "private" | "public"; version: number;
  createdAt: string; publishedAt?: string; isOwner: boolean;
  openQuestionCount?: number; errorCode?: string;
};
type Question = {
  questionId: string; stepId: string; prompt: string; template: string;
  status: "OPEN" | "ANSWERED" | "SKIPPED"; answer?: string;
};
type Detail = Summary & {
  ingredients?: string[]; highlights?: string[];
  steps?: {id: string; text: string; uncertain: boolean}[];
  questions?: Question[];
};
type Upload = Summary & {
  uploadMethod: "PUT"; uploadUrl: string; requiredHeaders: Record<string,string>;
};
```

Timestamps are UTC ISO strings. Treat IDs as opaque. Summary cards omit recipe content. During processing the detail may also lack content. The owner gets `openQuestionCount` and any failure code. Nonowners never receive questions or private file locations. Use `isOwner` for UI controls. Render recipe text as plain text.

## 4. Implement upload and polling

1. POST the exact byte size, not duration. Accepted MIME values are `audio/mpeg`, `audio/wav`, `audio/mp4`, `audio/webm`. Strip codec parameters before creating the record. Use 1–26,214,400 bytes. Optional title is 1–120 trimmed characters. Optional `fileName` is accepted but not stored. The generated title replaces the initial title.
2. Save the returned ID before uploading. PUT raw bytes to the returned URL with the exact required headers. Do not use multipart or a JSON wrapper. Let the browser set Content-Length. Only the local demo PUT needs a demo token. AWS signs Content-Type, Content-Length and If-None-Match.
3. After S3 200 or demo 204, fetch detail. Poll every 3–5 seconds while pending, avoid concurrent polls and pause hidden tabs. Stop polling on any other status. Show a stalled-upload action if progress stops. Timeout recovery on a PROCESSING row runs after 16 minutes when the owner reads it.
4. On expired S3 URL, request renewal while AWAITING_UPLOAD and reuse the same bytes. On S3 412, refetch detail because the key already exists. Signed URLs last at most five minutes. Keep them out of logs. Avoid automatic retries of creation since it creates another record.

Example creation body for a three-byte fixture in local mode only. Type `abc` with no newline as the upload body.

```json
{"title":"Halwa","fileName":"demo.mp3","contentType":"audio/mpeg","fileSize":3}
```

Browser PUT helper for the returned `data` object. Use a separate fetch so the API token interceptor cannot attach credentials to S3.

```ts
async function putAudio(u: Upload, file: Blob, demoToken?: "demo-a" | "demo-b") {
  const url = new URL(u.uploadUrl);
  const headers = new Headers(u.requiredHeaders);
  if (demoToken) {
    if (url.origin !== "http://127.0.0.1:5000" ||
        !url.pathname.startsWith("/local/audio/")) throw new Error("Unexpected demo URL");
    headers.set("Authorization", "Bearer " + demoToken);
  }
  const response = await fetch(url, {method: "PUT", headers, body: file, credentials: "omit"});
  if (!response.ok) throw new Error("Upload HTTP " + response.status);
}
```

For playback fetch the owner endpoint. In demo mode convert its bytes to a Blob URL and revoke it on cleanup. In AWS mode give the signed URL to an audio element and request a new link when it expires. Use only synthetic media while the fixture agent is deployed.

## 5. Clarification, review and visibility

Every PATCH and answer must include the integer `version` from the latest response. Each successful write returns the next version. The following examples illustrate alternative operations. Replace numbers and IDs from the current detail.

| State | UI action | JSON body |
|---|---|---|
| NEEDS_INPUT | Answer one OPEN question | `{"version":4,"questionId":"ghee","action":"answer","answer":"2 tablespoons"}` |
| NEEDS_INPUT | Preserve ambiguity | `{"version":4,"questionId":"ghee","action":"skip"}` |
| READY or FINALISED | Edit existing step and title | `{"version":5,"title":"Family halwa","steps":{"milk":"Add milk slowly."}}` |
| READY or FINALISED | Replace full arrays | `{"version":5,"ingredients":["Carrots","Ghee"],"highlights":["Wait for the water to evaporate."]}` |
| READY | Finalise | `{"version":5,"finalise":true}` |
| FINALISED | Publish | `{"version":6,"visibility":"public"}` |
| FINALISED | Unpublish | `{"version":7,"visibility":"private"}` |

Answers allow 1–160 trimmed characters. A5 replaces the entire targeted step using its template. Skips leave uncertainty visible. The last resolution moves the recipe to READY. Questions cannot be reopened. Content edits return a finalised recipe to private READY. Steps are patched by existing ID only. No insert, reorder or delete operation exists. Array limits are 50 entries of up to 500 characters each. Step text edits allow 500 characters. Confirm owner deletion because all audio and recipe object versions are removed permanently.

## 6. Failures and acceptance

| HTTP / signal | Client response |
|---|---|
| 401 INVALID_TOKEN | Refresh or sign in again. |
| 403 ACCESS_DENIED / 404 RECIPE_NOT_FOUND | Disable forbidden actions. Private records are hidden from other users. |
| 409 VERSION_CONFLICT, INVALID_STATE, QUESTION_ALREADY_RESOLVED or AUDIO_NOT_READY | Reload detail and offer only currently valid actions. |
| 413 / 415 / 422 | Correct file size, MIME or fields. |
| 429 / 503 | Back off. Avoid duplicate creates. |
| 200 with FAILED | Show the owner's errorCode. Processing retry is operator-only. |

Acceptance run with two accounts: A creates, uploads and resolves a gap. B sees 404 before publication. A finalises and publishes. B reads steps without questions and receives 403 on playback, edit and delete. A edits to restore private visibility, then deletes the disposable entry. Repeat with skip and an expired link. Confirm the frontend works on a phone after configuring an accessible origin and API host.

</details>
