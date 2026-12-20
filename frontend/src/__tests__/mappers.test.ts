import { describe, expect, it } from 'vitest';
import { toRecipeDetail, toRecipeSummary, toRecipeUpload } from '../api/mappers';

const summaryWire = {
  recipeId: 'rec-1',
  title: 'Quick Kanda Poha',
  status: 'FINALISED',
  visibility: 'public',
  version: 3,
  createdAt: '2026-12-19T07:30:00Z',
  publishedAt: '2026-12-19T07:45:00Z',
  isOwner: true,
  openQuestionCount: 0,
};

const detailWire = {
  ...summaryWire,
  status: 'NEEDS_INPUT',
  visibility: 'private',
  publishedAt: null,
  ingredients: ['Poha', 'Onion', 42, 'Peanuts'],
  highlights: ['Finish with coriander.'],
  steps: [
    { id: 's1', text: 'Rinse poha.', uncertain: true },
    { id: 7, text: 'Broken step' },
    { id: 's2', text: 'Temper mustard seeds.' },
  ],
  questions: [
    {
      questionId: 'q1',
      stepId: 's1',
      prompt: 'How much water?',
      template: 'Rinse poha with {answer} of water.',
      status: 'OPEN',
    },
    {
      questionId: 'q2',
      stepId: 's2',
      prompt: 'Which oil?',
      template: 'Temper mustard seeds in {answer}.',
      status: 'ANSWERED',
      answer: 'coconut oil',
    },
    { questionId: 'bad', status: 'MAYBE' },
  ],
};

describe('api/mappers', () => {
  it('maps a Backend A summary without inventing optional fields', () => {
    expect(toRecipeSummary(summaryWire)).toEqual({
      recipeId: 'rec-1',
      title: 'Quick Kanda Poha',
      status: 'FINALISED',
      visibility: 'public',
      version: 3,
      createdAt: '2026-12-19T07:30:00Z',
      publishedAt: '2026-12-19T07:45:00Z',
      isOwner: true,
      openQuestionCount: 0,
      errorCode: undefined,
    });
  });

  it('maps detail lists and drops malformed optional content', () => {
    const detail = toRecipeDetail(detailWire);
    expect(detail.publishedAt).toBeUndefined();
    expect(detail.ingredients).toEqual(['Poha', 'Onion', 'Peanuts']);
    expect(detail.steps).toEqual([
      { id: 's1', text: 'Rinse poha.', uncertain: true },
      { id: 's2', text: 'Temper mustard seeds.', uncertain: false },
    ]);
    expect(detail.questions).toEqual([
      {
        questionId: 'q1',
        stepId: 's1',
        prompt: 'How much water?',
        template: 'Rinse poha with {answer} of water.',
        status: 'OPEN',
        answer: undefined,
      },
      {
        questionId: 'q2',
        stepId: 's2',
        prompt: 'Which oil?',
        template: 'Temper mustard seeds in {answer}.',
        status: 'ANSWERED',
        answer: 'coconut oil',
      },
    ]);
  });

  it('rejects unknown statuses and missing mandatory fields with 502 INVALID_RESPONSE', () => {
    expect(() => toRecipeSummary({ ...summaryWire, status: 'processing' })).toThrowError(
      /Unknown recipe status/,
    );
    expect(() => toRecipeSummary({ ...summaryWire, status: 'needs_review' })).toThrowError(
      /Unknown recipe status/,
    );
    expect(() => toRecipeSummary({ ...summaryWire, recipeId: '' })).toThrowError(/INVALID_RESPONSE|recipeId/);
    expect(() => toRecipeSummary({ ...summaryWire, version: undefined })).toThrowError(/version/);
    expect(() => toRecipeSummary({ ...summaryWire, visibility: 'shared' })).toThrowError(
      /visibility/,
    );
    expect(() => toRecipeDetail({ ...summaryWire, ingredients: 'not-an-array' })).toThrowError(
      /ingredients/,
    );
    try {
      toRecipeSummary({ ...summaryWire, status: 'BOGUS' });
    } catch (error) {
      expect(error).toMatchObject({ status: 502, code: 'INVALID_RESPONSE' });
    }
  });

  it('keeps undefined content for responses that omit it', () => {
    const detail = toRecipeDetail({
      recipeId: 'rec-2',
      title: 'Plain',
      status: 'PROCESSING',
      visibility: 'private',
      version: 1,
      createdAt: '2026-12-20T00:00:00Z',
      isOwner: true,
    });
    expect(detail.ingredients).toBeUndefined();
    expect(detail.steps).toBeUndefined();
    expect(detail.questions).toBeUndefined();
    expect(detail.publishedAt).toBeUndefined();
    expect(detail.openQuestionCount).toBeUndefined();
  });

  it('maps upload details and rejects non-PUT or non-string headers', () => {
    const upload = toRecipeUpload({
      ...detailWire,
      status: 'AWAITING_UPLOAD',
      uploadMethod: 'PUT',
      uploadUrl: 'http://127.0.0.1:5000/local/audio/rec-1',
      requiredHeaders: { 'Content-Type': 'audio/mpeg', 'If-None-Match': '*' },
    });
    expect(upload).toMatchObject({
      recipeId: 'rec-1',
      status: 'AWAITING_UPLOAD',
      uploadMethod: 'PUT',
      uploadUrl: 'http://127.0.0.1:5000/local/audio/rec-1',
      requiredHeaders: { 'Content-Type': 'audio/mpeg', 'If-None-Match': '*' },
    });

    expect(() =>
      toRecipeUpload({
        ...summaryWire,
        uploadMethod: 'POST',
        uploadUrl: 'https://example.com',
        requiredHeaders: {},
      }),
    ).toThrowError(/uploadMethod/);
    expect(() =>
      toRecipeUpload({
        ...summaryWire,
        uploadMethod: 'PUT',
        uploadUrl: 'https://example.com',
        requiredHeaders: { 'Content-Type': 123 },
      }),
    ).toThrowError(/requiredHeaders/);
  });
});
