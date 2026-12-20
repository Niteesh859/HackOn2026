"""Data shapes for the extraction pipeline (context/extraction-pipeline.md §5, §7, §8).

Pure pydantic models, no I/O. `tests/fixtures/recipe_file.json` is the single source of
truth for the RecipeFile shape: change it, this file and the spec section together.

Two layers:
- Draft*  : what the model returns (step 3). No computed fields (start_seconds, answer).
- RecipeFile and friends: what the pipeline writes (after step 4 fills the computed fields).

Cases:
- extra keys anywhere -> rejected (extra="forbid"), so a model inventing fields is invalid
- empty from_segments -> rejected (min_length=1)
- ids must match i<n> / s<n> / q<n>
- speaker outside its enum -> rejected
- free text (`note` on ingredients and steps, recipe `notes`): null or non-blank; blank -> rejected
- schema v2 (2026-12-19) dropped optional, certain, step order, question fills/reason/state and the
  Note objects: "optional" goes in the ingredient's note, order is list order, open = answer null
- amount is one free string or null; never split into number + unit; blank string rejected
- DraftRecipe.is_recipe=False -> the model found no cooking instructions (not_a_recipe)
- cross-list rules (about ids exist, one question per null amount) live in check.py
"""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = 2

Speaker = Literal["main", "other"]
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

_NULL_WORDS = {"none", "null", "nil", "n/a"}


def _null_word(value: object) -> object:
    """A model's word for "nothing" in an optional text field -> None.

    Regression (2026-12-19 samples): the model wrote the text "None" for title and notes on
    6 of 12 clips. Cases: "None", " null ", "N/A", "nil" -> None; any other value unchanged.
    """
    if isinstance(value, str) and value.strip().lower() in _NULL_WORDS:
        return None
    return value


def _null_or_text(value: str | None, what: str) -> str | None:
    if value is not None and not value.strip():
        raise ValueError(f"{what} must be null when empty, not a blank string")
    return value


class Ingredient(_Strict):
    """Cases:
    - id not i<n> (i0, x1, i01) -> rejected
    - empty name -> rejected
    - amount / note missing -> rejected (must be given, null allowed)
    - amount null -> accepted (unknown: check.py requires a question about it); "" or blank -> rejected
    - note null -> accepted; "" or blank -> rejected; "Optional, ..." marks an optional ingredient
    - empty from_segments -> rejected
    """

    id: str = Field(pattern=r"^i[1-9][0-9]*$")
    name: str = Field(min_length=1)
    amount: str | None = Field(description="As a cook writes it ('2 tsp', '1.5 cups'), or null when unknown. Never guessed.")
    note: str | None = Field(description="Free text about this ingredient, e.g. 'Optional.' or a variation; null if none.")
    from_segments: list[int] = Field(min_length=1)

    @field_validator("amount", "note", mode="before")
    @classmethod
    def _null_words(cls, value: object) -> object:
        return _null_word(value)

    @field_validator("amount")
    @classmethod
    def _amount_not_blank(cls, value: str | None) -> str | None:
        return _null_or_text(value, "amount")

    @field_validator("note")
    @classmethod
    def _note_not_blank(cls, value: str | None) -> str | None:
        return _null_or_text(value, "note")


class DraftStep(_Strict):
    """Steps are in cooking order: their position in the list is the order.

    Cases:
    - id not s<n> -> rejected
    - empty text -> rejected
    - cue / note missing -> rejected (must be given, null allowed); blank note -> rejected
    - empty from_segments -> rejected
    """

    id: str = Field(pattern=r"^s[1-9][0-9]*$")
    text: str = Field(min_length=1, description="Simple English.")
    cue: str | None = Field(description="Doneness cue in the speaker's own words, unchanged; null for a plain time or no cue.")
    note: str | None = Field(description="Free text about this step (a tip, a warning); null if none.")
    from_segments: list[int] = Field(min_length=1)

    @field_validator("cue", "note", mode="before")
    @classmethod
    def _null_words(cls, value: object) -> object:
        return _null_word(value)

    @field_validator("note")
    @classmethod
    def _note_not_blank(cls, value: str | None) -> str | None:
        return _null_or_text(value, "note")


class DraftQuestion(_Strict):
    """Cases:
    - id not q<n> -> rejected
    - empty text -> rejected
    - about missing -> rejected; about null -> general question (existence checked in check.py)
    """

    id: str = Field(pattern=r"^q[1-9][0-9]*$")
    text: str = Field(min_length=1, description="Simple English.")
    about: str | None = Field(description="Id of an ingredient or step, or null for a general question.")

    @field_validator("about", mode="before")
    @classmethod
    def _null_words(cls, value: object) -> object:
        return _null_word(value)


class DraftRecipe(_Strict):
    """Model output (step 3). Set is_recipe=False, and leave the lists empty, when the
    segments hold no cooking instructions.

    Cases:
    - is_recipe missing -> rejected
    - only is_recipe given -> title None, notes None, all lists empty
    - any list item invalid -> rejected
    - notes blank -> rejected (null when there is nothing)
    - ingredients / steps / questions null -> [] (the model writes null for "none")
    - title, notes, amount, note, cue, about given as the text "None" / "null" / "N/A" -> null
    - extra top-level key -> rejected
    """

    is_recipe: bool
    title: str | None = Field(default=None, description="Dish name as spoken.")
    ingredients: list[Ingredient] = Field(default_factory=list)
    steps: list[DraftStep] = Field(default_factory=list, description="In cooking order.")
    notes: str | None = Field(default=None, description="Free text for the whole recipe: tips, stories, variations, serving ideas; null if none.")
    questions: list[DraftQuestion] = Field(default_factory=list)

    @field_validator("notes")
    @classmethod
    def _notes_not_blank(cls, value: str | None) -> str | None:
        return _null_or_text(value, "notes")

    @field_validator("title", "notes", mode="before")
    @classmethod
    def _null_words(cls, value: object) -> object:
        return _null_word(value)

    @field_validator("ingredients", "steps", "questions", mode="before")
    @classmethod
    def _null_list_is_empty(cls, value: object) -> object:
        # Regression (2026-12-19 eval run): the model wrote "questions": null when it had none,
        # and the whole draft was rejected (5 of 12 clips). null for a list means "none".
        return [] if value is None else value


# ---------- pipeline output ----------

class Step(DraftStep):
    """DraftStep plus start_seconds. Cases: start_seconds missing or negative -> rejected."""

    start_seconds: float = Field(ge=0, description="Start of the earliest from_segments segment. Filled by check.py.")


class Question(DraftQuestion):
    """DraftQuestion plus answer. Cases: default answer=None (the question is open); set by the app."""

    answer: str | None = None


class RecipeFile(_Strict):
    """The recipe file the pipeline writes (§7); shape = tests/fixtures/recipe_file.json.

    Cases:
    - the fixture -> accepted, and model_dump() round-trips to it exactly
    - schema_version other than 2 -> rejected; missing -> 2
    - empty recipe_id or title -> rejected
    - any of the three lists missing -> rejected; empty lists -> accepted
    - notes missing -> rejected; null -> accepted; blank -> rejected
    - a Step without start_seconds -> rejected
    - extra key (incl. v1 fields optional, certain, order, fills, reason, state) -> rejected
    """

    schema_version: Literal[2] = SCHEMA_VERSION
    recipe_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    ingredients: list[Ingredient]
    steps: list[Step]
    notes: str | None
    questions: list[Question]

    @field_validator("notes")
    @classmethod
    def _notes_not_blank(cls, value: str | None) -> str | None:
        return _null_or_text(value, "notes")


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
