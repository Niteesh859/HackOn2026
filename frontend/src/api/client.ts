/**
 * Central API client — the ONLY module in frontend/ allowed to make backend HTTP
 * or direct storage upload requests.
 *
 * Modes (checked in this order):
 * - `VITE_DEMO=true`  → local demo Flask (`http://127.0.0.1:5000`), tokens demo-a/demo-b.
 * - `VITE_USE_MOCK=false` → AWS/Flask with `VITE_API_BASE_URL` + Cognito access token.
 * - otherwise → in-memory mock (`mockAdapter.ts`), the default with no env set.
 *
 * Backend A contract: success bodies are `{"data": ...}`, errors are
 * `{"error":{"code":"..."}}`, and delete returns 204 with an empty body.
 */

import {
  ApiError,
  ACCEPTED_AUDIO_CONTENT_TYPES,
  MAX_ANSWER_LENGTH,
  MAX_AUDIO_FILE_SIZE_BYTES,
  MAX_TITLE_LENGTH,
  VersionConflictError,
  type AcceptedAudioContentType,
  type AnswerQuestionRequest,
  type CreateRecipeRequest,
  type RecipeDetail,
  type RecipeSummary,
  type RecipeUpload,
  type UpdateRecipeRequest,
} from '../types/recipe';
import {
  mockAnswerQuestion,
  mockCreateRecipeUpload,
  mockDeleteRecipe,
  mockGetPlaybackUrl,
  mockGetRecipe,
  mockListMyRecipes,
  mockListPublicRecipes,
  mockRenewUploadUrl,
  mockUpdateRecipe,
  mockUploadAudio,
} from './mockAdapter';
import { toRecipeDetail, toRecipeSummary, toRecipeUpload } from './mappers';

export type ApiMode = 'mock' | 'demo' | 'aws';

export const DEMO_BASE_URL = 'http://127.0.0.1:5000';

type TokenProvider = () => Promise<string | null> | string | null;
type UserContextProvider = () => { id: string; name: string } | null;
/** Returns true when a 401 was recovered (token refreshed) and the call can retry. */
type UnauthorizedHandler = () => Promise<boolean> | boolean;

let tokenProvider: TokenProvider = () => null;
let userContextProvider: UserContextProvider = () => null;
let onUnauthorizedHandler: UnauthorizedHandler | null = null;

/** Registers how client.ts reads the current auth token (wired by AuthContext). */
export function setAccessTokenProvider(provider: TokenProvider): void {
  tokenProvider = provider;
}

/** Registers how mock mode reads the current signed-in user identity. */
export function setUserContextProvider(provider: UserContextProvider): void {
  userContextProvider = provider;
}

/** Registers the 401 handler. Returning true retries the request once. */
export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  onUnauthorizedHandler = handler;
}

export function getApiMode(): ApiMode {
  if (import.meta.env.VITE_DEMO === 'true') return 'demo';
  if (import.meta.env.VITE_USE_MOCK === 'false') return 'aws';
  return 'mock';
}

/** @deprecated Prefer `getApiMode() === 'mock'`. */
export function isMockMode(): boolean {
  return getApiMode() === 'mock';
}

export function isDemoMode(): boolean {
  return getApiMode() === 'demo';
}

function getApiBaseUrl(): string {
  const configured = (import.meta.env.VITE_API_BASE_URL ?? '').trim();
  const raw = getApiMode() === 'demo' && !configured ? DEMO_BASE_URL : configured;
  return raw.replace(/\/+$/, '');
}

function requireMockUser(): { id: string; name: string } {
  const user = userContextProvider();
  if (!user) {
    throw new ApiError(401, 'UNAUTHORIZED', 'Please sign in to continue.');
  }
  return user;
}

const ERROR_MESSAGES: Record<string, string> = {
  INVALID_TOKEN: 'Your session has expired. Please sign in again.',
  ACCESS_DENIED: 'You do not have permission to do that.',
  RECIPE_NOT_FOUND: 'This recipe was not found.',
  VERSION_CONFLICT: 'This recipe changed since you loaded it. Reloading the latest version.',
  INVALID_STATE: 'That action is not available for this recipe right now.',
  QUESTION_ALREADY_RESOLVED: 'That question has already been answered.',
  AUDIO_NOT_READY: 'The recording is not available yet.',
  FILE_TOO_LARGE: 'That file is too large. Maximum size is 25 MB.',
  INVALID_FILE_TYPE: 'That audio format is not supported.',
  INVALID_UPLOAD: 'The uploaded file did not match its declared type or size.',
  RATE_LIMITED: 'Too many requests. Please wait a moment and try again.',
  SERVICE_UNAVAILABLE: 'The service is temporarily unavailable. Please try again.',
  INVALID_INPUT: 'Please check the details and try again.',
  UNAUTHORIZED: 'Please sign in to continue.',
};

