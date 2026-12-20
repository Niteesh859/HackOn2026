import { useEffect, useRef, useState } from 'react';
import { answerQuestion } from '../../api/client';
import {
  MAX_ANSWER_LENGTH,
  VersionConflictError,
  canAnswerQuestions,
  type AnswerQuestionRequest,
  type RecipeDetail,
  type RecipeQuestion,
} from '../../types/recipe';

interface QuestionErrorState {
  message: string;
  lastPayload: AnswerQuestionRequest;
}

interface QuestionsPanelProps {
  recipe: RecipeDetail;
  onRecipeUpdated: (updated: RecipeDetail) => void;
  onStale: (latest: RecipeDetail | null, message: string) => void;
}

export function QuestionsPanel({ recipe, onRecipeUpdated, onStale }: QuestionsPanelProps) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [validationErrors, setValidationErrors] = useState<Record<string, string>>({});
  const [submitErrors, setSubmitErrors] = useState<Record<string, QuestionErrorState>>({});
  const [submittingId, setSubmittingId] = useState<string | null>(null);

  const isMountedRef = useRef(true);
  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  if (!canAnswerQuestions(recipe)) return null;

  const questions = recipe.questions ?? [];
  const openQuestions = questions.filter((q) => q.status === 'OPEN');
  const resolvedCount = questions.filter((q) => q.status !== 'OPEN').length;
  if (openQuestions.length === 0) return null;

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
      const updated = await answerQuestion(recipe.recipeId, payload);
      if (!isMountedRef.current) return;
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[questionId];
        return next;
      });
      onRecipeUpdated(updated);
    } catch (err) {
      if (!isMountedRef.current) return;
      if (err instanceof VersionConflictError) {
        setDrafts((prev) => {
          const next = { ...prev };
          delete next[questionId];
          return next;
        });
        onStale(err.latest, err.message);
        return;
      }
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

  const handleSaveTyped = (question: RecipeQuestion) => {
    const trimmed = (drafts[question.questionId] ?? '').trim();
    if (!trimmed) {
      setValidationErrors((prev) => ({
        ...prev,
        [question.questionId]: 'Please type an answer or choose Not sure.',
      }));
      return;
    }
    if (trimmed.length > MAX_ANSWER_LENGTH) {
      setValidationErrors((prev) => ({
        ...prev,
        [question.questionId]: `Answers must be ${MAX_ANSWER_LENGTH} characters or fewer.`,
      }));
      return;
    }
    void submitAnswer(question.questionId, {
      version: recipe.version,
      questionId: question.questionId,
      action: 'answer',
      answer: trimmed,
    });
  };

  const handleNotSure = (question: RecipeQuestion) => {
    void submitAnswer(question.questionId, {
      version: recipe.version,
      questionId: question.questionId,
      action: 'skip',
    });
  };

  const handleRetryQuestion = (questionId: string) => {
    const failed = submitErrors[questionId];
    if (!failed) return;
    const payload: AnswerQuestionRequest =
      failed.lastPayload.action === 'skip'
        ? {
            version: recipe.version,
            questionId: failed.lastPayload.questionId,
            action: 'skip',
          }
        : {
            version: recipe.version,
            questionId: failed.lastPayload.questionId,
            action: 'answer',
            answer: failed.lastPayload.answer,
          };
    void submitAnswer(questionId, payload);
  };

  return (
    <section className="questions-panel no-print" aria-labelledby="questions-heading">
      <div className="questions-header">
        <div>
          <h2 id="questions-heading" className="questions-title">
            Open questions ({openQuestions.length})
          </h2>
          <p className="questions-subtitle">
            Answer each gap below, or choose Not sure to keep the step flagged for checking. The last
            answer moves the recipe to ready.
          </p>
        </div>
        {resolvedCount > 0 && (
          <span className="readonly-pill">{resolvedCount} resolved</span>
        )}
      </div>

      <ul className="questions-list">
        {openQuestions.map((question, index) => {
          const draft = drafts[question.questionId] ?? '';
          const validationError = validationErrors[question.questionId];
          const submitError = submitErrors[question.questionId];
          const isBusy = submittingId === question.questionId;
          const preview = question.template.replace('{answer}', draft.trim() || '…');

          return (
            <li key={question.questionId} className="question-card">
              <div className="question-card-meta">
                <span className="question-target-pill">Question {index + 1}</span>
              </div>

              <p id={`question-prompt-${question.questionId}`} className="question-prompt">
                {question.prompt}
              </p>

              <p className="question-template-preview">
                Step becomes: <span>{preview}</span>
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
                  aria-labelledby={`question-prompt-${question.questionId}`}
                  placeholder="Type your answer…"
                  value={draft}
                  maxLength={MAX_ANSWER_LENGTH}
                  disabled={isBusy}
                  onChange={(e) => {
                    const val = e.target.value;
                    setDrafts((prev) => ({ ...prev, [question.questionId]: val }));
                    if (validationError) {
                      setValidationErrors((prev) => {
                        const next = { ...prev };
                        delete next[question.questionId];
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
                <div
                  className="alert alert-error inline-error"
                  role="alert"
                  style={{ marginBottom: 0 }}
                >
                  <span>{submitError.message}</span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={isBusy}
                    onClick={() => handleRetryQuestion(question.questionId)}
                  >
                    Retry
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
