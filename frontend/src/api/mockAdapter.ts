// MOCK: In-memory mock data adapter used only while VITE_USE_MOCK !== 'false'
// and before context/api-contract.md & the live backend exist.
// Never treat mock data as a working backend integration.

import {
  ApiError,
  type AnswerQuestionRequest,
  type CreateRecipeRequest,
  type CreateRecipeResponse,
  type RecipeDetail,
  type RecipeSummary,
  type UpdateRecipeRequest,
} from '../types/recipe';

interface MockStoredRecipe {
  ownerId: string;
  detail: RecipeDetail;
  pollCount: number;
}

function createInitialMockRecipes(): MockStoredRecipe[] {
  return [
    {
      ownerId: 'demo-user',
      pollCount: 0,
      detail: {
        id: 'mock-dal-tadka',
        title: "Nani's Yellow Dal Tadka",
        createdAt: '2026-12-18T10:15:00Z',
        updatedAt: '2026-12-18T10:22:00Z',
        status: 'needs_review',
        isPublic: false,
        authorName: 'Demo Cook',
        isOwner: true,
        audioUrl: 'mock://audio/dal-tadka.m4a',
        ingredients: [
          { id: 'ing-1', name: 'Toor dal (split pigeon peas)', quantity: '1 cup' },
          { id: 'ing-2', name: 'Turmeric powder', quantity: '1/2 tsp' },
          { id: 'ing-3', name: 'Ghee', quantity: '2 tbsp', uncertain: true },
          { id: 'ing-4', name: 'Cumin seeds', quantity: '1 tsp' },
          { id: 'ing-5', name: 'Garlic cloves, sliced', quantity: '4 cloves' },
          { id: 'ing-6', name: 'Salt', quantity: 'to taste', uncertain: true },
        ],
        steps: [
          {
            id: 'step-1',
            order: 1,
            text: 'Rinse the toor dal twice and soak it briefly before adding to the pressure cooker with water and turmeric.',
            startSec: 4,
          },
          {
            id: 'step-2',
            order: 2,
            text: 'Pressure cook until soft and creamy, then gently mash with the back of a ladle.',
            startSec: 28,
            uncertain: true,
          },
          {
            id: 'step-3',
            order: 3,
            text: 'Heat ghee in a small tadka pan, splutter cumin seeds, then fry sliced garlic until golden.',
            startSec: 65,
          },
          {
            id: 'step-4',
            order: 4,
            text: 'Pour the hot tadka over the dal and cover immediately for two minutes so the aroma settles in.',
            startSec: 94,
          },
        ],
        notes: [
          {
            id: 'note-1',
            kind: 'warning',
            text: 'Do not let the garlic turn dark brown or the tadka will taste bitter.',
          },
          {
            id: 'note-2',
            kind: 'tip',
            text: 'Add a splash of warm water if the dal thickens while resting.',
          },
        ],
        questions: [
          {
            id: 'q-1',
            targetId: 'ing-3',
            targetType: 'ingredient',
            prompt: 'How much ghee was used for the tadka — was it 2 tbsp or 3 tbsp?',
            status: 'open',
          },
          {
            id: 'q-2',
            targetId: 'step-2',
            targetType: 'step',
            prompt: 'How many whistles did you cook the dal for on medium heat?',
            status: 'open',
          },
        ],
      },
    },
    {
      ownerId: 'demo-user',
      pollCount: 0,
      detail: {
        id: 'mock-masala-chai',
        title: 'Ginger Cardamom Masala Chai',
        createdAt: '2026-12-17T08:00:00Z',
        updatedAt: '2026-12-17T08:15:00Z',
        status: 'finalised',
        isPublic: true,
        authorName: 'Demo Cook',
        isOwner: true,
        audioUrl: 'mock://audio/masala-chai.mp3',
        ingredients: [
          { id: 'ing-c1', name: 'Water', quantity: '1 cup' },
          { id: 'ing-c2', name: 'Whole milk', quantity: '1 cup' },
          { id: 'ing-c3', name: 'Assam tea leaves', quantity: '2 tsp' },
          { id: 'ing-c4', name: 'Fresh ginger, crushed', quantity: '1 inch piece' },
          { id: 'ing-c5', name: 'Green cardamom pods', quantity: '2 pods' },
        ],
        steps: [
          {
            id: 'step-c1',
            order: 1,
            text: 'Boil water with crushed ginger and cardamom pods for 2 minutes.',
            startSec: 5,
          },
          {
            id: 'step-c2',
            order: 2,
            text: 'Add tea leaves and simmer until fragrant and amber-brown.',
            startSec: 22,
          },
          {
            id: 'step-c3',
            order: 3,
            text: 'Pour in milk, bring to a rolling boil twice, then strain into cups.',
            startSec: 47,
          },
        ],
        notes: [
          {
            id: 'note-c1',
            kind: 'tip',
            text: 'Crush the ginger right before boiling so the spice stays bright.',
          },
        ],
        questions: [],
      },
    },
    {
      ownerId: 'other-user-meera',
      pollCount: 0,
      detail: {
        id: 'mock-public-poha',
        title: 'Quick Kanda Poha',
        createdAt: '2026-12-19T07:30:00Z',
        updatedAt: '2026-12-19T07:45:00Z',
        status: 'finalised',
        isPublic: true,
        authorName: 'Meera Kulkarni',
        isOwner: false,
        ingredients: [
          { id: 'ing-p1', name: 'Thick flattened rice (poha)', quantity: '2 cups' },
          { id: 'ing-p2', name: 'Onion, finely chopped', quantity: '1 medium' },
          { id: 'ing-p3', name: 'Peanuts', quantity: '1/4 cup' },
          { id: 'ing-p4', name: 'Mustard seeds', quantity: '1 tsp' },
          { id: 'ing-p5', name: 'Curry leaves', quantity: '8-10 leaves' },
        ],
        steps: [
          {
            id: 'step-p1',
            order: 1,
            text: 'Rinse poha in a colander and let it drain until soft but not mushy.',
            startSec: 6,
          },
          {
            id: 'step-p2',
            order: 2,
            text: 'Roast peanuts in oil, set aside, then temper mustard seeds, curry leaves, and onions.',
            startSec: 34,
          },
          {
            id: 'step-p3',
            order: 3,
            text: 'Fold in the drained poha with turmeric and salt, cover briefly, and top with peanuts and lemon juice.',
            startSec: 70,
          },
        ],
        notes: [
          {
            id: 'note-p1',
            kind: 'tip',
            text: 'Finish with fresh coriander and grated coconut if you have them on hand.',
          },
        ],
        questions: [],
      },
    },
    {
      ownerId: 'other-user-arjun',
      pollCount: 0,
      detail: {
        id: 'mock-public-rasam',
        title: 'Pepper Tomato Rasam',
        createdAt: '2026-12-16T18:10:00Z',
        updatedAt: '2026-12-16T18:25:00Z',
        status: 'finalised',
        isPublic: true,
        authorName: 'Arjun Nair',
        isOwner: false,
        ingredients: [
          { id: 'ing-r1', name: 'Ripe tomatoes', quantity: '2 medium' },
          { id: 'ing-r2', name: 'Black peppercorns', quantity: '1 tsp' },
          { id: 'ing-r3', name: 'Tamarind water', quantity: '1/2 cup' },
          { id: 'ing-r4', name: 'Garlic cloves', quantity: '3 cloves' },
        ],
        steps: [
          {
            id: 'step-r1',
            order: 1,
            text: 'Coarsely crush pepper, cumin, and garlic together.',
            startSec: 8,
          },
          {
            id: 'step-r2',
            order: 2,
            text: 'Simmer mashed tomatoes with tamarind water and turmeric until the raw aroma fades.',
            startSec: 32,
          },
          {
            id: 'step-r3',
            order: 3,
            text: 'Turn off heat just as the rasam begins to froth and add ghee tadka.',
            startSec: 68,
          },
        ],
        notes: [
          {
            id: 'note-r1',
            kind: 'warning',
            text: 'Do not boil hard after it turns frothy or the aroma escapes.',
          },
        ],
        questions: [],
      },
    },
  ];
}

