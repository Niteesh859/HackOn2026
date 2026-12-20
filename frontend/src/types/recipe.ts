/**
 * Recipe and API types matching Backend A's contract exactly.
 *
 * Source of truth: `origin/feature/backend-a-handoff:context/api-contract.md`
 * and `backend/shared/recipes.py` (`create`, `authorize`, `view`, `answer`, `edit`).
 *
 * Do not add fields the backend does not return (author names, updatedAt,
 * ingredient quantities, step timestamps). They are intentionally absent.
 */

export type RecipeStatus =
  | 'AWAITING_UPLOAD'
  | 'PROCESSING'
  | 'NEEDS_INPUT'
  | 'READY'
  | 'FINALISED'
  | 'FAILED';

export type RecipeVisibility = 'private' | 'public';

export type QuestionStatus = 'OPEN' | 'ANSWERED' | 'SKIPPED';

/** Fields every list row and detail response carries. */
export interface RecipeSummary {
  recipeId: string;
  title: string;
  status: RecipeStatus;
  visibility: RecipeVisibility;
  version: number;
  /** UTC ISO string. */
  createdAt: string;
  /** UTC ISO string, only present while public. */
  publishedAt?: string;
  isOwner: boolean;
  /** Owner-only. */
  openQuestionCount?: number;
  /** Owner-only, safe failure code when status is FAILED. */
  errorCode?: string;
}

export interface RecipeStep {
  id: string;
  text: string;
  uncertain: boolean;
}

export interface RecipeQuestion {
  questionId: string;
  stepId: string;
  prompt: string;
  /** Full step line containing exactly one `{answer}` placeholder. */
  template: string;
  status: QuestionStatus;
  answer?: string;
}

/** Detail adds content. Fields are optional while PROCESSING or for non-owners. */
export interface RecipeDetail extends RecipeSummary {
  ingredients?: string[];
  highlights?: string[];
  steps?: RecipeStep[];
  /** Owner-only; never sent to other users. */
  questions?: RecipeQuestion[];
}

/** 201/200 response from POST /recipes and POST /recipes/{id}/upload-url. */
export interface RecipeUpload extends RecipeSummary {
  uploadMethod: 'PUT';
  uploadUrl: string;
  requiredHeaders: Record<string, string>;
}

export interface CreateRecipeRequest {
  /** Optional 1–120 trimmed characters. The generated title replaces it. */
  title?: string;
  /** Accepted but not stored by the backend. */
  fileName?: string;
  contentType: string;
  /** Exact byte size, 1–26,214,400. */
  fileSize: number;
}

export interface AnswerQuestionRequest {
  version: number;
  questionId: string;
  action: 'answer' | 'skip';
  answer?: string;
}

export interface UpdateRecipeRequest {
  version: number;
  title?: string;
  ingredients?: string[];
  highlights?: string[];
  /** Patch existing steps only, keyed by step id. No insert, reorder or delete. */
  steps?: Record<string, string>;
  finalise?: true;
  visibility?: RecipeVisibility;
}

/** Backend accepts exactly these four MIME values. */
export const ACCEPTED_AUDIO_CONTENT_TYPES = [
  'audio/mpeg',
  'audio/wav',
  'audio/mp4',
  'audio/webm',
] as const;

export type AcceptedAudioContentType = (typeof ACCEPTED_AUDIO_CONTENT_TYPES)[number];

/** Backend limit: 25 MiB. */
export const MAX_AUDIO_FILE_SIZE_BYTES = 26_214_400;
export const MAX_TITLE_LENGTH = 120;
export const MAX_ANSWER_LENGTH = 160;
export const MAX_STEP_LENGTH = 500;
export const MAX_LIST_ENTRIES = 50;

export const PENDING_STATUSES: readonly RecipeStatus[] = ['AWAITING_UPLOAD', 'PROCESSING'];

export function isPendingStatus(status: RecipeStatus): boolean {
  return status === 'AWAITING_UPLOAD' || status === 'PROCESSING';
}

export function isTerminalStatus(status: RecipeStatus): boolean {
  return status === 'FINALISED' || status === 'FAILED';
}

/** Backend only accepts content edits when READY or FINALISED. */
export function isEditableStatus(status: RecipeStatus): boolean {
  return status === 'READY' || status === 'FINALISED';
}

/** Finalise requires READY and zero open questions. */
export function canFinaliseRecipe(recipe: RecipeDetail): boolean {
  if (!recipe.isOwner || recipe.status !== 'READY') return false;
  const open = recipe.openQuestionCount ?? recipe.questions?.filter((q) => q.status === 'OPEN').length ?? 0;
  return open === 0;
}

/** Publish/unpublish requires FINALISED. */
export function canChangeVisibility(recipe: RecipeDetail): boolean {
  return recipe.isOwner && recipe.status === 'FINALISED';
}

/** Answering requires NEEDS_INPUT. */
export function canAnswerQuestions(recipe: RecipeDetail): boolean {
  return recipe.isOwner && recipe.status === 'NEEDS_INPUT';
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

/** Thrown after a 409 VERSION_CONFLICT so callers can show the refetched detail. */
export class VersionConflictError extends ApiError {
  readonly latest: RecipeDetail | null;

  constructor(latest: RecipeDetail | null) {
    super(
      409,
      'VERSION_CONFLICT',
      'This recipe changed since you loaded it. The latest version has been loaded.',
    );
    this.name = 'VersionConflictError';
    this.latest = latest;
  }
}
