import { useEffect, useRef, useState } from 'react';
import { deleteRecipe, updateRecipe } from '../../api/client';
import {
  VersionConflictError,
  canChangeVisibility,
  canFinaliseRecipe,
  isEditableStatus,
  type RecipeDetail,
} from '../../types/recipe';
import { formatRecipeDate } from '../../utils/formatDate';

interface RecipeActionsProps {
  recipe: RecipeDetail;
  /** True when the viewer cannot act (non-owner or forced read-only route). */
  isReadOnly: boolean;
  isEditing: boolean;
  onStartEdit: () => void;
  onRecipeUpdated: (updated: RecipeDetail, message: string) => void;
  onStale: (latest: RecipeDetail | null, message: string) => void;
  onDeleted: (title: string) => void;
}

type OwnerAction = 'finalise' | 'visibility';

export function RecipeActions({
  recipe,
  isReadOnly,
  isEditing,
  onStartEdit,
  onRecipeUpdated,
  onStale,
  onDeleted,
}: RecipeActionsProps) {
  const [pendingAction, setPendingAction] = useState<OwnerAction | null>(null);
  const [actionError, setActionError] = useState<{ action: OwnerAction; message: string } | null>(
    null,
  );

  const [shareMessage, setShareMessage] = useState<string | null>(null);
  const [fallbackShareUrl, setFallbackShareUrl] = useState<string | null>(null);

  const [showDeleteDialog, setShowDeleteDialog] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const isMountedRef = useRef(true);
  const cancelDeleteBtnRef = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (showDeleteDialog) {
      cancelDeleteBtnRef.current?.focus();
    }
  }, [showDeleteDialog]);

  useEffect(() => {
    if (!showDeleteDialog || isDeleting) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setShowDeleteDialog(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [showDeleteDialog, isDeleting]);

  const isOwner = recipe.isOwner && !isReadOnly;
  const canEdit = isOwner && isEditableStatus(recipe.status);
  const canFinalise = isOwner && canFinaliseRecipe(recipe);
  const canToggleVisibility = isOwner && canChangeVisibility(recipe);

  const runFinalise = async () => {
    setPendingAction('finalise');
    setActionError(null);
    try {
      const updated = await updateRecipe(recipe.recipeId, {
        version: recipe.version,
        finalise: true,
      });
      if (!isMountedRef.current) return;
      onRecipeUpdated(updated, 'Recipe finalised. It stays private until you publish it.');
    } catch (err) {
      if (!isMountedRef.current) return;
      if (err instanceof VersionConflictError) {
        onStale(err.latest, err.message);
        return;
      }
      setActionError({
        action: 'finalise',
        message: err instanceof Error ? err.message : 'Could not finalise this recipe.',
      });
    } finally {
      if (isMountedRef.current) setPendingAction(null);
    }
  };

  const runVisibility = async () => {
    const nextVisibility = recipe.visibility === 'public' ? 'private' : 'public';
    setPendingAction('visibility');
    setActionError(null);
    try {
      const updated = await updateRecipe(recipe.recipeId, {
        version: recipe.version,
        visibility: nextVisibility,
      });
      if (!isMountedRef.current) return;
      const message =
        nextVisibility === 'public'
          ? `Recipe is now public${
              updated.publishedAt ? ` (published ${formatRecipeDate(updated.publishedAt)})` : ''
            }.`
          : 'Recipe is now private again.';
      onRecipeUpdated(updated, message);
    } catch (err) {
      if (!isMountedRef.current) return;
      if (err instanceof VersionConflictError) {
        onStale(err.latest, err.message);
        return;
      }
      setActionError({
        action: 'visibility',
        message: err instanceof Error ? err.message : 'Could not update visibility.',
      });
    } finally {
      if (isMountedRef.current) setPendingAction(null);
    }
  };

  const retryActionError = () => {
    if (!actionError) return;
    if (actionError.action === 'finalise') void runFinalise();
    else void runVisibility();
  };

  const handleShare = async () => {
    const shareUrl = `${window.location.origin}/recipes/${encodeURIComponent(recipe.recipeId)}`;
    setShareMessage(null);
    setFallbackShareUrl(null);

    if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
      try {
        await navigator.share({ title: recipe.title, url: shareUrl });
        if (isMountedRef.current) setShareMessage('Recipe shared!');
        return;
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
      }
    }

    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(shareUrl);
        if (isMountedRef.current) setShareMessage('Link copied!');
        return;
      } catch {
        // Fall through to the manual copy box.
      }
    }

    if (isMountedRef.current) {
      setFallbackShareUrl(shareUrl);
      setShareMessage('Copy this link manually to share:');
    }
  };

  const handlePrint = () => {
    const previous = document.title;
    document.title = recipe.title + ' - Andaaz Se';
    try {
      window.print();
    } finally {
      document.title = previous;
    }
  };

  const handleConfirmDelete = async () => {
    setIsDeleting(true);
    setDeleteError(null);
    try {
      await deleteRecipe(recipe.recipeId);
      if (!isMountedRef.current) return;
      setShowDeleteDialog(false);
      onDeleted(recipe.title);
    } catch (err) {
      if (!isMountedRef.current) return;
      setDeleteError(
        err instanceof Error ? err.message : 'Could not delete this recipe. Please try again.',
      );
    } finally {
      if (isMountedRef.current) setIsDeleting(false);
    }
  };

  const busy = pendingAction !== null;

  return (
    <>
      <div className="recipe-actions-bar no-print" role="toolbar" aria-label="Recipe actions">
        {canEdit && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onStartEdit}
            disabled={isEditing || busy}
          >
            Edit
          </button>
        )}

        {canFinalise && (
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => void runFinalise()}
            disabled={busy}
          >
            {pendingAction === 'finalise' ? 'Finalising…' : 'Finalise'}
          </button>
        )}

        {canToggleVisibility && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void runVisibility()}
            disabled={busy}
          >
            {pendingAction === 'visibility'
              ? 'Updating…'
              : recipe.visibility === 'public'
                ? 'Unpublish'
                : 'Publish'}
          </button>
        )}

        <button type="button" className="btn btn-secondary btn-sm" onClick={() => void handleShare()}>
          Share
        </button>
        <button type="button" className="btn btn-secondary btn-sm" onClick={handlePrint} disabled={!recipe.steps?.length || isEditing}>
          Print / Save PDF
        </button>

        {isOwner && (
          <button
            type="button"
            className="btn btn-danger-outline btn-sm"
            onClick={() => {
              setDeleteError(null);
              setShowDeleteDialog(true);
            }}
          >
            Delete
          </button>
        )}
      </div>

      {actionError && (
        <div
          className="alert alert-error inline-error no-print"
          role="alert"
          style={{ marginBottom: 0 }}
        >
          <span>{actionError.message}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={busy}
            onClick={retryActionError}
          >
            Retry
          </button>
        </div>
      )}

      {shareMessage && !fallbackShareUrl && (
        <p
          className="field-hint no-print"
          role="status"
          style={{ margin: 0, color: 'var(--color-success)', fontSize: 'var(--text-xs)', fontWeight: 600 }}
        >
          {shareMessage}
        </p>
      )}

      {fallbackShareUrl && (
        <div className="share-fallback-box no-print" role="status">
          <span>{shareMessage}</span>
          <input
            type="text"
            className="field-input"
            aria-label="Shareable recipe link"
            readOnly
            value={fallbackShareUrl}
            onFocus={(e) => e.currentTarget.select()}
          />
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => {
              setFallbackShareUrl(null);
              setShareMessage(null);
            }}
          >
            Close
          </button>
        </div>
      )}

      {showDeleteDialog && (
        <div
          className="dialog-backdrop no-print"
          role="presentation"
          onClick={() => {
            if (!isDeleting) setShowDeleteDialog(false);
          }}
        >
          <div
            className="dialog-panel"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-dialog-title"
            aria-describedby="delete-dialog-desc"
            onClick={(e) => e.stopPropagation()}
          >
            <h2 id="delete-dialog-title" className="dialog-title">
              Delete this recipe?
            </h2>
            <p id="delete-dialog-desc" className="dialog-description">
              Are you sure you want to delete <strong>{recipe.title}</strong>? This permanently
              removes the recipe and its original audio recording. This cannot be undone.
            </p>
            {deleteError && (
              <div className="alert alert-error" role="alert">
                {deleteError}
              </div>
            )}
            <div className="dialog-actions">
              <button
                ref={cancelDeleteBtnRef}
                type="button"
                className="btn btn-secondary"
                disabled={isDeleting}
                onClick={() => setShowDeleteDialog(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger"
                disabled={isDeleting}
                onClick={() => void handleConfirmDelete()}
              >
                {isDeleting ? 'Deleting…' : 'Confirm delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
