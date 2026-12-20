import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import * as apiClient from '../api/client';
import { resetMockStore } from '../api/mockAdapter';
import { MyRecipesPage } from '../features/my-recipes';
import { UploadPage } from '../features/upload';
import { MAX_AUDIO_FILE_SIZE_BYTES, validateAudioFile } from '../features/upload/validation';
import { ApiError } from '../types/recipe';

describe('validateAudioFile', () => {
  it('rejects missing, unsupported, empty, and oversized files', () => {
    expect(validateAudioFile(null)).toMatch(/choose an audio recording/i);

    const empty = new File([], 'empty.mp3', { type: 'audio/mpeg' });
    expect(validateAudioFile(empty)).toMatch(/empty/i);

    const badType = new File(['hello'], 'notes.txt', { type: 'text/plain' });
    expect(validateAudioFile(badType)).toMatch(/unsupported file format/i);

    const oversized = new File(['x'], 'huge.wav', { type: 'audio/wav' });
    Object.defineProperty(oversized, 'size', { value: MAX_AUDIO_FILE_SIZE_BYTES + 1 });
    expect(validateAudioFile(oversized)).toMatch(/too large/i);
  });

  it('accepts valid audio files including m4a without explicit MIME type', () => {
    const mp3 = new File(['audio-bytes'], 'chai.mp3', { type: 'audio/mpeg' });
    const m4a = new File(['audio-bytes'], 'dal.m4a', { type: '' });
    expect(validateAudioFile(mp3)).toBeNull();
    expect(validateAudioFile(m4a)).toBeNull();
  });
});

describe('UploadPage', () => {
  beforeEach(() => {
    resetMockStore();
    vi.restoreAllMocks();
    apiClient.setUserContextProvider(() => ({ id: 'demo-user', name: 'Demo Cook' }));
  });

  it('shows validation errors for missing title and file', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/upload']}>
        <UploadPage />
      </MemoryRouter>,
    );

    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(await screen.findByText('Please enter a title for your recipe.')).toBeInTheDocument();
    expect(screen.getByText('Please choose an audio recording.')).toBeInTheDocument();
  });

  it('creates recipe upload URL, uploads with progress, and shows new recipe in My Recipes as Processing', async () => {
    const user = userEvent.setup();
    const createSpy = vi.spyOn(apiClient, 'createRecipeUpload');
    const uploadSpy = vi
      .spyOn(apiClient, 'uploadAudioToUrl')
      .mockImplementationOnce(async (_url, _file, onProgress) => {
        onProgress?.(55);
        await new Promise((resolve) => setTimeout(resolve, 20));
        onProgress?.(100);
      });

    render(
      <MemoryRouter initialEntries={['/upload']}>
        <Routes>
          <Route path="/upload" element={<UploadPage />} />
          <Route path="/my-recipes" element={<MyRecipesPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText('Recipe title'), 'Crispy Masala Dosa');
    const audioFile = new File(['fake-audio'], 'dosa.mp3', { type: 'audio/mpeg' });
    await user.upload(screen.getByLabelText('Audio recording'), audioFile);
    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(await screen.findByRole('progressbar', { name: 'Audio upload progress' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'My recipes' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Crispy Masala Dosa' })).toBeInTheDocument();
    expect(screen.getByText(/was uploaded and is now processing/i)).toBeInTheDocument();
    expect(screen.getByText('Processing')).toBeInTheDocument();

    expect(createSpy).toHaveBeenCalledTimes(1);
    expect(uploadSpy).toHaveBeenCalledTimes(1);
  });

  it('retries direct storage upload using the same upload URL after a failure', async () => {
    const user = userEvent.setup();
    const createSpy = vi.spyOn(apiClient, 'createRecipeUpload').mockResolvedValue({
      recipeId: 'rec-retry-1',
      uploadUrl: 'https://storage.example.com/presigned-put',
      status: 'processing',
    });
    const uploadSpy = vi
      .spyOn(apiClient, 'uploadAudioToUrl')
      .mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'Upload interrupted.'))
      .mockResolvedValueOnce(undefined);

    vi.spyOn(apiClient, 'listMyRecipes').mockResolvedValue([
      {
        id: 'rec-retry-1',
        title: 'Smoky Baingan Bharta',
        createdAt: '2026-12-20T01:30:00Z',
        updatedAt: '2026-12-20T01:30:00Z',
        status: 'processing',
        isPublic: false,
        authorName: 'Demo Cook',
      },
    ]);

    render(
      <MemoryRouter initialEntries={['/upload']}>
        <Routes>
          <Route path="/upload" element={<UploadPage />} />
          <Route path="/my-recipes" element={<MyRecipesPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText('Recipe title'), 'Smoky Baingan Bharta');
    const audioFile = new File(['fake-audio'], 'bharta.m4a', { type: 'audio/mp4' });
    await user.upload(screen.getByLabelText('Audio recording'), audioFile);
    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(await screen.findByText(/Upload interrupted\./i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry upload' }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'My recipes' })).toBeInTheDocument();
    });
    expect(await screen.findByRole('heading', { name: 'Smoky Baingan Bharta' })).toBeInTheDocument();

    // Must NOT create a duplicate recipe record on retry
    expect(createSpy).toHaveBeenCalledTimes(1);
    expect(uploadSpy).toHaveBeenCalledTimes(2);
    expect(uploadSpy).toHaveBeenLastCalledWith(
      'https://storage.example.com/presigned-put',
      audioFile,
      expect.any(Function),
    );
  });
});
