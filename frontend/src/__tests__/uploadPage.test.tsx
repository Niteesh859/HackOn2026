import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation, useParams } from 'react-router-dom';
import * as apiClient from '../api/client';
import { resetMockStore } from '../api/mockAdapter';
import { UploadPage } from '../features/upload';
import {
  MAX_AUDIO_FILE_SIZE_BYTES,
  normalizeAudioContentType,
  validateAudioFile,
} from '../features/upload/validation';
import { ApiError } from '../types/recipe';

function RecipeRouteEcho() {
  const { id } = useParams();
  const location = useLocation();
  const state = location.state as { uploaded?: boolean; uploadedTitle?: string } | null;
  return (
    <div>
      <span data-testid="recipe-id">{id}</span>
      <span data-testid="recipe-uploaded">{String(Boolean(state?.uploaded))}</span>
      <span data-testid="recipe-title">{state?.uploadedTitle ?? ''}</span>
    </div>
  );
}

function renderUploadRoute() {
  return render(
    <MemoryRouter initialEntries={['/upload']}>
      <Routes>
        <Route path="/upload" element={<UploadPage />} />
        <Route path="/recipes/:id" element={<RecipeRouteEcho />} />
        <Route path="/my-recipes" element={<div>My Recipes</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

function makeFile(name: string, type: string, content = 'fake-audio'): File {
  return new File([content], name, { type });
}

function setFileSize(file: File, size: number): File {
  Object.defineProperty(file, 'size', { value: size });
  return file;
}

describe('upload validation', () => {
  it('normalizes MIME types by stripping codec parameters and accepting Backend A aliases', () => {
    expect(normalizeAudioContentType(makeFile('a.webm', 'audio/webm;codecs=opus'))).toBe(
      'audio/webm',
    );
    expect(normalizeAudioContentType(makeFile('a.mp3', 'audio/mpeg'))).toBe('audio/mpeg');
    expect(normalizeAudioContentType(makeFile('a.m4a', 'audio/x-m4a'))).toBe('audio/mp4');
    expect(normalizeAudioContentType(makeFile('a.wav', 'audio/x-wav'))).toBe('audio/wav');
    expect(normalizeAudioContentType(makeFile('a.mp4', 'audio/mp4; codecs=mp4a.40.2'))).toBe(
      'audio/mp4',
    );
    // No MIME type from the browser: fall back to the extension.
    expect(normalizeAudioContentType(makeFile('dal.m4a', ''))).toBe('audio/mp4');
    expect(normalizeAudioContentType(makeFile('dal.wav', ''))).toBe('audio/wav');
    expect(normalizeAudioContentType(makeFile('dal.ogg', ''))).toBeNull();
    // Explicit unsupported types never fall back to the extension.
    expect(normalizeAudioContentType(makeFile('dal.mp3', 'audio/ogg'))).toBeNull();
    expect(normalizeAudioContentType(makeFile('dal.mp4', 'video/mp4'))).toBeNull();
    expect(normalizeAudioContentType(makeFile('notes.txt', 'text/plain'))).toBeNull();
  });

  it('rejects missing, empty, unsupported, and files over 25 MiB', async () => {
    expect(validateAudioFile(null)).toMatch(/choose an audio recording/i);

    const empty = makeFile('empty.mp3', 'audio/mpeg', '');
    expect(validateAudioFile(empty)).toMatch(/empty/i);

    expect(validateAudioFile(makeFile('notes.txt', 'text/plain'))).toMatch(/unsupported audio format/i);
    expect(validateAudioFile(makeFile('song.ogg', 'audio/ogg'))).toMatch(/unsupported audio format/i);

    const oversized = setFileSize(makeFile('huge.wav', 'audio/wav'), MAX_AUDIO_FILE_SIZE_BYTES + 1);
    expect(validateAudioFile(oversized)).toMatch(/too large/i);

    const atLimit = setFileSize(makeFile('limit.wav', 'audio/wav'), MAX_AUDIO_FILE_SIZE_BYTES);
    expect(MAX_AUDIO_FILE_SIZE_BYTES).toBe(26_214_400);
    expect(validateAudioFile(atLimit)).toBeNull();
    expect(validateAudioFile(makeFile('chai.mp3', 'audio/mpeg'))).toBeNull();
    expect(validateAudioFile(makeFile('dal.m4a', ''))).toBeNull();
  });
});

describe('UploadPage', () => {
  beforeEach(() => {
    resetMockStore();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    vi.stubEnv('VITE_DEMO', '');
    vi.stubEnv('VITE_USE_MOCK', '');
    vi.stubEnv('VITE_API_BASE_URL', '');
    apiClient.setUserContextProvider(() => ({ id: 'demo-user', name: 'Demo Cook' }));
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('requires a file but allows an optional title, showing inline errors', async () => {
    const user = userEvent.setup();
    const createSpy = vi.spyOn(apiClient, 'createRecipeUpload');
    renderUploadRoute();

    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(await screen.findByText('Please choose an audio recording.')).toBeInTheDocument();
    expect(screen.queryByText(/title/i, { selector: '.field-error' })).not.toBeInTheDocument();
    expect(createSpy).not.toHaveBeenCalled();

    // A title longer than 120 characters is rejected client-side.
    const titleInput = screen.getByLabelText('Recipe title');
    expect(titleInput).not.toBeRequired();
    fireEvent.change(titleInput, { target: { value: 'x'.repeat(121) } });
    await user.upload(screen.getByLabelText('Audio recording'), makeFile('dosa.mp3', 'audio/mpeg'));
    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(await screen.findByText('Keep the title to 120 characters or fewer.')).toBeInTheDocument();
    expect(createSpy).not.toHaveBeenCalled();
  });

  it('creates the record with normalized MIME, PUTs bytes with progress, and opens the recipe', async () => {
    const user = userEvent.setup();
    const createSpy = vi.spyOn(apiClient, 'createRecipeUpload');
    const uploadSpy = vi
      .spyOn(apiClient, 'uploadAudioToUrl')
      .mockImplementationOnce(async (_upload, _file, onProgress) => {
        onProgress?.(55);
        await new Promise((resolve) => setTimeout(resolve, 20));
        onProgress?.(100);
      });

    renderUploadRoute();

    await user.type(screen.getByLabelText('Recipe title'), '  Crispy Masala Dosa  ');
    const audioFile = makeFile('dosa.webm', 'audio/webm;codecs=opus');
    await user.upload(screen.getByLabelText('Audio recording'), audioFile);
    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(
      await screen.findByRole('progressbar', { name: 'Audio upload progress' }),
    ).toBeInTheDocument();

    const recipeId = await screen.findByTestId('recipe-id');
    expect(recipeId.textContent).toMatch(/^mock-/);
    expect(screen.getByTestId('recipe-uploaded')).toHaveTextContent('true');
    expect(screen.getByTestId('recipe-title')).toHaveTextContent('Crispy Masala Dosa');

    expect(createSpy).toHaveBeenCalledTimes(1);
    expect(createSpy).toHaveBeenCalledWith({
      title: 'Crispy Masala Dosa',
      fileName: 'dosa.webm',
      contentType: 'audio/webm',
      fileSize: audioFile.size,
    });
    expect(uploadSpy).toHaveBeenCalledTimes(1);
    expect(uploadSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        recipeId: recipeId.textContent,
        uploadMethod: 'PUT',
        requiredHeaders: { 'Content-Type': 'audio/webm' },
      }),
      audioFile,
      expect.any(Function),
    );
  });

  it('omits a blank title so the generated title is kept', async () => {
    const user = userEvent.setup();
    const createSpy = vi.spyOn(apiClient, 'createRecipeUpload');
    const uploadSpy = vi.spyOn(apiClient, 'uploadAudioToUrl').mockResolvedValue(undefined);
    renderUploadRoute();

    await user.type(screen.getByLabelText('Recipe title'), '   ');
    await user.upload(screen.getByLabelText('Audio recording'), makeFile('dal.m4a', ''));
    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(await screen.findByTestId('recipe-id')).toBeInTheDocument();
    expect(createSpy).toHaveBeenCalledWith({
      fileName: 'dal.m4a',
      contentType: 'audio/mp4',
      fileSize: 10,
    });
    expect(createSpy.mock.calls[0][0]).not.toHaveProperty('title');
    expect(uploadSpy).toHaveBeenCalledTimes(1);
  });

  it('retries the direct upload with the same record and bytes after a network failure', async () => {
    const user = userEvent.setup();
    const createSpy = vi.spyOn(apiClient, 'createRecipeUpload');
    const uploadSpy = vi
      .spyOn(apiClient, 'uploadAudioToUrl')
      .mockRejectedValueOnce(
        new ApiError(0, 'NETWORK_ERROR', 'Upload interrupted. Check your connection and retry.'),
      )
      .mockResolvedValueOnce(undefined);

    renderUploadRoute();

    const audioFile = makeFile('bharta.m4a', 'audio/mp4');
    await user.type(screen.getByLabelText('Recipe title'), 'Smoky Baingan Bharta');
    await user.upload(screen.getByLabelText('Audio recording'), audioFile);
    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(await screen.findByText(/Upload interrupted\./)).toBeInTheDocument();
    const errorAlert = screen.getByRole('alert');
    expect(errorAlert).toHaveTextContent(/reuses it/i);

    await user.click(screen.getByRole('button', { name: 'Retry upload' }));

    expect(await screen.findByTestId('recipe-id')).toBeInTheDocument();
    expect(createSpy).toHaveBeenCalledTimes(1);
    expect(uploadSpy).toHaveBeenCalledTimes(2);
    expect(uploadSpy.mock.calls[1][0].recipeId).toBe(uploadSpy.mock.calls[0][0].recipeId);
    expect(uploadSpy.mock.calls[1][1]).toBe(audioFile);
  });

  it('renews an expired upload link while AWAITING_UPLOAD and reuses the same bytes', async () => {
    const user = userEvent.setup();
    const createSpy = vi.spyOn(apiClient, 'createRecipeUpload');
    const renewSpy = vi.spyOn(apiClient, 'renewUploadUrl');
    const uploadSpy = vi
      .spyOn(apiClient, 'uploadAudioToUrl')
      .mockRejectedValueOnce(
        new ApiError(403, 'UPLOAD_URL_EXPIRED', 'The upload link has expired.'),
      )
      .mockResolvedValueOnce(undefined);

    renderUploadRoute();

    const audioFile = makeFile('chai.wav', 'audio/wav');
    await user.upload(screen.getByLabelText('Audio recording'), audioFile);
    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(await screen.findByTestId('recipe-id')).toBeInTheDocument();
    expect(createSpy).toHaveBeenCalledTimes(1);
    expect(renewSpy).toHaveBeenCalledTimes(1);
    const created = await createSpy.mock.results[0].value;
    expect(renewSpy).toHaveBeenCalledWith(created.recipeId);
    expect(uploadSpy).toHaveBeenCalledTimes(2);
    expect(uploadSpy.mock.calls[1][0].uploadUrl).toBe(`mock://upload/${created.recipeId}`);
    expect(uploadSpy.mock.calls[1][1]).toBe(audioFile);
  });

  it('refetches detail instead of retrying when the object already exists (412)', async () => {
    const user = userEvent.setup();
    const createSpy = vi.spyOn(apiClient, 'createRecipeUpload');
    const getSpy = vi.spyOn(apiClient, 'getRecipe');
    const uploadSpy = vi
      .spyOn(apiClient, 'uploadAudioToUrl')
      .mockRejectedValueOnce(
        new ApiError(412, 'UPLOAD_ALREADY_EXISTS', 'The recording already exists.'),
      );

    renderUploadRoute();

    await user.upload(screen.getByLabelText('Audio recording'), makeFile('poha.mp3', 'audio/mpeg'));
    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(await screen.findByTestId('recipe-id')).toBeInTheDocument();
    expect(createSpy).toHaveBeenCalledTimes(1);
    expect(uploadSpy).toHaveBeenCalledTimes(1);
    const created = await createSpy.mock.results[0].value;
    expect(getSpy).toHaveBeenCalledWith(created.recipeId);
    expect(screen.getByTestId('recipe-id')).toHaveTextContent(created.recipeId);
  });

  it('shows a file type error for an unsupported selection', async () => {
    const user = userEvent.setup({ applyAccept: false });
    renderUploadRoute();

    await user.upload(screen.getByLabelText('Audio recording'), makeFile('voice.ogg', 'audio/ogg'));
    await user.click(screen.getByRole('button', { name: 'Upload recording' }));

    expect(
      await screen.findByText('Unsupported audio format. Use MP3, M4A/MP4, WAV, or WebM.'),
    ).toBeInTheDocument();
  });
});
