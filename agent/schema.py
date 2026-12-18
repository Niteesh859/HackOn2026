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
- amount is one free string or null; never split into number + unit; blank string rejected
- DraftRecipe.is_recipe=False -> the model found no cooking instructions (not_a_recipe)
- cross-list rules (about ids exist, order 1..N, one question per null amount) live in check.py
"""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = 1

Speaker = Literal["main", "other"]
QuestionReason = Literal["underspecified", "unsaid", "misheard"]
QuestionFills = Literal["amount", "note"]
QuestionState = Literal["open", "answered", "skipped"]
FailureReason = Literal["transcription_failed", "no_speech", "not_a_recipe", "model_output_invalid"]

# Derived from the Literal so the two can never drift apart.
FAILURE_REASONS: tuple[str, ...] = get_args(FailureReason)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- step 2 output ----------

class Segment(_Strict):
    """One transcript segment (§7).

    Cases:
    - id < 1 -> rejected
    - speaker not main/other -> rejected
    - start or end negative -> rejected
    - end < start -> rejected; end == start (zero length) -> accepted
    - empty text -> accepted (prepare decides what to drop)
    - low_confidence_words missing -> []
    """

    id: int = Field(ge=1)
    speaker: Speaker
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str
    low_confidence_words: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _end_not_before_start(self) -> Segment:
        if self.end < self.start:
            raise ValueError(f"segment end {self.end} is before start {self.start}")
        return self


# ---------- recipe parts (shared by draft and file) ----------

class Ingredient(_Strict):
    """Cases:
    - id not i<n> (i0, x1, i01) -> rejected
    - empty name -> rejected
    - amount missing -> rejected (must be given, null allowed)
    - amount null -> accepted; amount "" or blank -> rejected (use null for unknown)
    - amount null with certain=True -> accepted here (check.py forces certain False;
      RecipeFile rejects it)
    - empty from_segments -> rejected
    """

    id: str = Field(pattern=r"^i[1-9][0-9]*$")
    name: str = Field(min_length=1)
    amount: str | None = Field(description="As a cook writes it ('2 tsp', '1.5 cups'), or null when unknown. Never guessed.")
    optional: bool
    certain: bool = Field(description="False whenever amount is null or came from a low-confidence word.")
    from_segments: list[int] = Field(min_length=1)

    @field_validator("amount")
    @classmethod
    def _amount_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("amount must be null when unknown, not a blank string")
        return value


class Note(_Strict):
    """Cases: id not n<n> -> rejected; empty text -> rejected; empty from_segments -> rejected."""

    id: str = Field(pattern=r"^n[1-9][0-9]*$")
    text: str = Field(min_length=1)
    from_segments: list[int] = Field(min_length=1)


class DraftStep(_Strict):
    """Cases:
    - id not s<n> -> rejected
    - order < 1 -> rejected (gaps / duplicates are check.py's job)
    - empty text -> rejected
    - cue missing -> rejected (must be given, null allowed)
    - empty from_segments -> rejected
    """

    id: str = Field(pattern=r"^s[1-9][0-9]*$")
    order: int = Field(ge=1)
    text: str = Field(min_length=1, description="Simple English.")
    cue: str | None = Field(description="Doneness cue in the speaker's own words, unchanged; null for a plain time or no cue.")
    from_segments: list[int] = Field(min_length=1)


class DraftQuestion(_Strict):
    """Cases:
    - id not q<n> -> rejected
    - empty text -> rejected
    - about missing -> rejected; about null -> general question (existence checked in check.py)
    - fills not amount/note -> rejected
    - reason not underspecified/unsaid/misheard -> rejected
    """

    id: str = Field(pattern=r"^q[1-9][0-9]*$")
    text: str = Field(min_length=1, description="Simple English.")
    about: str | None = Field(description="Id of an ingredient or step, or null for a general question.")
    fills: QuestionFills
    reason: QuestionReason


class DraftRecipe(_Strict):
    """Model output (step 3). Set is_recipe=False, and leave the lists empty, when the
    segments hold no cooking instructions.

    Cases:
    - is_recipe missing -> rejected
    - only is_recipe given -> title None, all lists empty
    - any list item invalid -> rejected
    - extra top-level key -> rejected
    """

    is_recipe: bool
    title: str | None = Field(default=None, description="Dish name as spoken.")
    ingredients: list[Ingredient] = Field(default_factory=list)
    steps: list[DraftStep] = Field(default_factory=list)
    notes: list[Note] = Field(default_factory=list)
    questions: list[DraftQuestion] = Field(default_factory=list)


# ---------- pipeline output ----------

class Step(DraftStep):
    """DraftStep plus start_seconds. Cases: start_seconds missing or negative -> rejected."""

    start_seconds: float = Field(ge=0, description="Start of the earliest from_segments segment. Filled by check.py.")


class Question(DraftQuestion):
    """DraftQuestion plus answer/state. Cases: defaults answer=None, state="open";
    state outside open/answered/skipped -> rejected."""

    answer: str | None = None
    state: QuestionState = "open"


class RecipeFile(_Strict):
    """The recipe file the pipeline writes (§7); shape = tests/fixtures/recipe_file.json.

    Cases:
    - the fixture -> accepted, and model_dump() round-trips to it exactly
    - schema_version other than 1 -> rejected; missing -> 1
    - empty recipe_id or title -> rejected
    - any of the four lists missing -> rejected; empty lists -> accepted
    - a Step without start_seconds -> rejected
    - an ingredient with amount null and certain=True -> rejected (§7 field rule)
    - extra key -> rejected
    """

    schema_version: Literal[1] = SCHEMA_VERSION
    recipe_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    ingredients: list[Ingredient]
    steps: list[Step]
    notes: list[Note]
    questions: list[Question]

    @model_validator(mode="after")
    def _null_amount_is_uncertain(self) -> RecipeFile:
        for ing in self.ingredients:
            if ing.amount is None and ing.certain:
                raise ValueError(f"ingredient {ing.id} has amount null, so certain must be false")
        return self


# ---------- contract types (§5) ----------

class AudioRef(_Strict):
    """Cases: empty bucket or key -> rejected."""

    bucket: str = Field(min_length=1)
    key: str = Field(min_length=1)  # audio/{user_id}/{recipe_id}.m4a


class PipelineResult(_Strict):
    """What build_recipe returns (§5).

    Cases:
    - ok=True with recipe_key and no failure_reason -> accepted
    - ok=True without recipe_key -> rejected
    - ok=True with a failure_reason -> rejected
    - ok=False with failure_reason -> accepted
    - ok=False without failure_reason -> rejected
    - ok=False with a recipe_key -> rejected (never write a recipe file on failure, §8)
    - failure_reason outside §8 codes -> rejected
    - question_count < 0 -> rejected
    """

    ok: bool
    recipe_key: str | None = None  # recipes/{user_id}/{recipe_id}.json
    question_count: int = Field(default=0, ge=0)
    failure_reason: FailureReason | None = None
    failure_detail: str | None = None

    @model_validator(mode="after")
    def _ok_matches_fields(self) -> PipelineResult:
        if self.ok:
            if not self.recipe_key:
                raise ValueError("ok=True needs a recipe_key")
            if self.failure_reason is not None:
                raise ValueError("ok=True must not carry a failure_reason")
        else:
            if self.failure_reason is None:
                raise ValueError("ok=False needs a failure_reason")
            if self.recipe_key is not None:
                raise ValueError("ok=False must not carry a recipe_key")
        return self


class Failure(_Strict):
    """An expected failure (§8). Returned, not raised, by the steps.

    Cases: reason outside §8 codes -> rejected; detail missing -> rejected.
    """

    reason: FailureReason
    detail: str


class PipelineFailure(Exception):
    """Raised by contracts.build_recipe_from_segments for an expected failure;
    contracts.build_recipe turns it into PipelineResult(ok=False).

    Cases:
    - reason in FAILURE_REASONS -> .reason, .detail set; str() is "<reason>: <detail>"
    - unknown reason -> ValueError (programming error)
    """

    def __init__(self, reason: str, detail: str):
        if reason not in FAILURE_REASONS:
            raise ValueError(f"unknown failure reason: {reason}")
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail
