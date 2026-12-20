import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  createRecipeUpload,
  getRecipe,
  renewUploadUrl,
  uploadAudioToUrl,
} from '../../api/client';
import { UploadIcon } from '../../components/Icons';
import { ApiError, MAX_TITLE_LENGTH, type RecipeUpload } from '../../types/recipe';
import {
  AUDIO_ACCEPT_ATTR,
  MAX_AUDIO_FILE_SIZE_MB,
  formatFileSize,
  normalizeAudioContentType,
  validateAudioFile,
} from './validation';

type UploadPhase = 'idle' | 'creating' | 'uploading' | 'error';

interface PendingUpload {
  upload: RecipeUpload;
  file: File;
  title: string;
}

export function UploadPage() {
  const navigate = useNavigate();
  const isMountedRef = useRef(true);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [title, setTitle] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [titleError, setTitleError] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [needsRenewal, setNeedsRenewal] = useState(false);
  const [phase, setPhase] = useState<UploadPhase>('idle');
  const [progress, setProgress] = useState(0);
  const [pending, setPending] = useState<PendingUpload | null>(null);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const isBusy = phase === 'creating' || phase === 'uploading';

  const clearPending = () => {
    setPending(null);
    setNeedsRenewal(false);
  };

  const handleTitleChange = (value: string) => {
    setTitle(value);
    if (titleError) setTitleError(null);
    if (uploadError) setUploadError(null);
    if (pending) clearPending();
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const selected = event.target.files?.[0] ?? null;
    setFile(selected);
    setUploadError(null);
    if (pending) clearPending();
    setProgress(0);
    setFileError(selected ? validateAudioFile(selected) : null);
  };

  const goToRecipe = (recipeId: string, uploadedTitle: string) => {
    navigate(`/recipes/${encodeURIComponent(recipeId)}`, {
      replace: true,
      state: { uploaded: true, uploadedTitle },
    });
  };

  /**
   * Uploads the bytes, renewing an expired pending link once and reusing the
   * same bytes. On 412 (key already exists) it refetches detail and continues.
   */
  const putAudio = async (current: RecipeUpload, uploadFile: File): Promise<void> => {
    let upload = current;
    for (let attempt = 0; attempt < 2; attempt += 1) {
      try {
        setPhase('uploading');
        setProgress(0);
        await uploadAudioToUrl(upload, uploadFile, (percent) => {
          if (isMountedRef.current) setProgress(percent);
        });
        if (isMountedRef.current) {
          goToRecipe(upload.recipeId, upload.title);
        }
        return;
      } catch (err) {
        if (err instanceof ApiError && err.code === 'UPLOAD_ALREADY_EXISTS') {
          // S3 412: the object key already exists — refetch detail instead of retrying the PUT.
          try {
            await getRecipe(upload.recipeId);
          } catch {
            // If the detail cannot be loaded the user still lands on the recipe route.
          }
          if (isMountedRef.current) {
            goToRecipe(upload.recipeId, upload.title);
          }
          return;
        }
        if (err instanceof ApiError && err.code === 'UPLOAD_URL_EXPIRED' && attempt === 0) {
          if (isMountedRef.current) setNeedsRenewal(true);
          try {
            upload = await renewUploadUrl(upload.recipeId);
          } catch (renewErr) {
            if (renewErr instanceof ApiError && renewErr.code === 'INVALID_STATE') {
              // Already uploaded/processing elsewhere: go and look at it.
              if (isMountedRef.current) goToRecipe(upload.recipeId, upload.title);
              return;
            }
            throw err;
          }
          if (isMountedRef.current) {
            setPending({ upload, file: uploadFile, title: upload.title });
            setNeedsRenewal(false);
          }
          continue;
        }
        throw err;
      }
    }
  };

  const runFromPending = async (target: PendingUpload) => {
    try {
      await putAudio(target.upload, target.file);
    } catch (err) {
      if (!isMountedRef.current) return;
      const message =
        err instanceof Error ? err.message : 'Upload failed. Please check your connection and retry.';
      setUploadError(message);
      setPhase('error');
    }
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isBusy) return;

    const trimmedTitle = title.trim();
    const nextTitleError =
      trimmedTitle.length > MAX_TITLE_LENGTH
        ? `Keep the title to ${MAX_TITLE_LENGTH} characters or fewer.`
        : null;
    const nextFileError = validateAudioFile(file);

    setTitleError(nextTitleError);
    setFileError(nextFileError);
    setUploadError(null);

    if (nextTitleError || nextFileError || !file) {
      return;
    }

    const contentType = normalizeAudioContentType(file);
    if (!contentType) return;

    // Reuse the existing record if the same file and title are retried.
    if (pending && pending.file === file && pending.title === trimmedTitle) {
      await runFromPending(pending);
      return;
    }

    setPhase('creating');
    setProgress(0);
    try {
      const upload = await createRecipeUpload({
        ...(trimmedTitle ? { title: trimmedTitle } : {}),
        fileName: file.name,
        contentType,
        fileSize: file.size,
      });
      if (!isMountedRef.current) return;
      const target: PendingUpload = { upload, file, title: trimmedTitle };
      setPending(target);
      await runFromPending(target);
    } catch (err) {
      if (!isMountedRef.current) return;
      const message =
        err instanceof Error ? err.message : 'Could not create the recipe. Please try again.';
      setUploadError(message);
      setPhase('error');
    }
  };

  const handleRetry = () => {
    if (isBusy) return;
    setUploadError(null);
    if (pending) {
      // Reuses the same recipe record and file; renews the link if it expired.
      void runFromPending(pending);
      return;
    }
    if (!file) return;
    const contentType = normalizeAudioContentType(file);
    const trimmedTitle = title.trim();
    if (!contentType) return;
    void (async () => {
      setPhase('creating');
      try {
        const upload = await createRecipeUpload({
          ...(trimmedTitle ? { title: trimmedTitle } : {}),
          fileName: file.name,
          contentType,
          fileSize: file.size,
        });
        if (!isMountedRef.current) return;
        const target: PendingUpload = { upload, file, title: trimmedTitle };
        setPending(target);
        await runFromPending(target);
      } catch (err) {
        if (!isMountedRef.current) return;
        const message =
          err instanceof Error ? err.message : 'Could not create the recipe. Please try again.';
        setUploadError(message);
        setPhase('error');
      }
    })();
  };

  const handleReset = () => {
    setTitle('');
    setFile(null);
    setTitleError(null);
    setFileError(null);
    setUploadError(null);
    clearPending();
    setProgress(0);
    setPhase('idle');
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  return (
    <section>
      <div className="page-header">
        <div className="page-header-text">
          <h1 className="page-title">Upload a recording</h1>
          <p className="page-subtitle">
            Share a voice note of someone cooking and talking — we&apos;ll turn it into a written
            recipe.
          </p>
        </div>
      </div>

      <div className="upload-card">
        {uploadError && (
          <div className="alert alert-error" role="alert">
            <strong>Upload failed:</strong> {uploadError}
            {pending && (
              <>
                {' '}
                The recipe record already exists — retrying reuses it
                {needsRenewal ? ' with a fresh upload link' : ''} instead of creating another.
              </>
            )}
          </div>
        )}

        <form className="upload-form" onSubmit={handleSubmit} noValidate>
          <div className="field">
            <label htmlFor="recipe-title" className="field-label">
              Recipe title
            </label>
            <input
              id="recipe-title"
              type="text"
              className="field-input"
              placeholder="Optional — e.g. Amma's Coconut Chutney"
              value={title}
              onChange={(e) => handleTitleChange(e.target.value)}
              disabled={isBusy}
              maxLength={MAX_TITLE_LENGTH}
              aria-invalid={Boolean(titleError)}
              aria-describedby={titleError ? 'recipe-title-error' : 'recipe-title-hint'}
            />
            <p id="recipe-title-hint" className="field-hint">
              Optional (up to 120 characters). The generated recipe title replaces it.
            </p>
            {titleError && (
              <span id="recipe-title-error" className="field-error" role="alert">
                {titleError}
              </span>
            )}
          </div>

          <div className="field">
            <label htmlFor="recipe-audio" className="field-label">
              Audio recording
            </label>
            <div className={`file-dropzone${file && !fileError ? ' has-file' : ''}`}>
              <span className="file-dropzone-icon" aria-hidden="true">
                <UploadIcon size={20} />
              </span>
              {file ? (
                <div className="file-selected">
                  {file.name} ({formatFileSize(file.size)})
                </div>
              ) : (
                <p className="file-dropzone-hint">Choose an audio file from your phone or computer</p>
              )}
              <input
                ref={fileInputRef}
                id="recipe-audio"
                type="file"
                accept={AUDIO_ACCEPT_ATTR}
                onChange={handleFileChange}
                disabled={isBusy}
                aria-invalid={Boolean(fileError)}
                aria-describedby={fileError ? 'recipe-audio-error' : 'recipe-audio-hint'}
              />
              <p id="recipe-audio-hint" className="file-dropzone-hint">
                MP3, M4A/MP4, WAV, or WebM · max {MAX_AUDIO_FILE_SIZE_MB} MB
              </p>
            </div>
            {fileError && (
              <span id="recipe-audio-error" className="field-error" role="alert">
                {fileError}
              </span>
            )}
          </div>

          {isBusy && (
            <div className="progress-box" aria-live="polite">
              <div className="progress-header">
                <span>
                  {phase === 'creating' ? 'Creating recipe record…' : 'Uploading audio recording…'}
                </span>
                <span>{progress}%</span>
              </div>
              <div className="progress-track">
                <div
                  className="progress-fill"
                  role="progressbar"
                  aria-label="Audio upload progress"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={progress}
                  style={{ width: `${progress}%` }}
                />
              </div>
            </div>
          )}

          <div className="upload-actions">
            {phase === 'error' ? (
              <>
                <button type="button" className="btn btn-primary" onClick={handleRetry}>
                  Retry upload
                </button>
                <button type="button" className="btn btn-secondary" onClick={handleReset}>
                  Start over
                </button>
              </>
            ) : (
              <button type="submit" className="btn btn-primary" disabled={isBusy}>
                {isBusy ? 'Uploading…' : 'Upload recording'}
              </button>
            )}
          </div>
        </form>
      </div>
    </section>
  );
}
