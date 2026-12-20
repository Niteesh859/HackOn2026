import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import * as apiClient from '../api/client';
import { RecipeDetailPage } from '../features/recipe';
import { VersionConflictError, type RecipeDetail } from '../types/recipe';

const needsInputRecipe: RecipeDetail = {
  recipeId: 'rec-halwa',
  title: 'Gajar ka Halwa',
  status: 'NEEDS_INPUT',
  visibility: 'private',
  version: 4,
  createdAt: '2026-12-18T10:15:00Z',
  isOwner: true,
  openQuestionCount: 2,
  ingredients: ['Grated carrots', 'Ghee', 'Milk'],
  highlights: ['Wait for the water to evaporate before adding milk.'],
  steps: [
    { id: 'roast', text: 'Cook the grated carrots with a little ghee.', uncertain: true },
    {
      id: 'milk',
      text: 'Add a splash of milk once the water from the carrots has evaporated.',
      uncertain: true,
    },
  ],
  questions: [
    {
      questionId: 'ghee',
      stepId: 'roast',
      prompt: 'How much ghee did you use?',
      template: 'Cook the grated carrots with {answer} of ghee.',
      status: 'OPEN',
    },
    {
      questionId: 'milk',
      stepId: 'milk',
      prompt: 'How much milk did you add?',
      template: 'Add {answer} of milk once the water from the carrots has evaporated.',
      status: 'OPEN',
    },
  ],
};

const firstAnswered: RecipeDetail = {
  ...needsInputRecipe,
  version: 5,
  openQuestionCount: 1,
  questions: [
    {
      ...needsInputRecipe.questions![0],
      status: 'ANSWERED',
      answer: '2 tbsp',
    },
    needsInputRecipe.questions![1],
  ],
  steps: [
    { id: 'roast', text: 'Cook the grated carrots with 2 tbsp of ghee.', uncertain: false },
    needsInputRecipe.steps![1],
  ],
};

const allResolved: RecipeDetail = {
  ...firstAnswered,
  version: 6,
  status: 'READY',
  openQuestionCount: 0,
  questions: [
    firstAnswered.questions![0],
    {
      ...firstAnswered.questions![1],
      status: 'SKIPPED',
    },
  ],
};

