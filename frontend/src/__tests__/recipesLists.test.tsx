import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation, useParams } from 'react-router-dom';
import * as apiClient from '../api/client';
import { MyRecipesPage } from '../features/my-recipes';
import { PublicRecipesPage } from '../features/public-recipes';
import type { RecipeSummary } from '../types/recipe';

function RecipeRouteEcho() {
  const { id } = useParams();
  const location = useLocation();
  const readOnly = Boolean((location.state as { readOnly?: boolean } | null)?.readOnly);
  return (
    <div>
      <span data-testid="recipe-id">{id}</span>
      <span data-testid="recipe-readonly">{String(readOnly)}</span>
    </div>
  );
}

describe('MyRecipesPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
  });

  it('renders recipe cards with title, date, and StatusBadge and links to /recipes/:id', async () => {
    const recipes: RecipeSummary[] = [
      {
        id: 'rec-1',
        title: "Nani's Yellow Dal Tadka",
        createdAt: '2026-12-18T10:15:00Z',
        updatedAt: '2026-12-18T10:22:00Z',
        status: 'needs_review',
        isPublic: false,
        authorName: 'Demo Cook',
      },
    ];
    vi.spyOn(apiClient, 'listMyRecipes').mockResolvedValue(recipes);

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/my-recipes']}>
        <Routes>
          <Route path="/my-recipes" element={<MyRecipesPage />} />
          <Route path="/recipes/:id" element={<RecipeRouteEcho />} />
        </Routes>
      </MemoryRouter>,
    );

    const cardLink = await screen.findByRole('link', { name: /Nani's Yellow Dal Tadka/i });
    expect(screen.getByText('Needs review')).toBeInTheDocument();
    expect(screen.getByText(/2026/)).toBeInTheDocument();

    await user.click(cardLink);
    expect(await screen.findByTestId('recipe-id')).toHaveTextContent('rec-1');
    expect(screen.getByTestId('recipe-readonly')).toHaveTextContent('false');
  });

  it('shows empty state with CTA to /upload', async () => {
    vi.spyOn(apiClient, 'listMyRecipes').mockResolvedValue([]);

    render(
      <MemoryRouter initialEntries={['/my-recipes']}>
        <Routes>
          <Route path="/my-recipes" element={<MyRecipesPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'No recipes yet' })).toBeInTheDocument();
    const uploadLink = screen.getByRole('link', { name: 'Upload your first recording' });
    expect(uploadLink).toHaveAttribute('href', '/upload');
  });

  it('shows error state and retries successfully', async () => {
    const spy = vi
      .spyOn(apiClient, 'listMyRecipes')
      .mockRejectedValueOnce(new Error('Network down'))
      .mockResolvedValueOnce([
        {
          id: 'rec-2',
          title: 'Recovered Khichdi',
          createdAt: '2026-12-19T12:00:00Z',
          updatedAt: '2026-12-19T12:05:00Z',
          status: 'finalised',
          isPublic: true,
          authorName: 'Demo Cook',
        },
      ]);

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/my-recipes']}>
        <MyRecipesPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText('Network down')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByText('Recovered Khichdi')).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it('polls while a recipe is processing and stops once it leaves processing', async () => {
    vi.useFakeTimers();
    vi.stubEnv('VITE_POLL_INTERVAL_MS', '500');

    const processingRecipe: RecipeSummary = {
      id: 'rec-proc',
      title: 'Freshly Uploaded Curry',
      createdAt: '2026-12-20T01:00:00Z',
      updatedAt: '2026-12-20T01:00:00Z',
      status: 'processing',
      isPublic: false,
      authorName: 'Demo Cook',
    };
    const finalisedRecipe: RecipeSummary = {
      ...processingRecipe,
      status: 'finalised',
      updatedAt: '2026-12-20T01:01:00Z',
    };

    const spy = vi
      .spyOn(apiClient, 'listMyRecipes')
      .mockResolvedValueOnce([processingRecipe])
      .mockResolvedValueOnce([finalisedRecipe]);

    render(
      <MemoryRouter initialEntries={['/my-recipes']}>
        <MyRecipesPage />
      </MemoryRouter>,
    );

    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByText('Processing')).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(screen.getByText('Finalised')).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);

    // Advance well past the interval — polling must have stopped
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(spy).toHaveBeenCalledTimes(2);
  });
});

describe('PublicRecipesPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('sorts public recipes newest first, shows author, and opens read-only', async () => {
    const publicRecipes: RecipeSummary[] = [
      {
        id: 'pub-older',
        title: 'Pepper Tomato Rasam',
        createdAt: '2026-12-16T18:10:00Z',
        updatedAt: '2026-12-16T18:25:00Z',
        status: 'finalised',
        isPublic: true,
        authorName: 'Arjun Nair',
      },
      {
        id: 'pub-newer',
        title: 'Quick Kanda Poha',
        createdAt: '2026-12-19T07:30:00Z',
        updatedAt: '2026-12-19T07:45:00Z',
        status: 'finalised',
        isPublic: true,
        authorName: 'Meera Kulkarni',
      },
    ];
    vi.spyOn(apiClient, 'listPublicRecipes').mockResolvedValue(publicRecipes);

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/other-recipes']}>
        <Routes>
          <Route path="/other-recipes" element={<PublicRecipesPage />} />
          <Route path="/recipes/:id" element={<RecipeRouteEcho />} />
        </Routes>
      </MemoryRouter>,
    );

    const cards = await screen.findAllByRole('link');
    expect(cards).toHaveLength(2);
    expect(cards[0]).toHaveTextContent('Quick Kanda Poha');
    expect(cards[0]).toHaveTextContent('By Meera Kulkarni');
    expect(cards[1]).toHaveTextContent('Pepper Tomato Rasam');
    expect(cards[1]).toHaveTextContent('By Arjun Nair');

    await user.click(cards[0]);
    expect(await screen.findByTestId('recipe-id')).toHaveTextContent('pub-newer');
    expect(screen.getByTestId('recipe-readonly')).toHaveTextContent('true');
  });

  it('shows empty state when there are no public recipes', async () => {
    vi.spyOn(apiClient, 'listPublicRecipes').mockResolvedValue([]);

    render(
      <MemoryRouter initialEntries={['/other-recipes']}>
        <PublicRecipesPage />
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'No public recipes yet' })).toBeInTheDocument();
  });

  it('shows error state and retries when loading public recipes fails', async () => {
    const spy = vi
      .spyOn(apiClient, 'listPublicRecipes')
      .mockRejectedValueOnce(new Error('Server busy'))
      .mockResolvedValueOnce([]);

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/other-recipes']}>
        <PublicRecipesPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText('Server busy')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByRole('heading', { name: 'No public recipes yet' })).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });
});
