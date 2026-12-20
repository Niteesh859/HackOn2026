import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Link, Route, Routes } from 'react-router-dom';
import * as apiClient from '../api/client';
import { RecipeDetailPage } from '../features/recipe';
import { ApiError, type RecipeDetail } from '../types/recipe';
import { formatTimestamp } from '../utils/formatTimestamp';

const ownerRecipeFixture: RecipeDetail = {
  id: 'rec-dal',
  title: "Nani's Yellow Dal Tadka",
  createdAt: '2026-12-18T10:15:00Z',
  updatedAt: '2026-12-18T10:22:00Z',
  status: 'needs_review',
  isPublic: false,
  authorName: 'Demo Cook',
  isOwner: true,
  audioUrl: 'https://storage.example.com/audio/dal-tadka.m4a',
  ingredients: [
    { id: 'ing-1', name: 'Toor dal', quantity: '1 cup' },
    { id: 'ing-2', name: 'Ghee', quantity: '2 tbsp', uncertain: true },
  ],
  steps: [
    {
      id: 'step-2',
      order: 2,
      text: 'Heat ghee and splutter cumin seeds.',
      startSec: 65,
      uncertain: true,
    },
    {
      id: 'step-1',
      order: 1,
      text: 'Rinse and pressure cook the dal with turmeric.',
      startSec: 4,
    },
  ],
  notes: [
    { id: 'n-warn', kind: 'warning', text: 'Do not burn the garlic.', uncertain: true },
    { id: 'n-tip', kind: 'tip', text: 'Add warm water if the dal thickens.' },
  ],
  questions: [],
};

function renderRecipeRoute(entry: string | { pathname: string; state?: { readOnly?: boolean } }) {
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

describe('formatTimestamp', () => {
  it('formats seconds into M:SS and H:MM:SS', () => {
    expect(formatTimestamp(4)).toBe('0:04');
    expect(formatTimestamp(65)).toBe('1:05');
    expect(formatTimestamp(3662)).toBe('1:01:02');
  });
});

describe('RecipeDetailPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders owner details, sorted steps, highlights, separate notes/warnings, and jumps audio timestamp', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(ownerRecipeFixture);
    const playSpy = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    const user = userEvent.setup();

    renderRecipeRoute('/recipes/rec-dal');

    expect(await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" })).toBeInTheDocument();
    expect(screen.getByText('Needs review')).toBeInTheDocument();
    expect(screen.getByText(/2026/)).toBeInTheDocument();

    // Ingredients
    expect(screen.getByText('Toor dal')).toBeInTheDocument();
    expect(screen.getByText('1 cup')).toBeInTheDocument();
    const gheeRow = screen.getByText('Ghee').closest('li');
    expect(gheeRow).toHaveAttribute('data-uncertain', 'true');

    // Ordered steps (order 1 must appear before order 2)
    const stepsSection = screen.getByRole('region', { name: 'Steps' });
    const stepItems = within(stepsSection).getAllByRole('listitem');
    expect(stepItems).toHaveLength(2);
    expect(stepItems[0]).toHaveTextContent('Rinse and pressure cook the dal with turmeric.');
    expect(stepItems[1]).toHaveTextContent('Heat ghee and splutter cumin seeds.');
    expect(stepItems[1]).toHaveAttribute('data-uncertain', 'true');

    // Separate Warnings and Notes & tips sections
    const warningsSection = screen.getByRole('region', { name: 'Warnings' });
    expect(within(warningsSection).getByText('Do not burn the garlic.')).toBeInTheDocument();
    expect(within(warningsSection).getByRole('listitem')).toHaveAttribute('data-uncertain', 'true');

    const notesSection = screen.getByRole('region', { name: 'Notes & tips' });
    expect(within(notesSection).getByText('Add warm water if the dal thickens.')).toBeInTheDocument();

    // Owner audio player & timestamp jump
    const audio = screen.getByLabelText("Audio recording for Nani's Yellow Dal Tadka") as HTMLAudioElement;
    expect(audio).toHaveAttribute('src', ownerRecipeFixture.audioUrl);

    await user.click(screen.getByRole('button', { name: 'Play step 2 from 1:05' }));
    expect(audio.currentTime).toBe(65);
    expect(playSpy).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Playing from 1:05')).toBeInTheDocument();
  });

  it('hides audio player and playback controls for non-owner read-only recipes', async () => {
    const publicRecipe: RecipeDetail = {
      ...ownerRecipeFixture,
      isOwner: false,
      isPublic: true,
      audioUrl: undefined,
      authorName: 'Meera Kulkarni',
    };
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(publicRecipe);

    const { container } = renderRecipeRoute({
      pathname: '/recipes/rec-dal',
      state: { readOnly: true },
    });

    expect(await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" })).toBeInTheDocument();
    expect(screen.getByText('Read-only')).toBeInTheDocument();
    expect(container.querySelector('audio')).toBeNull();
    expect(screen.queryByText(/Original recording/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Play step/i })).not.toBeInTheDocument();
    expect(container.innerHTML).not.toContain('dal-tadka.m4a');
  });

  it('renders not-found state on 404', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockRejectedValue(
      new ApiError(404, 'NOT_FOUND', 'Recipe not found.'),
    );

    renderRecipeRoute('/recipes/missing-id');

    expect(await screen.findByRole('heading', { name: 'Recipe not found' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to My recipes' })).toHaveAttribute(
      'href',
      '/my-recipes',
    );
  });

  it('renders error state and retries loading the recipe', async () => {
    const spy = vi
      .spyOn(apiClient, 'getRecipe')
      .mockRejectedValueOnce(new Error('Temporary outage'))
      .mockResolvedValueOnce(ownerRecipeFixture);
    const user = userEvent.setup();

    renderRecipeRoute('/recipes/rec-dal');

    expect(await screen.findByText('Temporary outage')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" })).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it('resets edit mode when navigating from one recipe to another', async () => {
    const secondRecipe: RecipeDetail = {
      ...ownerRecipeFixture,
      id: 'rec-chai',
      title: 'Ginger Cardamom Masala Chai',
    };
    vi.spyOn(apiClient, 'getRecipe').mockImplementation(async (recipeId) => {
      return recipeId === 'rec-chai' ? secondRecipe : ownerRecipeFixture;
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
    expect(await screen.findByRole('heading', { name: 'Ginger Cardamom Masala Chai' })).toBeInTheDocument();
    expect(screen.queryByRole('form', { name: 'Edit recipe' })).not.toBeInTheDocument();
  });
});
