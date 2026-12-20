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

function makeSummary(overrides: Partial<RecipeSummary> = {}): RecipeSummary {
  return {
    recipeId: 'rec-1',
    title: "Nani's Yellow Dal Tadka",
    status: 'NEEDS_INPUT',
    visibility: 'private',
    version: 4,
    createdAt: '2026-12-18T10:15:00Z',
    isOwner: true,
    openQuestionCount: 0,
    ...overrides,
  };
}

function setDocumentHidden(value: boolean) {
  Object.defineProperty(document, 'hidden', { configurable: true, value });
}

describe('MyRecipesPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    setDocumentHidden(false);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
    setDocumentHidden(false);
  });

  it('renders Backend A summary fields: status, visibility, open questions, error code, date', async () => {
    const recipes: RecipeSummary[] = [
      makeSummary({ openQuestionCount: 2 }),
      makeSummary({
        recipeId: 'rec-public',
        title: 'Ginger Chai',
        status: 'FINALISED',
        visibility: 'public',
        publishedAt: '2026-12-19T09:00:00Z',
      }),
      makeSummary({
        recipeId: 'rec-failed',
        title: 'Broken Recording',
        status: 'FAILED',
        errorCode: 'TRANSCRIBE_TIMEOUT',
      }),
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
    expect(screen.getByText('Needs your answers')).toBeInTheDocument();
    expect(screen.getAllByText('Private')).toHaveLength(2);
    expect(screen.getByText('2 open questions')).toBeInTheDocument();
    expect(screen.getByText('Finalised')).toBeInTheDocument();
    expect(screen.getByText('Public')).toBeInTheDocument();
    expect(screen.getByText('Failed')).toBeInTheDocument();
    expect(screen.getByText('Error: TRANSCRIBE_TIMEOUT')).toBeInTheDocument();
    expect(screen.getAllByText(/2026/)).toHaveLength(3);
    // No author or updatedAt are shown because Backend A never returns them.
    expect(screen.queryByText(/By /)).not.toBeInTheDocument();
    expect(screen.queryByText(/updated/i)).not.toBeInTheDocument();

    await user.click(cardLink);
    expect(await screen.findByTestId('recipe-id')).toHaveTextContent('rec-1');
    expect(screen.getByTestId('recipe-readonly')).toHaveTextContent('false');
  });

  it('shows uploaded and deleted notices from route state', async () => {
    vi.spyOn(apiClient, 'listMyRecipes').mockResolvedValue([]);
    render(
      <MemoryRouter
        initialEntries={[
          { pathname: '/my-recipes', state: { uploadedTitle: 'Crispy Dosa' } },
        ]}
      >
        <MyRecipesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Crispy Dosa/)).toBeInTheDocument();
    expect(screen.getByText(/was uploaded/i)).toBeInTheDocument();
  });

  it('shows the deleted notice and hides it when dismissed', async () => {
    vi.spyOn(apiClient, 'listMyRecipes').mockResolvedValue([]);
    const user = userEvent.setup();
    render(
      <MemoryRouter
        initialEntries={[
          { pathname: '/my-recipes', state: { deletedTitle: 'Old Chai' } },
        ]}
      >
        <MyRecipesPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Old Chai/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByText(/Old Chai/)).not.toBeInTheDocument();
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
    expect(screen.getByRole('link', { name: 'Upload your first recording' })).toHaveAttribute(
      'href',
      '/upload',
    );
  });

  it('shows error state and retries successfully', async () => {
    const spy = vi
      .spyOn(apiClient, 'listMyRecipes')
      .mockRejectedValueOnce(new Error('Network down'))
      .mockResolvedValueOnce([makeSummary({ recipeId: 'rec-2', title: 'Recovered Khichdi', status: 'READY' })]);

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/my-recipes']}>
        <MyRecipesPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText('Network down')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByText('Recovered Khichdi')).toBeInTheDocument();
    expect(screen.getByText('Ready to finalise')).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it('polls only while a recipe is AWAITING_UPLOAD/PROCESSING and stops on READY', async () => {
    vi.useFakeTimers();
    vi.stubEnv('VITE_POLL_INTERVAL_MS', '500');

    const processing = makeSummary({ recipeId: 'rec-proc', status: 'PROCESSING', title: 'Fresh Curry' });
    const ready = makeSummary({ recipeId: 'rec-proc', status: 'READY', title: 'Fresh Curry' });

    const spy = vi
      .spyOn(apiClient, 'listMyRecipes')
      .mockResolvedValueOnce([processing])
      .mockResolvedValueOnce([ready]);

    render(
      <MemoryRouter initialEntries={['/my-recipes']}>
        <MyRecipesPage />
      </MemoryRouter>,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByText('Processing')).toBeInTheDocument();
    expect(screen.getByText(/Refreshing status/i)).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(screen.getByText('Ready to finalise')).toBeInTheDocument();
    expect(screen.queryByText(/Refreshing status/i)).not.toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);

    // Past the interval polling must have stopped.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it('pauses polling while the tab is hidden and refreshes when it becomes visible again', async () => {
    vi.useFakeTimers();
    vi.stubEnv('VITE_POLL_INTERVAL_MS', '500');

    const spy = vi
      .spyOn(apiClient, 'listMyRecipes')
      .mockResolvedValue([makeSummary({ status: 'PROCESSING', title: 'Slow Roast' })]);

    render(
      <MemoryRouter initialEntries={['/my-recipes']}>
        <MyRecipesPage />
      </MemoryRouter>,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(spy).toHaveBeenCalledTimes(1);

    // One interval tick polls normally.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(spy).toHaveBeenCalledTimes(2);

    // Hide the tab before the next due tick: no request is sent.
    setDocumentHidden(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(spy).toHaveBeenCalledTimes(2);

    // Becoming visible polls again promptly.
    setDocumentHidden(false);
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'));
      await vi.advanceTimersByTimeAsync(0);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(spy).toHaveBeenCalledTimes(2 + 1);
  });

  it('keeps the list and offers retry when a background poll fails', async () => {
    vi.useFakeTimers();
    vi.stubEnv('VITE_POLL_INTERVAL_MS', '500');

    vi.spyOn(apiClient, 'listMyRecipes')
      .mockResolvedValueOnce([makeSummary({ status: 'PROCESSING', title: 'Flaky Poll' })])
      .mockRejectedValueOnce(new Error('Poll failed'))
      .mockResolvedValueOnce([makeSummary({ status: 'PROCESSING', title: 'Flaky Poll' })]);

    render(
      <MemoryRouter initialEntries={['/my-recipes']}>
        <MyRecipesPage />
      </MemoryRouter>,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });

    expect(screen.getByText('Flaky Poll')).toBeInTheDocument();
    expect(screen.getByText(/Couldn't refresh recipe status/i)).toBeInTheDocument();
  });
});

describe('PublicRecipesPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('sorts by publishedAt newest first, labels ownership, and marks non-owner links read-only', async () => {
    const publicRecipes: RecipeSummary[] = [
      makeSummary({
        recipeId: 'pub-older',
        title: 'Pepper Tomato Rasam',
        status: 'FINALISED',
        visibility: 'public',
        publishedAt: '2026-12-16T18:25:00Z',
        isOwner: false,
      }),
      makeSummary({
        recipeId: 'pub-own',
        title: 'My Published Chai',
        status: 'FINALISED',
        visibility: 'public',
        publishedAt: '2026-12-18T09:00:00Z',
        isOwner: true,
      }),
      makeSummary({
        recipeId: 'pub-newer',
        title: 'Quick Kanda Poha',
        status: 'FINALISED',
        visibility: 'public',
        publishedAt: '2026-12-19T07:45:00Z',
        isOwner: false,
      }),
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
    expect(cards).toHaveLength(3);
    expect(cards[0]).toHaveTextContent('Quick Kanda Poha');
    expect(cards[0]).toHaveTextContent('Read-only');
    expect(cards[0]).not.toHaveTextContent(/By /);
    expect(cards[1]).toHaveTextContent('My Published Chai');
    expect(cards[1]).toHaveTextContent('Your recipe');
    expect(cards[2]).toHaveTextContent('Pepper Tomato Rasam');
    expect(document.querySelectorAll('time')).toHaveLength(3);

    await user.click(cards[0]);
    expect(await screen.findByTestId('recipe-id')).toHaveTextContent('pub-newer');
    expect(screen.getByTestId('recipe-readonly')).toHaveTextContent('true');
  });

  it('opens an own public recipe without forcing read-only', async () => {
    vi.spyOn(apiClient, 'listPublicRecipes').mockResolvedValue([
      makeSummary({
        recipeId: 'pub-own',
        title: 'My Published Chai',
        status: 'FINALISED',
        visibility: 'public',
        publishedAt: '2026-12-18T09:00:00Z',
        isOwner: true,
      }),
    ]);

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/other-recipes']}>
        <Routes>
          <Route path="/other-recipes" element={<PublicRecipesPage />} />
          <Route path="/recipes/:id" element={<RecipeRouteEcho />} />
        </Routes>
      </MemoryRouter>,
    );

    await user.click(await screen.findByRole('link', { name: /My Published Chai/ }));
    expect(await screen.findByTestId('recipe-id')).toHaveTextContent('pub-own');
    expect(screen.getByTestId('recipe-readonly')).toHaveTextContent('false');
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

describe('Recipe title search', () => {
  it.each([
    [MyRecipesPage, 'listMyRecipes'],
    [PublicRecipesPage, 'listPublicRecipes'],
  ] as const)('filters and clears the loaded cards in %s without a network request', async (Page, method) => {
    const list = vi.spyOn(apiClient, method).mockResolvedValue([
      makeSummary({ title: 'Ginger Chai' }),
      makeSummary({ recipeId: 'rec-2', title: 'Masala Dosa' }),
    ]);
    const user = userEvent.setup();
    render(<MemoryRouter><Page /></MemoryRouter>);
    const input = await screen.findByRole('searchbox');
    await user.type(input, '  gER  ch  ');
    expect(screen.getByText('Ginger Chai')).toBeInTheDocument();
    expect(screen.queryByText('Masala Dosa')).not.toBeInTheDocument();
    await user.type(input, 'xyz');
    expect(screen.getByText(/No matching recipes/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Clear' }));
    expect(input).toHaveFocus();
    expect(screen.getByText('Masala Dosa')).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(1);
    list.mockRestore();
  });
});
