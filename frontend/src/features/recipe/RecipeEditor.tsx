import { useEffect, useRef, useState, type FormEvent } from 'react';
import { updateRecipe } from '../../api/client';
import type { Ingredient, RecipeDetail, RecipeNote, RecipeStep } from '../../types/recipe';

interface RecipeEditorProps {
  recipe: RecipeDetail;
  onSaved: (updated: RecipeDetail) => void;
  onCancel: () => void;
}

let draftCounter = 0;
function makeDraftId(prefix: string): string {
  draftCounter += 1;
  return `${prefix}-${Date.now()}-${draftCounter}`;
}

export function RecipeEditor({ recipe, onSaved, onCancel }: RecipeEditorProps) {
  const [title, setTitle] = useState(recipe.title);
  const [ingredients, setIngredients] = useState<Ingredient[]>(() =>
    recipe.ingredients.map((item) => ({ ...item })),
  );
  const [steps, setSteps] = useState<RecipeStep[]>(() =>
    [...recipe.steps].sort((a, b) => a.order - b.order).map((step) => ({ ...step })),
  );
  const [notes, setNotes] = useState<RecipeNote[]>(() =>
    recipe.notes.map((note) => ({ ...note })),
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

    const cleanedIngredients = ingredients.map((item) => ({
      ...item,
      name: item.name.trim(),
      quantity: item.quantity.trim(),
    }));
    if (cleanedIngredients.some((item) => !item.name)) {
      setValidationError('Each ingredient needs a name (or remove empty rows).');
      return;
    }

    const cleanedSteps = steps.map((step, index) => ({
      ...step,
      order: index + 1,
      text: step.text.trim(),
    }));
    if (cleanedSteps.some((step) => !step.text)) {
      setValidationError('Each cooking step needs instructions (or remove empty rows).');
      return;
    }
    if (
      cleanedSteps.some(
        (step) =>
          step.startSec !== undefined &&
          (!Number.isFinite(step.startSec) || step.startSec < 0),
      )
    ) {
      setValidationError('Step timestamps must be 0 or greater.');
      return;
    }

    const cleanedNotes = notes.map((note) => ({
      ...note,
      text: note.text.trim(),
    }));
    if (cleanedNotes.some((note) => !note.text)) {
      setValidationError('Each note or warning needs text (or remove empty rows).');
      return;
    }

    setValidationError(null);
    setSaveError(null);
    setIsSaving(true);
    try {
      const updated = await updateRecipe(recipe.id, {
        title: trimmedTitle,
        ingredients: cleanedIngredients,
        steps: cleanedSteps,
        notes: cleanedNotes,
      });
      if (!isMountedRef.current) return;
      onSaved(updated);
    } catch (err) {
      if (!isMountedRef.current) return;
      const message =
        err instanceof Error ? err.message : 'Could not save changes. Please try again.';
      setSaveError(message);
    } finally {
      if (isMountedRef.current) {
        setIsSaving(false);
      }
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void performSave();
  };

  return (
    <form className="editor-card no-print" onSubmit={handleSubmit} aria-label="Edit recipe" noValidate>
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
            disabled={isSaving}
            onClick={() =>
              setIngredients((prev) => [
                ...prev,
                { id: makeDraftId('ing'), name: '', quantity: '' },
              ])
            }
          >
            + Add ingredient
          </button>
        </div>
        {ingredients.map((item, idx) => (
          <div key={item.id} className="editor-row editor-row-ingredient">
            <input
              type="text"
              className="field-input"
              aria-label={`Ingredient ${idx + 1} name`}
              placeholder="Ingredient name"
              value={item.name}
              disabled={isSaving}
              onChange={(e) =>
                setIngredients((prev) =>
                  prev.map((row) =>
                    row.id === item.id ? { ...row, name: e.target.value } : row,
                  ),
                )
              }
            />
            <input
              type="text"
              className="field-input"
              aria-label={`Ingredient ${idx + 1} quantity`}
              placeholder="Quantity (e.g. 1 cup)"
              value={item.quantity}
              disabled={isSaving}
              onChange={(e) =>
                setIngredients((prev) =>
                  prev.map((row) =>
                    row.id === item.id ? { ...row, quantity: e.target.value } : row,
                  ),
                )
              }
            />
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              aria-label={`Remove ingredient ${idx + 1}`}
              disabled={isSaving}
              onClick={() =>
                setIngredients((prev) => prev.filter((row) => row.id !== item.id))
              }
            >
              Remove
            </button>
          </div>
        ))}
      </div>

      <div className="editor-group">
        <div className="editor-group-header">
          <h3 className="editor-group-title">Steps</h3>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={isSaving}
            onClick={() =>
              setSteps((prev) => [
                ...prev,
                { id: makeDraftId('step'), order: prev.length + 1, text: '' },
              ])
            }
          >
            + Add step
          </button>
        </div>
        {steps.map((step, idx) => (
          <div key={step.id} className="editor-row editor-row-step">
            <textarea
              className="field-input editor-textarea"
              aria-label={`Step ${idx + 1} instructions`}
              placeholder={`Step ${idx + 1} instructions`}
              value={step.text}
              disabled={isSaving}
              onChange={(e) =>
                setSteps((prev) =>
                  prev.map((row) =>
                    row.id === step.id ? { ...row, text: e.target.value } : row,
                  ),
                )
              }
            />
            <input
              type="number"
              min={0}
              className="field-input"
              aria-label={`Step ${idx + 1} timestamp seconds`}
              placeholder="Sec (opt.)"
              value={step.startSec ?? ''}
              disabled={isSaving}
              onChange={(e) => {
                const raw = e.target.value;
                setSteps((prev) =>
                  prev.map((row) =>
                    row.id === step.id
                      ? { ...row, startSec: raw === '' ? undefined : Number(raw) }
                      : row,
                  ),
                );
              }}
            />
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              aria-label={`Remove step ${idx + 1}`}
              disabled={isSaving}
              onClick={() => setSteps((prev) => prev.filter((row) => row.id !== step.id))}
            >
              Remove
            </button>
          </div>
        ))}
      </div>

      <div className="editor-group">
        <div className="editor-group-header">
          <h3 className="editor-group-title">Notes &amp; warnings</h3>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={isSaving}
            onClick={() =>
              setNotes((prev) => [
                ...prev,
                { id: makeDraftId('note'), kind: 'tip', text: '' },
              ])
            }
          >
            + Add note
          </button>
        </div>
        {notes.map((note, idx) => (
          <div key={note.id} className="editor-row editor-row-note">
            <select
              className="field-input"
              aria-label={`Note ${idx + 1} type`}
              value={note.kind}
              disabled={isSaving}
              onChange={(e) =>
                setNotes((prev) =>
                  prev.map((row) =>
                    row.id === note.id
                      ? { ...row, kind: e.target.value as RecipeNote['kind'] }
                      : row,
                  ),
                )
              }
            >
              <option value="tip">Tip</option>
              <option value="warning">Warning</option>
              <option value="note">Note</option>
            </select>
            <input
              type="text"
              className="field-input"
              aria-label={`Note ${idx + 1} text`}
              placeholder="Tip, warning, or note"
              value={note.text}
              disabled={isSaving}
              onChange={(e) =>
                setNotes((prev) =>
                  prev.map((row) =>
                    row.id === note.id ? { ...row, text: e.target.value } : row,
                  ),
                )
              }
            />
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              aria-label={`Remove note ${idx + 1}`}
              disabled={isSaving}
              onClick={() => setNotes((prev) => prev.filter((row) => row.id !== note.id))}
            >
              Remove
            </button>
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
