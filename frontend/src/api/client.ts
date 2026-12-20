/**
 * Central API client — the ONLY module in frontend/ allowed to make backend HTTP
 * or direct storage upload requests.
 *
 * MOCK guard:
 * While context/api-contract.md and the live backend API are unavailable,
 * VITE_USE_MOCK defaults to true and calls are routed to mockAdapter.ts.
 * Set VITE_USE_MOCK=false and VITE_API_BASE_URL=<api-url> to hit the real backend.
 */

import {
  ApiError,
  type AnswerQuestionRequest,
  type CreateRecipeRequest,
  type CreateRecipeResponse,
  type ListRecipesResponse,
  type RecipeDetail,
  type RecipeSummary,
  type UpdateRecipeRequest,
} from '../types/recipe';
import {
  mockAnswerQuestion,
  mockCreateRecipeUpload,
  mockDeleteRecipe,
  mockGetRecipe,
  mockListMyRecipes,
  mockListPublicRecipes,
  mockUpdateRecipe,
  mockUploadAudioToUrl,
} from './mockAdapter';

type TokenProvider = () => Promise<string | null> | string | null;
type UserContextProvider = () => { id: string; name: string } | null;
type UnauthorizedHandler = () => void;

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

/** Registers a callback invoked when the backend returns HTTP 401 (expired/invalid token). */
export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  onUnauthorizedHandler = handler;
}

/** Returns true when mock mode is active (default until VITE_USE_MOCK=false). */
export function isMockMode(): boolean {
  return import.meta.env.VITE_USE_MOCK !== 'false';
}

function getApiBaseUrl(): string {
  const raw = (import.meta.env.VITE_API_BASE_URL ?? '').trim();
  return raw.replace(/\/+$/, '');
}

