import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Link, Route, Routes } from 'react-router-dom';
import * as apiClient from '../api/client';
import { RecipeDetailPage } from '../features/recipe';
import { ApiError, type RecipeDetail } from '../types/recipe';

const ownerReadyRecipe: RecipeDetail = {
  recipeId: 'rec-dal',
  title: "Nani's Yellow Dal Tadka",
  status: 'READY',
  visibility: 'private',
  version: 6,
  createdAt: '2026-12-18T10:15:00Z',
  isOwner: true,
  openQuestionCount: 0,
  ingredients: ['Toor dal', 'Turmeric powder', 'Ghee', 'Cumin seeds', 'Garlic cloves', 'Salt'],
  highlights: ['Do not let the garlic turn dark brown or the tadka will taste bitter.'],
  steps: [
    { id: 'step-1', text: 'Rinse the toor dal twice and soak it briefly.', uncertain: false },
    {
      id: 'step-2',
      text: 'Pressure cook until soft and creamy, then mash gently.',
      uncertain: true,
    },
  ],
  questions: [],
};

function renderRecipeRoute(entry: string | { pathname: string; state?: { readOnly?: boolean; uploaded?: boolean; uploadedTitle?: string } }) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/recipes/:id" element={<RecipeDetailPage />} />
        <Route path="/my-recipes" element={<div>My Recipes Screen</div>} />
        <Route path="/other-recipes" element={<div>Other Recipes Screen</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('RecipeDetailPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    vi.stubEnv('VITE_POLL_INTERVAL_MS', '500');
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('renders owner detail: status, dates, lists, uncertain steps, and Backend A omissions', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(ownerReadyRecipe);

    renderRecipeRoute('/recipes/rec-dal');

    expect(await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" })).toBeInTheDocument();
    expect(screen.getByText('Ready to finalise')).toBeInTheDocument();
    expect(screen.getAllByText(/2026/).map(el => el.closest('.print-only') !== null)).toEqual([true, false]);
    expect(screen.getByText('Private')).toBeInTheDocument();
    expect(screen.getByText('1 uncertain step')).toBeInTheDocument();
    expect(
      screen.getByText(
        'All gaps are resolved. Review the recipe and finalise it when it looks right.',
      ),
    ).toBeInTheDocument();

    // Ingredients are plain strings — no fabricated quantities or ids.
    const ingredients = screen.getByRole('region', { name: 'Ingredients' });
    const ingredientItems = within(ingredients).getAllByRole('listitem');
    expect(ingredientItems).toHaveLength(6);
    expect(ingredientItems[0]).toHaveTextContent('Toor dal');
    expect(ingredients).not.toHaveTextContent(/\d+\s*(cup|tbsp|tsp)/i);

    // Steps keep array order and surface skipped uncertainty.
    const steps = screen.getByRole('region', { name: 'Steps' });
    const stepItems = within(steps).getAllByRole('listitem');
    expect(stepItems).toHaveLength(2);
    expect(stepItems[0]).toHaveTextContent('Rinse the toor dal twice and soak it briefly.');
    expect(stepItems[0]).not.toHaveAttribute('data-uncertain');
    expect(stepItems[1]).toHaveTextContent(
      'Pressure cook until soft and creamy, then mash gently.',
    );
    expect(stepItems[1]).toHaveAttribute('data-uncertain', 'true');
    expect(within(stepItems[1]).getByText('Needs check')).toBeInTheDocument();

    // Highlights are strings in their own section.
    const highlights = screen.getByRole('region', { name: 'Highlights' });
    expect(
      within(highlights).getByText(
        'Do not let the garlic turn dark brown or the tadka will taste bitter.',
      ),
    ).toBeInTheDocument();

    // No author, updated date, timestamp seek controls, or step ordering UI.
    expect(screen.queryByText(/By /)).not.toBeInTheDocument();
    expect(screen.queryByText(/updated/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Play step/i })).not.toBeInTheDocument();
    expect(screen.queryByText('Notes & tips')).not.toBeInTheDocument();
    expect(screen.queryByText('Warnings')).not.toBeInTheDocument();
  });

  it('loads owner playback lazily and revokes its blob URL on unmount', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(ownerReadyRecipe);
    const sourceSpy = vi
      .spyOn(apiClient, 'getPlaybackSource')
      .mockResolvedValue({ kind: 'blob', url: 'blob:demo-audio-url' });
    const revokeSpy = vi.fn();
    Object.defineProperty(URL, 'revokeObjectURL', { value: revokeSpy, configurable: true });

    const user = userEvent.setup();
    const { container, unmount } = renderRecipeRoute('/recipes/rec-dal');
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    // Audio is not fetched or embedded until the owner asks for it.
    expect(sourceSpy).not.toHaveBeenCalled();
    expect(container.querySelector('audio')).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Load original recording' }));

    const audio = (await screen.findByLabelText(
      "Audio recording for Nani's Yellow Dal Tadka",
    )) as HTMLAudioElement;
    expect(sourceSpy).toHaveBeenCalledWith('rec-dal');
    expect(audio).toHaveAttribute('src', 'blob:demo-audio-url');
    expect(audio).toHaveAttribute('controls');

    unmount();
    expect(revokeSpy).toHaveBeenCalledWith('blob:demo-audio-url');
  });

  it('shows playback errors, refreshes stale detail on 409, and lets the owner retry', async () => {
    const getSpy = vi
      .spyOn(apiClient, 'getRecipe')
      .mockResolvedValueOnce(ownerReadyRecipe)
      .mockResolvedValueOnce(ownerReadyRecipe);
    const sourceSpy = vi
      .spyOn(apiClient, 'getPlaybackSource')
      .mockRejectedValueOnce(new ApiError(409, 'AUDIO_NOT_READY', 'The recording is not available yet.'))
      .mockResolvedValueOnce({ kind: 'url', url: 'https://signed.example.com/audio' });

    const user = userEvent.setup();
    renderRecipeRoute('/recipes/rec-dal');
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Load original recording' }));
    expect(await screen.findByText('The recording is not available yet.')).toBeInTheDocument();
    expect(getSpy).toHaveBeenCalledTimes(2);

    await user.click(screen.getByRole('button', { name: 'Load original recording' }));
    const audio = (await screen.findByLabelText(
      "Audio recording for Nani's Yellow Dal Tadka",
    )) as HTMLAudioElement;
    expect(sourceSpy).toHaveBeenCalledTimes(2);
    expect(audio).toHaveAttribute('src', 'https://signed.example.com/audio');
  });

  it('hides audio, questions, and owner-only controls for non-owner read-only recipes', async () => {
    const publicRecipe: RecipeDetail = {
      ...ownerReadyRecipe,
      status: 'FINALISED',
      visibility: 'public',
      publishedAt: '2026-12-19T09:00:00Z',
      isOwner: false,
    };
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(publicRecipe);

    const { container } = renderRecipeRoute({
      pathname: '/recipes/rec-dal',
      state: { readOnly: true },
    });

    expect(await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" })).toBeInTheDocument();
    expect(screen.getByText('Read-only')).toBeInTheDocument();
    expect(screen.getByText('Finalised')).toBeInTheDocument();
    expect(container.querySelector('audio')).toBeNull();
    expect(screen.queryByText(/Original recording/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Publish|Unpublish/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Share' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Print / Save PDF' })).toBeInTheDocument();
    // Public content is still readable.
    expect(screen.getByText('Toor dal')).toBeInTheDocument();
    // No signed URL or audio URL exists in the markup.
    expect(container.innerHTML).not.toMatch(/audioUrl|\.mp3|\.m4a/);
  });

  it('renders not-found state on 404', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockRejectedValue(
      new ApiError(404, 'RECIPE_NOT_FOUND', 'This recipe was not found.'),
    );

    renderRecipeRoute('/recipes/missing-id');

    expect(await screen.findByRole('heading', { name: 'Recipe not found' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to My recipes' })).toHaveAttribute(
      'href',
      '/my-recipes',
    );
  });

  it('renders an error state and retries loading the recipe', async () => {
    const spy = vi
      .spyOn(apiClient, 'getRecipe')
      .mockRejectedValueOnce(new Error('Temporary outage'))
      .mockResolvedValueOnce(ownerReadyRecipe);
    const user = userEvent.setup();

    renderRecipeRoute('/recipes/rec-dal');

    expect(await screen.findByText('Temporary outage')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" })).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it('shows the uploaded notice and dismisses it', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue({
      ...ownerReadyRecipe,
      status: 'PROCESSING',
      ingredients: undefined,
      highlights: undefined,
      steps: undefined,
    });
    const user = userEvent.setup();
    renderRecipeRoute({
      pathname: '/recipes/rec-dal',
      state: { uploaded: true, uploadedTitle: 'Crispy Dosa' },
    });

    expect(await screen.findByText(/Crispy Dosa/)).toBeInTheDocument();
    expect(screen.getByText('Processing')).toBeInTheDocument();
    expect(screen.getByText(/Processing the recording/i)).toBeInTheDocument();
    expect(screen.getByText(/Ingredients appear once processing finishes/i)).toBeInTheDocument();
    // Playback is disabled until the upload has completed.
    // In PROCESSING the audio panel is present and enabled (not AWAITING_UPLOAD).
    expect(screen.getByRole('button', { name: 'Load original recording' })).toBeEnabled();

    await user.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByText(/Crispy Dosa/)).not.toBeInTheDocument();
  });

  it('polls PROCESSING recipes until NEEDS_INPUT and then stops', async () => {
    vi.useFakeTimers();
    const processing: RecipeDetail = {
      ...ownerReadyRecipe,
      status: 'PROCESSING',
      version: 1,
      openQuestionCount: 0,
      ingredients: undefined,
      highlights: undefined,
      steps: undefined,
      questions: undefined,
    };
    const needsInput: RecipeDetail = {
      ...ownerReadyRecipe,
      status: 'NEEDS_INPUT',
      version: 4,
      openQuestionCount: 1,
      steps: [
        { id: 'step-1', text: 'Cook the carrots with a little ghee.', uncertain: true },
        { id: 'step-2', text: 'Add milk when the water evaporates.', uncertain: false },
      ],
      questions: [
        {
          questionId: 'ghee',
          stepId: 'step-1',
          prompt: 'How much ghee did you use?',
          template: 'Cook the carrots with {answer} of ghee.',
          status: 'OPEN',
        },
      ],
    };
    const spy = vi
      .spyOn(apiClient, 'getRecipe')
      .mockResolvedValueOnce(processing)
      .mockResolvedValueOnce(needsInput);

    renderRecipeRoute('/recipes/rec-dal');

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByText('Processing')).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(screen.getByText('Needs your answers')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Open questions (1)' })).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it('shows FAILED error codes with no processing retry control', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue({
      ...ownerReadyRecipe,
      status: 'FAILED',
      errorCode: 'TRANSCRIBE_TIMEOUT',
      ingredients: undefined,
      highlights: undefined,
      steps: undefined,
    });

    renderRecipeRoute('/recipes/rec-dal');

    expect(await screen.findByText(/TRANSCRIBE_TIMEOUT/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /retry processing/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
  });

  it('resets edit mode when navigating from one recipe to another', async () => {
    const secondRecipe: RecipeDetail = {
      ...ownerReadyRecipe,
      recipeId: 'rec-chai',
      title: 'Ginger Cardamom Masala Chai',
    };
    vi.spyOn(apiClient, 'getRecipe').mockImplementation(async (recipeId) => {
      return recipeId === 'rec-chai' ? secondRecipe : ownerReadyRecipe;
    });
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/recipes/rec-dal']}>
        <Link to="/recipes/rec-chai">Switch to Chai</Link>
        <Routes>
          <Route path="/recipes/:id" element={<RecipeDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Edit' }));
    expect(screen.getByRole('form', { name: 'Edit recipe' })).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: 'Switch to Chai' }));
    expect(
      await screen.findByRole('heading', { name: 'Ginger Cardamom Masala Chai' }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('form', { name: 'Edit recipe' })).not.toBeInTheDocument();
  });
});
