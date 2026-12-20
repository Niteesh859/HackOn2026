/**
 * In-memory mock of Backend A, shaped exactly like `backend/shared/recipes.py`
 * and `backend/functions/api/handler.py`.
 *
 * Active only while `VITE_USE_MOCK !== 'false'` and `VITE_DEMO !== 'true'`
 * (see `getApiMode` in `client.ts`). It mirrors A2/A5 rules so mock mode can
 * exercise the same UI states: statuses, versioning, templates, finalise and
 * visibility gating, owner-only questions/audio, and permanent deletion.
 */

import {
  ApiError,
  type AcceptedAudioContentType,
  type AnswerQuestionRequest,
  type CreateRecipeRequest,
  type RecipeDetail,
  type RecipeQuestion,
  type RecipeStatus,
  type RecipeStep,
  type RecipeSummary,
  type RecipeUpload,
  type UpdateRecipeRequest,
} from '../types/recipe';
import { ACCEPTED_AUDIO_CONTENT_TYPES, MAX_AUDIO_FILE_SIZE_BYTES } from '../types/recipe';

type MockRowStatus = RecipeStatus | 'DELETING';

interface MockRow {
  ownerId: string;
  recipeId: string;
  title: string;
  /** DELETING is hidden from every read, mirroring Backend A's delete tombstone. */
  status: MockRowStatus;
  visibility: 'private' | 'public';
  version: number;
  createdAt: string;
  publishedAt?: string;
  contentType: AcceptedAudioContentType;
  fileSize: number;
  ingredients?: string[];
  highlights?: string[];
  steps?: RecipeStep[];
  questions?: RecipeQuestion[];
  openQuestionCount: number;
  errorCode?: string;
  hasAudio: boolean;
  pollCount: number;
}

function fixtureQuestions(): RecipeQuestion[] {
  return [
    {
      questionId: 'ghee',
      stepId: 'roast',
      prompt: 'How much ghee did you use?',
      template: 'Cook the grated carrots with {answer} of ghee.',
      status: 'OPEN',
    },
  ];
}

