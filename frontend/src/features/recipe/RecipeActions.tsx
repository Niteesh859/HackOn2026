import { useEffect, useRef, useState } from 'react';
import { deleteRecipe, updateRecipe } from '../../api/client';
import type { RecipeDetail } from '../../types/recipe';

interface RecipeActionsProps {
  recipe: RecipeDetail;
  isReadOnly: boolean;
  isEditing: boolean;
  onStartEdit: () => void;
  onRecipeUpdated: (updated: RecipeDetail, message: string) => void;
  onDeleted: (title: string) => void;
}

export function RecipeActions({
  recipe,
  isReadOnly,
  isEditing,
  onStartEdit,
  onRecipeUpdated,
  onDeleted,
}: RecipeActionsProps) {
  const [isTogglingVisibility, setIsTogglingVisibility] = useState(false);
  const [visibilityError, setVisibilityError] = useState<string | null>(null);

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

  // Move focus to the safe Cancel button when the delete confirmation dialog opens
  useEffect(() => {
    if (showDeleteDialog) {
      cancelDeleteBtnRef.current?.focus();
    }
  }, [showDeleteDialog]);

  // Close delete dialog with Escape when not busy deleting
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

  const handleToggleVisibility = async () => {
    const nextPublic = !recipe.isPublic;
    setIsTogglingVisibility(true);
    setVisibilityError(null);
    try {
      const updated = await updateRecipe(recipe.id, { isPublic: nextPublic });
      if (!isMountedRef.current) return;
      onRecipeUpdated(
        updated,
        nextPublic
          ? 'Recipe is now public and visible under Other recipes.'
          : 'Recipe is now private.',
      );
    } catch (err) {
      if (!isMountedRef.current) return;
      const message =
        err instanceof Error ? err.message : 'Could not update visibility. Please try again.';
      setVisibilityError(message);
    } finally {
      if (isMountedRef.current) {
        setIsTogglingVisibility(false);
      }
    }
  };

  const handleShare = async () => {
    const shareUrl = `${window.location.origin}/recipes/${encodeURIComponent(recipe.id)}`;
    setShareMessage(null);
    setFallbackShareUrl(null);

    if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
      try {
        await navigator.share({ title: recipe.title, url: shareUrl });
        if (isMountedRef.current) {
          setShareMessage('Recipe shared!');
        }
        return;
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        // Fall through to clipboard copy if Web Share isn't supported or failed
      }
    }

    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(shareUrl);
        if (isMountedRef.current) {
          setShareMessage('Link copied!');
        }
        return;
      } catch {
        // Fall through to manual copy box
      }
    }

    if (isMountedRef.current) {
      setFallbackShareUrl(shareUrl);
      setShareMessage('Copy this link manually to share:');
    }
  };

  const handlePrint = () => {
    window.print();
  };

  const handleConfirmDelete = async () => {
    setIsDeleting(true);
    setDeleteError(null);
    try {
      await deleteRecipe(recipe.id);
      if (!isMountedRef.current) return;
      setShowDeleteDialog(false);
      onDeleted(recipe.title);
    } catch (err) {
      if (!isMountedRef.current) return;
      const message =
        err instanceof Error ? err.message : 'Could not delete this recipe. Please try again.';
      setDeleteError(message);
    } finally {
      if (isMountedRef.current) {
        setIsDeleting(false);
      }
    }
  };

  return (
    <>
      <div className="recipe-actions-bar no-print" role="toolbar" aria-label="Recipe actions">
        {!isReadOnly && (
          <>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onStartEdit}
              disabled={isEditing}
            >
              Edit
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => void handleToggleVisibility()}
              disabled={isTogglingVisibility}
            >
              {isTogglingVisibility
                ? 'Updating…'
                : recipe.isPublic
                  ? 'Make private'
                  : 'Make public'}
            </button>
          </>
        )}

        <button type="button" className="btn btn-secondary btn-sm" onClick={() => void handleShare()}>
          Share
        </button>
        <button type="button" className="btn btn-secondary btn-sm" onClick={handlePrint}>
          Print
        </button>

        {!isReadOnly && (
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

      {visibilityError && (
        <div className="alert alert-error inline-error no-print" role="alert" style={{ marginBottom: 0 }}>
          <span>{visibilityError}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={isTogglingVisibility}
            onClick={() => void handleToggleVisibility()}
          >
            Retry
          </button>
        </div>
      )}

      {shareMessage && !fallbackShareUrl && (
        <p className="field-hint no-print" role="status" style={{ margin: 0, color: 'var(--color-success)', fontSize: 'var(--text-xs)', fontWeight: 600 }}>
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
              Are you sure you want to delete <strong>{recipe.title}</strong>? This action cannot be
              undone.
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
