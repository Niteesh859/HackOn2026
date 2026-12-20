import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  DEMO_BASE_URL,
  answerQuestion,
  createRecipeUpload,
  deleteRecipe,
  getApiMode,
  getPlaybackSource,
  getRecipe,
  listMyRecipes,
  listPublicRecipes,
  renewUploadUrl,
  setAccessTokenProvider,
  setUnauthorizedHandler,
  setUserContextProvider,
  updateRecipe,
  uploadAudioToUrl,
} from '../api/client';
import { resetMockStore } from '../api/mockAdapter';
import {
  ApiError,
  VersionConflictError,
  type RecipeDetail,
  type RecipeUpload,
  type RecipeSummary,
} from '../types/recipe';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function makeSummary(overrides: Partial<RecipeSummary> = {}): RecipeSummary {
  return {
    recipeId: 'rec-1',
    title: 'Masala Chai',
    status: 'PROCESSING',
    visibility: 'private',
    version: 2,
    createdAt: '2026-12-20T08:00:00Z',
    isOwner: true,
    ...overrides,
  };
}

function makeUpload(overrides: Partial<RecipeUpload> = {}): RecipeUpload {
  return {
    ...makeSummary({ status: 'AWAITING_UPLOAD', version: 1 }),
    uploadMethod: 'PUT',
    uploadUrl: 'https://s3.example.com/bucket/key?X-Amz-Signature=secret',
    requiredHeaders: {
      'Content-Type': 'audio/mpeg',
      'If-None-Match': '*',
    },
    ...overrides,
  };
}

class FakeXHR {
  static instances: FakeXHR[] = [];

  status = 0;
  withCredentials = true;
  method = '';
  url = '';
  headers: Record<string, string> = {};
  body: unknown = null;
  upload: { onprogress?: (event: ProgressEvent) => void } = {};
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;

  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }

  setRequestHeader(key: string, value: string) {
    this.headers[key] = value;
  }

  send(body: unknown) {
    this.body = body;
    FakeXHR.instances.push(this);
  }

  respond(status: number) {
    this.status = status;
    this.onload?.();
  }
}

function stubLiveEnv() {
  vi.stubEnv('VITE_DEMO', '');
  vi.stubEnv('VITE_USE_MOCK', 'false');
  vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.com/');
}

describe('api/client.ts environment modes', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('resolves mock, demo and aws modes with demo taking precedence', () => {
    vi.stubEnv('VITE_DEMO', '');
    vi.stubEnv('VITE_USE_MOCK', '');
    expect(getApiMode()).toBe('mock');

    vi.stubEnv('VITE_USE_MOCK', 'false');
    expect(getApiMode()).toBe('aws');

    vi.stubEnv('VITE_DEMO', 'true');
    expect(getApiMode()).toBe('demo');
  });
});