async function parseErrorResponse(response: Response): Promise<ApiError> {
  let code = `HTTP_${response.status}`;
  try {
    const body = (await response.json()) as {
      error?: string | { code?: string; message?: string };
      message?: string;
      code?: string;
    };
    if (typeof body.error === 'string') {
      code = body.code ?? code;
      return new ApiError(response.status, code, body.error);
    }
    if (body.error && typeof body.error === 'object') {
      code = body.error.code ?? code;
      return new ApiError(
        response.status,
        code,
        body.error.message ?? ERROR_MESSAGES[code] ?? `Request failed (${code}).`,
      );
    }
    if (body.code) {
      code = body.code;
      return new ApiError(
        response.status,
        code,
        body.message ?? ERROR_MESSAGES[code] ?? `Request failed (${code}).`,
      );
    }
    if (body.message) {
      return new ApiError(response.status, code, body.message);
    }
  } catch {
    // Response had no JSON body — keep the status-based fallback.
  }
  return new ApiError(
    response.status,
    code,
    ERROR_MESSAGES[code] ?? `Request failed (HTTP ${response.status}).`,
  );
}

async function authorizedFetch(
  path: string,
  init: RequestInit = {},
  allowRetry = true,
): Promise<Response> {
  const baseUrl = getApiBaseUrl();
  if (!baseUrl) {
    throw new ApiError(
      500,
      'CONFIG_ERROR',
      'VITE_API_BASE_URL is not configured. Set it, or use VITE_DEMO=true / VITE_USE_MOCK=true.',
    );
  }

  const token = await tokenProvider();
  if (!token) {
    const refreshed = await onUnauthorizedHandler?.();
    if (!refreshed) {
      throw new ApiError(401, 'UNAUTHORIZED', 'Your session has expired. Please sign in again.');
    }
  }
  const activeToken = token ?? (await tokenProvider());

  const headers = new Headers(init.headers);
  if (activeToken) {
    headers.set('Authorization', `Bearer ${activeToken}`);
  }
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  let response: Response;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...init,
      headers,
      credentials: 'omit',
    });
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', 'Network error. Check your connection and try again.');
  }

  if (response.status === 401 && allowRetry && onUnauthorizedHandler) {
    const refreshed = await onUnauthorizedHandler();
    if (refreshed) {
      return authorizedFetch(path, init, false);
    }
  }

  return response;
}

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authorizedFetch(path, init);

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  if (!text) {
    return undefined as T;
  }

  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    throw new ApiError(502, 'INVALID_RESPONSE', 'The server returned an invalid JSON response.');
  }

  if (body && typeof body === 'object' && 'data' in (body as Record<string, unknown>)) {
    return (body as Record<string, unknown>).data as T;
  }
  return body as T;
}

function toSummaryList(data: unknown): RecipeSummary[] {
  if (!Array.isArray(data)) {
    throw new ApiError(502, 'INVALID_RESPONSE', 'The recipe list response is not an array.');
  }
  return data.map(toRecipeSummary);
}

/**
 * GET /recipes — own summaries, newest created first.
 */
export async function listMyRecipes(): Promise<RecipeSummary[]> {
  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    return mockListMyRecipes(user.id);
  }
  return toSummaryList(await requestJson<unknown>('/recipes'));
}

/**
 * GET /recipes/public — published summaries, newest published first.
 * May include the viewer's own public recipes.
 */
export async function listPublicRecipes(): Promise<RecipeSummary[]> {
  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    return mockListPublicRecipes(user.id);
  }
  return toSummaryList(await requestJson<unknown>('/recipes/public'));
}

/**
 * GET /recipes/{id} — detail appropriate to the viewer.
 */
export async function getRecipe(recipeId: string): Promise<RecipeDetail> {
  if (!recipeId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID is required.');
  }
  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    return mockGetRecipe(recipeId, user.id);
  }
  return toRecipeDetail(await requestJson<unknown>(`/recipes/${encodeURIComponent(recipeId)}`));
}

/**
 * POST /recipes — create the record and receive the direct-PUT details.
 */