function createInitialRows(): MockRow[] {
  return [
    {
      ownerId: 'demo-user',
      recipeId: 'rec-halwa-needs-input',
      title: 'Gajar ka halwa',
      status: 'NEEDS_INPUT',
      visibility: 'private',
      version: 4,
      createdAt: '2026-12-18T10:15:00Z',
      contentType: 'audio/mpeg',
      fileSize: 1024,
      ingredients: ['Grated carrots', 'Ghee', 'Milk'],
      highlights: ['Look for the water to evaporate before adding milk.'],
      steps: [
        { id: 'roast', text: 'Cook the grated carrots with a little ghee.', uncertain: true },
        {
          id: 'milk',
          text: 'When the carrots soften and the pan has no watery puddles, add milk.',
          uncertain: false,
        },
      ],
      questions: fixtureQuestions(),
      openQuestionCount: 1,
      hasAudio: true,
      pollCount: 0,
    },
    {
      ownerId: 'demo-user',
      recipeId: 'rec-chai-ready',
      title: 'Ginger Cardamom Masala Chai',
      status: 'READY',
      visibility: 'private',
      version: 5,
      createdAt: '2026-12-17T08:00:00Z',
      contentType: 'audio/mp4',
      fileSize: 2048,
      ingredients: ['Water', 'Whole milk', 'Assam tea leaves', 'Crushed ginger', 'Cardamom pods'],
      highlights: ['Crush the ginger right before boiling so the spice stays bright.'],
      steps: [
        { id: 'c1', text: 'Boil water with crushed ginger and cardamom pods for 2 minutes.', uncertain: false },
        { id: 'c2', text: 'Add tea leaves and simmer until fragrant and amber-brown.', uncertain: false },
        { id: 'c3', text: 'Pour in milk, bring to a rolling boil twice, then strain into cups.', uncertain: false },
      ],
      questions: [],
      openQuestionCount: 0,
      hasAudio: true,
      pollCount: 0,
    },
    {
      ownerId: 'demo-user',
      recipeId: 'rec-dal-finalised',
      title: "Nani's Yellow Dal Tadka",
      status: 'FINALISED',
      visibility: 'public',
      version: 7,
      createdAt: '2026-12-16T10:15:00Z',
      publishedAt: '2026-12-19T09:00:00Z',
      contentType: 'audio/mpeg',
      fileSize: 3072,
      ingredients: ['Toor dal', 'Turmeric powder', 'Ghee', 'Cumin seeds', 'Garlic cloves', 'Salt'],
      highlights: ['Do not let the garlic turn dark brown or the tadka will taste bitter.'],
      steps: [
        { id: 'step-1', text: 'Rinse the toor dal twice and soak it briefly.', uncertain: false },
        { id: 'step-2', text: 'Pressure cook until soft and creamy, then mash gently.', uncertain: false },
        { id: 'step-3', text: 'Heat ghee, splutter cumin seeds, and fry sliced garlic until golden.', uncertain: false },
      ],
      questions: [],
      openQuestionCount: 0,
      hasAudio: true,
      pollCount: 0,
    },
    {
      ownerId: 'other-user-meera',
      recipeId: 'rec-poha-public',
      title: 'Quick Kanda Poha',
      status: 'FINALISED',
      visibility: 'public',
      version: 3,
      createdAt: '2026-12-19T07:30:00Z',
      publishedAt: '2026-12-19T07:45:00Z',
      contentType: 'audio/webm',
      fileSize: 4096,
      ingredients: ['Thick flattened rice (poha)', 'Onion, finely chopped', 'Peanuts', 'Mustard seeds'],
      highlights: ['Finish with fresh coriander and grated coconut if you have them on hand.'],
      steps: [
        { id: 'p1', text: 'Rinse poha in a colander and let it drain until soft but not mushy.', uncertain: false },
        { id: 'p2', text: 'Roast peanuts in oil, set aside, then temper mustard seeds, curry leaves, and onions.', uncertain: false },
        { id: 'p3', text: 'Fold in the drained poha with turmeric and salt, then top with peanuts.', uncertain: false },
      ],
      questions: [],
      openQuestionCount: 0,
      hasAudio: true,
      pollCount: 0,
    },
    {
      ownerId: 'other-user-arjun',
      recipeId: 'rec-rasam-public',
      title: 'Pepper Tomato Rasam',
      status: 'FINALISED',
      visibility: 'public',
      version: 2,
      createdAt: '2026-12-16T18:10:00Z',
      publishedAt: '2026-12-16T18:25:00Z',
      contentType: 'audio/wav',
      fileSize: 5120,
      ingredients: ['Ripe tomatoes', 'Black peppercorns', 'Tamarind water', 'Garlic cloves'],
      highlights: ['Do not boil hard after it turns frothy or the aroma escapes.'],
      steps: [
        { id: 'r1', text: 'Coarsely crush pepper, cumin, and garlic together.', uncertain: false },
        { id: 'r2', text: 'Simmer mashed tomatoes with tamarind water and turmeric.', uncertain: false },
        { id: 'r3', text: 'Turn off heat just as the rasam begins to froth and add ghee tadka.', uncertain: false },
      ],
      questions: [],
      openQuestionCount: 0,
      hasAudio: true,
      pollCount: 0,
    },
  ];
}

let rows: MockRow[] = createInitialRows();

export function resetMockStore(): void {
  rows = createInitialRows();
}

function nowIso(): string {
  return new Date().toISOString();
}

function problem(code: string, status = 422): never {
  throw new ApiError(status, code, code);
}

function requireCondition(condition: unknown, code = 'INVALID_INPUT', status = 422): asserts condition {
  if (!condition) problem(code, status);
}

function findRow(recipeId: string): MockRow | undefined {
  return rows.find((row) => row.recipeId === recipeId);
}

function authorize(row: MockRow | undefined, viewerId: string, write = false): MockRow {
  requireCondition(row && row.status !== 'DELETING', 'RECIPE_NOT_FOUND', 404);
  if (row.ownerId !== viewerId) {
    requireCondition(row.visibility === 'public', 'RECIPE_NOT_FOUND', 404);
    requireCondition(!write, 'ACCESS_DENIED', 403);
  }
  return row;
}

function view(row: MockRow, viewerId: string, summary = false): RecipeDetail {
  const isOwner = row.ownerId === viewerId;
  const base: RecipeSummary = {
    recipeId: row.recipeId,
    title: row.title,
    status: row.status as RecipeStatus,
    visibility: row.visibility,
    version: row.version,
    createdAt: row.createdAt,
    ...(row.publishedAt ? { publishedAt: row.publishedAt } : {}),
    isOwner,
  };
  const detail: RecipeDetail = summary
    ? { ...base }
    : {
        ...base,
        ingredients: row.ingredients ? [...row.ingredients] : undefined,
        highlights: row.highlights ? [...row.highlights] : undefined,
        steps: row.steps ? row.steps.map((step) => ({ ...step })) : undefined,
      };
  if (isOwner) {
    detail.openQuestionCount = row.openQuestionCount;
    if (row.errorCode) detail.errorCode = row.errorCode;
    if (!summary) {
      detail.questions = row.questions ? row.questions.map((q) => ({ ...q })) : [];
    }
  }
  return detail;
}

