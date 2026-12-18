"""The ONLY module code outside agent/ may import (context/extraction-pipeline.md §5).

Version 0 wires steps 3 and 4. `build_recipe` (full pipeline with Transcribe and S3)
comes in build steps 6-7.
"""

from __future__ import annotations

import logging
import time

from . import check, extract
from .schema import AudioRef, Failure, PipelineFailure, PipelineResult, RecipeFile, Segment

__all__ = ["build_recipe", "build_recipe_from_segments", "AudioRef", "PipelineResult",
           "RecipeFile", "Segment", "PipelineFailure"]

log = logging.getLogger(__name__)

MIN_MAIN_WORDS = 20  # §8 no_speech


def main_word_count(segments: list[Segment]) -> int:
    return sum(len(s.text.split()) for s in segments if s.speaker == "main")


def build_recipe_from_segments(segments: list[Segment], recipe_id: str, *, call_model=None) -> RecipeFile:
    """Steps 3 and 4 only. No AWS calls except the model. Used by evals and tests.

    `call_model` replaces the Bedrock call (tests pass a fake); None uses agent.model.

    Cases:
    - fewer than 20 words from main speakers (incl. no segments) -> PipelineFailure(no_speech), no model call
    - model output invalid twice (schema or check rules) -> PipelineFailure(model_output_invalid)
    - model says no cooking instructions -> PipelineFailure(not_a_recipe)
    - valid draft -> RecipeFile with start_seconds computed and questions open
    """
    t0 = time.monotonic()
    words = main_word_count(segments)
    if words < MIN_MAIN_WORDS:
        raise PipelineFailure("no_speech", f"{words} words from the main speaker (need {MIN_MAIN_WORDS})")

    def accept(draft) -> str | None:
        if not draft.is_recipe:
            return None  # a valid answer; check() turns it into not_a_recipe
        return "; ".join(check.rule_errors(draft, segments)) or None

    draft = extract.extract(segments, call_model=call_model, accept=accept)
    if isinstance(draft, Failure):
        log.info("recipe=%s step=extract outcome=%s duration=%.2fs", recipe_id, draft.reason, time.monotonic() - t0)
        raise PipelineFailure(draft.reason, draft.detail)

    t1 = time.monotonic()
    result = check.check(draft, segments, recipe_id)
    log.info("recipe=%s step=check duration=%.3fs", recipe_id, time.monotonic() - t1)
    if isinstance(result, Failure):
        raise PipelineFailure(result.reason, result.detail)
    return result


def build_recipe(audio: AudioRef, recipe_id: str) -> PipelineResult:
    """Full pipeline: hear -> prepare -> extract -> check. Build steps 6-7; not in v0 yet."""
    raise NotImplementedError("build_recipe arrives with prepare.py and hear.py (build steps 6-7)")