export async function createRecipeUpload(input: CreateRecipeRequest): Promise<RecipeUpload> {
  const title = input.title?.trim();
  if (title !== undefined && (title.length === 0 || title.length > MAX_TITLE_LENGTH)) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe title must be 1–120 characters.');
  }
  if (!ACCEPTED_AUDIO_CONTENT_TYPES.includes(input.contentType as AcceptedAudioContentType)) {
    throw new ApiError(415, 'INVALID_FILE_TYPE', 'Unsupported audio format.');
  }
  if (!Number.isInteger(input.fileSize) || input.fileSize <= 0) {
    throw new ApiError(422, 'INVALID_INPUT', 'Audio file size is required.');
  }
  if (input.fileSize > MAX_AUDIO_FILE_SIZE_BYTES) {
    throw new ApiError(413, 'FILE_TOO_LARGE', 'Audio files must be 25 MB or smaller.');
  }

  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    return mockCreateRecipeUpload({ ...input, title }, user.id);
  }

  const body: Record<string, unknown> = {
    contentType: input.contentType,
    fileSize: input.fileSize,
  };
  if (title) body.title = title;
  if (input.fileName) body.fileName = input.fileName;

  return toRecipeUpload(
    await requestJson<unknown>('/recipes', { method: 'POST', body: JSON.stringify(body) }),
  );
}

/**
 * POST /recipes/{id}/upload-url — renew an expired pending upload link.
 * Only valid while AWAITING_UPLOAD.
 */
export async function renewUploadUrl(recipeId: string): Promise<RecipeUpload> {
  if (!recipeId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID is required.');
  }
  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    return mockRenewUploadUrl(recipeId, user.id);
  }
  return toRecipeUpload(
    await requestJson<unknown>(`/recipes/${encodeURIComponent(recipeId)}/upload-url`, {
      method: 'POST',
    }),
  );
}

function assertUploadTarget(upload: RecipeUpload, demoToken?: string): URL {
  if (upload.uploadMethod !== 'PUT') {
    throw new ApiError(400, 'INVALID_UPLOAD_URL', 'The upload method must be PUT.');
  }
  let url: URL;
  try {
    url = new URL(upload.uploadUrl);
  } catch {
    throw new ApiError(400, 'INVALID_UPLOAD_URL', 'The upload URL is invalid.');
  }
  if (demoToken) {
    // Never send a token to S3: only the local demo PUT accepts one.
    if (url.origin !== DEMO_BASE_URL || !url.pathname.startsWith('/local/audio/')) {
      throw new ApiError(400, 'INVALID_UPLOAD_URL', 'Refusing to send demo credentials to storage.');
    }
  }
  return url;
}

/**
 * PUT raw bytes to the returned URL with exactly `requiredHeaders`.
 * The API Authorization header is never attached; only the local demo URL gets
 * the demo token. S3 signed requests must not be wrapped or re-signed.
 */
export async function uploadAudioToUrl(
  upload: RecipeUpload,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<void> {
  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    await mockUploadAudio(upload, file, user.id, onProgress);
    return;
  }

  let demoToken: string | undefined;
  if (getApiMode() === 'demo') {
    demoToken = (await tokenProvider()) ?? undefined;
    if (!demoToken) {
      throw new ApiError(401, 'UNAUTHORIZED', 'Please sign in to continue.');
    }
  }
  const url = assertUploadTarget(upload, demoToken);

  const headers = new Headers(upload.requiredHeaders);
  if (demoToken) headers.set('Authorization', `Bearer ${demoToken}`);

  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', url.toString());
    xhr.withCredentials = false;
    headers.forEach((value, key) => xhr.setRequestHeader(key, value));

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(100);
        resolve();
        return;
      }
      if (xhr.status === 412) {
        reject(
          new ApiError(
            412,
            'UPLOAD_ALREADY_EXISTS',
            'The recording already exists for this recipe. Reloading it.',
          ),
        );
        return;
      }
      if (xhr.status === 403 || xhr.status === 400) {
        reject(
          new ApiError(
            xhr.status,
            'UPLOAD_URL_EXPIRED',
            'The upload link has expired. Request a fresh link and try again.',
          ),
        );
        return;
      }
      if (xhr.status === 413) {
        reject(new ApiError(413, 'FILE_TOO_LARGE', 'Audio files must be 25 MB or smaller.'));
        return;
      }
      reject(new ApiError(xhr.status, 'UPLOAD_FAILED', 'Audio upload failed. Please try again.'));
    };

    xhr.onerror = () => {
      reject(
        new ApiError(0, 'NETWORK_ERROR', 'Upload interrupted. Check your connection and retry.'),
      );
    };

    xhr.onabort = () => {
      reject(new ApiError(0, 'UPLOAD_ABORTED', 'Upload was cancelled.'));
    };

    xhr.send(file);
  });
}

export interface PlaybackSource {
  kind: 'blob' | 'url';
  url: string;
}

/**
 * GET /recipes/{id}/audio — owner only.
 * Demo returns raw bytes (converted to a Blob URL); AWS returns
 * `{"data":{"audioUrl": "..."}}` for an audio element. Never send this token to S3.
 */
