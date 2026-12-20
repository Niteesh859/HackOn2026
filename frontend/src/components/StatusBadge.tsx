import type { RecipeStatus } from '../types/recipe';

const STATUS_LABELS: Record<RecipeStatus, string> = {
  AWAITING_UPLOAD: 'Awaiting upload',
  PROCESSING: 'Processing',
  NEEDS_INPUT: 'Needs your answers',
  READY: 'Ready to finalise',
  FINALISED: 'Finalised',
  FAILED: 'Failed',
};

export function formatRecipeStatus(status: RecipeStatus): string {
  return STATUS_LABELS[status] ?? status;
}

export function StatusBadge({ status }: { status: RecipeStatus }) {
  return (
    <span className={`status-badge status-${status.toLowerCase()}`}>
      <span className="status-dot" aria-hidden="true" />
      {formatRecipeStatus(status)}
    </span>
  );
}
