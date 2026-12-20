import type { RecipeStatus } from '../types/recipe';

const STATUS_LABELS: Record<RecipeStatus, string> = {
  uploading: 'Uploading',
  processing: 'Processing',
  needs_review: 'Needs review',
  finalised: 'Finalised',
  failed: 'Failed',
};

export function formatRecipeStatus(status: RecipeStatus): string {
  return STATUS_LABELS[status] ?? status;
}

export function StatusBadge({ status }: { status: RecipeStatus }) {
  return (
    <span className={`status-badge status-${status}`}>
      <span className="status-dot" aria-hidden="true" />
      {formatRecipeStatus(status)}
    </span>
  );
}
