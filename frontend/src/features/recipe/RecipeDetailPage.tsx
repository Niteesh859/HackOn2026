import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { getRecipe } from '../../api/client';
import { PlayIcon } from '../../components/Icons';
import { EmptyState, ErrorState, LoadingState } from '../../components/StateViews';
import { StatusBadge } from '../../components/StatusBadge';
import { ApiError, isProcessingStatus, type RecipeDetail } from '../../types/recipe';
import { formatRecipeDate } from '../../utils/formatDate';
import { formatTimestamp } from '../../utils/formatTimestamp';
import { QuestionsPanel } from './QuestionsPanel';
import { RecipeActions } from './RecipeActions';
import { RecipeEditor } from './RecipeEditor';

interface RecipeRouteState {
  readOnly?: boolean;
}

const DEFAULT_POLL_INTERVAL_MS = 4000;

function getPollIntervalMs(): number {
  const raw = Number(import.meta.env.VITE_POLL_INTERVAL_MS);
  return Number.isFinite(raw) && raw > 0 ? raw : DEFAULT_POLL_INTERVAL_MS;
}

export function RecipeDetailPage() {
  const { id } = useParams<{ id: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const forcedReadOnly = Boolean((location.state as RecipeRouteState | null)?.readOnly);

  const [recipe, setRecipe] = useState<RecipeDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isNotFound, setIsNotFound] = useState(false);

  const [activeStepId, setActiveStepId] = useState<string | null>(null);
  const [lastSeekLabel, setLastSeekLabel] = useState<string | null>(null);
  const [audioPlaybackError, setAudioPlaybackError] = useState<string | null>(null);
  const [statusFeedback, setStatusFeedback] = useState<string | null>(null);
  const [isEditing, setIsEditing] = useState(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const isMountedRef = useRef(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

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
        setIsNotFound(false);
      } catch (err) {
        if (!isMountedRef.current) return;
        if (err instanceof ApiError && err.status === 404) {
          setIsNotFound(true);
          setRecipe(null);
        } else {
          const message = err instanceof Error ? err.message : 'Unable to load this recipe.';
          if (!isBackgroundRefresh) {
            setError(message);
          }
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
    setActiveStepId(null);
    setLastSeekLabel(null);
    setAudioPlaybackError(null);
    setStatusFeedback(null);
    void loadRecipe(false);
  }, [id, loadRecipe]);

  const isProcessing = recipe ? isProcessingStatus(recipe.status) : false;

  // Poll gently while the opened recipe is still processing
  useEffect(() => {
    if (!isProcessing) return;
    const timerId = window.setInterval(() => {
      void loadRecipe(true);
    }, getPollIntervalMs());
    return () => window.clearInterval(timerId);
  }, [isProcessing, loadRecipe]);

  const orderedSteps = useMemo(() => {
    if (!recipe) return [];
    return [...recipe.steps].sort((a, b) => a.order - b.order);
  }, [recipe]);

  const warnings = useMemo(() => {
    if (!recipe) return [];
    return recipe.notes.filter((note) => note.kind === 'warning');
  }, [recipe]);

  const tipsAndNotes = useMemo(() => {
    if (!recipe) return [];
    return recipe.notes.filter((note) => note.kind !== 'warning');
  }, [recipe]);

  // Owner-only access check: never expose audioUrl or playback controls in read-only/non-owner view
  const isReadOnly = Boolean(forcedReadOnly || !recipe?.isOwner);
  const ownerAudioUrl = !isReadOnly && recipe?.audioUrl ? recipe.audioUrl : undefined;
  const isMockAudioUrl = Boolean(ownerAudioUrl?.startsWith('mock://'));

  const handleJumpToTimestamp = (stepId: string, startSec: number) => {
    setActiveStepId(stepId);
    setAudioPlaybackError(null);
    const label = formatTimestamp(startSec);
    setLastSeekLabel(isMockAudioUrl ? `Jumped to ${label} (mock audio preview)` : `Playing from ${label}`);

    const audio = audioRef.current;
    if (!audio) return;

    try {
      audio.currentTime = startSec;
      if (!isMockAudioUrl && typeof audio.play === 'function') {
        const playPromise = audio.play();
        if (playPromise && typeof playPromise.catch === 'function') {
          playPromise.catch(() => {
            if (isMountedRef.current) {
              setAudioPlaybackError(
                'Audio jumped to this step. Press play in the audio bar to listen.',
              );
            }
          });
        }
      }
    } catch {
      setAudioPlaybackError('Could not jump to that timestamp in this browser.');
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
          description="This recipe may have been deleted or you may not have access to it."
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

  const uncertainCount =
    recipe.ingredients.filter((i) => i.uncertain).length +
    recipe.steps.filter((s) => s.uncertain).length +
    recipe.notes.filter((n) => n.uncertain).length;

  return (
    <article>
      <Link to={backHref} className="back-link no-print">
        {backLabel}
      </Link>

      <header className="recipe-hero">
        <div className="recipe-hero-top">
          <h1 className="page-title">{recipe.title}</h1>
          <div className="recipe-hero-badges">
            <StatusBadge status={recipe.status} />
            {isReadOnly ? (
              <span className="readonly-pill">Read-only</span>
            ) : (
              <span className="readonly-pill">{recipe.isPublic ? 'Public' : 'Private'}</span>
            )}
          </div>
        </div>

        <div className="recipe-hero-meta">
          <span>
            Created <time dateTime={recipe.createdAt}>{formatRecipeDate(recipe.createdAt)}</time>
          </span>
          <span>By {recipe.authorName}</span>
          {uncertainCount > 0 && !isReadOnly && (
            <span className="uncertain-badge">
              {uncertainCount} uncertain {uncertainCount === 1 ? 'item' : 'items'}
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
          onDeleted={(deletedTitle) => {
            navigate('/my-recipes', {
              replace: true,
              state: { deletedTitle },
            });
          }}
        />
      </header>

      {isProcessing && (
        <div className="alert alert-info inline-error" role="status">
          <span>This recipe is still being processed. Details will refresh automatically.</span>
        </div>
      )}

      {recipe.status === 'failed' && (
        <div className="alert alert-error inline-error" role="alert">
          <span>
            Processing failed{recipe.errorReason ? `: ${recipe.errorReason}` : '.'}
          </span>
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

      {!isReadOnly && isEditing && (
        <RecipeEditor
          recipe={recipe}
          onSaved={(updated) => {
            setRecipe(updated);
            setIsEditing(false);
            setStatusFeedback('Changes saved!');
          }}
          onCancel={() => setIsEditing(false)}
        />
      )}

      {!isReadOnly && !isEditing && !isProcessing && recipe.status !== 'failed' && (
        <QuestionsPanel
          recipe={recipe}
          onRecipeUpdated={(updated) => {
            setRecipe(updated);
            setStatusFeedback('Answer saved and recipe updated.');
          }}
          onFinalised={(updated) => {
            setRecipe(updated);
            setStatusFeedback('Recipe finalised!');
          }}
        />
      )}

      {ownerAudioUrl && (
        <section className="audio-panel no-print" aria-label="Original recording">
          <div className="audio-panel-header">
            <h2 className="audio-panel-title">Original recording (owner only)</h2>
            {lastSeekLabel && (
              <span className="audio-panel-status" role="status" aria-live="polite">
                {lastSeekLabel}
              </span>
            )}
          </div>
          <audio
            ref={audioRef}
            className="audio-element"
            controls
            preload="metadata"
            src={isMockAudioUrl ? undefined : ownerAudioUrl}
            aria-label={`Audio recording for ${recipe.title}`}
          />
          {isMockAudioUrl && (
            <p className="audio-mock-note">
              Mock recording placeholder — real audio playback will connect when S3 playback links
              are enabled. Step buttons still demonstrate timestamp jumping.
            </p>
          )}
          {audioPlaybackError && (
            <p className="audio-mock-note" role="status">
              {audioPlaybackError}
            </p>
          )}
        </section>
      )}

      <div className="recipe-sections-grid">
        <section className="recipe-section-card" aria-labelledby="ingredients-heading">
          <h2 id="ingredients-heading" className="section-heading">
            Ingredients
          </h2>
          {recipe.ingredients.length === 0 ? (
            <p className="empty-inline">No ingredients extracted yet.</p>
          ) : (
            <ul className="ingredient-list">
              {recipe.ingredients.map((item) => (
                <li
                  key={item.id}
                  className={`ingredient-item${item.uncertain ? ' uncertain-highlight' : ''}`}
                  data-uncertain={item.uncertain ? 'true' : undefined}
                >
                  <div>
                    <span className="ingredient-name">{item.name}</span>
                    {item.uncertain && (
                      <>
                        {' '}
                        <span className="uncertain-badge">Needs check</span>
                      </>
                    )}
                  </div>
                  <span className="ingredient-qty">{item.quantity}</span>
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
            {orderedSteps.length === 0 ? (
              <p className="empty-inline">No cooking steps extracted yet.</p>
            ) : (
              <ol className="step-list">
                {orderedSteps.map((step, index) => {
                  const hasTimestamp =
                    typeof step.startSec === 'number' && Number.isFinite(step.startSec);
                  const isActive = activeStepId === step.id;
                  return (
                    <li
                      key={step.id}
                      className={`step-item${step.uncertain ? ' uncertain-highlight' : ''}${isActive ? ' active-step' : ''}`}
                      data-uncertain={step.uncertain ? 'true' : undefined}
                    >
                      <span className="step-number" aria-hidden="true">
                        {index + 1}
                      </span>
                      <div className="step-body">
                        <p className="step-text">{step.text}</p>
                        <div className="step-footer">
                          {hasTimestamp && (
                            <span className="timestamp-pill">
                              {formatTimestamp(step.startSec!)}
                            </span>
                          )}
                          {ownerAudioUrl && hasTimestamp && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm no-print"
                              onClick={() => handleJumpToTimestamp(step.id, step.startSec!)}
                              aria-label={`Play step ${index + 1} from ${formatTimestamp(step.startSec!)}`}
                            >
                              <PlayIcon size={12} />
                              <span>Play from {formatTimestamp(step.startSec!)}</span>
                            </button>
                          )}
                          {step.uncertain && <span className="uncertain-badge">Needs check</span>}
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ol>
            )}
          </section>

          {warnings.length > 0 && (
            <section className="recipe-section-card" aria-labelledby="warnings-heading">
              <h2 id="warnings-heading" className="section-heading">
                Warnings
              </h2>
              <ul className="note-list">
                {warnings.map((warning) => (
                  <li
                    key={warning.id}
                    className={`note-item note-warning${warning.uncertain ? ' uncertain-highlight' : ''}`}
                    data-uncertain={warning.uncertain ? 'true' : undefined}
                  >
                    <span className="note-kind">Warning</span>
                    <p className="note-text">{warning.text}</p>
                    {warning.uncertain && <span className="uncertain-badge">Needs check</span>}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {tipsAndNotes.length > 0 && (
            <section className="recipe-section-card" aria-labelledby="notes-heading">
              <h2 id="notes-heading" className="section-heading">
                Notes &amp; tips
              </h2>
              <ul className="note-list">
                {tipsAndNotes.map((note) => (
                  <li
                    key={note.id}
                    className={`note-item note-${note.kind}${note.uncertain ? ' uncertain-highlight' : ''}`}
                    data-uncertain={note.uncertain ? 'true' : undefined}
                  >
                    <span className="note-kind">{note.kind === 'tip' ? 'Tip' : 'Note'}</span>
                    <p className="note-text">{note.text}</p>
                    {note.uncertain && <span className="uncertain-badge">Needs check</span>}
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
