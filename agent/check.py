"""Step 4: check. Enforce the code-checkable rules of context/extraction-pipeline.md §7 on
a schema-valid draft and turn it into a RecipeFile.

Pure: no I/O, no logging, no network. Schema validation itself (pydantic) happens before
this step; here we check the rules that span fields and lists.
"""

from __future__ import annotations

from .schema import (
    SCHEMA_VERSION,
    DraftRecipe,
    Failure,
    Ingredient,
    Question,
    RecipeFile,
    Segment,
    Step,
)

_DETAIL_LIMIT = 300


def _duplicate_ids(ids: list[str]) -> list[str]:
    """Ids that occur more than once, each listed once, in first-repeat order.

    Cases:
    - empty or one id -> []
    - all distinct -> []
    - an id three times -> listed once
    """
    seen: set[str] = set()
    dups: list[str] = []
    for item_id in ids:
        if item_id in seen and item_id not in dups:
            dups.append(item_id)
        seen.add(item_id)
    return dups


UNTITLED = "Untitled recipe"  # title when the dish name is never said


def rule_errors(draft: DraftRecipe, segments: list[Segment]) -> list[str]:
    """Return short human-readable rule errors for a recipe draft; empty list = passes.

    Only meaningful when draft.is_recipe is True (check() handles not_a_recipe first).
    Schema v2: steps have no `order` (list position is the order), questions have no
    `fills`/`reason`/`state`, and recipe `notes` is free text with no from_segments.

    Cases:
    - valid draft -> []
    - title missing or blank -> fine: check() uses UNTITLED (the dish is not always named; the family
      can rename it in the app). Decided 2026-12-19 after C06/C07 had no spoken dish name.
    - no steps -> error
    - duplicate id within ingredients / steps / questions -> one error per id
    - from_segments id not in segments (ingredient or step) -> error
    - from_segments id belongs to an `other` speaker segment -> error
    - the same segment id twice in one from_segments -> fine (harmless; kept as given)
    - question `about` id is not an ingredient or step id (unknown, or "n1") -> error
    - question about a step or about null -> fine (a general or step question)
    - ingredient with amount null and zero questions about it -> error
    - ingredient with amount null and two or more questions about it -> error
    - ingredient with an amount and any number of questions about it -> fine
    - zero ingredients / questions, notes null -> fine (only steps are required)

    Not checked here (not reliably code-checkable): a low-confidence word that affects an
    amount or ingredient should get a question. The model translates names and amounts
    ("adrak" -> "ginger", "dedh" -> "1.5"), so a cited segment having low-confidence words
    does not tell us the word mattered. Left to the prompt (rule 8) and evals.
    """
    errors: list[str] = []

    if not draft.steps:
        errors.append("no steps")

    # ids unique within each list
    for label, ids in (
        ("ingredient", [i.id for i in draft.ingredients]),
        ("step", [s.id for s in draft.steps]),
        ("question", [q.id for q in draft.questions]),
    ):
        for dup in _duplicate_ids(ids):
            errors.append(f"duplicate {label} id {dup}")

    # from_segments exist and are main-speaker
    speaker_by_id = {seg.id: seg.speaker for seg in segments}
    sourced = (
        [(i.id, i.from_segments) for i in draft.ingredients]
        + [(s.id, s.from_segments) for s in draft.steps]
    )
    for item_id, seg_ids in sourced:
        for seg_id in seg_ids:
            speaker = speaker_by_id.get(seg_id)
            if speaker is None:
                errors.append(f"{item_id} cites unknown segment {seg_id}")
            elif speaker != "main":
                errors.append(f"{item_id} cites segment {seg_id} from a non-main speaker")

    # question targets
    ingredient_ids = {i.id for i in draft.ingredients}
    step_ids = {s.id for s in draft.steps}
    for q in draft.questions:
        if q.about is not None and q.about not in ingredient_ids and q.about not in step_ids:
            errors.append(f"{q.id} is about unknown id {q.about}")

    # every null amount has exactly one question about that ingredient; its answer is the
    # amount (all draft questions are open)
    for ing in draft.ingredients:
        if ing.amount is not None:
            continue
        count = sum(1 for q in draft.questions if q.about == ing.id)
        if count != 1:
            errors.append(f"{ing.id} has no amount and {count} questions about it (need 1)")

    return errors


def _truncate(text: str) -> str:
    """Cases: up to 300 chars -> unchanged; longer -> first 297 chars + "..." (300 total)."""
    return text if len(text) <= _DETAIL_LIMIT else text[: _DETAIL_LIMIT - 3] + "..."


def check(draft: DraftRecipe, segments: list[Segment], recipe_id: str) -> RecipeFile | Failure:
    """Turn a schema-valid draft into a RecipeFile, or return a Failure.

    Cases:
    - draft.is_recipe False -> Failure("not_a_recipe")
    - any rule_errors -> Failure("model_output_invalid", detail = errors joined by "; ",
      truncated to 300 chars)
    - valid draft -> RecipeFile with schema_version 2, the given recipe_id, ingredients,
      steps and questions in the draft's list order (list order is cooking order), each
      step's start_seconds = min start of its from_segments, questions with answer=None,
      notes and every `note` copied unchanged
    - is_recipe False with rule-breaking lists -> still not_a_recipe (checked first)
    - empty recipe_id -> pydantic ValidationError (caller bug, not an expected failure)
    """
    if not draft.is_recipe:
        return Failure(reason="not_a_recipe", detail="the model found no cooking instructions")

    errors = rule_errors(draft, segments)
    if errors:
        return Failure(reason="model_output_invalid", detail=_truncate("; ".join(errors)))

    start_by_id = {seg.id: seg.start for seg in segments}

    ingredients = [Ingredient(**ing.model_dump()) for ing in draft.ingredients]
    steps = [
        Step(**s.model_dump(), start_seconds=min(start_by_id[i] for i in s.from_segments))
        for s in draft.steps
    ]
    questions = [Question(**q.model_dump(), answer=None) for q in draft.questions]

    return RecipeFile(
        schema_version=SCHEMA_VERSION,
        recipe_id=recipe_id,
        title=(draft.title or "").strip() or UNTITLED,
        ingredients=ingredients,
        steps=steps,
        notes=draft.notes,
        questions=questions,
    )