/** Mirrors A4 finishing a job on later polls: PROCESSING becomes NEEDS_INPUT. */
function advanceProcessing(row: MockRow): void {
  if (row.status !== 'PROCESSING') return;
  row.pollCount += 1;
  if (row.pollCount < 2) return;
  row.status = 'NEEDS_INPUT';
  row.ingredients = ['Main ingredient', 'Ghee'];
  row.highlights = ['Wait for the water to evaporate before adding the next ingredient.'];
  row.steps = [
    { id: 's1', text: 'Heat the pan and add the main ingredient.', uncertain: true },
    { id: 's2', text: 'Cook until the raw aroma disappears.', uncertain: false },
  ];
  row.questions = [
    {
      questionId: 'q1',
      stepId: 's1',
      prompt: 'How much of the main ingredient did you use?',
      template: 'Heat the pan and add {answer} of the main ingredient.',
      status: 'OPEN',
    },
  ];
  row.openQuestionCount = 1;
}

function uploadView(row: MockRow, viewerId: string): RecipeUpload {
  return {
    ...view(row, viewerId, false),
    uploadMethod: 'PUT',
    uploadUrl: `mock://upload/${row.recipeId}`,
    requiredHeaders: { 'Content-Type': row.contentType },
  };
}

function requireVersion(row: MockRow, version: unknown): void {
  requireCondition(typeof version === 'number' && version === row.version, 'VERSION_CONFLICT', 409);
}

function readText(value: unknown, limit: number): string {
  requireCondition(typeof value === 'string');
  const trimmed = value.trim();
  requireCondition(trimmed.length > 0 && trimmed.length <= limit);
  return trimmed;
}

function readTextList(value: unknown): string[] {
  requireCondition(Array.isArray(value) && value.length <= 50);
  return value.map((entry) => readText(entry, 500));
}

export async function mockListMyRecipes(viewerId: string): Promise<RecipeSummary[]> {
  rows.filter((row) => row.ownerId === viewerId && row.status !== 'DELETING').forEach(advanceProcessing);
  return rows
    .filter((row) => row.ownerId === viewerId && row.status !== 'DELETING')
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
    .map((row) => view(row, viewerId, true) as RecipeSummary);
}

export async function mockListPublicRecipes(viewerId: string): Promise<RecipeSummary[]> {
  return rows
    .filter((row) => row.visibility === 'public' && row.status !== 'DELETING')
    .sort((a, b) => (b.publishedAt ?? b.createdAt).localeCompare(a.publishedAt ?? a.createdAt))
    .map((row) => view(row, viewerId, true) as RecipeSummary);
}

export async function mockGetRecipe(recipeId: string, viewerId: string): Promise<RecipeDetail> {
  const row = authorize(findRow(recipeId), viewerId, false);
  if (row.ownerId === viewerId) advanceProcessing(row);
  return view(row, viewerId, false);
}

export async function mockCreateRecipeUpload(
  input: CreateRecipeRequest,
  viewerId: string,
): Promise<RecipeUpload> {
  requireCondition(
    ACCEPTED_AUDIO_CONTENT_TYPES.includes(input.contentType as AcceptedAudioContentType),
    'INVALID_FILE_TYPE',
    415,
  );
  requireCondition(
    typeof input.fileSize === 'number' &&
      Number.isInteger(input.fileSize) &&
      input.fileSize > 0,
  );
  requireCondition(input.fileSize <= MAX_AUDIO_FILE_SIZE_BYTES, 'FILE_TOO_LARGE', 413);
  const title = input.title === undefined ? 'Untitled recipe' : readText(input.title, 120);

  const row: MockRow = {
    ownerId: viewerId,
    recipeId: `mock-${Date.now().toString(16)}-${rows.length}`,
    title,
    status: 'AWAITING_UPLOAD',
    visibility: 'private',
    version: 1,
    createdAt: nowIso(),
    contentType: input.contentType as AcceptedAudioContentType,
    fileSize: input.fileSize,
    openQuestionCount: 0,
    hasAudio: false,
    pollCount: 0,
  };
  rows.unshift(row);
  return uploadView(row, viewerId);
}

export async function mockRenewUploadUrl(recipeId: string, viewerId: string): Promise<RecipeUpload> {
  const row = authorize(findRow(recipeId), viewerId, true);
  requireCondition(row.status === 'AWAITING_UPLOAD', 'INVALID_STATE', 409);
  return uploadView(row, viewerId);
}

