/**
 * Typed mapping layer between Backend A's wire payloads and app types.
 *
 * Backend A always wraps success bodies as `{"data": ...}` and returns fields
 * exactly as documented. This module:
 * - validates the mandatory summary fields,
 * - drops malformed optional content instead of rendering `undefined`,
 * - rejects unknown statuses so integration drift fails loudly.
 */

import {
  ApiError,
  type QuestionStatus,
  type RecipeDetail,
  type RecipeQuestion,
  type RecipeStatus,
  type RecipeStep,
  type RecipeSummary,
  type RecipeUpload,
  type RecipeVisibility,
} from '../types/recipe';

const STATUSES: readonly RecipeStatus[] = [
  'AWAITING_UPLOAD',
  'PROCESSING',
  'NEEDS_INPUT',
  'READY',
  'FINALISED',
  'FAILED',
];

const QUESTION_STATUSES: readonly QuestionStatus[] = ['OPEN', 'ANSWERED', 'SKIPPED'];

function invalid(field: string): never {
  throw new ApiError(502, 'INVALID_RESPONSE', `The server response is missing or invalid: ${field}.`);
}

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) invalid('object');
  return value as Record<string, unknown>;
}

function readString(value: unknown, field: string): string {
  if (typeof value !== 'string' || !value.trim()) invalid(field);
  return value;
}

function readOptionalString(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() ? value : undefined;
}

function readNumber(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) invalid(field);
  return value;
}

function readStatus(value: unknown): RecipeStatus {
  if (typeof value !== 'string' || !STATUSES.includes(value as RecipeStatus)) {
    throw new ApiError(502, 'INVALID_RESPONSE', `Unknown recipe status: ${String(value)}.`);
  }
  return value as RecipeStatus;
}

function readVisibility(value: unknown): RecipeVisibility {
  if (value !== 'private' && value !== 'public') invalid('visibility');
  return value;
}

function readStringList(value: unknown, field: string): string[] | undefined {
  if (value === undefined || value === null) return undefined;
  if (!Array.isArray(value)) invalid(field);
  return value.filter((entry): entry is string => typeof entry === 'string');
}

function readSteps(value: unknown): RecipeStep[] | undefined {
  if (value === undefined || value === null) return undefined;
  if (!Array.isArray(value)) invalid('steps');
  return value.flatMap((entry) => {
    if (!entry || typeof entry !== 'object') return [];
    const row = entry as Record<string, unknown>;
    if (typeof row.id !== 'string' || typeof row.text !== 'string') return [];
    return [{ id: row.id, text: row.text, uncertain: row.uncertain === true }];
  });
}

function readQuestions(value: unknown): RecipeQuestion[] | undefined {
  if (value === undefined || value === null) return undefined;
  if (!Array.isArray(value)) invalid('questions');
  return value.flatMap((entry) => {
    if (!entry || typeof entry !== 'object') return [];
    const row = entry as Record<string, unknown>;
    if (
      typeof row.questionId !== 'string' ||
      typeof row.stepId !== 'string' ||
      typeof row.prompt !== 'string' ||
      typeof row.template !== 'string' ||
      typeof row.status !== 'string' ||
      !QUESTION_STATUSES.includes(row.status as QuestionStatus)
    ) {
      return [];
    }
    return [
      {
        questionId: row.questionId,
        stepId: row.stepId,
        prompt: row.prompt,
        template: row.template,
        status: row.status as QuestionStatus,
        answer: readOptionalString(row.answer),
      },
    ];
  });
}

export function toRecipeSummary(raw: unknown): RecipeSummary {
  const row = asRecord(raw);
  return {
    recipeId: readString(row.recipeId, 'recipeId'),
    title: readString(row.title, 'title'),
    status: readStatus(row.status),
    visibility: readVisibility(row.visibility),
    version: readNumber(row.version, 'version'),
    createdAt: readString(row.createdAt, 'createdAt'),
    publishedAt: readOptionalString(row.publishedAt),
    isOwner: row.isOwner === true,
    openQuestionCount:
      typeof row.openQuestionCount === 'number' ? row.openQuestionCount : undefined,
    errorCode: readOptionalString(row.errorCode),
  };
}

export function toRecipeDetail(raw: unknown): RecipeDetail {
  const row = asRecord(raw);
  return {
    ...toRecipeSummary(row),
    ingredients: readStringList(row.ingredients, 'ingredients'),
    highlights: readStringList(row.highlights, 'highlights'),
    steps: readSteps(row.steps),
    questions: readQuestions(row.questions),
  };
}

export function toRecipeUpload(raw: unknown): RecipeUpload {
  const row = asRecord(raw);
  if (row.uploadMethod !== 'PUT') invalid('uploadMethod');
  const headers = asRecord(row.requiredHeaders);
  const requiredHeaders: Record<string, string> = {};
  for (const [key, value] of Object.entries(headers)) {
    if (typeof value !== 'string') invalid('requiredHeaders');
    requiredHeaders[key] = value;
  }
  return {
    ...toRecipeSummary(row),
    uploadMethod: 'PUT',
    uploadUrl: readString(row.uploadUrl, 'uploadUrl'),
    requiredHeaders,
  };
}