function renderDetail(
  entry: string | { pathname: string; state?: { readOnly?: boolean } } = '/recipes/rec-halwa',
) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/recipes/:id" element={<RecipeDetailPage />} />
        <Route path="/my-recipes" element={<div>My Recipes</div>} />
        <Route path="/other-recipes" element={<div>Other Recipes</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('QuestionsPanel & finalisation hand-off', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('answers one question with version/action, shows template preview, then skips and keeps uncertainty', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(needsInputRecipe);
    const answerSpy = vi
      .spyOn(apiClient, 'answerQuestion')
      .mockResolvedValueOnce(firstAnswered)
      .mockResolvedValueOnce(allResolved);

    const user = userEvent.setup();
    renderDetail();

    expect(
      await screen.findByRole('heading', { name: 'Open questions (2)' }),
    ).toBeInTheDocument();
    expect(screen.getByText('Needs your answers')).toBeInTheDocument();
    expect(screen.getByText('How much ghee did you use?')).toBeInTheDocument();
    expect(screen.getByText('Cook the grated carrots with … of ghee.')).toBeInTheDocument();

    // Initially both target steps are highlighted as uncertain.
    expect(
      screen.getByText('Cook the grated carrots with a little ghee.').closest('li'),
    ).toHaveAttribute('data-uncertain', 'true');

    const inputs = screen.getAllByPlaceholderText('Type your answer…');
    await user.type(inputs[0], '2 tbsp');
    // Live preview substitutes the typed answer into the backend template.
    expect(await screen.findByText('Cook the grated carrots with 2 tbsp of ghee.')).toBeInTheDocument();

    await user.click(screen.getAllByRole('button', { name: 'Save answer' })[0]);

    expect(
      await screen.findByRole('heading', { name: 'Open questions (1)' }),
    ).toBeInTheDocument();
    expect(answerSpy).toHaveBeenNthCalledWith(1, 'rec-halwa', {
      version: 4,
      questionId: 'ghee',
      action: 'answer',
      answer: '2 tbsp',
    });

    // The answered step was replaced by the template result and is no longer uncertain.
    const roastStep = screen
      .getByText('Cook the grated carrots with 2 tbsp of ghee.')
      .closest('li');
    expect(roastStep).not.toHaveAttribute('data-uncertain');
    expect(within(roastStep as HTMLElement).queryByText('Needs check')).not.toBeInTheDocument();
    // The other step is still flagged.
    expect(
      screen
        .getByText('Add a splash of milk once the water from the carrots has evaporated.')
        .closest('li'),
    ).toHaveAttribute('data-uncertain', 'true');

    // Second question: "Not sure" sends action=skip with the latest version and no answer.
    await user.click(screen.getByRole('button', { name: 'Not sure' }));

    expect(await screen.findByText('Ready to finalise')).toBeInTheDocument();
    expect(answerSpy).toHaveBeenNthCalledWith(2, 'rec-halwa', {
      version: 5,
      questionId: 'milk',
      action: 'skip',
    });
    expect(answerSpy.mock.calls[1][1]).not.toHaveProperty('answer');
    expect(screen.getByText(/the recipe is ready to finalise/i)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Open questions/i })).not.toBeInTheDocument();

    // Skipping leaves the original step text and uncertainty visible.
    const milkStep = screen
      .getByText('Add a splash of milk once the water from the carrots has evaporated.')
      .closest('li');
    expect(milkStep).toHaveAttribute('data-uncertain', 'true');
    expect(within(milkStep as HTMLElement).getByText('Needs check')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Finalise' })).toBeEnabled();
  });

  it('validates an empty or whitespace-only typed answer before calling the API', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(needsInputRecipe);
    const answerSpy = vi.spyOn(apiClient, 'answerQuestion');

    const user = userEvent.setup();
    renderDetail();
    await screen.findByRole('heading', { name: 'Open questions (2)' });

    await user.type(screen.getAllByPlaceholderText('Type your answer…')[0], '   ');
    await user.click(screen.getAllByRole('button', { name: 'Save answer' })[0]);

    expect(
      await screen.findByText('Please type an answer or choose Not sure.'),
    ).toBeInTheDocument();
    expect(answerSpy).not.toHaveBeenCalled();
  });

  it('shows an error for a failed submission and retries the same answer payload', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(needsInputRecipe);
    const answerSpy = vi
      .spyOn(apiClient, 'answerQuestion')
      .mockRejectedValueOnce(new Error('Save failed'))
      .mockResolvedValueOnce(allResolved);

    const user = userEvent.setup();
    renderDetail();
    await screen.findByRole('heading', { name: 'Open questions (2)' });

    await user.type(screen.getAllByPlaceholderText('Type your answer…')[0], '2 tbsp');
    await user.click(screen.getAllByRole('button', { name: 'Save answer' })[0]);

    expect(await screen.findByText('Save failed')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry' }));

    expect(await screen.findByText('Ready to finalise')).toBeInTheDocument();
    expect(answerSpy).toHaveBeenCalledTimes(2);
    expect(answerSpy.mock.calls[1][1]).toEqual({
      version: 4,
      questionId: 'ghee',
      action: 'answer',
      answer: '2 tbsp',
    });
    // The typed draft is cleared once the submission succeeds.
    expect(screen.queryByDisplayValue('2 tbsp')).not.toBeInTheDocument();
  });

  it('reloads the latest detail on VERSION_CONFLICT and drops the stale draft', async () => {
    const latest: RecipeDetail = {
      ...needsInputRecipe,
      version: 7,
      openQuestionCount: 1,
      questions: [
        {
          ...needsInputRecipe.questions![0],
          status: 'ANSWERED',
          answer: '1 tbsp',
        },
        {
          ...needsInputRecipe.questions![1],
          prompt: 'How much milk did you add in total?',
        },
      ],
      steps: [
        { id: 'roast', text: 'Cook the grated carrots with 1 tbsp of ghee.', uncertain: false },
        needsInputRecipe.steps![1],
      ],
    };
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(needsInputRecipe);
    vi.spyOn(apiClient, 'answerQuestion').mockRejectedValueOnce(new VersionConflictError(latest));

    const user = userEvent.setup();
    renderDetail();
    await screen.findByRole('heading', { name: 'Open questions (2)' });

    await user.type(screen.getAllByPlaceholderText('Type your answer…')[0], '2 tbsp');
    await user.click(screen.getAllByRole('button', { name: 'Save answer' })[0]);

    expect(
      await screen.findByText('This recipe changed since you loaded it. The latest version has been loaded.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Open questions (1)' })).toBeInTheDocument();
    expect(screen.getByText('How much milk did you add in total?')).toBeInTheDocument();
    expect(screen.queryByText('How much ghee did you use?')).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue('2 tbsp')).not.toBeInTheDocument();
    expect(screen.getByText('Cook the grated carrots with 1 tbsp of ghee.')).toBeInTheDocument();
  });

  it('reloads detail when there is no latest version to show', async () => {
    const getSpy = vi
      .spyOn(apiClient, 'getRecipe')
      .mockResolvedValueOnce(needsInputRecipe)
      .mockResolvedValueOnce(allResolved);
    vi.spyOn(apiClient, 'answerQuestion').mockRejectedValueOnce(new VersionConflictError(null));

    const user = userEvent.setup();
    renderDetail();
    await screen.findByRole('heading', { name: 'Open questions (2)' });

    await user.type(screen.getAllByPlaceholderText('Type your answer…')[0], '2 tbsp');
    await user.click(screen.getAllByRole('button', { name: 'Save answer' })[0]);

    expect(await screen.findByText('Ready to finalise')).toBeInTheDocument();
    expect(
      screen.getByText('This recipe changed since you loaded it. The latest version has been loaded.'),
    ).toBeInTheDocument();
    expect(getSpy).toHaveBeenCalledTimes(2);
  });

  it('hides questions and finalisation controls in read-only mode', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(needsInputRecipe);

    renderDetail({ pathname: '/recipes/rec-halwa', state: { readOnly: true } });

    expect(await screen.findByRole('heading', { name: 'Gajar ka Halwa' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Open questions/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Not sure' })).not.toBeInTheDocument();
    expect(screen.getByText('Read-only')).toBeInTheDocument();
  });

  it('hides questions once the recipe is no longer NEEDS_INPUT', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(allResolved);

    renderDetail();

    expect(await screen.findByRole('heading', { name: 'Gajar ka Halwa' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Open questions/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Finalise' })).toBeEnabled();
  });
});
