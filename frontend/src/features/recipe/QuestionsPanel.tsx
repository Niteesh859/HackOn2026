import { useEffect, useRef, useState } from 'react';
import { answerQuestion, updateRecipe } from '../../api/client';
import type { AnswerQuestionRequest, OpenQuestion, RecipeDetail } from '../../types/recipe';

interface QuestionErrorState {
  message: string;
  lastPayload: AnswerQuestionRequest;
}

interface QuestionsPanelProps {
  recipe: RecipeDetail;
  onRecipeUpdated: (updated: RecipeDetail) => void;
  onFinalised: (updated: RecipeDetail) => void;
}

export function QuestionsPanel({
  recipe,
  onRecipeUpdated,
  onFinalised,
}: QuestionsPanelProps) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [validationErrors, setValidationErrors] = useState<Record<string, string>>({});
  const [submitErrors, setSubmitErrors] = useState<Record<string, QuestionErrorState>>({});
  const [submittingId, setSubmittingId] = useState<string | null>(null);

  const [isFinalising, setIsFinalising] = useState(false);
  const [finaliseError, setFinaliseError] = useState<string | null>(null);
  const [confirmingEarlyFinalise, setConfirmingEarlyFinalise] = useState(false);

  const isMountedRef = useRef(true);
  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const openQuestions = recipe.questions.filter((q) => q.status === 'open');
  const resolvedCount = recipe.questions.filter((q) => q.status !== 'open').length;
  const canFinalise = recipe.status !== 'finalised' && recipe.status !== 'failed';

  // Hide panel completely once finalised with no open questions left
  if (openQuestions.length === 0 && !canFinalise) {
    return null;
  }

  const submitAnswer = async (questionId: string, payload: AnswerQuestionRequest) => {
    setSubmittingId(questionId);
    setValidationErrors((prev) => {
      const next = { ...prev };
      delete next[questionId];
      return next;
    });
    setSubmitErrors((prev) => {
      const next = { ...prev };
      delete next[questionId];
      return next;
    });

    try {
      const updated = await answerQuestion(recipe.id, payload);
      if (!isMountedRef.current) return;
      onRecipeUpdated(updated);
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[questionId];
        return next;
      });
    } catch (err) {
      if (!isMountedRef.current) return;
      const message =
        err instanceof Error ? err.message : 'Could not save your answer. Please try again.';
      setSubmitErrors((prev) => ({
        ...prev,
        [questionId]: { message, lastPayload: payload },
      }));
    } finally {
      if (isMountedRef.current) {
        setSubmittingId(null);
      }
    }
  };

  const handleSaveTyped = (question: OpenQuestion) => {
    const trimmed = (drafts[question.id] ?? '').trim();
    if (!trimmed) {
      setValidationErrors((prev) => ({
        ...prev,
        [question.id]: 'Please type an answer or choose Not sure.',
      }));
      return;
    }
    void submitAnswer(question.id, { questionId: question.id, answer: trimmed });
  };

  const handleNotSure = (question: OpenQuestion) => {
    void submitAnswer(question.id, { questionId: question.id, skipped: true });
  };

  const handleRetryQuestion = (questionId: string) => {
    const failed = submitErrors[questionId];
    if (!failed) return;
    void submitAnswer(questionId, failed.lastPayload);
  };

  const executeFinalise = async () => {
    setIsFinalising(true);
    setFinaliseError(null);
    setConfirmingEarlyFinalise(false);
    try {
      const updated = await updateRecipe(recipe.id, { finalise: true });
      if (!isMountedRef.current) return;
      onFinalised(updated);
    } catch (err) {
      if (!isMountedRef.current) return;
      const message =
        err instanceof Error ? err.message : 'Could not finalise this recipe. Please try again.';
      setFinaliseError(message);
    } finally {
      if (isMountedRef.current) {
        setIsFinalising(false);
      }
    }
  };

  const handleFinaliseClick = () => {
    if (openQuestions.length > 0 && !confirmingEarlyFinalise) {
      setConfirmingEarlyFinalise(true);
      return;
    }
    void executeFinalise();
  };

  return (
    <section className="questions-panel no-print" aria-labelledby="questions-heading">
      <div className="questions-header">
        <div>
          <h2 id="questions-heading" className="questions-title">
            {openQuestions.length > 0
              ? `Open questions (${openQuestions.length})`
              : 'Ready to finalise'}
          </h2>
          <p className="questions-subtitle">
            {openQuestions.length > 0
              ? 'Answer each gap below (or choose Not sure) to clear uncertainty highlights.'
              : resolvedCount > 0
                ? 'All questions have been answered. Finalise to lock in this version.'
                : 'Review the recipe below and finalise when it looks ready.'}
          </p>
        </div>
        {resolvedCount > 0 && (
          <span className="readonly-pill">
            {resolvedCount} resolved
          </span>
        )}
      </div>

      {openQuestions.length > 0 && (
        <ul className="questions-list">
          {openQuestions.map((question, index) => {
            const draft = drafts[question.id] ?? '';
            const validationError = validationErrors[question.id];
            const submitError = submitErrors[question.id];
            const isBusy = submittingId === question.id;

            return (
              <li key={question.id} className="question-card">
                <div className="question-card-meta">
                  <span className="question-target-pill">
                    Question {index + 1} · {question.targetType}
                  </span>
                </div>

                <p id={`question-prompt-${question.id}`} className="question-prompt">
                  {question.prompt}
                </p>

                <form
                  className="question-controls"
                  onSubmit={(e) => {
                    e.preventDefault();
                    handleSaveTyped(question);
                  }}
                  noValidate
                >
                  <input
                    type="text"
                    className="field-input"
                    aria-labelledby={`question-prompt-${question.id}`}
                    placeholder="Type your answer…"
                    value={draft}
                    disabled={isBusy}
                    onChange={(e) => {
                      const val = e.target.value;
                      setDrafts((prev) => ({ ...prev, [question.id]: val }));
                      if (validationError) {
                        setValidationErrors((prev) => {
                          const next = { ...prev };
                          delete next[question.id];
                          return next;
                        });
                      }
                    }}
                  />
                  <button type="submit" className="btn btn-primary btn-sm" disabled={isBusy}>
                    {isBusy ? 'Saving…' : 'Save answer'}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={isBusy}
                    onClick={() => handleNotSure(question)}
                  >
                    Not sure
                  </button>
                </form>

                {validationError && (
                  <span className="field-error" role="alert">
                    {validationError}
                  </span>
                )}

                {submitError && (
                  <div className="alert alert-error inline-error" role="alert" style={{ marginBottom: 0 }}>
                    <span>{submitError.message}</span>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={isBusy}
                      onClick={() => handleRetryQuestion(question.id)}
                    >
                      Retry
                    </button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {canFinalise && (
        <div className="finalise-bar">
          <p className="finalise-copy">
            {confirmingEarlyFinalise
              ? `${openQuestions.length} ${openQuestions.length === 1 ? 'question is' : 'questions are'} still open. Finalise anyway?`
              : openQuestions.length > 0
                ? 'You can finalise now or finish answering questions first.'
                : 'Everything looks good? Mark this recipe as finalised.'}
          </p>

          <div className="finalise-actions">
            {confirmingEarlyFinalise ? (
              <>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={isFinalising}
                  onClick={() => void executeFinalise()}
                >
                  {isFinalising ? 'Finalising…' : 'Confirm finalise'}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={isFinalising}
                  onClick={() => setConfirmingEarlyFinalise(false)}
                >
                  Keep answering
                </button>
              </>
            ) : (
              <button
                type="button"
                className="btn btn-primary"
                disabled={isFinalising}
                onClick={handleFinaliseClick}
              >
                {isFinalising ? 'Finalising…' : 'Finalise'}
              </button>
            )}
          </div>
        </div>
      )}

      {finaliseError && (
        <div className="alert alert-error inline-error" role="alert" style={{ marginBottom: 0 }}>
          <span>{finaliseError}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={isFinalising}
            onClick={() => void executeFinalise()}
          >
            Retry
          </button>
        </div>
      )}
    </section>
  );
}
