import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import * as apiClient from '../api/client';
import { MyRecipesPage } from '../features/my-recipes';
import { RecipeDetailPage } from '../features/recipe';
import { VersionConflictError, type RecipeDetail } from '../types/recipe';

const readyRecipe: RecipeDetail = {
  recipeId: 'rec-dal',
  title: "Nani's Yellow Dal Tadka",
  status: 'READY',
  visibility: 'private',
  version: 6,
  createdAt: '2026-12-18T10:15:00Z',
  isOwner: true,
  openQuestionCount: 0,
  ingredients: ['Toor dal', 'Ghee', 'Cumin seeds'],
  highlights: ['Do not let the garlic turn dark brown.'],
  steps: [
    { id: 'step-1', text: 'Rinse the toor dal and pressure cook it.', uncertain: false },
    { id: 'step-2', text: 'Pressure cook until soft and creamy.', uncertain: false },
  ],
  questions: [],
};

const finalisedRecipe: RecipeDetail = {
  ...readyRecipe,
  status: 'FINALISED',
  version: 8,
};

const publicFinalisedRecipe: RecipeDetail = {
  ...finalisedRecipe,
  visibility: 'public',
  version: 9,
  publishedAt: '2026-12-19T09:00:00Z',
};

function renderDetail(
  entry: string | { pathname: string; state?: { readOnly?: boolean } } = '/recipes/rec-dal',
) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/recipes/:id" element={<RecipeDetailPage />} />
        <Route path="/my-recipes" element={<MyRecipesPage />} />
        <Route path="/other-recipes" element={<div>Other Recipes</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('RecipeActions gating and requests', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('shows Edit on READY but hides Finalise while an open question remains', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue({
      ...readyRecipe,
      openQuestionCount: 1,
    });

    renderDetail();

    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });
    expect(screen.getByRole('button', { name: 'Edit' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Publish|Unpublish/ })).not.toBeInTheDocument();
  });

  it('hides content and workflow actions on NEEDS_INPUT/FAILED while keeping Delete', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue({
      ...readyRecipe,
      status: 'NEEDS_INPUT',
      openQuestionCount: 1,
      questions: [
        {
          questionId: 'q1',
          stepId: 'step-1',
          prompt: 'How much dal?',
          template: 'Use {answer} of dal.',
          status: 'OPEN',
        },
      ],
    });
    const { unmount } = renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Publish|Unpublish/ })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Delete' })).toBeInTheDocument();
    unmount();

    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue({
      ...readyRecipe,
      status: 'FAILED',
      errorCode: 'INGEST_FAILED',
    });
    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Delete' })).toBeInTheDocument();
  });

  it('finalises a READY recipe with a single PATCH including the latest version', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(readyRecipe);
    const updateSpy = vi.spyOn(apiClient, 'updateRecipe').mockResolvedValueOnce({
      ...readyRecipe,
      status: 'FINALISED',
      version: 7,
    });

    const user = userEvent.setup();
    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Finalise' }));

    expect(
      await screen.findByText('Recipe finalised. It stays private until you publish it.'),
    ).toBeInTheDocument();
    expect(updateSpy).toHaveBeenCalledTimes(1);
    expect(updateSpy).toHaveBeenCalledWith('rec-dal', { version: 6, finalise: true });
    expect(screen.getByText('Finalised')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Publish' })).toBeInTheDocument();
  });

  it('toggles visibility only on FINALISED recipes and sends one PATCH per operation', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(finalisedRecipe);
    const updateSpy = vi
      .spyOn(apiClient, 'updateRecipe')
      .mockResolvedValueOnce(publicFinalisedRecipe)
      .mockResolvedValueOnce({
        ...publicFinalisedRecipe,
        visibility: 'private',
        version: 10,
        publishedAt: undefined,
      });

    const user = userEvent.setup();
    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Publish' }));

    expect(await screen.findByText(/Recipe is now public/i)).toBeInTheDocument();
    expect(updateSpy).toHaveBeenNthCalledWith(1, 'rec-dal', {
      version: 8,
      visibility: 'public',
    });
    expect(screen.getByText('Public')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Unpublish' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Unpublish' }));

    expect(await screen.findByText('Recipe is now private again.')).toBeInTheDocument();
    expect(updateSpy).toHaveBeenNthCalledWith(2, 'rec-dal', {
      version: 9,
      visibility: 'private',
    });
    expect(screen.getByText('Private')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Publish' })).toBeInTheDocument();
  });

  it('shows an error and retries the same finalise request', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(readyRecipe);
    const updateSpy = vi
      .spyOn(apiClient, 'updateRecipe')
      .mockRejectedValueOnce(new Error('Save interrupted'))
      .mockResolvedValueOnce({ ...readyRecipe, status: 'FINALISED', version: 7 });

    const user = userEvent.setup();
    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Finalise' }));
    expect(await screen.findByText('Save interrupted')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(
      await screen.findByText('Recipe finalised. It stays private until you publish it.'),
    ).toBeInTheDocument();
    expect(updateSpy).toHaveBeenCalledTimes(2);
    expect(updateSpy.mock.calls[1]).toEqual(['rec-dal', { version: 6, finalise: true }]);
  });

  it('reloads the latest recipe on VERSION_CONFLICT and offers only valid actions', async () => {
    const latest: RecipeDetail = {
      ...readyRecipe,
      status: 'NEEDS_INPUT',
      version: 9,
      openQuestionCount: 1,
      steps: [
        { id: 'step-1', text: 'Rinse the toor dal with 1 cup of water.', uncertain: true },
        readyRecipe.steps![1],
      ],
      questions: [
        {
          questionId: 'water',
          stepId: 'step-1',
          prompt: 'How much water did you add?',
          template: 'Rinse the toor dal with {answer} of water.',
          status: 'OPEN',
        },
      ],
    };
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(readyRecipe);
    vi.spyOn(apiClient, 'updateRecipe').mockRejectedValueOnce(new VersionConflictError(latest));

    const user = userEvent.setup();
    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Finalise' }));

    expect(
      await screen.findByText(
        'This recipe changed since you loaded it. The latest version has been loaded.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('Needs your answers')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Open questions (1)' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Finalise' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
  });

  it('shares via clipboard with manual fallback, and prints', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(finalisedRecipe);
    const writeText = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();
    // Override after userEvent.setup(), which installs its own clipboard stub.
    Object.defineProperty(navigator, 'share', { value: undefined, configurable: true });
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    });
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});

    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Share' }));
    expect(await screen.findByText('Link copied!')).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining('/recipes/rec-dal'));

    // Fallback when clipboard rejects.
    writeText.mockRejectedValueOnce(new Error('Permission denied'));
    await user.click(screen.getByRole('button', { name: 'Share' }));
    const shareInput = (await screen.findByLabelText(
      'Shareable recipe link',
    )) as HTMLInputElement;
    expect(shareInput.value).toContain('/recipes/rec-dal');

    await user.click(screen.getByRole('button', { name: 'Print / Save PDF' }));
    expect(printSpy).toHaveBeenCalledTimes(1);
  });

  it('confirms deletion in a dialog, supports Escape, and navigates with a notice after deleting', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(finalisedRecipe);
    vi.spyOn(apiClient, 'listMyRecipes').mockResolvedValue([]);
    const deleteSpy = vi.spyOn(apiClient, 'deleteRecipe').mockResolvedValue(undefined);

    const user = userEvent.setup();
    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Delete' }));
    expect(screen.getByRole('dialog', { name: 'Delete this recipe?' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(deleteSpy).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Delete' }));
    await user.click(screen.getByRole('button', { name: 'Confirm delete' }));

    expect(await screen.findByText(/was deleted/i)).toBeInTheDocument();
    expect(deleteSpy).toHaveBeenCalledWith('rec-dal');
  });

  it('hides Edit, visibility toggle, and Delete in read-only mode while keeping Share and Print', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(publicFinalisedRecipe);

    renderDetail({ pathname: '/recipes/rec-dal', state: { readOnly: true } });
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Publish|Unpublish/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Share' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Print / Save PDF' })).toBeInTheDocument();
  });
});

