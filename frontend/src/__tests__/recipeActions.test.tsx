import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import * as apiClient from '../api/client';
import { resetMockStore } from '../api/mockAdapter';
import { MyRecipesPage } from '../features/my-recipes';
import { RecipeDetailPage } from '../features/recipe';

function renderDetail(
  entry: string | { pathname: string; state?: { readOnly?: boolean } } = '/recipes/mock-dal-tadka',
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

describe('RecipeActions & RecipeEditor', () => {
  beforeEach(() => {
    resetMockStore();
    vi.restoreAllMocks();
    apiClient.setUserContextProvider(() => ({ id: 'demo-user', name: 'Demo Cook' }));
  });

  it('edits title, ingredients, and steps with validation and saves via updateRecipe', async () => {
    const user = userEvent.setup();
    const updateSpy = vi.spyOn(apiClient, 'updateRecipe');

    renderDetail('/recipes/mock-dal-tadka');
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Edit' }));

    const titleInput = screen.getByLabelText('Recipe title');
    await user.clear(titleInput);
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByText('Recipe title cannot be empty.')).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();

    await user.type(titleInput, 'Grandma Yellow Dal');
    await user.click(screen.getByRole('button', { name: '+ Add ingredient' }));
    await user.type(screen.getByLabelText('Ingredient 7 name'), 'Coriander leaves');
    await user.type(screen.getByLabelText('Ingredient 7 quantity'), '2 tbsp');

    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByRole('heading', { name: 'Grandma Yellow Dal' })).toBeInTheDocument();
    expect(screen.getByText('Changes saved!')).toBeInTheDocument();
    expect(screen.getByText('Coriander leaves')).toBeInTheDocument();
    expect(updateSpy).toHaveBeenCalledTimes(1);
  });

  it('shows error and retries saving edits when updateRecipe fails', async () => {
    const user = userEvent.setup();
    const realUpdate = apiClient.updateRecipe;
    const updateSpy = vi
      .spyOn(apiClient, 'updateRecipe')
      .mockRejectedValueOnce(new Error('Save interrupted'))
      .mockImplementationOnce(realUpdate);

    renderDetail('/recipes/mock-dal-tadka');
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Edit' }));
    const titleInput = screen.getByLabelText('Recipe title');
    await user.clear(titleInput);
    await user.type(titleInput, 'Retried Dal Title');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByText('Save interrupted')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry save' }));

    expect(await screen.findByRole('heading', { name: 'Retried Dal Title' })).toBeInTheDocument();
    expect(updateSpy).toHaveBeenCalledTimes(2);
  });

  it('toggles visibility between private and public', async () => {
    const user = userEvent.setup();
    const updateSpy = vi.spyOn(apiClient, 'updateRecipe');

    renderDetail('/recipes/mock-dal-tadka');
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Make public' }));
    expect(await screen.findByText(/now public/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Make private' })).toBeInTheDocument();
    expect(updateSpy).toHaveBeenCalledWith('mock-dal-tadka', { isPublic: true });
  });

  it('shares link via clipboard and falls back gracefully when clipboard is unavailable', async () => {
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'share', { value: undefined, configurable: true });
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    });

    renderDetail('/recipes/mock-dal-tadka');
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Share' }));
    expect(await screen.findByText('Link copied!')).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining('/recipes/mock-dal-tadka'));

    // Fallback when clipboard rejects
    writeText.mockRejectedValueOnce(new Error('Permission denied'));
    await user.click(screen.getByRole('button', { name: 'Share' }));
    const shareInput = (await screen.findByLabelText('Shareable recipe link')) as HTMLInputElement;
    expect(shareInput.value).toContain('/recipes/mock-dal-tadka');
  });

  it('triggers window.print when Print is clicked', async () => {
    const user = userEvent.setup();
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});

    renderDetail('/recipes/mock-dal-tadka');
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    await user.click(screen.getByRole('button', { name: 'Print' }));
    expect(printSpy).toHaveBeenCalledTimes(1);
  });

  it('confirms deletion in a dialog, cancels cleanly, and deletes + navigates on confirm', async () => {
    const user = userEvent.setup();
    const deleteSpy = vi.spyOn(apiClient, 'deleteRecipe');

    renderDetail('/recipes/mock-dal-tadka');
    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });

    // Cancel leaves recipe intact and dialog focuses Cancel + supports Escape
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    expect(screen.getByRole('dialog', { name: 'Delete this recipe?' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(deleteSpy).not.toHaveBeenCalled();

    // Confirm deletes and navigates to /my-recipes with notice
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    await user.click(screen.getByRole('button', { name: 'Confirm delete' }));

    expect(await screen.findByRole('heading', { name: 'My recipes' })).toBeInTheDocument();
    expect(await screen.findByText(/was deleted\./i)).toBeInTheDocument();
    expect(deleteSpy).toHaveBeenCalledWith('mock-dal-tadka');
  });

  it('hides Edit, visibility toggle, and Delete in read-only mode while keeping Share and Print', async () => {
    renderDetail({
      pathname: '/recipes/mock-dal-tadka',
      state: { readOnly: true },
    });

    await screen.findByRole('heading', { name: "Nani's Yellow Dal Tadka" });
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Make (public|private)/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Share' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Print' })).toBeInTheDocument();
  });
});