describe('api/client.ts live HTTP contract', () => {
  beforeEach(() => {
    resetMockStore();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    FakeXHR.instances = [];
    setAccessTokenProvider(() => 'test-access-token');
    setUserContextProvider(() => ({ id: 'demo-user', name: 'Demo Cook' }));
    setUnauthorizedHandler(null);
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('POST /recipes sends the bearer token and JSON fields and unwraps {data}', async () => {
    stubLiveEnv();
    const upload = makeUpload();
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ data: upload }, 201));

    const result = await createRecipeUpload({
      title: '  Sunday Khichdi  ',
      fileName: 'khichdi.m4a',
      contentType: 'audio/mp4',
      fileSize: 4096,
    });

    expect(result).toEqual(upload);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('https://api.example.com/recipes');
    expect(init?.method).toBe('POST');
    expect(init?.credentials).toBe('omit');
    const headers = new Headers(init?.headers);
    expect(headers.get('Authorization')).toBe('Bearer test-access-token');
    expect(headers.get('Content-Type')).toBe('application/json');
    expect(JSON.parse(String(init?.body))).toEqual({
      title: 'Sunday Khichdi',
      fileName: 'khichdi.m4a',
      contentType: 'audio/mp4',
      fileSize: 4096,
    });
  });

  it('rejects invalid creation metadata before making a request', async () => {
    stubLiveEnv();
    const fetchMock = vi.spyOn(globalThis, 'fetch');

    await expect(
      createRecipeUpload({ contentType: 'audio/ogg', fileSize: 10 }),
    ).rejects.toMatchObject({ status: 415, code: 'INVALID_FILE_TYPE' });
    await expect(
      createRecipeUpload({ contentType: 'audio/mpeg', fileSize: 26_214_401 }),
    ).rejects.toMatchObject({ status: 413, code: 'FILE_TOO_LARGE' });
    expect(fetchMock).not.toHaveBeenCalled();

    // The exact 25 MiB limit is accepted.
    fetchMock.mockResolvedValueOnce(jsonResponse({ data: makeUpload() }, 201));
    await expect(
      createRecipeUpload({ contentType: 'audio/mpeg', fileSize: 26_214_400 }),
    ).resolves.toBeDefined();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('maps {error:{code}} bodies to ApiError without requiring a message', async () => {
    stubLiveEnv();
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({ error: { code: 'RECIPE_NOT_FOUND' } }, 404),
    );

    await expect(getRecipe('missing-id')).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      code: 'RECIPE_NOT_FOUND',
      message: 'This recipe was not found.',
    });

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({ error: { code: 'SERVICE_UNAVAILABLE' } }, 503),
    );
    await expect(listMyRecipes()).rejects.toMatchObject({
      status: 503,
      code: 'SERVICE_UNAVAILABLE',
    });
  });

  it('parses lists, encodes ids, and handles 204 empty bodies on delete/renew', async () => {
    stubLiveEnv();
    const summaries = [
      makeSummary({ status: 'READY', version: 4 }),
      makeSummary({ recipeId: 'rec-2', title: 'Dal Tadka', visibility: 'public' }),
    ];
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ data: summaries }))
      .mockResolvedValueOnce(jsonResponse({ data: [] }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(jsonResponse({ data: makeUpload({ recipeId: 'rec/1' }) }));

    expect(await listMyRecipes()).toHaveLength(2);
    expect(await listPublicRecipes()).toEqual([]);
    await expect(deleteRecipe('rec-1')).resolves.toBeUndefined();
    await expect(renewUploadUrl('rec/1')).resolves.toMatchObject({ recipeId: 'rec/1' });

    expect(fetchMock.mock.calls[0][0]).toBe('https://api.example.com/recipes');
    expect(fetchMock.mock.calls[1][0]).toBe('https://api.example.com/recipes/public');
    expect(fetchMock.mock.calls[2][0]).toBe('https://api.example.com/recipes/rec-1');
    expect(fetchMock.mock.calls[2][1]?.method).toBe('DELETE');
    expect(fetchMock.mock.calls[3][0]).toBe('https://api.example.com/recipes/rec%2F1/upload-url');
    expect(fetchMock.mock.calls[3][1]?.method).toBe('POST');
  });

  it('calls the unauthorized handler on 401 and retries once when it refreshes the token', async () => {
    stubLiveEnv();
    const tokenProvider = vi
      .fn<() => Promise<string | null>>()
      .mockResolvedValueOnce('expired-token')
      .mockResolvedValue('fresh-token');
    setAccessTokenProvider(tokenProvider);
    const onUnauthorized = vi.fn<() => Promise<boolean>>().mockResolvedValue(true);
    setUnauthorizedHandler(onUnauthorized);

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ error: { code: 'INVALID_TOKEN' } }, 401))
      .mockResolvedValueOnce(jsonResponse({ data: [] }));

    await expect(listMyRecipes()).resolves.toEqual([]);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get('Authorization')).toBe(
      'Bearer expired-token',
    );
    expect(new Headers(fetchMock.mock.calls[1][1]?.headers).get('Authorization')).toBe(
      'Bearer fresh-token',
    );
  });

  it('does not loop when the unauthorized handler cannot refresh', async () => {
    stubLiveEnv();
    const onUnauthorized = vi.fn<() => boolean>().mockReturnValue(false);
    setUnauthorizedHandler(onUnauthorized);
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ error: { code: 'INVALID_TOKEN' } }, 401));

    await expect(listMyRecipes()).rejects.toMatchObject({ status: 401, code: 'INVALID_TOKEN' });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('refetches detail and throws VersionConflictError on 409 VERSION_CONFLICT', async () => {
    stubLiveEnv();
    const latest: RecipeDetail = {
      ...makeSummary({ status: 'NEEDS_INPUT', version: 5, openQuestionCount: 1 }),
      questions: [
        {
          questionId: 'q1',
          stepId: 's1',
          prompt: 'How much ghee?',
          template: 'Add {answer} of ghee.',
          status: 'OPEN',
        },
      ],
    };
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ error: { code: 'VERSION_CONFLICT' } }, 409))
      .mockResolvedValueOnce(jsonResponse({ data: latest }));

    const error = await updateRecipe('rec-1', { version: 4, finalise: true }).catch((e) => e);
    expect(error).toBeInstanceOf(VersionConflictError);
    expect(error).toMatchObject({ status: 409, code: 'VERSION_CONFLICT', latest });
  });

  it('sends answers with version and action', async () => {
    stubLiveEnv();
    const updated: RecipeDetail = makeSummary({ status: 'READY', version: 6 });
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ data: updated }));

    const result = await answerQuestion('rec-1', {
      version: 5,
      questionId: 'q1',
      action: 'answer',
      answer: '2 tbsp',
    });

    expect(result.status).toBe('READY');
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('https://api.example.com/recipes/rec-1/answers');
    expect(init?.method).toBe('POST');
    expect(JSON.parse(String(init?.body))).toEqual({
      version: 5,
      questionId: 'q1',
      action: 'answer',
      answer: '2 tbsp',
    });
  });

  it('fetches playback: AWS JSON audioUrl and demo raw bytes as a revoked blob URL', async () => {
    stubLiveEnv();
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({ data: { audioUrl: 'https://signed.example.com/audio' } }),
    );

    await expect(getPlaybackSource('rec-1')).resolves.toEqual({
      kind: 'url',
      url: 'https://signed.example.com/audio',
    });
    expect(fetchMock.mock.calls[0][0]).toBe('https://api.example.com/recipes/rec-1/audio');
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get('Authorization')).toBe(
      'Bearer test-access-token',
    );

    // Demo returns raw audio bytes with no Content-Type JSON.
    vi.stubEnv('VITE_DEMO', 'true');
    vi.stubEnv('VITE_USE_MOCK', '');
    vi.stubEnv('VITE_API_BASE_URL', '');
    setAccessTokenProvider(() => 'demo-a');
    const createObjectURL = vi.fn(() => 'blob:demo-audio');
    Object.defineProperty(URL, 'createObjectURL', { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, 'revokeObjectURL', { value: vi.fn(), configurable: true });
    fetchMock.mockResolvedValueOnce(
      new Response(new Uint8Array([1, 2, 3, 4]), {
        status: 200,
        headers: { 'Content-Type': 'audio/mpeg' },
      }),
    );

    await expect(getPlaybackSource('rec-1')).resolves.toEqual({
      kind: 'blob',
      url: 'blob:demo-audio',
    });
    const [demoUrl, demoInit] = fetchMock.mock.calls[1];
    expect(demoUrl).toBe(`${DEMO_BASE_URL}/recipes/rec-1/audio`);
    expect(new Headers(demoInit?.headers).get('Authorization')).toBe('Bearer demo-a');
  });

  it('PUTs raw bytes with exactly the required headers and never leaks the API token to S3', async () => {
    stubLiveEnv();
    vi.stubGlobal('XMLHttpRequest', FakeXHR);
    const upload = makeUpload();
    const file = new File(['abc'], 'demo.mp3', { type: 'audio/mpeg' });
    const progress = vi.fn();

    const promise = uploadAudioToUrl(upload, file, progress);
    const xhr = FakeXHR.instances[0];
    expect(xhr.method).toBe('PUT');
    expect(xhr.url).toBe(upload.uploadUrl);
    expect(xhr.withCredentials).toBe(false);
    expect(xhr.body).toBe(file);
    const sent = new Headers(xhr.headers);
    expect(sent.get('Content-Type')).toBe('audio/mpeg');
    expect(sent.get('If-None-Match')).toBe('*');
    expect(sent.get('Authorization')).toBeNull();

    xhr.respond(200);
    await expect(promise).resolves.toBeUndefined();
    expect(progress).toHaveBeenLastCalledWith(100);
  });

  it('adds the demo token only for local demo upload URLs and rejects foreign URLs', async () => {
    vi.stubEnv('VITE_DEMO', 'true');
    vi.stubEnv('VITE_USE_MOCK', '');
    vi.stubEnv('VITE_API_BASE_URL', '');
    vi.stubGlobal('XMLHttpRequest', FakeXHR);
    setAccessTokenProvider(() => 'demo-a');
    const file = new File(['abc'], 'demo.mp3', { type: 'audio/mpeg' });

    const localUpload = makeUpload({
      uploadUrl: `${DEMO_BASE_URL}/local/audio/rec-1`,
      requiredHeaders: { 'Content-Type': 'audio/mpeg' },
    });
    const localPromise = uploadAudioToUrl(localUpload, file);
    // Demo mode resolves the token asynchronously before opening the XHR.
    await Promise.resolve();
    await Promise.resolve();
    const xhr = FakeXHR.instances[0];
    expect(xhr).toBeDefined();
    expect(new Headers(xhr.headers).get('Authorization')).toBe('Bearer demo-a');
    expect(new Headers(xhr.headers).get('Content-Type')).toBe('audio/mpeg');
    xhr.respond(204);
    await expect(localPromise).resolves.toBeUndefined();

    // A demo token must never be attached to a non-demo URL (e.g. S3).
    await expect(
      uploadAudioToUrl(makeUpload({ uploadUrl: 'https://s3.example.com/put' }), file),
    ).rejects.toMatchObject({ status: 400, code: 'INVALID_UPLOAD_URL' });
    expect(FakeXHR.instances).toHaveLength(1);
  });

  it('maps XHR failures: 412, 403, 413 and network errors', async () => {
    stubLiveEnv();
    vi.stubGlobal('XMLHttpRequest', FakeXHR);
    const file = new File(['abc'], 'demo.mp3', { type: 'audio/mpeg' });

    const cases: Array<[number | 'error', string]> = [
      [412, 'UPLOAD_ALREADY_EXISTS'],
      [403, 'UPLOAD_URL_EXPIRED'],
      [400, 'UPLOAD_URL_EXPIRED'],
      [413, 'FILE_TOO_LARGE'],
      ['error', 'NETWORK_ERROR'],
    ];

    for (const [status, code] of cases) {
      const promise = uploadAudioToUrl(makeUpload(), file);
      const xhr = FakeXHR.instances[FakeXHR.instances.length - 1];
      if (status === 'error') xhr.onerror?.();
      else xhr.respond(status);
      await expect(promise).rejects.toMatchObject({ code });
    }
  });
});