describe('RecipeEditor', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('validates the title and empty rows before saving', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(readyRecipe);
    const updateSpy = vi.spyOn(apiClient, 'updateRecipe');
    const user = userEvent.setup();

    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });
    await user.click(screen.getByRole('button', { name: 'Edit' }));

    const titleInput = screen.getByLabelText('Recipe title');
    await user.clear(titleInput);
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByText('Recipe title cannot be empty.')).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();

    await user.type(titleInput, 'Grandma Yellow Dal');
    await user.click(screen.getByRole('button', { name: '+ Add ingredient' }));
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(
      await screen.findByText('Each ingredient needs text (or remove empty rows).'),
    ).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText('Ingredient 4'), 'Coriander leaves');
    const stepOne = screen.getByLabelText('Step 1 instructions');
    await user.clear(stepOne);
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(
      await screen.findByText('Each cooking step needs instructions.'),
    ).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();
  });

  it('edits title, ingredients, highlights and existing step text, then saves a full content PATCH', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(readyRecipe);
    const updateSpy = vi.spyOn(apiClient, 'updateRecipe').mockResolvedValueOnce({
      ...readyRecipe,
      title: 'Grandma Yellow Dal',
      ingredients: ['Toor dal', 'Cumin seeds', 'Coriander leaves'],
      highlights: ['Do not let the garlic turn dark brown.', 'Serve hot.'],
      steps: [
        { id: 'step-1', text: 'Simmer the dal gently.', uncertain: false },
        { id: 'step-2', text: 'Pressure cook until soft and creamy.', uncertain: false },
      ],
      version: 7,
    });
    const user = userEvent.setup();

    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });
    await user.click(screen.getByRole('button', { name: 'Edit' }));

    // Unsupported step controls from the old UI must not exist.
    const editor = screen.getByRole('form', { name: 'Edit recipe' });
    expect(within(editor).queryByRole('button', { name: /add step/i })).not.toBeInTheDocument();
    expect(within(editor).queryByRole('button', { name: /remove step/i })).not.toBeInTheDocument();
    expect(
      within(editor).queryByRole('button', {
        name: /\b(add|remove) step\b|\bmove\b|\breorder\b|\bup\b|\bdown\b/i,
      }),
    ).not.toBeInTheDocument();
    // Existing steps keep their IDs: only text inputs exist for them.
    expect(screen.getByLabelText('Step 1 instructions')).toBeInTheDocument();
    expect(screen.getByLabelText('Step 2 instructions')).toBeInTheDocument();

    const titleInput = screen.getByLabelText('Recipe title');
    await user.clear(titleInput);
    await user.type(titleInput, 'Grandma Yellow Dal');

    await user.click(screen.getByRole('button', { name: '+ Add ingredient' }));
    await user.type(screen.getByLabelText('Ingredient 4'), 'Coriander leaves');
    await user.click(screen.getByRole('button', { name: 'Remove ingredient 2' }));

    await user.click(screen.getByRole('button', { name: '+ Add highlight' }));
    await user.type(screen.getByLabelText('Highlight 2'), 'Serve hot.');

    const stepOne = screen.getByLabelText('Step 1 instructions');
    await user.clear(stepOne);
    await user.type(stepOne, 'Simmer the dal gently.');

    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByRole('heading', { name: 'Grandma Yellow Dal' })).toBeInTheDocument();
    expect(screen.getByText('Changes saved!')).toBeInTheDocument();
    expect(screen.queryByRole('form', { name: 'Edit recipe' })).not.toBeInTheDocument();
    expect(screen.getByText('Coriander leaves')).toBeInTheDocument();
    expect(screen.getByText('Serve hot.')).toBeInTheDocument();
    expect(screen.getByText('Simmer the dal gently.')).toBeInTheDocument();

    expect(updateSpy).toHaveBeenCalledTimes(1);
    expect(updateSpy).toHaveBeenCalledWith('rec-dal', {
      version: 6,
      title: 'Grandma Yellow Dal',
      ingredients: ['Toor dal', 'Cumin seeds', 'Coriander leaves'],
      highlights: ['Do not let the garlic turn dark brown.', 'Serve hot.'],
      steps: {
        'step-1': 'Simmer the dal gently.',
        'step-2': 'Pressure cook until soft and creamy.',
      },
    });
  });

  it('sends a FINALISED content edit without visibility/finalise flags so the backend resets it to READY private', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(finalisedRecipe);
    const updateSpy = vi.spyOn(apiClient, 'updateRecipe').mockResolvedValueOnce({
      ...finalisedRecipe,
      title: 'Tadka Dal, Revisited',
      status: 'READY',
      visibility: 'private',
      version: 9,
    });
    const user = userEvent.setup();

    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });
    await user.click(screen.getByRole('button', { name: 'Edit' }));

    const titleInput = screen.getByLabelText('Recipe title');
    await user.clear(titleInput);
    await user.type(titleInput, 'Tadka Dal, Revisited');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(
      await screen.findByRole('heading', { name: 'Tadka Dal, Revisited' }),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Changes saved. The recipe is now private and ready for review again.'),
    ).toBeInTheDocument();
    expect(screen.getByText('Ready to finalise')).toBeInTheDocument();
    expect(screen.getByText('Private')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Finalise' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Publish' })).not.toBeInTheDocument();

    const payload = updateSpy.mock.calls[0][1];
    expect(payload.version).toBe(8);
    expect(payload).not.toHaveProperty('visibility');
    expect(payload).not.toHaveProperty('finalise');
    expect(payload.title).toBe('Tadka Dal, Revisited');
    expect((payload.steps as Record<string, string>)['step-1']).toBe(
      'Rinse the toor dal and pressure cook it.',
    );
  });

  it('shows a save error, keeps edits, and retries successfully', async () => {
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(readyRecipe);
    const updateSpy = vi
      .spyOn(apiClient, 'updateRecipe')
      .mockRejectedValueOnce(new Error('Save interrupted'))
      .mockResolvedValueOnce({ ...readyRecipe, title: 'Retried Dal Title', version: 7 });
    const user = userEvent.setup();

    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });
    await user.click(screen.getByRole('button', { name: 'Edit' }));

    const titleInput = screen.getByLabelText('Recipe title');
    await user.clear(titleInput);
    await user.type(titleInput, 'Retried Dal Title');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByText('Save interrupted')).toBeInTheDocument();
    expect(screen.getByLabelText('Recipe title')).toHaveValue('Retried Dal Title');

    await user.click(screen.getByRole('button', { name: 'Retry save' }));
    expect(await screen.findByRole('heading', { name: 'Retried Dal Title' })).toBeInTheDocument();
    expect(updateSpy).toHaveBeenCalledTimes(2);
  });

  it('reloads latest detail and closes the editor on VERSION_CONFLICT while saving', async () => {
    const latest: RecipeDetail = {
      ...readyRecipe,
      title: 'Edited In Another Tab',
      version: 10,
    };
    vi.spyOn(apiClient, 'getRecipe').mockResolvedValue(readyRecipe);
    vi.spyOn(apiClient, 'updateRecipe').mockRejectedValueOnce(new VersionConflictError(latest));
    const user = userEvent.setup();

    renderDetail();
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });
    await user.click(screen.getByRole('button', { name: 'Edit' }));
    await user.type(screen.getByLabelText('Recipe title'), ' plus my edit');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(
      await screen.findByRole('heading', { name: 'Edited In Another Tab' }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('form', { name: 'Edit recipe' })).not.toBeInTheDocument();
    expect(
      screen.getByText(
        'This recipe changed since you loaded it. The latest version has been loaded.',
      ),
    ).toBeInTheDocument();
  });
});