export async function getPlaybackSource(recipeId: string): Promise<PlaybackSource> {
  if (!recipeId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID is required.');
  }
  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    return { kind: 'url', url: await mockGetPlaybackUrl(recipeId, user.id) };
  }

  const response = await authorizedFetch(`/recipes/${encodeURIComponent(recipeId)}/audio`);
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  const contentType = response.headers.get('Content-Type') ?? '';
  if (contentType.includes('application/json')) {
    const body = (await response.json()) as { data?: { audioUrl?: unknown } };
    const audioUrl = body?.data?.audioUrl;
    if (typeof audioUrl !== 'string' || !audioUrl) {
      throw new ApiError(502, 'INVALID_RESPONSE', 'The playback response has no audio URL.');
    }
    return { kind: 'url', url: audioUrl };
  }

  const blob = await response.blob();
  if (typeof URL.createObjectURL !== 'function') {
    throw new ApiError(500, 'UNSUPPORTED_ENVIRONMENT', 'This browser cannot play the recording.');
  }
  return { kind: 'blob', url: URL.createObjectURL(blob) };
}

async function requestDetailWithRecovery(
  recipeId: string,
  path: string,
  init: RequestInit,
): Promise<RecipeDetail> {
  try {
    return toRecipeDetail(await requestJson<unknown>(path, init));
  } catch (err) {
    if (err instanceof ApiError && err.code === 'VERSION_CONFLICT') {
      let latest: RecipeDetail | null = null;
      try {
        latest = await getRecipe(recipeId);
      } catch {
        // Keep null; the UI will offer a manual reload.
      }
      throw new VersionConflictError(latest);
    }
    throw err;
  }
}

/**
 * POST /recipes/{id}/answers — one question, action and the latest version.
 */
export async function answerQuestion(
  recipeId: string,
  payload: AnswerQuestionRequest,
): Promise<RecipeDetail> {
  if (!recipeId.trim() || !payload.questionId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID and question ID are required.');
  }
  if (!Number.isInteger(payload.version)) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'A recipe version is required.');
  }
  if (payload.action !== 'answer' && payload.action !== 'skip') {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Choose an answer or skip.');
  }
  if (payload.action === 'answer') {
    const answer = (payload.answer ?? '').trim();
    if (!answer) {
      throw new ApiError(400, 'VALIDATION_ERROR', 'Please enter an answer or choose Not sure.');
    }
    if (answer.length > MAX_ANSWER_LENGTH) {
      throw new ApiError(400, 'VALIDATION_ERROR', 'Answers must be 160 characters or fewer.');
    }
  }

  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    try {
      return await mockAnswerQuestion(recipeId, payload, user.id);
    } catch (err) {
      if (err instanceof ApiError && err.code === 'VERSION_CONFLICT') {
        throw new VersionConflictError(await mockGetRecipe(recipeId, user.id));
      }
      throw err;
    }
  }

  return requestDetailWithRecovery(
    recipeId,
    `/recipes/${encodeURIComponent(recipeId)}/answers`,
    { method: 'POST', body: JSON.stringify(payload) },
  );
}

/**
 * PATCH /recipes/{id} — one operation (content edit, finalise, or visibility)
 * plus the latest version. Content edits return a finalised recipe to private READY.
 */
export async function updateRecipe(
  recipeId: string,
  payload: UpdateRecipeRequest,
): Promise<RecipeDetail> {
  if (!recipeId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID is required.');
  }
  if (!Number.isInteger(payload.version)) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'A recipe version is required.');
  }
  if (payload.title !== undefined) {
    const title = payload.title.trim();
    if (!title || title.length > MAX_TITLE_LENGTH) {
      throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe title must be 1–120 characters.');
    }
  }
  if (payload.visibility !== undefined && payload.visibility !== 'private' && payload.visibility !== 'public') {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Visibility must be private or public.');
  }

  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    try {
      return await mockUpdateRecipe(recipeId, payload, user.id);
    } catch (err) {
      if (err instanceof ApiError && err.code === 'VERSION_CONFLICT') {
        throw new VersionConflictError(await mockGetRecipe(recipeId, user.id));
      }
      throw err;
    }
  }

  return requestDetailWithRecovery(recipeId, `/recipes/${encodeURIComponent(recipeId)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

/**
 * DELETE /recipes/{id} — 204 empty body. Removes audio and recipe object versions.
 */
export async function deleteRecipe(recipeId: string): Promise<void> {
  if (!recipeId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID is required.');
  }
  if (getApiMode() === 'mock') {
    const user = requireMockUser();
    return mockDeleteRecipe(recipeId, user.id);
  }
  await requestJson<void>(`/recipes/${encodeURIComponent(recipeId)}`, { method: 'DELETE' });
}
