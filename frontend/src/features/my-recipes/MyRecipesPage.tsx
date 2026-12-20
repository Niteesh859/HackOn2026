import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { listMyRecipes } from '../../api/client';
import { EmptyState, ErrorState, LoadingState } from '../../components/StateViews';
import { StatusBadge } from '../../components/StatusBadge';
import { isProcessingStatus, type RecipeSummary } from '../../types/recipe';
import { formatRecipeDate } from '../../utils/formatDate';

const DEFAULT_POLL_INTERVAL_MS = 4000;

function getPollIntervalMs(): number {
  const raw = Number(import.meta.env.VITE_POLL_INTERVAL_MS);
  return Number.isFinite(raw) && raw > 0 ? raw : DEFAULT_POLL_INTERVAL_MS;
}

interface UploadRedirectState {
  uploadedTitle?: string;
  deletedTitle?: string;
}

export function MyRecipesPage() {
  const location = useLocation();
  const redirectState = location.state as UploadRedirectState | null;
  const uploadedTitle = redirectState?.uploadedTitle;
  const deletedTitle = redirectState?.deletedTitle;
  const [dismissedNotice, setDismissedNotice] = useState(false);

  useEffect(() => {
    setDismissedNotice(false);
  }, [location.key]);

  const [recipes, setRecipes] = useState<RecipeSummary[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const isMountedRef = useRef(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const loadRecipes = useCallback(async (isBackgroundRefresh = false) => {
    if (!isBackgroundRefresh) {
      setIsLoading(true);
      setError(null);
    }
    try {
      const data = await listMyRecipes();
      if (!isMountedRef.current) return;
      setRecipes(data);
      setError(null);
      setPollError(null);
    } catch (err) {
      if (!isMountedRef.current) return;
      const message = err instanceof Error ? err.message : 'Unable to load your recipes.';
      if (isBackgroundRefresh) {
        // Keep existing cards visible if a background refresh fails
        setPollError(message);
      } else {
        setError(message);
      }
    } finally {
      if (isMountedRef.current && !isBackgroundRefresh) {
        setIsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadRecipes(false);
  }, [loadRecipes]);

  const hasProcessingRecipes = recipes.some((recipe) => isProcessingStatus(recipe.status));

  // Auto-refresh while any recipe is still uploading/processing.
  // Automatically stops once no recipe is processing or on unmount.
  useEffect(() => {
    if (!hasProcessingRecipes) {
      return;
    }

    const timerId = window.setInterval(() => {
      void loadRecipes(true);
    }, getPollIntervalMs());

    return () => {
      window.clearInterval(timerId);
    };
  }, [hasProcessingRecipes, loadRecipes]);

  if (isLoading) {
    return (
      <section>
        <div className="page-header">
          <div className="page-header-text">
            <h1 className="page-title">My recipes</h1>
            <p className="page-subtitle">Your uploaded cooking recordings and generated recipes.</p>
          </div>
        </div>
        <LoadingState message="Loading your recipes…" />
      </section>
    );
  }

  if (error) {
    return (
      <section>
        <div className="page-header">
          <div className="page-header-text">
            <h1 className="page-title">My recipes</h1>
            <p className="page-subtitle">Your uploaded cooking recordings and generated recipes.</p>
          </div>
        </div>
        <ErrorState
          title="Couldn't load your recipes"
          message={error}
          onRetry={() => void loadRecipes(false)}
        />
      </section>
    );
  }

  return (
    <section>
      <div className="page-header">
        <div className="page-header-text">
          <h1 className="page-title">My recipes</h1>
          <p className="page-subtitle">Your uploaded cooking recordings and generated recipes.</p>
        </div>
        {hasProcessingRecipes && (
          <span className="polling-indicator" role="status" aria-live="polite">
            <span className="polling-dot" aria-hidden="true" />
            Refreshing status…
          </span>
        )}
      </div>

      {uploadedTitle && !dismissedNotice && (
        <div className="alert alert-success inline-error" role="status">
          <span>
            <strong>{uploadedTitle}</strong> was uploaded and is now processing.
          </span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setDismissedNotice(true)}
          >
            Dismiss
          </button>
        </div>
      )}

      {deletedTitle && !dismissedNotice && (
        <div className="alert alert-info inline-error" role="status">
          <span>
            <strong>{deletedTitle}</strong> was deleted.
          </span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setDismissedNotice(true)}
          >
            Dismiss
          </button>
        </div>
      )}

      {pollError && (
        <div className="alert alert-error inline-error" role="alert">
          <span>Couldn&apos;t refresh recipe status: {pollError}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void loadRecipes(true)}
          >
            Retry
          </button>
        </div>
      )}

      {recipes.length === 0 ? (
        <EmptyState
          title="No recipes yet"
          description="Record someone cooking and talking, then upload the audio to turn it into a clear written recipe."
          action={
            <Link to="/upload" className="btn btn-primary">
              Upload your first recording
            </Link>
          }
        />
      ) : (
        <ul className="recipe-grid" aria-label="My recipes list">
          {recipes.map((recipe) => (
            <li key={recipe.id}>
              <Link to={`/recipes/${encodeURIComponent(recipe.id)}`} className="recipe-card">
                <div className="recipe-card-top">
                  <h2 className="recipe-card-title">{recipe.title}</h2>
                  <StatusBadge status={recipe.status} />
                </div>
                <div className="recipe-card-meta">
                  <time dateTime={recipe.createdAt}>{formatRecipeDate(recipe.createdAt)}</time>
                  <span className="visibility-pill">{recipe.isPublic ? 'Public' : 'Private'}</span>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