let store: MockStoredRecipe[] = createInitialMockRecipes();

/** Resets mock store state (useful in tests). */
export function resetMockStore(): void {
  store = createInitialMockRecipes();
}

function toSummary(detail: RecipeDetail): RecipeSummary {
  return {
    id: detail.id,
    title: detail.title,
    createdAt: detail.createdAt,
    updatedAt: detail.updatedAt,
    status: detail.status,
    isPublic: detail.isPublic,
    authorName: detail.authorName,
  };
}

function cloneDetail(entry: MockStoredRecipe, viewerId: string): RecipeDetail {
  const isOwner = entry.ownerId === viewerId;
  return {
    ...entry.detail,
    isOwner,
    // Enforce owner-only rule: never expose original recording to non-owners
    audioUrl: isOwner ? entry.detail.audioUrl : undefined,
    ingredients: entry.detail.ingredients.map((item) => ({ ...item })),
    steps: entry.detail.steps.map((step) => ({ ...step })),
    notes: entry.detail.notes.map((note) => ({ ...note })),
    questions: isOwner ? entry.detail.questions.map((q) => ({ ...q })) : [],
  };
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function mockListMyRecipes(viewerId: string): Promise<RecipeSummary[]> {
  await delay(120);
  // Advance any mock processing recipes after 2 polls so auto-refresh can be demonstrated
  for (const entry of store) {
    if (entry.ownerId === viewerId && entry.detail.status === 'processing') {
      entry.pollCount += 1;
      if (entry.pollCount >= 2) {
        entry.detail.status = 'needs_review';
        entry.detail.updatedAt = new Date().toISOString();
      }
    }
  }
  return store
    .filter((entry) => entry.ownerId === viewerId)
    .sort((a, b) => b.detail.createdAt.localeCompare(a.detail.createdAt))
    .map((entry) => toSummary(entry.detail));
}

export async function mockListPublicRecipes(): Promise<RecipeSummary[]> {
  await delay(120);
  return store
    .filter((entry) => entry.detail.isPublic)
    .sort((a, b) => b.detail.createdAt.localeCompare(a.detail.createdAt))
    .map((entry) => toSummary(entry.detail));
}

export async function mockGetRecipe(recipeId: string, viewerId: string): Promise<RecipeDetail> {
  await delay(100);
  const entry = store.find((item) => item.detail.id === recipeId);
  if (!entry) {
    throw new ApiError(404, 'NOT_FOUND', 'Recipe not found.');
  }
  const isOwner = entry.ownerId === viewerId;
  if (!isOwner && !entry.detail.isPublic) {
    throw new ApiError(403, 'FORBIDDEN', 'You do not have permission to view this recipe.');
  }
  return cloneDetail(entry, viewerId);
}

export async function mockCreateRecipeUpload(
  input: CreateRecipeRequest,
  viewerId: string,
  viewerName: string,
): Promise<CreateRecipeResponse> {
  await delay(120);
  const trimmedTitle = input.title.trim();
  if (!trimmedTitle) {
    throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe title is required.');
  }
  const now = new Date().toISOString();
  const recipeId = `mock-${Date.now()}`;
  const detail: RecipeDetail = {
    id: recipeId,
    title: trimmedTitle,
    createdAt: now,
    updatedAt: now,
    status: 'processing',
    isPublic: false,
    authorName: viewerName,
    isOwner: true,
    audioUrl: `mock://audio/${recipeId}-${input.fileName}`,
    ingredients: [
      { id: `${recipeId}-ing-1`, name: 'Ingredient (from recording)', quantity: 'about 1 cup', uncertain: true },
    ],
    steps: [
      {
        id: `${recipeId}-step-1`,
        order: 1,
        text: 'Mock draft generated from uploaded audio. Replace mockAdapter once backend is connected.',
        startSec: 0,
        uncertain: true,
      },
    ],
    notes: [],
    questions: [
      {
        id: `${recipeId}-q-1`,
        targetId: `${recipeId}-ing-1`,
        targetType: 'ingredient',
        prompt: 'What is the exact measurement for the main ingredient?',
        status: 'open',
      },
    ],
  };
  store.unshift({ ownerId: viewerId, detail, pollCount: 0 });
  return {
    recipeId,
    uploadUrl: `mock://upload/${recipeId}`,
    status: 'processing',
    recipe: toSummary(detail),
  };
}

export async function mockUploadAudioToUrl(
  onProgress?: (percent: number) => void,
): Promise<void> {
  const steps = [20, 45, 70, 90, 100];
  for (const percent of steps) {
    await delay(120);
    onProgress?.(percent);
  }
}

export async function mockAnswerQuestion(
  recipeId: string,
  payload: AnswerQuestionRequest,
  viewerId: string,
): Promise<RecipeDetail> {
  await delay(100);
  const entry = store.find((item) => item.detail.id === recipeId);
  if (!entry) {
    throw new ApiError(404, 'NOT_FOUND', 'Recipe not found.');
  }
  if (entry.ownerId !== viewerId) {
    throw new ApiError(403, 'FORBIDDEN', 'Only the recipe owner can answer questions.');
  }
  const question = entry.detail.questions.find((q) => q.id === payload.questionId);
  if (!question) {
    throw new ApiError(404, 'QUESTION_NOT_FOUND', 'Question not found.');
  }
  if (question.status !== 'open') {
    throw new ApiError(409, 'ALREADY_ANSWERED', 'This question has already been answered.');
  }

  if (payload.skipped) {
    question.status = 'skipped';
  } else {
    const trimmed = payload.answer?.trim() ?? '';
    if (!trimmed) {
      throw new ApiError(400, 'VALIDATION_ERROR', 'Please enter an answer or choose Not sure.');
    }
    question.status = 'answered';
    question.answer = trimmed;
  }

  // Clear uncertainty highlight on the targeted item
  if (question.targetType === 'ingredient') {
    const ing = entry.detail.ingredients.find((item) => item.id === question.targetId);
    if (ing) {
      ing.uncertain = false;
      if (question.answer) {
        ing.quantity = `${ing.quantity} (${question.answer})`;
      }
    }
  } else if (question.targetType === 'step') {
    const step = entry.detail.steps.find((item) => item.id === question.targetId);
    if (step) {
      step.uncertain = false;
      if (question.answer) {
        step.text = `${step.text} (${question.answer})`;
      }
    }
  } else if (question.targetType === 'note') {
    const note = entry.detail.notes.find((item) => item.id === question.targetId);
    if (note) {
      note.uncertain = false;
      if (question.answer) {
        note.text = `${note.text} (${question.answer})`;
      }
    }
  }

  entry.detail.updatedAt = new Date().toISOString();
  return cloneDetail(entry, viewerId);
}

export async function mockUpdateRecipe(
  recipeId: string,
  payload: UpdateRecipeRequest,
  viewerId: string,
): Promise<RecipeDetail> {
  await delay(100);
  const entry = store.find((item) => item.detail.id === recipeId);
  if (!entry) {
    throw new ApiError(404, 'NOT_FOUND', 'Recipe not found.');
  }
  if (entry.ownerId !== viewerId) {
    throw new ApiError(403, 'FORBIDDEN', 'Only the recipe owner can edit this recipe.');
  }

  if (payload.title !== undefined) {
    const trimmed = payload.title.trim();
    if (!trimmed) {
      throw new ApiError(400, 'VALIDATION_ERROR', 'Recipe title cannot be empty.');
    }
    entry.detail.title = trimmed;
  }
  if (payload.ingredients) {
    entry.detail.ingredients = payload.ingredients.map((item) => ({ ...item }));
  }
  if (payload.steps) {
    entry.detail.steps = payload.steps.map((step) => ({ ...step }));
  }
  if (payload.notes) {
    entry.detail.notes = payload.notes.map((note) => ({ ...note }));
  }
  if (payload.isPublic !== undefined) {
    entry.detail.isPublic = payload.isPublic;
  }
  if (payload.finalise) {
    entry.detail.status = 'finalised';
  }
  if (payload.retry) {
    entry.detail.status = 'processing';
    entry.detail.errorReason = undefined;
    entry.pollCount = 0;
  }

  entry.detail.updatedAt = new Date().toISOString();
  return cloneDetail(entry, viewerId);
}

export async function mockDeleteRecipe(recipeId: string, viewerId: string): Promise<void> {
  await delay(100);
  const index = store.findIndex((item) => item.detail.id === recipeId);
  if (index === -1) {
    throw new ApiError(404, 'NOT_FOUND', 'Recipe not found.');
  }
  if (store[index].ownerId !== viewerId) {
    throw new ApiError(403, 'FORBIDDEN', 'Only the recipe owner can delete this recipe.');
  }
  store.splice(index, 1);
}
