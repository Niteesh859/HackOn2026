import { useEffect, useRef, useState, type FormEvent } from 'react';
import { updateRecipe } from '../../api/client';
import {
  MAX_LIST_ENTRIES,
  MAX_STEP_LENGTH,
  MAX_TITLE_LENGTH,
  VersionConflictError,
  type RecipeDetail,
  type RecipeStep,
} from '../../types/recipe';

interface RecipeEditorProps {
  recipe: RecipeDetail;
  onSaved: (updated: RecipeDetail, message: string) => void;
  onStale: (latest: RecipeDetail | null, message: string) => void;
  onCancel: () => void;
}

const MAX_ENTRY_LENGTH = 500;

export function RecipeEditor({ recipe, onSaved, onStale, onCancel }: RecipeEditorProps) {
  const [title, setTitle] = useState(recipe.title);
  const [ingredients, setIngredients] = useState<string[]>(() => [...(recipe.ingredients ?? [])]);
  const [highlights, setHighlights] = useState<string[]>(() => [...(recipe.highlights ?? [])]);
  // Existing steps only; back-end patches by existing ID and offers no insert, reorder or delete.
  const [steps, setSteps] = useState<RecipeStep[]>(() =>
    (recipe.steps ?? []).map((step) => ({ ...step })),
  );

  const [validationError, setValidationError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const isMountedRef = useRef(true);
  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const performSave = async () => {
    const trimmedTitle = title.trim();
    if (!trimmedTitle) {
      setValidationError('Recipe title cannot be empty.');
      return;
    }
    if (trimmedTitle.length > MAX_TITLE_LENGTH) {
      setValidationError(`Recipe title must be ${MAX_TITLE_LENGTH} characters or fewer.`);
      return;
    }
    if (ingredients.length > MAX_LIST_ENTRIES || highlights.length > MAX_LIST_ENTRIES) {
      setValidationError(`Use at most ${MAX_LIST_ENTRIES} ingredients and ${MAX_LIST_ENTRIES} highlights.`);
      return;
    }

    const trimmedIngredients = ingredients.map((item) => item.trim());
    if (trimmedIngredients.some((item) => !item)) {
      setValidationError('Each ingredient needs text (or remove empty rows).');
      return;
    }
    if (trimmedIngredients.some((item) => item.length > MAX_ENTRY_LENGTH)) {
      setValidationError(`Each ingredient must be ${MAX_ENTRY_LENGTH} characters or fewer.`);
      return;
    }

    const trimmedHighlights = highlights.map((item) => item.trim());
    if (trimmedHighlights.some((item) => !item)) {
      setValidationError('Each highlight needs text (or remove empty rows).');
      return;
    }
    if (trimmedHighlights.some((item) => item.length > MAX_ENTRY_LENGTH)) {
      setValidationError(`Each highlight must be ${MAX_ENTRY_LENGTH} characters or fewer.`);
      return;
    }

    const trimmedSteps = steps.map((step) => ({ ...step, text: step.text.trim() }));
    if (trimmedSteps.some((step) => !step.text)) {
      setValidationError('Each cooking step needs instructions.');
      return;
    }
    if (trimmedSteps.some((step) => step.text.length > MAX_STEP_LENGTH)) {
      setValidationError(`Each step must be ${MAX_STEP_LENGTH} characters or fewer.`);
      return;
    }

    const stepsPatch: Record<string, string> = {};
    for (const step of trimmedSteps) {
      stepsPatch[step.id] = step.text;
    }

    setValidationError(null);
    setSaveError(null);
    setIsSaving(true);
    try {
      const updated = await updateRecipe(recipe.recipeId, {
        version: recipe.version,
        title: trimmedTitle,
        ingredients: trimmedIngredients,
        highlights: trimmedHighlights,
        steps: stepsPatch,
      });
      if (!isMountedRef.current) return;
      const message =
        recipe.status === 'FINALISED'
          ? 'Changes saved. The recipe is now private and ready for review again.'
          : 'Changes saved!';
      onSaved(updated, message);
    } catch (err) {
      if (!isMountedRef.current) return;
      if (err instanceof VersionConflictError) {
        onStale(err.latest, err.message);
        return;
      }
      setSaveError(
        err instanceof Error ? err.message : 'Could not save changes. Please try again.',
      );
    } finally {
      if (isMountedRef.current) setIsSaving(false);
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void performSave();
  };

  return (
    <form
      className="editor-card no-print"
      onSubmit={handleSubmit}
      aria-label="Edit recipe"
      noValidate
    >
      <div className="editor-group-header">
        <h2 className="questions-title">Edit recipe</h2>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel} disabled={isSaving}>
          Cancel
        </button>
      </div>

      {validationError && (
        <div className="alert alert-error" role="alert">
          {validationError}
        </div>
      )}

      {saveError && (
        <div className="alert alert-error inline-error" role="alert" style={{ marginBottom: 0 }}>
          <span>{saveError}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={isSaving}
            onClick={() => void performSave()}
          >
            Retry save
          </button>
        </div>
      )}

      <div className="field">
        <label htmlFor="edit-recipe-title" className="field-label">
          Recipe title
        </label>
        <input
          id="edit-recipe-title"
          type="text"
          className="field-input"
          value={title}
          maxLength={MAX_TITLE_LENGTH}
          disabled={isSaving}
          onChange={(e) => {
            setTitle(e.target.value);
            if (validationError) setValidationError(null);
          }}
        />
      </div>

      <div className="editor-group">
        <div className="editor-group-header">
          <h3 className="editor-group-title">Ingredients</h3>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={isSaving || ingredients.length >= MAX_LIST_ENTRIES}
            onClick={() => setIngredients((prev) => [...prev, ''])}
          >
            + Add ingredient
          </button>
        </div>
        {ingredients.map((item, idx) => (
          <div key={idx} className="editor-row editor-row-ingredient">
            <input
              type="text"
              className="field-input"
              aria-label={`Ingredient ${idx + 1}`}
              placeholder="Ingredient"
              value={item}
              maxLength={MAX_ENTRY_LENGTH}
              disabled={isSaving}
              onChange={(e) =>
                setIngredients((prev) =>
                  prev.map((row, rowIdx) => (rowIdx === idx ? e.target.value : row)),
                )
              }
            />
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              aria-label={`Remove ingredient ${idx + 1}`}
              disabled={isSaving}
              onClick={() => setIngredients((prev) => prev.filter((_, rowIdx) => rowIdx !== idx))}
            >
              Remove
            </button>
          </div>
        ))}
      </div>

      <div className="editor-group">
        <div className="editor-group-header">
          <h3 className="editor-group-title">Highlights</h3>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={isSaving || highlights.length >= MAX_LIST_ENTRIES}
            onClick={() => setHighlights((prev) => [...prev, ''])}
          >
            + Add highlight
          </button>
        </div>
        {highlights.map((item, idx) => (
          <div key={idx} className="editor-row editor-row-ingredient">
            <input
              type="text"
              className="field-input"
              aria-label={`Highlight ${idx + 1}`}
              placeholder="Sensory cue or tip"
              value={item}
              maxLength={MAX_ENTRY_LENGTH}
              disabled={isSaving}
              onChange={(e) =>
                setHighlights((prev) =>
                  prev.map((row, rowIdx) => (rowIdx === idx ? e.target.value : row)),
                )
              }
            />
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              aria-label={`Remove highlight ${idx + 1}`}
              disabled={isSaving}
              onClick={() => setHighlights((prev) => prev.filter((_, rowIdx) => rowIdx !== idx))}
            >
              Remove
            </button>
          </div>
        ))}
      </div>

      <div className="editor-group">
        <div className="editor-group-header">
          <h3 className="editor-group-title">Steps</h3>
        </div>
        <p className="field-hint">
          Reword existing steps only. Steps cannot be added, removed or reordered.
        </p>
        {steps.map((step, idx) => (
          <div key={step.id} className="editor-row editor-row-step">
            <textarea
              className="field-input editor-textarea"
              aria-label={`Step ${idx + 1} instructions`}
              placeholder={`Step ${idx + 1} instructions`}
              value={step.text}
              maxLength={MAX_STEP_LENGTH}
              disabled={isSaving}
              onChange={(e) =>
                setSteps((prev) =>
                  prev.map((row) =>
                    row.id === step.id ? { ...row, text: e.target.value } : row,
                  ),
                )
              }
            />
          </div>
        ))}
      </div>

      <div className="editor-footer">
        <button type="submit" className="btn btn-primary" disabled={isSaving}>
          {isSaving ? 'Saving changes…' : 'Save changes'}
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={isSaving}
          onClick={onCancel}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
