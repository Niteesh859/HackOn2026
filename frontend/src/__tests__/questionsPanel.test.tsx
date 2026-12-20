import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import * as apiClient from '../api/client';
import { resetMockStore } from '../api/mockAdapter';
import { RecipeDetailPage } from '../features/recipe';
import type { RecipeDetail } from '../types/recipe';

function renderDetail(
  entry: string | { pathname: string; state?: { readOnly?: boolean } } = '/recipes/mock-dal-tadka',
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

describe('QuestionsPanel & finalisation', () => {
  beforeEach(() => {
    resetMockStore();
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    apiClient.setUserContextProvider(() => ({ id: 'demo-user', name: 'Demo Cook' }));
  });

  it('answers a question, supports "Not sure", clears uncertainty highlights, and finalises', async () => {
    const user = userEvent.setup();
    const answerSpy = vi.spyOn(apiClient, 'answerQuestion');
    const updateSpy = vi.spyOn(apiClient, 'updateRecipe');

    renderDetail('/recipes/mock-dal-tadka');

    expect(await screen.findByRole('heading', { name: 'Open questions (2)' })).toBeInTheDocument();

    // Initially ghee ingredient and step 2 are highlighted as uncertain
    expect(screen.getByText('Ghee').closest('li')).toHaveAttribute('data-uncertain', 'true');
    expect(
      screen.getByText(/Pressure cook until soft and creamy/i).closest('li'),
    ).toHaveAttribute('data-uncertain', 'true');

    // 1. Typed answer for question 1 (ghee)
    const inputs = screen.getAllByPlaceholderText('Type your answer…');
    await user.type(inputs[0], '3 tbsp');
    await user.click(screen.getAllByRole('button', { name: 'Save answer' })[0]);

    expect(await screen.findByRole('heading', { name: 'Open questions (1)' })).toBeInTheDocument();
    expect(answerSpy).toHaveBeenNthCalledWith(1, 'mock-dal-tadka', {
      questionId: 'q-1',
      answer: '3 tbsp',
    });
    expect(screen.getByText('Ghee').closest('li')).not.toHaveAttribute('data-uncertain');
    expect(screen.getByText(/3 tbsp/)).toBeInTheDocument();

    // 2. "Not sure" for question 2 (pressure cooker whistles)
    await user.click(screen.getByRole('button', { name: 'Not sure' }));

    expect(await screen.findByRole('heading', { name: 'Ready to finalise' })).toBeInTheDocument();
    expect(answerSpy).toHaveBeenNthCalledWith(2, 'mock-dal-tadka', {
      questionId: 'q-2',
      skipped: true,
    });
    expect(
      screen.getByText(/Pressure cook until soft and creamy/i).closest('li'),
    ).not.toHaveAttribute('data-uncertain');

    // 3. Finalise (no open questions left -> immediate PATCH)
    await user.click(screen.getByRole('button', { name: 'Finalise' }));

    expect(await screen.findByText('Recipe finalised!')).toBeInTheDocument();
    expect(screen.getByText('Finalised')).toBeInTheDocument();
    expect(updateSpy).toHaveBeenCalledWith('mock-dal-tadka', { finalise: true });
    expect(screen.queryByRole('heading', { name: 'Ready to finalise' })).not.toBeInTheDocument();
  });

  it('validates empty typed answer before calling API', async () => {
    const user = userEvent.setup();
    const answerSpy = vi.spyOn(apiClient, 'answerQuestion');

    renderDetail('/recipes/mock-dal-tadka');
    await screen.findByRole('heading', { name: 'Open questions (2)' });

    await user.click(screen.getAllByRole('button', { name: 'Save answer' })[0]);

    expect(
      await screen.findByText('Please type an answer or choose Not sure.'),
    ).toBeInTheDocument();
    expect(answerSpy).not.toHaveBeenCalled();
  });

  it('shows error and retries when submitting an answer fails', async () => {
    const user = userEvent.setup();
    const updatedRecipe: RecipeDetail = {
      id: 'mock-dal-tadka',
      title: "Nani's Yellow Dal Tadka",
      createdAt: '2026-12-18T10:15:00Z',
      updatedAt: '2026-12-18T10:25:00Z',
      status: 'needs_review',
      isPublic: false,
      authorName: 'Demo Cook',
      isOwner: true,
      ingredients: [{ id: 'ing-3', name: 'Ghee', quantity: '3 tbsp', uncertain: false }],
      steps: [],
      notes: [],
      questions: [{ id: 'q-1', targetId: 'ing-3', targetType: 'ingredient', prompt: 'How much ghee?', status: 'answered', answer: '3 tbsp' }],
    };

    const answerSpy = vi
      .spyOn(apiClient, 'answerQuestion')
      .mockRejectedValueOnce(new Error('Save failed'))
      .mockResolvedValueOnce(updatedRecipe);

    renderDetail('/recipes/mock-dal-tadka');
    await screen.findByRole('heading', { name: 'Open questions (2)' });

    await user.type(screen.getAllByPlaceholderText('Type your answer…')[0], '3 tbsp');
    await user.click(screen.getAllByRole('button', { name: 'Save answer' })[0]);

    expect(await screen.findByText('Save failed')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry' }));

    expect(await screen.findByRole('heading', { name: 'Ready to finalise' })).toBeInTheDocument();
    expect(answerSpy).toHaveBeenCalledTimes(2);
  });

  it('asks confirmation before finalising when open questions remain', async () => {
    const user = userEvent.setup();
    const updateSpy = vi.spyOn(apiClient, 'updateRecipe');

    renderDetail('/recipes/mock-dal-tadka');
    await screen.findByRole('heading', { name: 'Open questions (2)' });

    await user.click(screen.getByRole('button', { name: 'Finalise' }));
    expect(screen.getByText(/2 questions are still open/i)).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Confirm finalise' }));
    expect(await screen.findByText('Recipe finalised!')).toBeInTheDocument();
    expect(updateSpy).toHaveBeenCalledWith('mock-dal-tadka', { finalise: true });
  });

  it('hides QuestionsPanel and Finalise in read-only mode', async () => {
    renderDetail({
      pathname: '/recipes/mock-dal-tadka',
      state: { readOnly: true },
    });

    expect(await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Open questions/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Not sure' })).not.toBeInTheDocument();
  });
});
