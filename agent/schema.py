"""Data shapes for the extraction pipeline (context/extraction-pipeline.md §5, §7, §8).

Pure pydantic models, no I/O. `tests/fixtures/recipe_file.json` is the single source of
truth for the RecipeFile shape: change it, this file and the spec section together.

Two layers:
- Draft*  : what the model returns (step 3). No computed fields (start_seconds, answer, state).
- RecipeFile and friends: what the pipeline writes (after step 4 fills the computed fields).

Cases:
- extra keys anywhere -> rejected (extra="forbid"), so a model inventing fields is invalid
- empty from_segments -> rejected (min_length=1)
- ids must match i<n> / s<n> / n<n> / q<n>
- reason / fills / state / speaker outside their enums -> rejected
- amount is one free string or null; never split into number + unit
- DraftRecipe.is_recipe=False -> the model found no cooking instructions (not_a_recipe)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1

Speaker = Literal["main", "other"]
QuestionReason = Literal["underspecified", "unsaid", "misheard"]
QuestionFills = Literal["amount", "note"]
QuestionState = Literal["open", "answered", "skipped"]
FailureReason = Literal["transcription_failed", "no_speech", "not_a_recipe", "model_output_invalid"]

FAILURE_REASONS: tuple[str, ...] = ("transcription_failed", "no_speech", "not_a_recipe", "model_output_invalid")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- step 2 output ----------

class Segment(_Strict):
    id: int = Field(ge=1)
    speaker: Speaker
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str
    low_confidence_words: list[str] = Field(default_factory=list)


# ---------- recipe parts (shared by draft and file) ----------

class Ingredient(_Strict):
    id: str = Field(pattern=r"^i[1-9][0-9]*$")
    name: str = Field(min_length=1)
    amount: str | None = Field(description="As a cook writes it ('2 tsp', '1.5 cups'), or null when unknown. Never guessed.")
    optional: bool
    certain: bool = Field(description="False whenever amount is null or came from a low-confidence word.")
    from_segments: list[int] = Field(min_length=1)


class Note(_Strict):
    id: str = Field(pattern=r"^n[1-9][0-9]*$")
    text: str = Field(min_length=1)
    from_segments: list[int] = Field(min_length=1)


class DraftStep(_Strict):
    id: str = Field(pattern=r"^s[1-9][0-9]*$")
    order: int = Field(ge=1)
    text: str = Field(min_length=1, description="Simple English.")
    cue: str | None = Field(description="Doneness cue in the speaker's own words, unchanged; null for a plain time or no cue.")
    from_segments: list[int] = Field(min_length=1)


class DraftQuestion(_Strict):
    id: str = Field(pattern=r"^q[1-9][0-9]*$")
    text: str = Field(min_length=1, description="Simple English.")
    about: str | None = Field(description="Id of an ingredient or step, or null for a general question.")
    fills: QuestionFills
    reason: QuestionReason


class DraftRecipe(_Strict):
    """Model output (step 3). Set is_recipe=False, and leave the lists empty, when the
    segments hold no cooking instructions."""

    is_recipe: bool
    title: str | None = Field(default=None, description="Dish name as spoken.")
    ingredients: list[Ingredient] = Field(default_factory=list)
    steps: list[DraftStep] = Field(default_factory=list)
    notes: list[Note] = Field(default_factory=list)
    questions: list[DraftQuestion] = Field(default_factory=list)


# ---------- pipeline output ----------

class Step(DraftStep):
    start_seconds: float = Field(ge=0, description="Start of the earliest from_segments segment. Filled by check.py.")


class Question(DraftQuestion):
    answer: str | None = None
    state: QuestionState = "open"


class RecipeFile(_Strict):
    schema_version: Literal[1] = SCHEMA_VERSION
    recipe_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    ingredients: list[Ingredient]
    steps: list[Step]
    notes: list[Note]
    questions: list[Question]


# ---------- contract types (§5) ----------

class AudioRef(_Strict):
    bucket: str = Field(min_length=1)
    key: str = Field(min_length=1)  # audio/{user_id}/{recipe_id}.m4a


class PipelineResult(_Strict):
    ok: bool
    recipe_key: str | None = None  # recipes/{user_id}/{recipe_id}.json
    question_count: int = 0
    failure_reason: FailureReason | None = None
    failure_detail: str | None = None


class Failure(_Strict):
    """An expected failure (§8). Returned, not raised, by the steps."""

    reason: FailureReason
    detail: str


class PipelineFailure(Exception):
    """Raised by contracts.build_recipe_from_segments for an expected failure;
    contracts.build_recipe turns it into PipelineResult(ok=False)."""

    def __init__(self, reason: str, detail: str):
        if reason not in FAILURE_REASONS:
            raise ValueError(f"unknown failure reason: {reason}")
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail
