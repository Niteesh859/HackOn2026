import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  answerQuestion,
  createRecipeUpload,
  getRecipe,
  listMyRecipes,
  setAccessTokenProvider,
  setUnauthorizedHandler,
  setUserContextProvider,
} from '../api/client';
import { resetMockStore } from '../api/mockAdapter';
import { ApiError } from '../types/recipe';

describe('api/client.ts', () => {
  beforeEach(() => {
    resetMockStore();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    setAccessTokenProvider(() => 'test-jwt-token');
    setUserContextProvider(() => ({ id: 'demo-user', name: 'Demo Cook' }));
    setUnauthorizedHandler(null);
  });

  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it('sends Authorization header and POST body when live mode is enabled', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'false');
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.com/');

    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          recipeId: 'rec-123',
          uploadUrl: 'https://s3.example.com/upload',
          status: 'processing',
        }),
        { status: 201, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    const result = await createRecipeUpload({
      title: 'Sunday Khichdi',
      fileName: 'khichdi.m4a',
      contentType: 'audio/mp4',
    });

    expect(result.recipeId).toBe('rec-123');
    expect(fetchMock).toHaveBeenCalledTimes(1);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('https://api.example.com/recipes');
    expect(init?.method).toBe('POST');
    const headers = new Headers(init?.headers);
    expect(headers.get('Authorization')).toBe('Bearer test-jwt-token');
    expect(headers.get('Content-Type')).toBe('application/json');
  });

  it('normalizes JSON error responses into ApiError', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'false');
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.com');

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({ code: 'NOT_FOUND', message: 'Recipe does not exist' }),
        { status: 404, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    await expect(getRecipe('missing-id')).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      code: 'NOT_FOUND',
      message: 'Recipe does not exist',
    });
  });

  it('triggers unauthorized handler on 401 reply', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'false');
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.com');
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Token expired' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    await expect(listMyRecipes()).rejects.toBeInstanceOf(ApiError);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it('hides audioUrl for public recipes owned by other users in mock mode', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'true');

    const publicRecipe = await getRecipe('mock-public-poha');
    expect(publicRecipe.isOwner).toBe(false);
    expect(publicRecipe.audioUrl).toBeUndefined();
    expect(publicRecipe.questions).toEqual([]);
  });

  it('rejects answering an already-answered question in mock mode', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'true');

    await answerQuestion('mock-dal-tadka', { questionId: 'q-1', answer: '3 tbsp' });
    await expect(
      answerQuestion('mock-dal-tadka', { questionId: 'q-1', answer: '4 tbsp' }),
    ).rejects.toMatchObject({
      status: 409,
      code: 'ALREADY_ANSWERED',
    });
  });
});
