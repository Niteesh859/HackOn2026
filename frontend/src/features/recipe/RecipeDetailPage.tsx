import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { getPlaybackSource, getRecipe } from '../../api/client';
import { EmptyState, ErrorState, LoadingState } from '../../components/StateViews';
import { StatusBadge } from '../../components/StatusBadge';
import {
  ApiError,
  canAnswerQuestions,
  isPendingStatus,
  type RecipeDetail,
} from '../../types/recipe';
import { formatRecipeDate } from '../../utils/formatDate';
import { getPollIntervalMs, useVisiblePolling } from '../../utils/useVisiblePolling';
import { QuestionsPanel } from './QuestionsPanel';
import { RecipeActions } from './RecipeActions';
import { RecipeEditor } from './RecipeEditor';

interface RecipeRouteState {
  readOnly?: boolean;
  uploaded?: boolean;
  uploadedTitle?: string;
}

interface LoadedAudio {
  url: string;
  revoke: boolean;
}

export function RecipeDetailPage() {
  const { id } = useParams<{ id: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const routeState = location.state as RecipeRouteState | null;
  const forcedReadOnly = Boolean(routeState?.readOnly);
  const uploadedNotice = Boolean(routeState?.uploaded);
  const uploadedTitle = routeState?.uploadedTitle;

  const [recipe, setRecipe] = useState<RecipeDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [isNotFound, setIsNotFound] = useState(false);

  const [statusFeedback, setStatusFeedback] = useState<string | null>(null);
  const [noticeDismissed, setNoticeDismissed] = useState(false);
  const [isEditing, setIsEditing] = useState(false);

  const [audio, setAudio] = useState<LoadedAudio | null>(null);
  const [audioLoading, setAudioLoading] = useState(false);
  const [audioError, setAudioError] = useState<string | null>(null);

  const isMountedRef = useRef(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  // Revoke any object URL created for demo playback when replaced or unmounted.
  useEffect(() => {
    return () => {
      if (audio?.revoke) {
        URL.revokeObjectURL(audio.url);
      }
    };
  }, [audio]);

  const loadRecipe = useCallback(
    async (isBackgroundRefresh = false) => {
      if (!id) {
        setIsNotFound(true);
        setIsLoading(false);
        return;
      }
      if (!isBackgroundRefresh) {
        setIsLoading(true);
        setError(null);
        setIsNotFound(false);
      }
      try {
        const data = await getRecipe(id);
        if (!isMountedRef.current) return;
        setRecipe(data);
        setError(null);
        setPollError(null);
        setIsNotFound(false);
      } catch (err) {
        if (!isMountedRef.current) return;
        if (err instanceof ApiError && err.status === 404) {
          setIsNotFound(true);
          setRecipe(null);
        } else if (isBackgroundRefresh) {
          setPollError(err instanceof Error ? err.message : 'Unable to refresh this recipe.');
        } else {
          setError(err instanceof Error ? err.message : 'Unable to load this recipe.');
        }
      } finally {
        if (isMountedRef.current && !isBackgroundRefresh) {
          setIsLoading(false);
        }
      }
    },
    [id],
  );

  useEffect(() => {
    setIsEditing(false);
    setAudio(null);
    setAudioError(null);
    setAudioLoading(false);
    setStatusFeedback(null);
    setPollError(null);
    setNoticeDismissed(false);
    void loadRecipe(false);
  }, [id, loadRecipe]);

  const isPending = recipe ? isPendingStatus(recipe.status) : false;

  const pollRecipe = useCallback(async () => {
    await loadRecipe(true);
  }, [loadRecipe]);

  // Poll every 3–5 s while AWAITING_UPLOAD/PROCESSING; stops on any other status,
  // pauses on hidden tabs and avoids overlapping requests.
  useVisiblePolling(pollRecipe, getPollIntervalMs(), isPending);

  const handleLoadAudio = async () => {
    if (!id) return;
    setAudioLoading(true);
    setAudioError(null);
    try {
      const source = await getPlaybackSource(id);
      if (!isMountedRef.current) {
        if (source.kind === 'blob') URL.revokeObjectURL(source.url);
        return;
      }
      setAudio({ url: source.url, revoke: source.kind === 'blob' });
    } catch (err) {
      if (!isMountedRef.current) return;
      setAudioError(
        err instanceof Error ? err.message : 'Could not load the original recording.',
      );
      // A 409/403/404 means the detail we rendered is stale: refresh valid actions.
      if (err instanceof ApiError && err.status >= 400 && err.status < 500) {
        void loadRecipe(true);
      }
    } finally {
      if (isMountedRef.current) setAudioLoading(false);
    }
  };

  const handleStale = (latest: RecipeDetail | null, message: string) => {
    setIsEditing(false);
    if (latest) {
      setRecipe(latest);
      setStatusFeedback(message);
    } else {
      setStatusFeedback(message);
      void loadRecipe(true);
    }
  };

  const backHref = forcedReadOnly ? '/other-recipes' : '/my-recipes';
  const backLabel = forcedReadOnly ? '← Back to Other recipes' : '← Back to My recipes';

  if (isLoading) {
    return (
      <section>
        <Link to={backHref} className="back-link no-print">
          {backLabel}
        </Link>
        <LoadingState message="Loading recipe…" />
      </section>
    );
  }

  if (isNotFound) {
    return (
      <section>
        <Link to={backHref} className="back-link no-print">
          {backLabel}
        </Link>
        <EmptyState
          title="Recipe not found"
          description="This recipe may have been deleted, or you may not have access to it."
          action={
            <Link to="/my-recipes" className="btn btn-primary">
              Go to My recipes
            </Link>
          }
        />
      </section>
    );
  }

  if (error || !recipe) {
    return (
      <section>
        <Link to={backHref} className="back-link no-print">
          {backLabel}
        </Link>
        <ErrorState
          title="Couldn't load recipe"
          message={error ?? 'Please try again.'}
          onRetry={() => void loadRecipe(false)}
        />
      </section>
    );
  }

  const isReadOnly = Boolean(forcedReadOnly || !recipe.isOwner);
  const ingredients = recipe.ingredients;
  const highlights = recipe.highlights;
  const steps = recipe.steps;
  const uncertainCount = (steps ?? []).filter((step) => step.uncertain).length;
  const isOwner = !isReadOnly;

  return (
    <article className="recipe-sheet">
      <Link to={backHref} className="back-link no-print">
        {backLabel}
      </Link>

      <header className="recipe-hero">
        <div className="print-only print-masthead">
          <span>Andaaz Se</span>
          <span>Kitchen notebook</span>
          <time dateTime={recipe.createdAt}>{formatRecipeDate(recipe.createdAt)}</time>
        </div>
        <svg className="print-only print-bowl" aria-hidden="true" viewBox="0 0 132 96"
          fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="M21 47H111Q105 82 66 82Q27 82 21 47ZM25 58H107M49 80L45 86H87L83 80" />
          <path d="M21 49C1 34 2 62 27 62M111 49C131 34 130 62 105 62" />
          <path d="M42 65Q66 83 90 65" strokeDasharray="1 6" />
          <path d="M47 39C34 29 57 25 45 15M65 38C49 26 76 21 63 6M82 37C71 30 89 24 82 18" />
          <path d="M91 46L113 17Q119 11 121 19L99 46" />
        </svg>
        <div className="recipe-hero-top">
          <h1 className="page-title">{recipe.title}</h1>
          <div className="recipe-hero-badges">
            <StatusBadge status={recipe.status} />
            {isReadOnly ? (
              <span className="readonly-pill">Read-only</span>
            ) : (
              <span className="readonly-pill">
                {recipe.visibility === 'public' ? 'Public' : 'Private'}
              </span>
            )}
          </div>
        </div>

        <div className="print-only print-summary">
          <span>{ingredients?.length ?? 0} {ingredients?.length === 1 ? 'ingredient' : 'ingredients'}</span>
          <span>{steps?.length ?? 0} {steps?.length === 1 ? 'step' : 'steps'}</span>
          {uncertainCount > 0 && <span>Check marked steps</span>}
        </div>
        <div className="recipe-hero-meta">
          <span>
            Created <time dateTime={recipe.createdAt}>{formatRecipeDate(recipe.createdAt)}</time>
          </span>
          {recipe.publishedAt && (
            <span>
              Published{' '}
              <time dateTime={recipe.publishedAt}>{formatRecipeDate(recipe.publishedAt)}</time>
            </span>
          )}
          {uncertainCount > 0 && isOwner && (
            <span className="uncertain-badge">
              {uncertainCount} uncertain {uncertainCount === 1 ? 'step' : 'steps'}
            </span>
          )}
        </div>

        <RecipeActions
          recipe={recipe}
          isReadOnly={isReadOnly}
          isEditing={isEditing}
          onStartEdit={() => {
            setStatusFeedback(null);
            setIsEditing(true);
          }}
          onRecipeUpdated={(updated, message) => {
            setRecipe(updated);
            setStatusFeedback(message);
          }}
          onStale={handleStale}
          onDeleted={(deletedTitle) => {
            navigate('/my-recipes', {
              replace: true,
              state: { deletedTitle },
            });
          }}
        />
      </header>

      {uploadedNotice && !noticeDismissed && (
        <div className="alert alert-success inline-error" role="status">
          <span>
            {uploadedTitle ? (
              <>
                <strong>{uploadedTitle}</strong> was uploaded.
              </>
            ) : (
              'Upload complete.'
            )}
          </span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setNoticeDismissed(true)}
          >
            Dismiss
          </button>
        </div>
      )}

      {isPending && (
        <div className="alert alert-info inline-error" role="status">
          <span>
            {recipe.status === 'AWAITING_UPLOAD'
              ? 'Waiting for the audio upload to finish. If it stalled, retry the upload from the Upload page.'
              : 'Processing the recording. This page refreshes automatically.'}
          </span>
        </div>
      )}

      {recipe.status === 'NEEDS_INPUT' && isOwner && (
        <div className="alert alert-info inline-error" role="status">
          <span>
            The recipe needs your answers before it can be finalised. Answer or skip every open
            question below.
          </span>
        </div>
      )}

      {recipe.status === 'READY' && isOwner && (
        <div className="alert alert-info inline-error" role="status">
          <span>All gaps are resolved. Review the recipe and finalise it when it looks right.</span>
        </div>
      )}

      {recipe.status === 'FINALISED' && isOwner && (
        <div className="alert alert-info inline-error" role="status">
          <span>
            {recipe.visibility === 'public'
              ? 'This recipe is finalised and published for other signed-in cooks.'
              : 'This recipe is finalised and private. Publish it when you want others to see it.'}
          </span>
        </div>
      )}

      {recipe.status === 'FAILED' && (
        <div className="alert alert-error inline-error" role="alert">
          <span>
            Processing failed{recipe.errorCode ? ` (${recipe.errorCode})` : ''}. This recipe cannot be
            retried from the app; contact the project operator with the recipe ID.
          </span>
        </div>
      )}

      {pollError && (
        <div className="alert alert-error inline-error" role="alert">
          <span>Couldn&apos;t refresh this recipe: {pollError}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void loadRecipe(true)}
          >
            Retry
          </button>
        </div>
      )}

      {statusFeedback && (
        <div className="alert alert-success inline-error no-print" role="status">
          <span>{statusFeedback}</span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setStatusFeedback(null)}
          >
            Dismiss
          </button>
        </div>
      )}

      {isOwner && isEditing && (
        <RecipeEditor
          recipe={recipe}
          onSaved={(updated, message) => {
            setRecipe(updated);
            setIsEditing(false);
            setStatusFeedback(message);
          }}
          onStale={handleStale}
          onCancel={() => setIsEditing(false)}
        />
      )}

      {isOwner && !isEditing && canAnswerQuestions(recipe) && (
        <QuestionsPanel
          recipe={recipe}
          onRecipeUpdated={(updated) => {
            setRecipe(updated);
            setStatusFeedback(
              updated.status === 'READY'
                ? 'Answer saved. No open questions remain — the recipe is ready to finalise.'
                : 'Answer saved and recipe updated.',
            );
          }}
          onStale={handleStale}
        />
      )}

      {isOwner && (audio || audioError || audioLoading || recipe.status !== 'AWAITING_UPLOAD') && (
        <section className="audio-panel no-print" aria-label="Original recording">
          <div className="audio-panel-header">
            <h2 className="audio-panel-title">Original recording (owner only)</h2>
          </div>
          {audio ? (
            <audio
              className="audio-element"
              controls
              preload="metadata"
              src={audio.url}
              aria-label={`Audio recording for ${recipe.title}`}
            />
          ) : (
            <>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={audioLoading || recipe.status === 'AWAITING_UPLOAD'}
                onClick={() => void handleLoadAudio()}
              >
                {audioLoading ? 'Loading recording…' : 'Load original recording'}
              </button>
              {recipe.status === 'AWAITING_UPLOAD' && (
                <p className="field-hint">Available once the upload has finished.</p>
              )}
              {audioError && (
                <p className="audio-mock-note" role="alert">
                  {audioError}
                </p>
              )}
            </>
          )}
        </section>
      )}

      <div className="recipe-sections-grid">
        <section className="recipe-section-card" aria-labelledby="ingredients-heading">
          <h2 id="ingredients-heading" className="section-heading">
            Ingredients
          </h2>
          {ingredients === undefined ? (
            <p className="empty-inline">
              {isPending ? 'Ingredients appear once processing finishes.' : 'No ingredients listed.'}
            </p>
          ) : ingredients.length === 0 ? (
            <p className="empty-inline">No ingredients listed.</p>
          ) : (
            <ul className="ingredient-list">
              {ingredients.map((item, index) => (
                <li key={`${index}-${item}`} className="ingredient-item">
                  <span className="ingredient-name">{item}</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <div>
          <section className="recipe-section-card" aria-labelledby="steps-heading">
            <h2 id="steps-heading" className="section-heading">
              Steps
            </h2>
            {steps === undefined ? (
              <p className="empty-inline">
                {isPending ? 'Steps appear once processing finishes.' : 'No steps listed.'}
              </p>
            ) : steps.length === 0 ? (
              <p className="empty-inline">No steps listed.</p>
            ) : (
              <ol className="step-list">
                {steps.map((step, index) => (
                  <li
                    key={step.id}
                    className={`step-item${step.uncertain ? ' uncertain-highlight' : ''}`}
                    data-uncertain={step.uncertain ? 'true' : undefined}
                  >
                    <span className="step-number" aria-hidden="true">
                      {index + 1}
                    </span>
                    <div className="step-body">
                      <p className="step-text">{step.text}</p>
                      {step.uncertain && (
                        <div className="step-footer">
                          <span className="uncertain-badge">Needs check</span>
                        </div>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </section>

          {highlights !== undefined && highlights.length > 0 && (
            <section className="recipe-section-card" aria-labelledby="highlights-heading">
              <h2 id="highlights-heading" className="section-heading">
                Highlights
              </h2>
              <ul className="note-list">
                {highlights.map((item, index) => (
                  <li key={`${index}-${item}`} className="note-item note-tip">
                    <p className="note-text">{item}</p>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </article>
  );
}