export async function mockUploadAudio(
  upload: RecipeUpload,
  file: File,
  viewerId: string,
  onProgress?: (percent: number) => void,
): Promise<void> {
  const row = authorize(findRow(upload.recipeId), viewerId, true);
  requireCondition(row.status === 'AWAITING_UPLOAD', 'INVALID_STATE', 409);
  requireCondition(file.size === row.fileSize, 'INVALID_UPLOAD');
  row.hasAudio = true;
  row.status = 'PROCESSING';
  row.pollCount = 0;
  for (const percent of [25, 50, 75, 100]) {
    onProgress?.(percent);
  }
}

export async function mockGetPlaybackUrl(recipeId: string, viewerId: string): Promise<string> {
  const row = authorize(findRow(recipeId), viewerId, true);
  requireCondition(row.status !== 'AWAITING_UPLOAD' && row.hasAudio, 'AUDIO_NOT_READY', 409);
  return `mock://audio/${row.recipeId}.${row.contentType.split('/')[1]}`;
}

export async function mockAnswerQuestion(
  recipeId: string,
  payload: AnswerQuestionRequest,
  viewerId: string,
): Promise<RecipeDetail> {
  const row = authorize(findRow(recipeId), viewerId, true);
  requireVersion(row, payload.version);
  const question = row.questions?.find((q) => q.questionId === payload.questionId);
  requireCondition(question, 'QUESTION_NOT_FOUND', 404);
  requireCondition(question.status === 'OPEN', 'QUESTION_ALREADY_RESOLVED', 409);
  requireCondition(row.status === 'NEEDS_INPUT', 'INVALID_STATE', 409);
  const step = row.steps?.find((s) => s.id === question.stepId);
  requireCondition(step, 'INVALID_STATE', 409);

  if (payload.action === 'skip') {
    requireCondition(
      payload.answer === undefined || payload.answer === null || typeof payload.answer === 'string',
    );
    question.status = 'SKIPPED';
    step.uncertain = true;
  } else {
    requireCondition(payload.action === 'answer');
    const value = readText(payload.answer, 160);
    question.status = 'ANSWERED';
    question.answer = value;
    step.text = question.template.replace('{answer}', value);
    step.uncertain = false;
  }

  row.openQuestionCount -= 1;
  if (row.openQuestionCount <= 0) {
    row.openQuestionCount = 0;
    row.status = 'READY';
  }
  row.version += 1;
  return view(row, viewerId, false);
}

export async function mockUpdateRecipe(
  recipeId: string,
  payload: UpdateRecipeRequest,
  viewerId: string,
): Promise<RecipeDetail> {
  const row = authorize(findRow(recipeId), viewerId, true);
  requireVersion(row, payload.version);

  const fields = new Set(
    Object.keys(payload).filter((key) => key !== 'version' && payload[key as keyof UpdateRecipeRequest] !== undefined),
  );

  if (fields.size === 1 && fields.has('visibility')) {
    requireCondition(row.status === 'FINALISED', 'INVALID_STATE', 409);
    requireCondition(payload.visibility === 'private' || payload.visibility === 'public');
    row.visibility = payload.visibility;
    if (payload.visibility === 'public') {
      row.publishedAt = row.publishedAt ?? nowIso();
    } else {
      delete row.publishedAt;
    }
  } else if (fields.size === 1 && fields.has('finalise') && payload.finalise === true) {
    requireCondition(row.status === 'READY', 'INVALID_STATE', 409);
    row.status = 'FINALISED';
  } else {
    requireCondition(row.status === 'READY' || row.status === 'FINALISED', 'INVALID_STATE', 409);
    requireCondition(
      fields.size > 0 &&
        [...fields].every((key) =>
          ['title', 'ingredients', 'highlights', 'steps'].includes(key),
        ),
      'INVALID_INPUT',
      422,
    );
    if (payload.title !== undefined) row.title = readText(payload.title, 120);
    if (payload.ingredients !== undefined) row.ingredients = readTextList(payload.ingredients);
    if (payload.highlights !== undefined) row.highlights = readTextList(payload.highlights);
    if (payload.steps !== undefined) {
      requireCondition(payload.steps && typeof payload.steps === 'object' && !Array.isArray(payload.steps));
      const ids = Object.keys(payload.steps);
      requireCondition(ids.length > 0 && ids.every((id) => row.steps?.some((s) => s.id === id)));
      for (const step of row.steps ?? []) {
        if (ids.includes(step.id)) {
          step.text = readText(payload.steps[step.id], 500);
        }
      }
    }
    row.status = 'READY';
    row.visibility = 'private';
    delete row.publishedAt;
  }

  row.version += 1;
  return view(row, viewerId, false);
}

export async function mockDeleteRecipe(recipeId: string, viewerId: string): Promise<void> {
  const row = authorize(findRow(recipeId), viewerId, true);
  row.status = 'DELETING';
  row.visibility = 'private';
  rows = rows.filter((item) => item !== row);
}
