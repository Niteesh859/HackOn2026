import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { createRecipeUpload, uploadAudioToUrl } from '../../api/client';
import { UploadIcon } from '../../components/Icons';
import {
  AUDIO_ACCEPT_ATTR,
  MAX_AUDIO_FILE_SIZE_MB,
  formatFileSize,
  inferAudioContentType,
  validateAudioFile,
} from './validation';

type UploadPhase = 'idle' | 'requesting_url' | 'uploading' | 'error';

interface PendingUploadTarget {
  recipeId: string;
  uploadUrl: string;
  title: string;
  file: File;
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
  const [phase, setPhase] = useState<UploadPhase>('idle');
  const [progress, setProgress] = useState(0);
  const [pendingUpload, setPendingUpload] = useState<PendingUploadTarget | null>(null);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const isBusy = phase === 'requesting_url' || phase === 'uploading';

  const handleTitleChange = (value: string) => {
    setTitle(value);
    if (titleError) setTitleError(null);
    if (uploadError) setUploadError(null);
    if (pendingUpload) setPendingUpload(null);
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const selected = event.target.files?.[0] ?? null;
    setFile(selected);
    setUploadError(null);
    setPendingUpload(null);
    setProgress(0);
    setFileError(selected ? validateAudioFile(selected) : null);
  };

  const runDirectUpload = async (target: PendingUploadTarget) => {
    setPhase('uploading');
    setUploadError(null);
    setProgress(0);
    try {
      await uploadAudioToUrl(target.uploadUrl, target.file, (percent) => {
        if (isMountedRef.current) {
          setProgress(percent);
        }
      });
      if (!isMountedRef.current) return;
      navigate('/my-recipes', {
        replace: true,
        state: {
          uploadedTitle: target.title,
          uploadedRecipeId: target.recipeId,
        },
      });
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
    const nextTitleError = trimmedTitle ? null : 'Please enter a title for your recipe.';
    const nextFileError = validateAudioFile(file);

    setTitleError(nextTitleError);
    setFileError(nextFileError);
    setUploadError(null);

    if (nextTitleError || nextFileError || !file) {
      return;
    }

    // Step 1: Request a direct upload link from POST /recipes
    setPhase('requesting_url');
    setProgress(0);
    try {
      const created = await createRecipeUpload({
        title: trimmedTitle,
        fileName: file.name,
        contentType: inferAudioContentType(file),
        sizeBytes: file.size,
      });

      if (!isMountedRef.current) return;

      const target: PendingUploadTarget = {
        recipeId: created.recipeId,
        uploadUrl: created.uploadUrl,
        title: trimmedTitle,
        file,
      };
      setPendingUpload(target);

      // Step 2: Upload audio straight to the returned storage URL
      await runDirectUpload(target);
    } catch (err) {
      if (!isMountedRef.current) return;
      const message =
        err instanceof Error ? err.message : 'Could not start the upload. Please try again.';
      setUploadError(message);
      setPhase('error');
    }
  };

  const handleRetry = () => {
    if (isBusy) return;
    if (pendingUpload) {
      // Reuse the already-issued upload URL so we don't create duplicate recipe records
      void runDirectUpload(pendingUpload);
    } else if (file && title.trim()) {
      void (async () => {
        setPhase('requesting_url');
        setUploadError(null);
        setProgress(0);
        try {
          const trimmedTitle = title.trim();
          const created = await createRecipeUpload({
            title: trimmedTitle,
            fileName: file.name,
            contentType: inferAudioContentType(file),
            sizeBytes: file.size,
          });
          if (!isMountedRef.current) return;
          const target: PendingUploadTarget = {
            recipeId: created.recipeId,
            uploadUrl: created.uploadUrl,
            title: trimmedTitle,
            file,
          };
          setPendingUpload(target);
          await runDirectUpload(target);
        } catch (err) {
          if (!isMountedRef.current) return;
          const message =
            err instanceof Error ? err.message : 'Could not start the upload. Please try again.';
          setUploadError(message);
          setPhase('error');
        }
      })();
    }
  };

  const handleReset = () => {
    setTitle('');
    setFile(null);
    setTitleError(null);
    setFileError(null);
    setUploadError(null);
    setPendingUpload(null);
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
            {pendingUpload && (
              <> Your recipe slot is already created — retrying will re-upload the audio file.</>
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
              placeholder="e.g. Amma's Coconut Chutney"
              value={title}
              onChange={(e) => handleTitleChange(e.target.value)}
              disabled={isBusy}
              aria-invalid={Boolean(titleError)}
              aria-describedby={titleError ? 'recipe-title-error' : undefined}
              required
            />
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
                MP3, M4A, WAV, OGG, WebM, AAC, or FLAC · max {MAX_AUDIO_FILE_SIZE_MB} MB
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
                  {phase === 'requesting_url'
                    ? 'Preparing secure upload link…'
                    : 'Uploading audio recording…'}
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