function requireMockUser(): { id: string; name: string } {
  const user = userContextProvider();
  if (!user) {
    throw new ApiError(401, 'UNAUTHORIZED', 'Please sign in to continue.');
  }
  return user;
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  let code = `HTTP_${response.status}`;
  let message = response.statusText || 'Request failed.';
  try {
    const body = (await response.json()) as {
      error?: string | { code?: string; message?: string };
      message?: string;
      code?: string;
    };
    if (typeof body.error === 'string') {
      message = body.error;
    } else if (body.error && typeof body.error === 'object') {
      code = body.error.code ?? code;
      message = body.error.message ?? message;
    } else {
      code = body.code ?? code;
      message = body.message ?? message;
    }
  } catch {
    // Response had no JSON body — keep statusText fallback
  }
  return new ApiError(response.status, code, message);
}

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const baseUrl = getApiBaseUrl();
  if (!baseUrl) {
    throw new ApiError(
      500,
      'CONFIG_ERROR',
      'VITE_API_BASE_URL is not configured. Enable VITE_USE_MOCK=true or set the API URL.',
    );
  }

  const token = await tokenProvider();
  if (!token) {
    onUnauthorizedHandler?.();
    throw new ApiError(401, 'UNAUTHORIZED', 'Your session has expired. Please sign in again.');
  }

  const headers = new Headers(init.headers);
  headers.set('Authorization', `Bearer ${token}`);
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  let response: Response;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...init,
      headers,
    });
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', 'Network error. Check your connection and try again.');
  }

  if (response.status === 401) {
    onUnauthorizedHandler?.();
    throw await parseErrorResponse(response);
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

/**
 * List recipes owned by the signed-in user (GET /recipes).
 * Cases:
 * - Zero, one, or many recipes returned.
 * - Unauthenticated (401) triggers unauthorized handler.
 * - Network or server error throws ApiError.
 */
export async function listMyRecipes(): Promise<RecipeSummary[]> {
  if (isMockMode()) {
    // MOCK
    const user = requireMockUser();
    return mockListMyRecipes(user.id);
  }
  const data = await requestJson<ListRecipesResponse | RecipeSummary[]>('/recipes');
  return Array.isArray(data) ? data : data.recipes;
}

/**
 * List public recipes from all users, newest first (GET /recipes/public).
 * Cases:
 * - Zero, one, or many public recipes returned.
 * - Unauthenticated (401) triggers unauthorized handler.
 * - Network or server error throws ApiError.
 */
export async function listPublicRecipes(): Promise<RecipeSummary[]> {
  if (isMockMode()) {
    // MOCK
    requireMockUser();
    return mockListPublicRecipes();
  }
  const data = await requestJson<ListRecipesResponse | RecipeSummary[]>('/recipes/public');
  return Array.isArray(data) ? data : data.recipes;
}

/**
 * Fetch a single recipe with status and details (GET /recipes/{id}).
 * Cases:
 * - Owner viewing private/public recipe (audioUrl may be included).
 * - Non-owner viewing public recipe (read-only, no audioUrl).
 * - Non-owner viewing private recipe (403).
 * - Recipe not found (404) or missing id (400).
 * - Unauthenticated (401) or network failure.
 */
export async function getRecipe(recipeId: string): Promise<RecipeDetail> {
  if (!recipeId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID is required.');
  }
  if (isMockMode()) {
    // MOCK
    const user = requireMockUser();
    return mockGetRecipe(recipeId, user.id);
  }
  return requestJson<RecipeDetail>(`/recipes/${encodeURIComponent(recipeId)}`);
}

/**
 * Create a recipe record and request a direct upload URL (POST /recipes).
 * Cases:
 * - Valid title and audio metadata returns recipeId and uploadUrl.
 * - Empty title refused before calling the API (400).
 * - Unauthenticated (401), server error, or network failure.
 */
export async function createRecipeUpload(
  input: CreateRecipeRequest,
): Promise<CreateRecipeResponse> {
  if (!input.title.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Please enter a recipe title.');
  }
  if (!input.fileName.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Please choose an audio file.');
  }
  if (isMockMode()) {
    // MOCK
    const user = requireMockUser();
    return mockCreateRecipeUpload(input, user.id, user.name);
  }
  return requestJson<CreateRecipeResponse>('/recipes', {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

/**
 * Upload an audio file straight to storage using the presigned URL from POST /recipes.
 * Cases:
 * - Reports progress 0..100 via onProgress callback.
 * - Rejects with ApiError on HTTP error, network drop, or abort.
 * - Mock mode simulates progressive upload without touching the network.
 */
export async function uploadAudioToUrl(
  uploadUrl: string,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<void> {
  if (isMockMode() || uploadUrl.startsWith('mock://')) {
    // MOCK
    await mockUploadAudioToUrl(onProgress);
    return;
  }

  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', uploadUrl);
    if (file.type) {
      xhr.setRequestHeader('Content-Type', file.type);
    }

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(100);
        resolve();
      } else {
        reject(new ApiError(xhr.status, 'UPLOAD_FAILED', 'Audio upload failed. Please try again.'));
      }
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

/**
 * Submit an answer or skip ("Not sure") for an open question (POST /recipes/{id}/answers).
 * Cases:
 * - Valid typed answer updates recipe and clears highlight.
 * - Skipped ("Not sure") marks question skipped.
 * - Empty answer when not skipped refused (400).
 * - Already answered question refused (409).
 * - Non-owner (403), missing recipe/question (404), or unauthenticated (401).
 */
export async function answerQuestion(
  recipeId: string,
  payload: AnswerQuestionRequest,
): Promise<RecipeDetail> {
  if (!recipeId.trim() || !payload.questionId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID and question ID are required.');
  }
  if (!payload.skipped && !(payload.answer ?? '').trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Please enter an answer or choose Not sure.');
  }
  if (isMockMode()) {
    // MOCK
    const user = requireMockUser();
    return mockAnswerQuestion(recipeId, payload, user.id);
  }
  return requestJson<RecipeDetail>(`/recipes/${encodeURIComponent(recipeId)}/answers`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

/**
 * Update a recipe: manual edits, visibility toggle, finalise, or retry (PATCH /recipes/{id}).
 * Cases:
 * - Owner edits title/ingredients/steps/notes.
 * - Owner changes isPublic visibility.
 * - Owner finalises recipe.
 * - Non-owner (403), invalid empty title (400), not found (404), or unauthenticated (401).
 */
export async function updateRecipe(
  recipeId: string,
  payload: UpdateRecipeRequest,
): Promise<RecipeDetail> {
  if (!recipeId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID is required.');
  }
  if (payload.title !== undefined && !payload.title.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe title cannot be empty.');
  }
  if (isMockMode()) {
    // MOCK
    const user = requireMockUser();
    return mockUpdateRecipe(recipeId, payload, user.id);
  }
  return requestJson<RecipeDetail>(`/recipes/${encodeURIComponent(recipeId)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

/**
 * Delete a recipe (DELETE /recipes/{id}).
 * Cases:
 * - Owner deletes existing recipe.
 * - Non-owner refused (403), missing recipe (404), or unauthenticated (401).
 */
export async function deleteRecipe(recipeId: string): Promise<void> {
  if (!recipeId.trim()) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe ID is required.');
  }
  if (isMockMode()) {
    // MOCK
    const user = requireMockUser();
    return mockDeleteRecipe(recipeId, user.id);
  }
  await requestJson<void>(`/recipes/${encodeURIComponent(recipeId)}`, {
    method: 'DELETE',
  });
}
