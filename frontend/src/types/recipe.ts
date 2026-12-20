// MOCK: Provisional recipe & API shapes derived from context/overview.md.
// Replace these once context/api-contract.md and context/recipe-schema.md exist.

export type RecipeStatus =
  | 'uploading'
  | 'processing'
  | 'needs_review'
  | 'finalised'
  | 'failed';

export function isProcessingStatus(status: RecipeStatus): boolean {
  return status === 'uploading' || status === 'processing';
}

export function isTerminalStatus(status: RecipeStatus): boolean {
  return status === 'finalised' || status === 'failed';
}

export interface Ingredient {
  id: string;
  name: string;
  quantity: string;
  uncertain?: boolean;
}

export interface RecipeStep {
  id: string;
  order: number;
  text: string;
  /** Start timestamp in the original audio recording, in seconds. */
  startSec?: number;
  uncertain?: boolean;
}

export interface RecipeNote {
  id: string;
  kind: 'tip' | 'warning' | 'note';
  text: string;
  uncertain?: boolean;
}

export type QuestionTargetType = 'ingredient' | 'step' | 'note';

export interface OpenQuestion {
  id: string;
  targetId: string;
  targetType: QuestionTargetType;
  prompt: string;
  status: 'open' | 'answered' | 'skipped';
  answer?: string;
}

export interface RecipeSummary {
  id: string;
  title: string;
  createdAt: string; // ISO-8601 timestamp
  updatedAt: string; // ISO-8601 timestamp
  status: RecipeStatus;
  isPublic: boolean;
  authorName: string;
}

export interface RecipeDetail extends RecipeSummary {
  isOwner: boolean;
  /** Owner-only playback link issued by the backend (never returned for other users). */
  audioUrl?: string;
  ingredients: Ingredient[];
  steps: RecipeStep[];
  notes: RecipeNote[];
  questions: OpenQuestion[];
  errorReason?: string;
}

// Provisional request/response DTOs matching the 7 endpoints in context/overview.md
export interface CreateRecipeRequest {
  title: string;
  fileName: string;
  contentType: string;
  sizeBytes?: number;
}

export interface CreateRecipeResponse {
  recipeId: string;
  uploadUrl: string;
  status: RecipeStatus;
  recipe?: RecipeSummary;
}

export interface ListRecipesResponse {
  recipes: RecipeSummary[];
}

export interface AnswerQuestionRequest {
  questionId: string;
  answer?: string;
  skipped?: boolean;
}

export interface UpdateRecipeRequest {
  title?: string;
  ingredients?: Ingredient[];
  steps?: RecipeStep[];
  notes?: RecipeNote[];
  isPublic?: boolean;
  finalise?: boolean;
  retry?: boolean;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}