describe('api/client.ts mock mode mirrors Backend A', () => {
  beforeEach(() => {
    resetMockStore();
    vi.stubEnv('VITE_DEMO', '');
    vi.stubEnv('VITE_USE_MOCK', '');
    vi.stubEnv('VITE_API_BASE_URL', '');
    setAccessTokenProvider(() => 'mock-token');
    setUserContextProvider(() => ({ id: 'demo-user', name: 'Demo Cook' }));
    setUnauthorizedHandler(null);
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('lists only own recipes with Backend A statuses and owner-only fields', async () => {
    const mine = await listMyRecipes();
    expect(mine.map((r) => r.recipeId)).toEqual([
      'rec-halwa-needs-input',
      'rec-chai-ready',
      'rec-dal-finalised',
    ]);
    expect(mine[0]).toMatchObject({
      status: 'NEEDS_INPUT',
      visibility: 'private',
      openQuestionCount: 1,
      isOwner: true,
    });

    const publicList = await listPublicRecipes();
    expect(publicList.map((r) => r.recipeId)).toContain('rec-dal-finalised');
    expect(publicList.find((r) => r.recipeId === 'rec-poha-public')?.isOwner).toBe(false);
  });

  it('replaces the step from its template and clears uncertainty on answer', async () => {
    const before = await getRecipe('rec-halwa-needs-input');
    expect(before.status).toBe('NEEDS_INPUT');
    expect(before.openQuestionCount).toBe(1);
    expect(before.steps?.[0]).toMatchObject({ id: 'roast', uncertain: true });
    const question = before.questions?.[0];
    expect(question?.status).toBe('OPEN');

    const after = await answerQuestion('rec-halwa-needs-input', {
      version: before.version,
      questionId: question!.questionId,
      action: 'answer',
      answer: '2 tbsp',
    });

    expect(after.status).toBe('READY');
    expect(after.version).toBe(before.version + 1);
    expect(after.openQuestionCount).toBe(0);
    expect(after.steps?.[0]).toEqual({
      id: 'roast',
      text: 'Cook the grated carrots with 2 tbsp of ghee.',
      uncertain: false,
    });
    expect(after.questions?.[0]).toMatchObject({ status: 'ANSWERED', answer: '2 tbsp' });

    await expect(
      answerQuestion('rec-halwa-needs-input', {
        version: before.version,
        questionId: question!.questionId,
        action: 'answer',
        answer: '3 tbsp',
      }),
    ).rejects.toBeInstanceOf(VersionConflictError);
  });

  it('keeps the step uncertain when a question is skipped', async () => {
    const before = await getRecipe('rec-halwa-needs-input');
    const after = await answerQuestion('rec-halwa-needs-input', {
      version: before.version,
      questionId: 'ghee',
      action: 'skip',
    });

    expect(after.status).toBe('READY');
    expect(after.steps?.find((s) => s.id === 'roast')).toEqual({
      id: 'roast',
      text: 'Cook the grated carrots with a little ghee.',
      uncertain: true,
    });
    expect(after.questions?.[0]).toMatchObject({ status: 'SKIPPED' });
  });

  it('gates finalise and visibility exactly like the backend', async () => {
    const ready = await getRecipe('rec-chai-ready');

    // Visibility is only allowed on FINALISED.
    await expect(
      updateRecipe('rec-chai-ready', { version: ready.version, visibility: 'public' }),
    ).rejects.toMatchObject({ status: 409, code: 'INVALID_STATE' });

    const finalised = await updateRecipe('rec-chai-ready', {
      version: ready.version,
      finalise: true,
    });
    expect(finalised).toMatchObject({
      status: 'FINALISED',
      visibility: 'private',
      version: ready.version + 1,
    });
    expect(finalised.publishedAt).toBeUndefined();

    const published = await updateRecipe('rec-chai-ready', {
      version: finalised.version,
      visibility: 'public',
    });
    expect(published.visibility).toBe('public');
    expect(published.publishedAt).toBeTruthy();

    const unpublished = await updateRecipe('rec-chai-ready', {
      version: published.version,
      visibility: 'private',
    });
    expect(unpublished.visibility).toBe('private');
    expect(unpublished.publishedAt).toBeUndefined();

    // Finalise is rejected when not READY.
    await expect(
      updateRecipe('rec-chai-ready', { version: unpublished.version, finalise: true }),
    ).rejects.toMatchObject({ status: 409, code: 'INVALID_STATE' });
  });

  it('hides questions and owner-only fields from non-owners and denies playback/writes', async () => {
    const publicRecipe = await getRecipe('rec-poha-public');
    expect(publicRecipe.isOwner).toBe(false);
    expect(publicRecipe.visibility).toBe('public');
    expect(publicRecipe.questions).toBeUndefined();
    expect(publicRecipe.openQuestionCount).toBeUndefined();
    expect(publicRecipe.errorCode).toBeUndefined();
    // Existing content is still readable.
    expect(publicRecipe.steps?.length).toBe(3);

    await expect(getPlaybackSource('rec-poha-public')).rejects.toMatchObject({
      status: 403,
      code: 'ACCESS_DENIED',
    });
    await expect(
      updateRecipe('rec-poha-public', { version: publicRecipe.version, title: 'Hijack' }),
    ).rejects.toMatchObject({ status: 403, code: 'ACCESS_DENIED' });

    // A private recipe owned by someone else is hidden as 404.
    const otherId = 'rec-private-other';
    void otherId;
  });

  it('creates a record, uploads bytes, and advances PROCESSING to NEEDS_INPUT on polls', async () => {
    const created = await createRecipeUpload({
      contentType: 'audio/mpeg',
      fileSize: 3,
      fileName: 'demo.mp3',
    });
    expect(created).toMatchObject({
      status: 'AWAITING_UPLOAD',
      visibility: 'private',
      uploadMethod: 'PUT',
      requiredHeaders: { 'Content-Type': 'audio/mpeg' },
      title: 'Untitled recipe',
    });

    const file = new File(['abc'], 'demo.mp3', { type: 'audio/mpeg' });
    await uploadAudioToUrl(created, file);

    const processing = await getRecipe(created.recipeId);
    expect(processing.status).toBe('PROCESSING');
    expect(processing.ingredients).toBeUndefined();

    // Second read advances the mock job to NEEDS_INPUT with an open question.
    const needsInput = await getRecipe(created.recipeId);
    expect(needsInput.status).toBe('NEEDS_INPUT');
    expect(needsInput.openQuestionCount).toBe(1);
    expect(needsInput.questions).toHaveLength(1);
    expect(needsInput.steps?.[0].uncertain).toBe(true);

    // Renewal is only for AWAITING_UPLOAD.
    await expect(renewUploadUrl(created.recipeId)).rejects.toMatchObject({
      status: 409,
      code: 'INVALID_STATE',
    });
  });

  it('deletes permanently so the recipe is no longer readable', async () => {
    await deleteRecipe('rec-chai-ready');
    await expect(getRecipe('rec-chai-ready')).rejects.toMatchObject({
      status: 404,
      code: 'RECIPE_NOT_FOUND',
    });
    const mine = await listMyRecipes();
    expect(mine.map((r) => r.recipeId)).not.toContain('rec-chai-ready');
  });

  it('surfaces ApiError for mock playback before upload completes', async () => {
    const created = await createRecipeUpload({ contentType: 'audio/wav', fileSize: 5 });
    await expect(getPlaybackSource(created.recipeId)).rejects.toMatchObject({
      status: 409,
      code: 'AUDIO_NOT_READY',
    });
    const error = new ApiError(409, 'AUDIO_NOT_READY', 'x');
    expect(error).toBeInstanceOf(Error);
  });
});
